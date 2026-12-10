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

    def bad(rule, source, values, limit, tol=TOL):
        v = np.atleast_1d(np.asarray(values, float))
        v = v[v < limit - tol]
        if len(v):
            e = found.setdefault((rule, source), {"rule": rule, "source": source, "count": 0, "mm": math.inf,
                                                  "limit": limit})
            e["count"] += len(v)
            e["mm"] = min(e["mm"], round(float(v.min()), 3))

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

    for t in tracks:
        bad("track width", "routing", t[4], fl["min_track_width"])
    for (_, _, size, drill, _), s in zip(vias, vsrc):
        if (size, drill) in sizes:  # a design via we moved keeps its size; ours are never below the fab
            s = "input"
        bad("via drill", s, drill, fl["min_through_hole_diameter"])
        bad("via pad", s, size, fl["min_via_diameter"])
        bad("via ring", s, (size - drill) / 2, fl["min_via_annular_width"])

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
        for t, w in zip(T, tw):
            bad("track to board edge", "routing", _gaps(t, E).min() - w / 2, edge)
        for v, r, s in zip(VS, vr, vsrc):
            bad("via to board edge", s, _gaps(v, E).min() - r, edge)
        EP = _sample(E)[0]
        for p in copper_pads:
            d = pad_dist(p, EP[:, 0], EP[:, 1]).min()
            if d > TOL:
                bad("pad to board edge", "input", d, edge)

    # clearance between different nets
    clr = fl["min_clearance"]
    for i in range(len(T)):
        o = (tl == tl[i]) & (tn != tn[i])
        o[:i] = False
        if o.any():
            bad("track to track clearance", "routing", _gaps(T[i], T[o]) - (tw[i] + tw[o]) / 2, clr)
    for v, r, n, s in zip(VS, vr, vn, vsrc):
        o = tn != n
        if o.any():
            bad("via to track clearance", "routing", _gaps(v, T[o]) - r - tw[o] / 2, clr)
    for i in range(len(VS)):
        o = vn != vn[i]
        o[:i] = False
        if o.any():
            bad("via to via clearance", "routing", _gaps(VS[i], VS[o]) - vr[i] - vr[o], clr)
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
                bad("track to pad clearance", "routing", per, clr)
    for p in copper_pads:
        m = vn != p.net
        if m.any():
            bad("via to pad clearance", "routing", pad_dist(p, VS[m, 0], VS[m, 1]) - vr[m], clr)

    # pours (KiCad fills them by the board's own rules)
    for li, polys in fills.items():
        for net, path in polys:
            v = path.vertices
            S = np.hstack([v, np.roll(v, -1, 0)])
            F = _sample(S)[0]
            if b.edges:
                bad("pour to board edge", "input", _pt_seg(F, E).min(), fl["min_copper_edge_clearance"], FILL_TOL)
            tree = cKDTree(F)
            o = (tl[pk] == li) & (tn[pk] != net)
            if o.any():
                d = tree.query(P[o])[0] - tw[pk[o]] / 2
                per = np.full(len(T), np.inf)
                np.minimum.at(per, pk[o], d)
                bad("pour to track clearance", "routing", per, clr, FILL_TOL)
            for x, r, n in zip(VS, vr, vn):
                if n != net:
                    bad("pour to via clearance", "routing", tree.query(x[:2])[0] - r, clr, FILL_TOL)

    # holes: (axis segment, radius, kind, net)
    holes = [(np.array([x, y, x, y]), d / 2, "via", n, s) for (x, y, _, d, n), s in zip(vias, vsrc)]
    for p in b.pads:
        if not p.drill:
            continue
        hw, hh = p.hole if p.hole != (0.0, 0.0) else (p.drill, p.drill)
        ax, ay = local_to_board(max(hw - hh, 0) / 2, max(hh - hw, 0) / 2, p.angle, False)
        cx, cy = p.x + p.hole_off[0], p.y + p.hole_off[1]
        holes.append((np.array([cx - ax, cy - ay, cx + ax, cy + ay]), min(hw, hh) / 2,
                      "npth" if p.npth else "pth", p.net, "input"))
        if not p.npth and p.layers and not p.prims:
            off = math.hypot(*p.hole_off)  # (a shape offset from its hole thins one side)
            bad("plated pad annular ring", "input", min(p.w - hw, p.h - hh) / 2 - off, hl["pth_ring"])
    if holes:
        H, hr = np.array([h[0] for h in holes]), np.array([h[1] for h in holes])
        for i, (a, r, kind, n, s) in enumerate(holes):
            d = _gaps(a, H) - r - hr
            for j in np.nonzero(d[i + 1:] < 1.0)[0] + i + 1:
                if "via" in (kind, holes[j][2]):
                    src = "routing" if "routing" in (s, holes[j][4]) else "input"
                    bad("hole to hole", src, d[j], fl["min_hole_to_hole"])
                elif n != holes[j][3]:
                    bad("pad hole to pad hole", "input", d[j], hl["pad_hole_to_hole"])
            key = {"via": "via_hole_to_track", "pth": "pth_to_track", "npth": "npth_to_track"}[kind]
            o = (tn != n) if n else np.ones(len(T), bool)
            if key in hl and o.any():
                bad(f"{ {'via': 'via', 'pth': 'plated', 'npth': 'unplated'}[kind]} hole to track", "routing",
                    _gaps(a, T[o]) - r - tw[o] / 2, hl[key])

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
                    bad("pad to pad clearance", "input", d, clr)
    return sorted(found.values(), key=lambda e: (e["source"], e["rule"]))
