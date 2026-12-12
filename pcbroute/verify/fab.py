"""What the fab can make, measured on a written board. KiCad's DRC checks the board's own rules, which may be
looser than the fab's minimums (constraints/standards.py).

source "routing": a track or via we (or the router before) placed; "input": the design's pads, pours or kept vias.
Not measured: silk text size / clearance (cosmetic), crossing copper and overlaps (shorts: KiCad's DRC).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from ..constraints import standards
from ..constraints.engine import _stackup
from ..io import sexpr
from ..place.placer import local_to_board
from ..router import board as bmod
from ..router.grid import pad_dist
from ..router.quality import _copper
from ..router.route import _pt_seg

STEP = 0.02       # mm between samples along tracks, edges and pour outlines
TOL = 1e-3
FILL_TOL = 5e-3   # KiCad's polygon approximation of a pour


def coverage() -> dict:
    """Scope of the selected supplier profile, independent of how many violations were found."""
    return {
        "checks": ["track width", "via diameter and drill", "annular rings", "hole spacing",
                   "hole to track gaps", "copper gaps", "copper to board edge"],
        "not_checked": ["solder mask webs", "trace-to-pad drill and etch tolerances",
                        "silkscreen", "assembly and inspection access", "shorts and crossings",
                        "pour to pad and pour to pour gaps", "pads touching the board edge"],
        "limitations": ["Arcs use two chords. Pour checks use existing fills only.",
                        "Custom pads have limited ring and pad-to-pad coverage.",
                        "The via model assumes through vias."],
        "sample_step_mm": STEP, "tolerance_mm": TOL, "pour_tolerance_mm": FILL_TOL,
    }


def _suggestion(rule):
    if rule == "track width":
        return "Widen the track and recheck nearby gaps."
    if rule == "via drill":
        return "Increase the drill diameter and check the remaining annular ring."
    if rule == "via pad" or rule.endswith("ring"):
        return "Check the drill requirement and increase the copper diameter where possible."
    if rule.endswith("board edge"):
        return "Move copper away from the outline or confirm the edge feature with the supplier."
    if "hole" in rule:
        return "Increase the gap from the drilled hole and recheck the footprint and routing."
    return "Separate the indicated copper features and check the gap again after zone refill."


def _feature(kind, net, layers, point, **fields):
    return {"kind": kind, "net": net, "layers": list(layers), "at_mm": list(point[:2]), **fields}


def _pad(p):
    return _feature("pad", p.net, p.layers, (p.x, p.y), ref=p.ref, pad=p.num)


def _sample(S):
    """Points every STEP along segments S (m, 4): (n, 2), segment index per point."""
    n = np.maximum(np.ceil(np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]) / STEP), 1).astype(int) + 1
    k = np.repeat(np.arange(len(S)), n)
    t = (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n - 1, n)
    return S[k, :2] + t[:, None] * (S[k, 2:] - S[k, :2]), k


def _gaps(a, S):
    """Distance from segment a (x1, y1, x2, y2) to each segment of S (m, 4), 0 length allowed (not crossing)."""
    ends = _pt_seg(a.reshape(2, 2), S).min(0)
    back = _pt_seg(S.reshape(-1, 2), a[None])[:, 0].reshape(-1, 2).min(1)
    return np.minimum(ends, back)


def check(board: Path, fab: str, input_board: Path | None = None) -> list[dict]:
    """Violations of `fab`'s minimums on `board`, one entry per rule and source with the worst value. input_board:
    the board before routing; vias it already had are the design's."""
    b = bmod.load(board)
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    layers = len(b.copper)
    fl = standards.fab_floors(fab, layers, _stackup(root).get("outer_copper_mm"))
    hl = standards.fab_holes(fab, layers)
    found: dict = {}

    def bad(rule, source, values, limit, features, tol=TOL):
        # Keep the unrounded minimum until all candidates have been compared. Resolve
        # features immediately, only for a new worst case, while loop indices are valid.
        v = np.atleast_1d(np.asarray(values, float))
        below = np.flatnonzero(v < limit - tol)
        if len(below):
            e = found.setdefault((rule, source), {"rule": rule, "source": source, "count": 0, "mm": math.inf,
                                                  "limit": limit, "suggestion": _suggestion(rule)})
            e["count"] += len(below)
            j = below[v[below].argmin()]
            if v[j] < e["mm"]:
                e.update(mm=float(v[j]), features=features(j))

    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    tracks, _, fills = _copper(board, b)  # shortcut: arcs as two chords (we write none)
    vias = [(float(v.child("at")[1]), float(v.child("at")[2]), float(v.child("size")[1]),
             float(v.child("drill")[1]), bmod._net(v, codes)) for v in root.children("via")]
    had, sizes = set(), set()
    if input_board is not None:
        r0 = sexpr.parse(Path(input_board).read_text(encoding="utf-8"))
        had = {(round(float(v.child("at")[1]), 3), round(float(v.child("at")[2]), 3)) for v in r0.children("via")}
        sizes = {(float(v.child("size")[1]), float(v.child("drill")[1])) for v in r0.children("via")}
    vsrc = ["input" if (round(x, 3), round(y, 3)) in had else "routing" for x, y, *_ in vias]

    def track(i):
        t = tracks[i]
        return _feature("track", t[6], [b.copper[t[5]]], t, end_mm=list(t[2:4]))

    def via(i):
        return _feature("via", vias[i][4], b.copper, vias[i])

    for i, t in enumerate(tracks):
        bad("track width", "routing", t[4], fl["min_track_width"], lambda _: [track(i)])
    for i, ((_, _, size, drill, _), s) in enumerate(zip(vias, vsrc)):
        if (size, drill) in sizes:  # a design via we moved keeps its size; ours are never below the fab
            s = "input"
        bad("via drill", s, drill, fl["min_through_hole_diameter"], lambda _: [via(i)])
        bad("via pad", s, size, fl["min_via_diameter"], lambda _: [via(i)])
        bad("via ring", s, (size - drill) / 2, fl["min_via_annular_width"], lambda _: [via(i)])

    T = np.array([t[:4] for t in tracks], float).reshape(-1, 4)
    tw, tl = np.array([t[4] for t in tracks]), np.array([t[5] for t in tracks], int)
    tn = np.array([t[6] for t in tracks], object)
    VS = np.array([(v[0], v[1], v[0], v[1]) for v in vias], float).reshape(-1, 4)
    vr, vn = np.array([v[2] / 2 for v in vias]), np.array([v[4] for v in vias], object)
    copper_pads = [p for p in b.pads if p.layers and not p.npth]

    # copper to board edge (a pad reaching the outline is meant to: castellations, edge connectors)
    if b.edges:
        E = np.array(b.edges, float)
        edge = fl["min_copper_edge_clearance"]

        def outline(j):
            return _feature("edge", None, ["Edge.Cuts"], E[j], end_mm=list(E[j, 2:]))

        for i, (t, w) in enumerate(zip(T, tw)):
            gaps = _gaps(t, E)
            bad("track to board edge", "routing", gaps.min() - w / 2, edge,
                lambda _: [track(i), outline(gaps.argmin())])
        for i, (v, r, s) in enumerate(zip(VS, vr, vsrc)):
            gaps = _gaps(v, E)
            bad("via to board edge", s, gaps.min() - r, edge, lambda _: [via(i), outline(gaps.argmin())])
        EP, ek = _sample(E)
        for p in copper_pads:
            gaps = pad_dist(p, EP[:, 0], EP[:, 1])
            if gaps.min() > TOL:
                bad("pad to board edge", "input", gaps.min(), edge, lambda _: [_pad(p), outline(ek[gaps.argmin()])])

    # clearance between different nets
    clr = fl["min_clearance"]
    for i in range(len(T)):
        o = (tl == tl[i]) & (tn != tn[i])
        o[:i] = False
        if o.any():
            bad("track to track clearance", "routing", _gaps(T[i], T[o]) - (tw[i] + tw[o]) / 2, clr,
                lambda j: [track(i), track(np.flatnonzero(o)[j])])
    for i, (v, r, n) in enumerate(zip(VS, vr, vn)):
        o = tn != n
        if o.any():
            bad("via to track clearance", "routing", _gaps(v, T[o]) - r - tw[o] / 2, clr,
                lambda j: [via(i), track(np.flatnonzero(o)[j])])
    for i in range(len(VS)):
        o = vn != vn[i]
        o[:i] = False
        if o.any():
            bad("via to via clearance", "routing", _gaps(VS[i], VS[o]) - vr[i] - vr[o], clr,
                lambda j: [via(i), via(np.flatnonzero(o)[j])])
    P, pk = _sample(T) if len(T) else (np.zeros((0, 2)), np.zeros(0, int))
    for li, layer in enumerate(b.copper):
        on = tl[pk] == li
        Q, k = P[on], pk[on]
        for p in copper_pads:
            if layer not in p.layers:
                continue
            reach = math.hypot(p.w, p.h) / 2 + 1.0
            m = (np.abs(Q[:, 0] - p.x) < reach) & (np.abs(Q[:, 1] - p.y) < reach) & (tn[k] != p.net)
            if m.any():
                d = pad_dist(p, Q[m, 0], Q[m, 1]) - tw[k[m]] / 2
                per = np.full(len(T), np.inf)
                np.minimum.at(per, k[m], d)
                bad("track to pad clearance", "routing", per, clr, lambda j: [track(j), _pad(p)])
    for p in copper_pads:
        m = vn != p.net
        if m.any():
            bad("via to pad clearance", "routing", pad_dist(p, VS[m, 0], VS[m, 1]) - vr[m], clr,
                lambda j: [via(np.flatnonzero(m)[j]), _pad(p)])

    # pours (KiCad fills them by the board's own rules)
    for li, polys in fills.items():
        for net, path in polys:
            v = path.vertices
            S = np.hstack([v, np.roll(v, -1, 0)])
            F = _sample(S)[0]

            def pour(k):
                return _feature("pour", net, [b.copper[li]], F[k])

            if b.edges:
                distances = _pt_seg(F, E)
                row, col = np.unravel_index(distances.argmin(), distances.shape)
                bad("pour to board edge", "input", distances[row, col], fl["min_copper_edge_clearance"],
                    lambda _: [pour(row), outline(col)], FILL_TOL)
                del distances
            tree = cKDTree(F)
            o = (tl[pk] == li) & (tn[pk] != net)
            if o.any():
                d, nearest = tree.query(P[o])
                d -= tw[pk[o]] / 2
                per = np.full(len(T), np.inf)
                ids = pk[o]
                np.minimum.at(per, ids, d)

                def pour_track(j):
                    samples = np.flatnonzero(ids == j)
                    closest = samples[d[samples].argmin()]
                    return [pour(nearest[closest]), track(j)]

                bad("pour to track clearance", "routing", per, clr, pour_track, FILL_TOL)
            for i, (x, r, n) in enumerate(zip(VS, vr, vn)):
                if n != net:
                    gap, nearest = tree.query(x[:2])
                    bad("pour to via clearance", "routing", gap - r, clr, lambda _: [pour(nearest), via(i)], FILL_TOL)

    # holes: (axis segment, radius, kind, net)
    holes = [(np.array([x, y, x, y]), d / 2, "via", n, s) for (x, y, _, d, n), s in zip(vias, vsrc)]
    drilled = [p for p in b.pads if p.drill]

    def hole(j):
        if j < len(vias):
            return via(j)
        p = drilled[j - len(vias)]
        return _feature(holes[j][2], p.net, b.copper, (p.x + p.hole_off[0], p.y + p.hole_off[1]), ref=p.ref, pad=p.num)

    for p in drilled:
        hw, hh = p.hole if p.hole != (0.0, 0.0) else (p.drill, p.drill)
        ax, ay = local_to_board(max(hw - hh, 0) / 2, max(hh - hw, 0) / 2, p.angle, False)
        cx, cy = p.x + p.hole_off[0], p.y + p.hole_off[1]
        holes.append((np.array([cx - ax, cy - ay, cx + ax, cy + ay]), min(hw, hh) / 2,
                      "npth" if p.npth else "pth", p.net, "input"))
        if not p.npth and p.layers and not p.prims:
            off = math.hypot(*p.hole_off)  # (a shape offset from its hole thins one side)
            bad("plated pad annular ring", "input", min(p.w - hw, p.h - hh) / 2 - off, hl["pth_ring"],
                lambda _: [_pad(p), hole(len(holes) - 1)])
    if holes:
        H, hr = np.array([h[0] for h in holes]), np.array([h[1] for h in holes])
        for i, (a, r, kind, n, s) in enumerate(holes):
            d = _gaps(a, H) - r - hr
            for j in np.nonzero(d[i + 1:] < 1.0)[0] + i + 1:
                if "via" in (kind, holes[j][2]):
                    src = "routing" if "routing" in (s, holes[j][4]) else "input"
                    bad("hole to hole", src, d[j], fl["min_hole_to_hole"], lambda _: [hole(i), hole(j)])
                elif n != holes[j][3]:
                    bad("pad hole to pad hole", "input", d[j], hl["pad_hole_to_hole"], lambda _: [hole(i), hole(j)])
            key = {"via": "via_hole_to_track", "pth": "pth_to_track", "npth": "npth_to_track"}[kind]
            o = (tn != n) if n else np.ones(len(T), bool)
            if key in hl and o.any():
                bad(f"{ {'via': 'via', 'pth': 'plated', 'npth': 'unplated'}[kind]} hole to track", "routing",
                    _gaps(a, T[o]) - r - tw[o] / 2, hl[key], lambda j: [hole(i), track(np.flatnonzero(o)[j])])

    pads = [p for p in copper_pads]
    PX = np.array([(p.x, p.y, math.hypot(p.w, p.h) / 2) for p in pads]).reshape(-1, 3)
    for i, p in enumerate(pads):  # the design's own pads against each other
        near = np.nonzero(np.hypot(PX[i + 1:, 0] - p.x, PX[i + 1:, 1] - p.y) < PX[i + 1:, 2] + PX[i, 2] + clr)[0]
        for q in (pads[j + i + 1] for j in near):
            if q.net != p.net and set(p.layers) & set(q.layers) and not q.prims:
                w, h, r = q.w / 2, q.h / 2, min(q.rr, q.w / 2, q.h / 2)
                c = [local_to_board(sx * (w - r), sy * (h - r), q.angle, False) for sx, sy in
                     ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]  # q's outline: its corner-centre box, grown by r
                S = np.array([(*c[k], *c[k + 1]) for k in range(4)]) + [q.x, q.y, q.x, q.y]
                Q = _sample(S)[0]
                d = pad_dist(p, Q[:, 0], Q[:, 1]).min() - r
                if d > TOL:  # (overlapping pads: one piece of copper, or a short that DRC reports)
                    bad("pad to pad clearance", "input", d, clr, lambda _: [_pad(p), _pad(q)])
    for e in found.values():
        e["mm"] = round(e["mm"], 3)
    return sorted(found.values(), key=lambda e: (e["source"], e["rule"]))
