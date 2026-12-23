"""Rule-based signal-integrity checks (§9.3) on a routed board. Tracks, vias and zones from the board file
(board_copper), targets from the constraints report (RouteSpecs + length groups + keep-aways). Layers use the
KiCad 9 layer ids: F.Cu 0, B.Cu 2, In<n>.Cu 2 + 2n.

Checks (each returns {"ok": bool, ...}):
  impedance      every segment of a net with z0/zdiff target within tol of target (stackup-based formulas)
  diff_pairs     coupled fraction: share of both nets that runs at <= 1.5x target gap from the other; uncoupled length;
                 length match between the parts that both nets join
  length_groups  per-group skew = max - min routed length (segments + via barrels) vs max_skew_mm
  keepaway       parallel run length of aggressor/victim closer than min_mm (DRC already enforces clearance)
  reference      impedance-controlled outer-layer tracks: share of sample points over a pour on the adjacent layer
  via_stubs      through vias on nets with impedance targets on boards with > 2 layers (stub = unused barrel)
  widths         nets with a current or a width: the length that is narrower, and how much of it is away from the pads

The last two are advice (ADVICE): no key of the rules file asks for them, and the router makes through vias only. They
do not count in the overall `ok`. unmet() says in words which of the asked rules a board does not meet."""
from __future__ import annotations

import math
from collections import defaultdict, namedtuple
from pathlib import Path

from ..constraints import impedance as zi
from ..io import sexpr

SAMPLE_MM = 0.25
ADVICE = ("reference", "via_stubs")
COUPLED_SHARE = 0.8  # a pair must run at its gap on this share of its length
Track = namedtuple("Track", "x1_mm y1_mm x2_mm y2_mm width_mm layer net_name")
Via = namedtuple("Via", "x_mm y_mm width_mm drill_mm net_name top_layer bottom_layer")


def layer_id(name: str) -> int:
    """KiCad 9 layer id of a copper layer name (the ids the checks below compare)."""
    return 0 if name == "F.Cu" else 2 if name == "B.Cu" else 2 + 2 * int(name[2:-3])


def _depth(layer: int) -> float:
    """Physical order of a KiCad 9 copper layer id: F.Cu, In1.Cu ... InN.Cu, B.Cu."""
    return -1 if layer == 0 else math.inf if layer == 2 else layer


def board_copper(board: Path) -> tuple[list, list, int]:
    """(tracks, vias, copper layer count) of a board file, KiCad 6 to 10. An arc is cut into chords of at most about
    5 degrees, so its length is that of the arc."""
    from .geometry import arc_pts
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    names = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    layers = root.child("layers")
    copper = [sexpr.unquote(c[1]) for c in layers.children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")]

    def net(n):
        c = n.child("net")
        if c is None or len(c) < 2:
            return ""
        return sexpr.unquote(c[2]) if len(c) > 2 else names.get(c[1], sexpr.unquote(c[1]))

    xy = lambda n, k: (float(n.child(k)[1]), float(n.child(k)[2]))  # noqa: E731
    tracks = []
    for s in root.children("segment") + root.children("arc"):
        lay = sexpr.unquote(s.child("layer")[1])
        if lay not in copper:
            continue
        pts = [xy(s, "start"), xy(s, "end")] if s.head == "segment" else arc_pts(xy(s, "start"), xy(s, "mid"), xy(s, "end"))
        tracks += [Track(a[0], a[1], b[0], b[1], float(s.child("width")[1]), layer_id(lay), net(s)) for a, b in zip(pts, pts[1:])]
    vias = []
    for v in root.children("via"):
        ls = [sexpr.unquote(x) for x in (v.child("layers") or [])[1:]]
        ids = [layer_id(x) for x in ls if x in copper]
        ids = ids or [0, 2]
        top, bottom = min(ids, key=_depth), max(ids, key=_depth)
        vias.append(Via(*xy(v, "at"), float(v.child("size")[1]), float(v.child("drill")[1]) if v.child("drill") is not None
                        else 0.0, net(v), top, bottom))
    return tracks, vias, len(copper)


def seg_len(t) -> float:
    return math.hypot(t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm)


def _pt_seg(px, py, t) -> float:
    dx, dy = t.x2_mm - t.x1_mm, t.y2_mm - t.y1_mm
    L = dx * dx + dy * dy
    s = 0.0 if L == 0 else max(0.0, min(1.0, ((px - t.x1_mm) * dx + (py - t.y1_mm) * dy) / L))
    return math.hypot(t.x1_mm + s * dx - px, t.y1_mm + s * dy - py)


def _samples(t):
    n = max(1, int(seg_len(t) / SAMPLE_MM))
    for i in range(n + 1):
        u = i / n
        yield t.x1_mm + u * (t.x2_mm - t.x1_mm), t.y1_mm + u * (t.y2_mm - t.y1_mm)


def net_lengths(tracks, vias, via_barrel_mm: float = 0.0) -> dict[str, float]:
    out = defaultdict(float)
    for t in tracks:
        out[t.net_name] += seg_len(t)
    for v in vias:
        out[v.net_name] += via_barrel_mm
    return dict(out)


def check_impedance(tracks, specs: dict, stackup: dict, tol: float = 0.10) -> dict:
    need = {"dielectric_h_mm", "er", "outer_copper_mm"}
    rows, bad, nets = [], 0, {}
    targets = {n: s for n, s in specs.items() if s.get("z0_ohm") or s.get("zdiff_ohm")}
    if targets and not need <= stackup.keys():
        return {"ok": False, "error": "stackup unknown (need dielectric_h_mm, er, outer_copper_mm)"}
    for t in tracks:
        s = targets.get(t.net_name)
        if not s or t.layer not in (0, 2):  # shortcut: outer layers (microstrip) only; inner stripline needs plane spacing
            continue
        h, cu, er = stackup["dielectric_h_mm"], stackup["outer_copper_mm"], stackup["er"]
        if s.get("zdiff_ohm") and s.get("diff_gap_mm"):
            z, target = zi.microstrip_diff_ipc(t.width_mm, s["diff_gap_mm"], h, cu, er), s["zdiff_ohm"]
        else:
            z, target = zi.microstrip_ipc(t.width_mm, h, cu, er), s["z0_ohm"]
        off = abs(z - target) / target
        bad += off > tol
        rows.append({"net": t.net_name, "width_mm": t.width_mm, "z_ohm": round(z, 1), "target": target,
                     "off": round(off, 3)})
        n = nets.setdefault(t.net_name, {"net": t.net_name, "target": target, "length_mm": 0.0, "off_mm": 0.0, "worst_ohm": None})
        n["length_mm"] += seg_len(t)
        if off > tol:
            n["off_mm"] += seg_len(t)
            if n["worst_ohm"] is None or off > abs(n["worst_ohm"] - target) / target:
                n["worst_ohm"] = z
    out = [{**n, "length_mm": round(n["length_mm"], 2), "off_mm": round(n["off_mm"], 2), "worst_ohm": round(n["worst_ohm"], 1)}
           for _, n in sorted(nets.items()) if n["worst_ohm"] is not None]
    return {"ok": bad == 0, "segments": len(rows), "out_of_tolerance": bad, "worst": sorted(rows, key=lambda r: -r["off"])[:5],
            "nets_off": out}


def _coupled(P, N, gap: float) -> float:
    """Length (mm) of the tracks P that runs beside N: the distance to the nearest track of N on the same layer, minus
    both half widths, is within 1.5x the gap. One sample in the middle of each piece, so that a short track does not count twice."""
    out = 0.0
    for t in P:
        n = max(1, math.ceil(seg_len(t) / SAMPLE_MM))
        same = [u for u in N if u.layer == t.layer]
        for i in range(n if same else 0):
            f = (i + 0.5) / n
            x, y = t.x1_mm + f * (t.x2_mm - t.x1_mm), t.y1_mm + f * (t.y2_mm - t.y1_mm)
            if min(_pt_seg(x, y, u) - (t.width_mm + u.width_mm) / 2 for u in same) <= 1.5 * gap:
                out += seg_len(t) / n
    return out


def pair_spans(board: Path, tracks, vias, pairs) -> dict[tuple[str, str], tuple[float, float]]:
    """(p, n) -> the length of each net between the parts that both join, without side branches such as the loop
    between the two pads of a USB-C connector (router/quality.pair_lengths: the length tuning uses the same)."""
    from ..router import board as bmod
    from ..router.quality import pair_lengths
    b = bmod.load(Path(board))
    li = {layer_id(name): k for k, name in enumerate(b.copper)}
    T = [(t.x1_mm, t.y1_mm, t.x2_mm, t.y2_mm, t.width_mm, li[t.layer], t.net_name) for t in tracks]
    V = [(v.x_mm, v.y_mm, v.width_mm, v.net_name) for v in vias]
    return {(p, n): pair_lengths(b, p, n, T, V) for p, n, _ in pairs}


def check_diff_pairs(tracks, pairs: list[tuple[str, str, float]], match_mm: float = 0.5, spans: dict | None = None) -> dict:
    """pairs: (p, n, target gap mm). The coupled share counts both nets, breakouts at the pads included (_coupled).
    spans: the lengths to compare (pair_spans); without it, all copper of each net."""
    by_net = defaultdict(list)
    for t in tracks:
        by_net[t.net_name].append(t)
    res, ok = [], True
    for p, n, gap in pairs:
        P, N = by_net.get(p, []), by_net.get(n, [])
        if not P or not N:
            res.append({"pair": f"{p}/{n}", "nets": [p, n], "ok": False, "error": "pair not routed"})
            ok = False
            continue
        all_p, all_n = sum(map(seg_len, P)), sum(map(seg_len, N))
        cp, cn = _coupled(P, N, gap), _coupled(N, P, gap)
        frac = (cp + cn) / (all_p + all_n) if all_p + all_n else 0.0
        lp, ln = (spans or {}).get((p, n), (all_p, all_n))
        row = {"pair": f"{p}/{n}", "nets": [p, n], "coupled_fraction": round(frac, 3),
               "uncoupled_mm": round(max(all_p - cp, all_n - cn), 2),  # (of the net that has more of it)
               "length_p_mm": round(lp, 2), "length_n_mm": round(ln, 2), "mismatch_mm": round(abs(lp - ln), 2),
               "gap_mm": gap, "min_coupled": COUPLED_SHARE, "max_mismatch_mm": match_mm}
        row["ok"] = frac >= COUPLED_SHARE and row["mismatch_mm"] <= match_mm
        ok &= row["ok"]
        res.append(row)
    return {"ok": ok, "pairs": res}


def check_length_groups(lengths: dict[str, float], groups: list[dict]) -> dict:
    res, ok = [], True
    for g in groups:
        ls = {n: round(lengths.get(n, 0.0), 2) for n in g["nets"]}
        skew = max(ls.values()) - min(ls.values()) if ls else 0.0
        row = {"group": g["name"], "lengths_mm": ls, "skew_mm": round(skew, 2), "max_mm": g["max_mm"],
               "ok": skew <= g["max_mm"] + 1e-6 and all(v > 0 for v in ls.values())}
        ok &= row["ok"]
        res.append(row)
    return {"ok": ok, "groups": res}


def check_keepaway(tracks, rules: list[dict]) -> dict:
    """Parallel run (sampled) of a-net tracks within min_mm (edge-to-edge) of b-net tracks on the same layer."""
    from ..constraints.derive_rules import matches
    res, ok = [], True
    for r in rules:
        A = [t for t in tracks if matches(r["a"], t.net_name)]
        B = [t for t in tracks if matches(r["b"], t.net_name)]
        run = 0.0
        for t in A:
            step = seg_len(t) / max(1, int(seg_len(t) / SAMPLE_MM))
            for x, y in _samples(t):
                if any(u.layer == t.layer and _pt_seg(x, y, u) - (t.width_mm + u.width_mm) / 2 < r["min_mm"] - 1e-6 for u in B):
                    run += step
        row = {"a": r["a"], "b": r["b"], "min_mm": r["min_mm"], "violating_run_mm": round(run, 2), "ok": run == 0.0}
        ok &= row["ok"]
        res.append(row)
    return {"ok": ok, "rules": res}


def zone_fills(board: Path) -> list[dict]:
    """[{net, layer, polygons: [[(x, y), ...]]}] from (zone ... (filled_polygon (layer L) (pts ...))) blocks."""
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    names = {n[1]: sexpr.unquote(n[2]) for n in root.children("net") if len(n) == 3}
    out = []
    for z in root.children("zone"):
        net = z.child("net_name") or z.child("net")
        name = sexpr.unquote(net[1]) if net is not None and net.head == "net_name" else \
            (names.get(net[1], sexpr.unquote(net[1])) if net is not None else "")
        for fp in z.children("filled_polygon"):
            lay = fp.child("layer")
            pts = fp.child("pts")
            if lay is None or pts is None:
                continue
            poly = [(float(p[1]), float(p[2])) for p in pts.children("xy")]
            out.append({"net": name, "layer": sexpr.unquote(lay[1]), "polygon": poly})
    return out


def _inside(x, y, poly) -> bool:
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def check_reference(tracks, controlled: set[str], fills: list[dict], plane_nets=("GND",), min_share: float = 0.95,
                    copper_layers: int = 2) -> dict:
    # the copper next to each outer layer. shortcut: tracks on inner layers count as not covered
    adjacent = {0: "In1.Cu", 2: f"In{copper_layers - 2}.Cu"} if copper_layers > 2 else {0: "B.Cu", 2: "F.Cu"}
    res, ok = [], True
    for net in sorted(controlled):
        pts = [(x, y, adjacent.get(t.layer)) for t in tracks if t.net_name == net for x, y in _samples(t)]
        if not pts:
            continue
        polys = [f for f in fills if f["net"] in plane_nets]
        covered = sum(any(f["layer"] == lay and _inside(x, y, f["polygon"]) for f in polys) for x, y, lay in pts)
        share = covered / len(pts)
        row = {"net": net, "reference_share": round(share, 3), "ok": share >= min_share}
        ok &= row["ok"]
        res.append(row)
    return {"ok": ok, "nets": res}


def check_via_stubs(vias, controlled: set[str], copper_layers: int) -> dict:
    if copper_layers <= 2:
        return {"ok": True, "note": "2-layer board: through vias have no stubs"}
    n = sum(1 for v in vias if v.net_name in controlled and (v.top_layer, v.bottom_layer) == (0, 2))
    return {"ok": n == 0, "through_vias_on_controlled_nets": n,
            "note": "each through via on an inner-layer transition leaves an unused barrel (stub)"}


def run_checks(tracks, vias, board: Path, specs: dict, rules: list[dict], stackup: dict, copper_layers: int) -> dict:
    pairs, seen = [], set()
    for n, s in specs.items():
        if s.get("diff_partner") and frozenset((n, s["diff_partner"])) not in seen:
            seen.add(frozenset((n, s["diff_partner"])))
            pairs.append((n, s["diff_partner"], s.get("diff_gap_mm") or 0.2))
    controlled = {n for n, s in specs.items() if s.get("z0_ohm") or s.get("zdiff_ohm")}
    lengths = net_lengths(tracks, vias, via_barrel_mm=stackup.get("thickness_mm", 1.6))
    out = {
        "impedance": check_impedance(tracks, specs, stackup),
        "diff_pairs": check_diff_pairs(tracks, pairs, spans=pair_spans(board, tracks, vias, pairs) if pairs else None),
        "length_groups": check_length_groups(lengths, [r for r in rules if r["kind"] == "skew"]),
        "keepaway": check_keepaway(tracks, [r for r in rules if r["kind"] == "keepaway"]),
        "reference": check_reference(tracks, controlled, zone_fills(board), copper_layers=copper_layers) if controlled else {"ok": True},
        "via_stubs": check_via_stubs(vias, controlled, copper_layers),
    }
    out["ok"] = all(v.get("ok", True) for name, v in out.items() if name not in ADVICE)
    return out


def check_widths(tracks, specs: dict, pads, reach_mm: float = 1.0) -> dict:
    """Nets with a width from the file (a current, a width): how much track is narrower. A neck beside a pad of the net
    is allowed, within reach_mm or one width of the pad, whichever is more: a wide track cannot enter a small pad."""
    from ..router.grid import pad_dist
    import numpy as np
    rows = []
    for net, s in sorted(specs.items()):
        want = s.get("width_mm")
        if not want or s.get("zdiff_ohm") or s.get("z0_ohm"):  # (check_impedance judges those)
            continue
        thin = [t for t in tracks if t.net_name == net and t.width_mm < want - 1e-3]
        if not thin:
            continue
        far, mine, reach = 0.0, [p for p in pads if p.net == net], max(want, reach_mm) + 0.1  # (+ the grid)
        for t in thin:
            P = np.array(list(_samples(t)))
            near = min((np.maximum(pad_dist(p, P[:, 0], P[:, 1]), 0) for p in mine), key=lambda d: d.mean(), default=np.full(len(P), np.inf))
            far += seg_len(t) * float((near > reach * math.sqrt(2)).mean())  # (the router's neck zone is a square)
        rows.append({"net": net, "width_mm": want, "narrower_mm": round(sum(map(seg_len, thin)), 2),
                     "narrowest_mm": min(t.width_mm for t in thin), "away_from_pads_mm": round(far, 2), "ok": far < 0.05})
    return {"ok": all(r["ok"] for r in rows), "nets": rows}


def unmet(checks: dict) -> list[str]:
    """The rules of the user's file that the board does not meet, one plain sentence part each, with the amount."""
    out = []
    z = checks.get("impedance") or {}
    if z.get("error"):
        out.append(f"the impedance is not checked: {z['error']}")
    for n in z.get("nets_off") or []:
        out.append(f"{n['net']}: {n['off_mm']:g} mm of {n['length_mm']:g} mm is up to {n['worst_ohm']:g} ohm, "
                   f"the rule asks for {n['target']:g} ohm")
    for p in (checks.get("diff_pairs") or {}).get("pairs", []):
        if p["ok"]:
            continue
        name = "pair " + " and ".join(p["nets"])
        if p.get("error"):
            out.append(f"{name}: {p['error']}")
            continue
        if p["coupled_fraction"] < p["min_coupled"]:
            out.append(f"{name}: the two tracks run at the {p['gap_mm']:g} mm gap on {p['coupled_fraction']:.0%} of their "
                       f"length, at least {p['min_coupled']:.0%} is needed")
        if p["mismatch_mm"] > p["max_mismatch_mm"]:
            out.append(f"{name}: the lengths differ by {p['mismatch_mm']:g} mm, at most {p['max_mismatch_mm']:g} mm is allowed")
    for g in (checks.get("length_groups") or {}).get("groups", []):
        if not g["ok"]:
            none = [n for n, mm in g["lengths_mm"].items() if not mm]
            out.append(f"length group {g['group']}: " + (f"{', '.join(none)} has no track" if none else
                       f"the lengths differ by {g['skew_mm']:g} mm, at most {g['max_mm']:g} mm is allowed"))
    for k in (checks.get("keepaway") or {}).get("rules", []):
        if not k["ok"]:
            out.append(f"keep-away {k['a']} to {k['b']}: {k['violating_run_mm']:g} mm of track is closer than {k['min_mm']:g} mm")
    for w in (checks.get("widths") or {}).get("nets", []):
        if not w["ok"]:
            out.append(f"{w['net']}: {w['away_from_pads_mm']:g} mm of track away from its pads is narrower than the {w['width_mm']:g} mm "
                       f"that the rule asks for (down to {w['narrowest_mm']:g} mm)")
    if n := len((checks.get("via_necks") or {}).get("violations", [])):
        out.append(f"via necks: {n} via(s) leave less copper than asked")
    return out
