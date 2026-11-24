"""Rule-based signal-integrity checks (§9.3) on a routed board. Geometry from the engine (tracks, vias), zones
from the board file, targets from the constraints report (RouteSpecs + length groups + keep-aways).

Checks (each returns {"ok": bool, ...}):
  impedance      every segment of a net with z0/zdiff target within tol of target (stackup-based formulas)
  diff_pairs     coupled fraction: P length running at <= 1.5x target gap from N; uncoupled length; length match
  length_groups  per-group skew = max - min routed length (segments + via barrels) vs max_skew_mm
  keepaway       parallel run length of aggressor/victim closer than min_mm (DRC already enforces clearance)
  reference      impedance-controlled outer-layer tracks: share of sample points over a pour on the adjacent layer
  via_stubs      through vias on nets with impedance targets on boards with > 2 layers (stub = unused barrel)
"""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from ..constraints import impedance as zi
from ..io import sexpr

SAMPLE_MM = 0.25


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
    rows, bad = [], 0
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
    return {"ok": bad == 0, "segments": len(rows), "out_of_tolerance": bad, "worst": sorted(rows, key=lambda r: -r["off"])[:5]}


def check_diff_pairs(tracks, pairs: list[tuple[str, str, float]], match_mm: float = 0.5) -> dict:
    """pairs: (p, n, target gap mm). Coupled = P sample points whose distance to the nearest N track on the same
    layer, minus both half widths, is within 1.5x the target gap."""
    by_net = defaultdict(list)
    for t in tracks:
        by_net[t.net_name].append(t)
    res, ok = [], True
    for p, n, gap in pairs:
        P, N = by_net.get(p, []), by_net.get(n, [])
        if not P or not N:
            res.append({"pair": f"{p}/{n}", "ok": False, "error": "pair not routed"})
            ok = False
            continue
        total = coupled = 0.0
        for t in P:
            step = seg_len(t) / max(1, int(seg_len(t) / SAMPLE_MM))
            for x, y in _samples(t):
                same = [u for u in N if u.layer == t.layer]
                d = min((_pt_seg(x, y, u) - (t.width_mm + u.width_mm) / 2 for u in same), default=1e9)
                total += step
                coupled += step if d <= 1.5 * gap else 0.0
        lp, ln = sum(map(seg_len, P)), sum(map(seg_len, N))
        frac = coupled / total if total else 0.0
        row = {"pair": f"{p}/{n}", "coupled_fraction": round(frac, 3), "uncoupled_mm": round(total - coupled, 2),
               "length_p_mm": round(lp, 2), "length_n_mm": round(ln, 2), "mismatch_mm": round(abs(lp - ln), 2)}
        row["ok"] = frac >= 0.8 and row["mismatch_mm"] <= match_mm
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
    from ..constraints.engine import matches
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


def check_reference(tracks, controlled: set[str], fills: list[dict], plane_nets=("GND",), min_share: float = 0.95) -> dict:
    adjacent = {0: "B.Cu", 2: "F.Cu"}  # shortcut: 2-layer boards (adjacent copper of an outer layer); extend for stacks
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
        "diff_pairs": check_diff_pairs(tracks, pairs),
        "length_groups": check_length_groups(lengths, [r for r in rules if r["kind"] == "skew"]),
        "keepaway": check_keepaway(tracks, [r for r in rules if r["kind"] == "keepaway"]),
        "reference": check_reference(tracks, controlled, zone_fills(board)) if controlled else {"ok": True},
        "via_stubs": check_via_stubs(vias, controlled, copper_layers),
    }
    out["ok"] = all(v.get("ok", True) for v in out.values())
    return out


def si_plan(constraints_report: dict) -> dict:
    """Executor plan entries for the SI router from a constraints report (route_specs + rules)."""
    specs = constraints_report.get("route_specs", {})
    pairs, seen = [], set()
    for n, sp in specs.items():
        if sp.get("diff_partner") and frozenset((n, sp["diff_partner"])) not in seen:
            seen.add(frozenset((n, sp["diff_partner"])))
            pairs.append([n, sp["diff_partner"], sp.get("diff_gap_mm") or 0.2])
    groups = []
    for row in constraints_report.get("rules", []):
        if row["rule"] == "length_group" and isinstance(row.get("value"), dict):
            groups.append({"name": row["target"], "nets": row["value"]["nets"], "max_mm": row["value"]["max_skew_mm"]})
    necks = constraints_report.get("via_necks", [])
    return {k: v for k, v in (("diff_pairs", pairs), ("length_groups", groups), ("via_necks", necks)) if v}


def si_report(board_k9: Path, constraints_report: dict, stackup: dict) -> dict:
    """Run the SI checks on an engine-format routed board."""
    import sys
    from ..executor.engine_client import EngineClient
    rules = [{"kind": "skew", **g} for g in si_plan(constraints_report).get("length_groups", [])]
    rules += [{"kind": "keepaway", "a": r["target"].split(" <-> ")[0], "b": r["target"].split(" <-> ")[1],
               "min_mm": r["value"]} for r in constraints_report.get("rules", []) if r["rule"] == "keepaway"]
    with EngineClient(python=sys.executable) as e:
        e.construct(Path(board_k9).resolve(), engine_seed=0)
        r = e.r
        return run_checks(r.get_tracks(), r.get_vias(), Path(board_k9), constraints_report.get("route_specs", {}),
                          rules, stackup, r.get_copper_layer_count())
