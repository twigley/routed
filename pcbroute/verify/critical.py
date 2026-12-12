"""Advisory inspection of named signals against saved KiCad zone fills."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from ..constraints.engine import _stackup
from ..io import sexpr
from ..router import board as bmod
from ..router.quality import _copper

STEP_MM = 0.1


def _requirements(path, layers):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not data:
        raise ValueError("Expected an object keyed by critical net name")
    for net, spec in data.items():
        if not net.strip() or not isinstance(spec, dict) or set(spec) - {"reference", "layers"}:
            raise ValueError(f"Invalid critical net specification for {net!r}")
        ref = spec.get("reference")
        if not isinstance(ref, str) or not ref.strip() or ref == net:
            raise ValueError(f"Supply a distinct reference net for {net!r}")
        allowed = spec.get("layers", layers)
        if not isinstance(allowed, list) or not allowed or any(x not in layers for x in allowed):
            raise ValueError(f"Invalid copper layers for {net!r}")
    return data


def review(board: Path, requirements: Path) -> dict:
    b = bmod.load(board)
    specs = _requirements(requirements, b.copper)
    tracks, vias, fills = _copper(board, b)
    stack = _stackup(sexpr.parse(board.read_text(encoding="utf-8")))
    result = {}
    for net, spec in specs.items():
        reference = spec["reference"]
        gaps, outside, unknown = [], [], set()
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
            adjacent = [k for k in (layer - 1, layer + 1) if 0 <= k < len(b.copper)]
            if not any(fills.get(k) for k in adjacent):
                unknown.add(f"no saved adjacent fills for {name}")
                continue
            n = max(1, math.ceil(math.hypot(u - x, v - y) / STEP_MM))
            points = np.array([x, y]) + ((np.arange(n) + 0.5) / n)[:, None] * [u - x, v - y]
            covered = np.zeros(n, dtype=bool)
            for k in adjacent:
                for other, poly in fills.get(k, []):
                    if other == reference:
                        covered |= poly.contains_points(points)
            if not covered.all():
                gaps.append(dict(loc, first_gap_mm=points[~covered][0].round(4).tolist(),
                                 uncovered_samples=int((~covered).sum()), samples=n))
        result[net] = dict(reference=reference, segments=len(segments), gaps=gaps, outside_layers=outside,
                           allowed_layers=spec.get("layers", b.copper), unknown=sorted(unknown),
                           status="review" if gaps or outside else "unknown" if unknown else "covered_samples",
                           vias_mm=[[x, y] for x, y, _, via_net in vias if via_net == net])
    return dict(advisory=True, max_sample_step_mm=STEP_MM, nets=result,
                method="Saved adjacent zone fills at track centreline samples. Arcs use two chords. "
                       "Via return paths, fill freshness and electrical continuity are unverified.")
