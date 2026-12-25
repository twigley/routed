"""Advisory inspection of named signals against saved KiCad zone fills."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from matplotlib.path import Path as Polygon

from ..constraints import impedance
from ..constraints.derive_rules import _stackup
from ..io import sexpr
from ..router import board as bmod
from ..router.quality import _copper, pair_lengths

STEP_MM = 0.1


def _requirements(path, layers):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected an object keyed by critical net name")
    for net, spec in data.items():
        fields = {"reference", "layers", "reference_layers", "pair", "max_skew_mm",
                  "impedance_ohm", "impedance_tolerance_pct"}
        if not net.strip() or not isinstance(spec, dict) or set(spec) - fields:
            raise ValueError(f"Invalid critical net specification for {net!r}")
        ref = spec.get("reference")
        if not isinstance(ref, str) or not ref.strip() or ref == net:
            raise ValueError(f"Supply a distinct reference net for {net!r}")
        for field in ("layers", "reference_layers"):
            allowed = spec.get(field, layers)
            if not isinstance(allowed, list) or not allowed or any(x not in layers for x in allowed):
                raise ValueError(f"Invalid {field} for {net!r}")
        if "pair" in spec or "max_skew_mm" in spec:
            mate = spec.get("pair")
            if not isinstance(mate, str) or not mate.strip() or mate in (ref, net):
                raise ValueError(f"Supply a distinct pair net for {net!r}")
        for field in ("max_skew_mm", "impedance_ohm", "impedance_tolerance_pct"):
            if field not in spec:
                continue
            value = spec[field]
            if (type(value) not in (float, int) or not math.isfinite(value) or value < 0
                    or (field == "impedance_ohm" and not value)
                    or (field == "impedance_tolerance_pct" and ("impedance_ohm" not in spec or value > 100))):
                raise ValueError(f"Invalid {field} for {net!r}")
    return data


def _aligned_gap(segment, mates, reference_fills):
    """Require a single equal-width, parallel mate with a shared reference polygon."""
    x, y, u, v, width, layer, _ = segment
    length = math.hypot(u - x, v - y)
    if length <= 0:
        return None
    dx, dy = (u - x) / length, (v - y) / length
    gaps = []
    for a, b, c, d, w, level, _ in mates:
        if level != layer or not math.isclose(width, w):
            continue
        if abs((c - a) * dy - (d - b) * dx) > 1e-6:
            continue
        left, right = sorted(((a - x) * dx + (b - y) * dy, (c - x) * dx + (d - y) * dy))
        if abs(left) <= 1e-6 and abs(right - length) <= 1e-6:
            corners = [(x, y), (u, v), (c, d), (a, b)] if (c - a) * dx + (d - b) * dy > 0 else [
                (x, y), (u, v), (a, b), (c, d)]
            perimeter = Polygon([*corners, corners[0]])
            if any(poly.contains_points(corners).all() and not poly.intersects_path(perimeter, filled=False)
                   for poly in reference_fills):
                gaps.append(abs((a - x) * dy - (b - y) * dx) - width)
    return gaps[0] if len(gaps) == 1 and gaps[0] > 0 else None


def _electrical(spec, b, net, tracks, vias, segments, stack, incomplete, continuous, fills):
    """Explicit targets only. Never treat a missing mate or stack-up as a zero deviation."""
    mate = spec.get("pair")
    mates = [t for t in tracks if t[6] == mate] if mate else []
    unavailable = ("incomplete board" if incomplete else "missing tracks" if not segments or (mate and not mates)
                   else None)
    result = {}
    if mate:
        limit = spec.get("max_skew_mm")
        pair = result["pair"] = dict(net=mate, max_skew_mm=limit, status="unknown")
        if unavailable:
            pair["reason"] = unavailable
        else:
            a, c = pair_lengths(b, net, mate, tracks, vias)
            skew = abs(a - c)
            pair.update(lengths_mm=[a, c], skew_mm=round(skew, 6),
                        status="review" if limit is not None and skew > limit + 1e-9 else "measured")
    if "impedance_ohm" not in spec:
        return result
    target, tolerance = spec["impedance_ohm"], spec.get("impedance_tolerance_pct")
    z = result["impedance"] = dict(target_ohm=target, tolerance_pct=tolerance, status="unknown")
    h, t, er = (stack.get(k, 0) for k in ("dielectric_h_mm", "outer_copper_mm", "er"))
    if unavailable or not continuous or h <= 0 or t <= 0 or not 1 <= er <= 15:
        z["reason"] = unavailable or ("unverified reference" if not continuous else "missing or invalid stack-up")
        return result
    reference_fills = [Polygon(np.vstack([poly.vertices, poly.vertices[0]]))
                       for name, poly in fills.get(1, []) if name == spec["reference"]]
    estimates = []
    for segment in segments:
        width, layer = segment[4:6]
        if layer != 0 or not impedance.valid_microstrip(width, h, er):
            z["reason"] = "unsupported layer or microstrip dimensions"
            return result
        if mate:
            gap = _aligned_gap(segment, mates, reference_fills) if len(segments) == len(mates) else None
            if gap is None:
                z["reason"] = "pair spacing or shared reference unverified"
                return result
            estimates.append(impedance.microstrip_zdiff(width, gap, h, t, er))
        else:
            estimates.append(impedance.microstrip_z0(width, h, t, er))
    error = max(abs(x - target) for x in estimates) / target * 100
    z.update(method="odd-mode field solution, microstrip pair" if mate else "field solution, microstrip",
             range_ohm=[round(min(estimates), 3), round(max(estimates), 3)], max_deviation_pct=round(error, 3),
             status="review" if tolerance is not None and error > tolerance else "estimated")
    return result


def review(board: Path, requirements: Path, *, incomplete: bool = False) -> dict:
    b = bmod.load(board)
    specs = _requirements(requirements, b.copper)
    tracks, vias, fills = _copper(board, b)
    stack = _stackup(sexpr.parse(board.read_text(encoding="utf-8")))
    result = {}
    for net, spec in specs.items():
        reference = spec["reference"]
        gaps, outside, unknown = [], [], set()
        boundaries, transitions, endpoints = [], [], {}
        reference_layers = spec.get("reference_layers", b.copper)
        if incomplete:
            unknown.add("board connectivity incomplete or unverified")
        segments = [t for t in tracks if t[6] == net]
        if not segments:
            unknown.add("no signal tracks")
        for x, y, u, v, _, layer, _ in segments:
            name = b.copper[layer]
            loc = dict(layer=name, start_mm=[x, y], end_mm=[u, v])
            if name not in spec.get("layers", b.copper):
                outside.append(loc)
            if stack.get("copper_layers") != len(b.copper):
                unknown.add("missing or inconsistent copper stack-up")
                continue
            adjacent = [k for k in (layer - 1, layer + 1)
                        if 0 <= k < len(b.copper) and b.copper[k] in reference_layers]
            if not adjacent:
                gaps.append(dict(loc, reason="no permitted adjacent reference layer"))
                continue
            if not any(fills.get(k) for k in adjacent):
                unknown.add(f"no saved adjacent fills for {name}")
                continue
            n = max(1, math.ceil(math.hypot(u - x, v - y) / STEP_MM))
            points = np.array([x, y]) + ((np.arange(n) + 0.5) / n)[:, None] * [u - x, v - y]
            covered = np.zeros(n, dtype=bool)
            spans = set()
            # A track may end on a polygon edge. Count only interior crossings,
            # leaving the endpoint check to the adjoining segment or transition.
            inset = min(0.25, 1e-6 / max(math.hypot(u - x, v - y), 1e-9))
            dx, dy = inset * (u - x), inset * (v - y)
            line = Polygon([(x + dx, y + dy), (u - dx, v - dy)])
            for k in adjacent:
                for idx, (other, poly) in enumerate(fills.get(k, [])):
                    if other == reference:
                        inside = poly.contains_points(points)
                        covered |= inside
                        if inside.all():
                            # A thin slit or fill boundary can fall between samples.
                            closed = Polygon(np.vstack([poly.vertices, poly.vertices[0]]))
                            if not closed.intersects_path(line, filled=False):
                                spans.add((b.copper[k], idx))
            if not covered.all():
                gaps.append(dict(loc, first_gap_mm=points[~covered][0].round(4).tolist(),
                                 uncovered_samples=int((~covered).sum()), samples=n))
            elif not spans:
                boundaries.append(dict(loc, reason="reference boundary crossing or change of fill polygon"))
            for point in ((x, y), (u, v)):
                endpoints.setdefault(point, []).append((name, spans))
        ref_vias = [(x, y) for x, y, _, n in vias if n == reference]
        for point, ends in endpoints.items():
            signal_layers = sorted({l for l, _ in ends})
            if len(signal_layers) > 1:
                transitions.append(dict(at_mm=list(point), layers=signal_layers,
                                        reference_layers=sorted({l for _, ids in ends for l, _ in ids}),
                                        nearest_reference_via_mm=min((math.dist(point, v) for v in ref_vias),
                                                                     default=None)))
            elif len(ends) > 1 and all(ids for _, ids in ends) and not set.intersection(*(ids for _, ids in ends)):
                boundaries.append(dict(at_mm=list(point), layer=signal_layers[0], reason="change of fill polygon"))
        electrical = _electrical(spec, b, net, tracks, vias, segments, stack, incomplete,
                                 not (gaps or boundaries or transitions or unknown), fills)
        flag = gaps or outside or boundaries or transitions or any(x["status"] == "review" for x in electrical.values())
        unknown.update(x["reason"] for x in electrical.values() if x["status"] == "unknown")
        result[net] = dict(reference=reference, segments=len(segments), gaps=gaps, outside_layers=outside,
                           reference_layers=reference_layers, boundaries=boundaries, transitions=transitions, **electrical,
                           allowed_layers=spec.get("layers", b.copper), unknown=sorted(unknown),
                           status="review" if flag else "unknown" if unknown else "covered_samples",
                           vias_mm=[[x, y] for x, y, _, via_net in vias if via_net == net])
    return dict(advisory=True, max_sample_step_mm=STEP_MM, nets=result,
                method="Saved adjacent fills and layer changes at shared segment ends. Arcs use two chords. "
                       "Pair lengths use shared footprint spans or total track length. Impedance estimates "
                       "use front microstrip only. Via return paths, fill freshness and electrical continuity "
                       "are unverified. A polygon boundary is a review flag, not proof of isolation.")
