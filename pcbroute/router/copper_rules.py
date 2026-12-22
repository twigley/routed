"""Design rules from the designer's own copper, for a board that has no rules of its own.

A board with no `.kicad_pro` (or one that holds only KiCad's defaults) gives the router no track width, via size or
clearance. The router then uses its defaults (0.25 mm track, 0.6 mm via, 0.2 mm clearance), which can be too large for the
pins of a fine-pitch part: zynq-sdr-dongle has 0.1 mm tracks and 0.4 / 0.2 mm vias, and 467 of its connections had no way
(docs/design/DENSE_BOARD_SPEED.md). The sizes in the copper are the rules that the designer could really use.

`infer` reads the tracks and vias of the board file, whether or not the router keeps them, and returns the sizes. The
fab and board minimums are a floor. Only the width and via size may go above the defaults, because the designer used
them; a clearance only goes below the default, because a wide gap is not a rule.
"""
from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path

from ..io import sexpr

# the values that KiCad writes into a new project: a project with only these has no design rules of its own
KICAD_DEFAULTS = {"clearance": (0.2,), "track_width": (0.2,), "via_diameter": (0.6, 0.8), "via_drill": (0.3, 0.4)}
# the board minimums that KiCad writes into a new project (the clearance and the ring are 0 / 0.1 mm there)
KICAD_MINIMUMS = {"min_track_width": 0.2, "min_clearance": 0.0, "min_via_diameter": 0.5, "min_via_annular_width": 0.1,
                  "min_through_hole_diameter": 0.3}
LOW = 0.10          # percentile of track widths and via diameters: the narrowest common size, not the odd stub
LOW_GAP = 0.05      # percentile of the nearest-gap of each item
MIN_TRACKS, MIN_VIAS, MIN_GAPS = 20, 5, 30
SEARCH = 0.3        # mm: a gap above this is not near enough to say anything about the clearance
STEP = 0.005        # mm: sizes are rounded to this


def rules_are_default(pj: dict, has_dru: bool) -> bool:
    """True if the project holds no design rules (none, or only the values that KiCad writes into a new project)."""
    if has_dru:
        return False
    classes = pj.get("net_settings", {}).get("classes", [])
    for c in classes:
        for key, ok in KICAD_DEFAULTS.items():
            if c.get(key) is not None and not any(abs(c[key] - v) < 1e-6 for v in ok):
                return False
    return True


def _pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[int(q * (len(s) - 1))]


def _round(x: float) -> float:
    return round(round(x / STEP) * STEP, 4)


def _seg_dist(a, b) -> float:
    """Distance between two segments (each ((x1, y1), (x2, y2)))."""
    (p, p2), (q, q2) = a, b
    d1, d2, r = (p2[0] - p[0], p2[1] - p[1]), (q2[0] - q[0], q2[1] - q[1]), (p[0] - q[0], p[1] - q[1])
    A, E, B = d1[0] ** 2 + d1[1] ** 2, d2[0] ** 2 + d2[1] ** 2, d1[0] * d2[0] + d1[1] * d2[1]
    C, F = d1[0] * r[0] + d1[1] * r[1], d2[0] * r[0] + d2[1] * r[1]
    den = A * E - B * B
    s = min(max((B * F - C * E) / den, 0.0), 1.0) if den > 1e-12 and A > 1e-12 else 0.0
    t = (B * s + F) / E if E > 1e-12 else 0.0
    if t < 0 or t > 1:
        t = min(max(t, 0.0), 1.0)
        s = min(max((B * t - C) / A, 0.0), 1.0) if A > 1e-12 else 0.0
    return math.hypot(p[0] + d1[0] * s - q[0] - d2[0] * t, p[1] + d1[1] * s - q[1] - d2[1] * t)


def _gaps(items: list[tuple]) -> list[float]:
    """For each item (a, b, radius, layers, net), the smallest edge-to-edge gap to copper of another net on a shared
    layer, where that gap is between 0 and SEARCH. Items with none are left out."""
    cell = 1.0
    grid: dict[tuple[int, int], list[int]] = {}
    for i, (a, b, r, _, _) in enumerate(items):
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        pad = r + SEARCH
        for cx in range(math.floor((x0 - pad) / cell), math.floor((x1 + pad) / cell) + 1):
            for cy in range(math.floor((y0 - pad) / cell), math.floor((y1 + pad) / cell) + 1):
                grid.setdefault((cx, cy), []).append(i)
    best: dict[int, float] = {}
    for ids in grid.values():
        for n, i in enumerate(ids):
            ai, bi, ri, li, ni = items[i]
            for j in ids[n + 1:]:
                aj, bj, rj, lj, nj = items[j]
                if ni == nj or not ni or not nj or not set(li) & set(lj):
                    continue
                g = _seg_dist((ai, bi), (aj, bj)) - ri - rj
                if 0 < g < SEARCH:
                    best[i] = min(g, best.get(i, SEARCH))
                    best[j] = min(g, best.get(j, SEARCH))
    return list(best.values())


def measure(root, codes: dict, copper: list[str], net_of) -> dict:
    """The tracks, vias and gaps of the board file: widths, (diameter, drill) pairs and the nearest gaps."""
    items, widths, vias = [], [], []
    for s in root.children("segment") + root.children("arc"):
        lay = s.child("layer")
        w = float(s.child("width")[1]) if s.child("width") is not None else 0.0
        if lay is None or sexpr.unquote(lay[1]) not in copper or w <= 0:
            continue
        widths.append(w)
        if s.head == "segment":
            pt = lambda k: (float(s.child(k)[1]), float(s.child(k)[2]))  # noqa: E731
            items.append((pt("start"), pt("end"), w / 2, (sexpr.unquote(lay[1]),), net_of(s)))
    for v in root.children("via"):
        if any(x in ("blind", "micro") for x in v if isinstance(x, str)):
            continue
        size, drill = float(v.child("size")[1]), float(v.child("drill")[1]) if v.child("drill") is not None else 0.0
        if size <= 0 or drill <= 0:
            continue
        vias.append((size, drill))
        at = (float(v.child("at")[1]), float(v.child("at")[2]))
        items.append((at, at, size / 2, tuple(copper), net_of(v)))
    return {"widths": widths, "vias": vias, "gaps": _gaps(items) if len(widths) + len(vias) >= MIN_TRACKS else []}


def infer(root, codes: dict, copper: list[str], net_of, rules, mins: dict) -> dict | None:
    """Set the track width, via size and clearance of `rules` from the board's copper. mins: the board and fab minimums
    (KiCad board-setup names), a floor for every value. Returns what was taken, or None if the copper says nothing."""
    m = measure(root, codes, copper, net_of)
    got, notes, floored = {}, [], []
    before = dict(track=rules.track, via_diameter=rules.via_d, via_drill=rules.via_drill, clearance=rules.clearance)
    if len(m["widths"]) >= MIN_TRACKS:
        w = _round(_pct(m["widths"], LOW))
        floor = mins.get("min_track_width") or 0.0
        if w < floor - 1e-9:
            floored.append(f"track width {w:g} mm raised to the minimum {floor:g} mm")
            w = floor
        got["track"] = w
    if len(m["vias"]) >= MIN_VIAS:
        size = _pct([v[0] for v in m["vias"]], LOW)
        drill = Counter(round(h, 3) for d, h in m["vias"] if abs(d - size) < 1e-6).most_common(1)[0][0]
        ring = mins.get("min_via_annular_width") or 0.0
        d_min, h_min = mins.get("min_via_diameter") or 0.0, mins.get("min_through_hole_diameter") or 0.0
        h = max(drill, h_min)
        d = max(size, d_min, h + 2 * ring)
        if (d, h) != (size, drill):
            floored.append(f"via {size:g} / {drill:g} mm raised to {d:g} / {h:g} mm (minimum)")
        got["via_diameter"], got["via_drill"] = _round(d), _round(h)
    if len(m["gaps"]) >= MIN_GAPS:
        g = _round(_pct(m["gaps"], LOW_GAP))
        floor = max(mins.get("min_clearance") or 0.0, 0.05)
        if g < floor - 1e-9:
            floored.append(f"clearance {g:g} mm raised to the minimum {floor:g} mm")
            g = floor
        if g < rules.clearance - 1e-9:  # a wider gap is a roomy layout, not a rule
            got["clearance"] = g
        else:
            notes.append(f"nearest gap {g:g} mm is not below the default {rules.clearance:g} mm: clearance unchanged")
    if not got:
        return None
    if "track" in got:
        rules.track = rules.track_wanted = got["track"]
        rules.neck = min(rules.neck, rules.track)
    if "via_diameter" in got:
        rules.via_d, rules.via_drill = got["via_diameter"], got["via_drill"]
    if "clearance" in got:
        rules.clearance = got["clearance"]
    for key, val in got.items():
        if val > before[key] + 1e-9:
            notes.append(f"{key.replace('_', ' ')} {val:g} mm is above the default {before[key]:g} mm: the designer used it")
    return {"source": "existing copper", "applied_mm": got, "defaults_mm": before, "notes": notes + floored,
            "samples": {"tracks": len(m["widths"]), "vias": len(m["vias"]), "gaps": len(m["gaps"])},
            "measured_mm": {"track_low": round(_pct(m["widths"], LOW), 4) if m["widths"] else None}}


def describe(info: dict) -> str:
    a = info["applied_mm"]
    parts = [f"{k.replace('_', ' ')} {a[k]:g} mm" for k in ("track", "clearance") if k in a]
    if "via_diameter" in a:
        parts.append(f"via {a['via_diameter']:g} / {a['via_drill']:g} mm")
    return ("rules from the existing copper: " + ", ".join(parts) + f" ({info['samples']['tracks']} tracks, "
            f"{info['samples']['vias']} vias). Give --rules-from-copper off to use the defaults")


def write_project(board: Path, rules) -> dict:
    """Write the rules that the router used into the project next to `board` (a copy that we own, never the user's
    file), so that KiCad's design rule check and anyone who opens the board use the same values. Without this, KiCad
    judges a board of 0.1 mm tracks against its own minimums (0.2 mm track, 0.5 mm via, 0.3 mm drill, 0.2 mm clearance).

    The Default class, and every class that still holds a KiCad default, takes the track width, via size and clearance.
    The board minimums come down to what we used, never up, and never below the fab minimum (`rules` is already
    raised to it). Returns what was written."""
    board = Path(board)
    pro_path = board.with_suffix(".kicad_pro")
    pro = json.loads(pro_path.read_text(encoding="utf-8")) if pro_path.exists() else \
        {"meta": {"filename": pro_path.name, "version": 3}}
    ns = pro.setdefault("net_settings", {"meta": {"version": 4}})
    classes = ns.setdefault("classes", [])
    if not any(c.get("name") == "Default" for c in classes):
        classes.insert(0, {"name": "Default", "priority": 2147483647})
    used = {"clearance": rules.clearance, "track_width": rules.track, "via_diameter": rules.via_d, "via_drill": rules.via_drill}
    for c in classes:
        for key, val in used.items():
            if c.get("name") == "Default" or c.get(key) is None or any(abs(c[key] - d) < 1e-6 for d in KICAD_DEFAULTS[key]):
                c[key] = val
    mins = pro.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    narrow = min(rules.track, rules.neck)
    ring = (rules.via_d - rules.via_drill) / 2
    want = {"min_clearance": rules.clearance, "min_track_width": narrow, "min_via_diameter": rules.via_d,
            "min_through_hole_diameter": rules.via_drill, "min_via_annular_width": round(ring, 4)}
    written = {}
    for key, val in want.items():
        if mins.get(key) is None or mins[key] > val + 1e-9:
            mins[key] = written[key] = round(val, 4)
    pro_path.write_text(json.dumps(pro, indent=2), encoding="utf-8")
    return {"file": pro_path.name, "default_class": used, "board_minimums": written}
