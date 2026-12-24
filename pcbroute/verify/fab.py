"""What the fab can make, measured on a written board. KiCad's DRC checks the board's own rules, which may be
looser than the fab's minimums (constraints/standards.py).

source "routing": a track or via we (or the router before) placed; "input": the design's pads, pours, and the tracks
and vias that the input board has too (kept copper).
Not measured: silk text size / clearance (cosmetic), crossing copper and overlaps (shorts: KiCad's DRC).
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from ..constraints import standards
from ..constraints.derive_rules import _stackup
from ..io import sexpr
from ..place.placer import local_to_board
from ..router import board as bmod
from ..router.grid import pad_dist
from ..router.quality import _copper
from ..router.route import _pt_seg

STEP = 0.02       # mm between samples along tracks, edges and pour outlines
TOL = 1e-3
FILL_TOL = 5e-3   # KiCad's polygon approximation of a pour
CHUNK = 2_000_000  # point-segment distances in one block (_nearest_pair): about 100 MB of temporary arrays


def coverage(fab: str | None = None, board: Path | None = None, *, root=None) -> dict:
    """Scope of the selected supplier profile, independent of how many violations were found."""
    result = {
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
    if fab and fab != "none":
        profile = standards.FABS[fab.lower()]
        if root is None and board is not None:
            root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
        copper = _stackup(root).get("outer_copper_mm") if root is not None else None
        assumptions = []
        if not copper:
            assumptions.append("Outer copper thickness absent. Using standard 1 oz limits.")
        elif not (0.030 <= copper <= 0.040 or 0.060 <= copper <= 0.080):
            assumptions.append("Copper thickness outside nominal 1 oz and 2 oz profiles. Confirm limits with supplier.")
        if fab.lower() == "pcbway" and copper and copper >= 0.060:
            assumptions.append("PCBWay 2 oz copper rules require confirmation. Core checks use standard limits.")
        result.update(source=profile["source"], feature_rules_checked=profile["feature_rules_checked"],
                      outer_copper_mm=copper, assumptions=assumptions)
        if "smd_pad_gap" in profile:
            result["checks"].append("different-net SMD pad spacing")
        if root is not None and "pth_recommended_1oz" in profile and copper and 0.030 <= copper <= 0.040:
            layers = sum(1 for l in root.child("layers").children() if sexpr.unquote(l[1]).endswith(".Cu"))
            result["recommended_pth_ring_mm"] = profile["pth_recommended_1oz"]["2" if layers <= 2 else "multi"]
    return result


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


def _nearest_pair(P, S, rows=CHUNK, cap=math.inf):
    """(distance, i, j) of the closest point P[i] (n, 2) to segment S[j] (m, 4). The same result as the argmin of the
    full _pt_seg(P, S) matrix (the first minimum in row order wins), which can take gigabytes for a long pour outline
    against a detailed board edge. A big problem goes by two steps: points on the segments give an upper bound of the
    distance; only the pairs within that bound are measured exactly. cap: a distance above it is of no interest. A
    problem that is too big for blocks then returns (inf, 0, 0) when no pair is within cap."""
    if len(P) * len(S) <= rows:
        return _nearest_pair_blocks(P, S, rows)
    ub = cKDTree(_sample(S)[0]).query(P)[0].min()  # (a point on a segment is never nearer than the segment)
    reach = min(ub, cap) * (1 + 1e-9) + 1e-9
    half = np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]) / 2
    found = cKDTree(P).query_ball_point((S[:, :2] + S[:, 2:]) / 2, reach + half + 1e-9)  # (a superset of the pairs within reach)
    j = np.repeat(np.arange(len(S)), [len(f) for f in found])
    i = np.fromiter((x for f in found for x in f), int, len(j))
    if not len(j):
        return math.inf, 0, 0
    a, v = S[j, :2], S[j, 2:4] - S[j, :2]  # (the formula of _pt_seg, for given pairs: the same value for the same pair)
    w = P[i] - a
    t = np.clip((w * v).sum(-1) / np.maximum((v * v).sum(-1), 1e-18), 0, 1)
    d = np.hypot(*np.moveaxis(w - t[..., None] * v, -1, 0))
    if not (d <= reach).any():
        return math.inf, 0, 0
    k = np.flatnonzero(d == d.min())
    k = k[np.argmin(i[k] * len(S) + j[k])]  # (row order: the lowest point, then the lowest segment)
    return d[k], int(i[k]), int(j[k])


def _nearest_pair_blocks(P, S, rows=CHUNK):
    best = (math.inf, 0, 0)
    step = max(1, rows // max(len(S), 1))
    for lo in range(0, len(P), step):
        d = _pt_seg(P[lo:lo + step], S)
        i, j = np.unravel_index(d.argmin(), d.shape)
        if d[i, j] < best[0]:  # (strict: the first minimum wins, as in one argmin over the full matrix)
            best = (d[i, j], lo + i, j)
    return best


def _gaps(a, S):
    """Distance from segment a (x1, y1, x2, y2) to each segment of S (m, 4), 0 length allowed (not crossing)."""
    ends = _pt_seg(a.reshape(2, 2), S).min(0)
    back = _pt_seg(S.reshape(-1, 2), a[None])[:, 0].reshape(-1, 2).min(1)
    return np.minimum(ends, back)


def _near(lo, hi, boxes, reach):
    """Indices (ascending) of the boxes (lo, hi) of items that reach within `reach` of the box lo..hi: a cheap first
    cut, so the exact distances are only worked out for items that can matter. Never drops one that is nearer."""
    return np.flatnonzero(np.all((boxes[1] >= lo - reach) & (boxes[0] <= hi + reach), 1))


def check(board: Path, fab: str, input_board: Path | None = None, *, advisory: dict | None = None) -> list[dict]:
    """Violations of `fab`'s minimums on `board`, one worst value per rule, source and limit. input_board:
    the board before routing; vias it already had are the design's."""
    b = bmod.load(board)
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    layers = len(b.copper)
    copper = _stackup(root).get("outer_copper_mm")
    fl = standards.fab_floors(fab, layers, copper)
    hl = standards.fab_holes(fab, layers, copper)
    found: dict = {}

    def bad(rule, source, values, limit, features, tol=TOL):
        # Keep the unrounded minimum until all candidates have been compared. Resolve
        # features immediately, only for a new worst case, while loop indices are valid.
        v = np.atleast_1d(np.asarray(values, float))
        below = np.flatnonzero(v < limit - tol)
        if len(below):
            e = found.setdefault((rule, source, limit), {"rule": rule, "source": source, "count": 0, "mm": math.inf,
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
    # tracks the input board has too (kept copper): the design's, not ours. Arcs are always the design's: we write none
    t_had = set()
    if input_board is not None:
        c0 = {c[1]: sexpr.unquote(c[2]) for c in r0.children("net") if len(c) > 2}
        for s in r0.children("segment"):
            ends = sorted((round(float(s.child(k)[1]), 4), round(float(s.child(k)[2]), 4)) for k in ("start", "end"))
            t_had.add((*ends, sexpr.unquote(s.child("layer")[1]), bmod._net(s, c0)))
    arcs = {(round(float(a.child(k)[1]), 4), round(float(a.child(k)[2]), 4)) for a in root.children("arc")
            for k in ("start", "mid")}  # (an arc is two chords: start-mid and mid-end)
    tin = np.array([(*sorted([(round(t[0], 4), round(t[1], 4)), (round(t[2], 4), round(t[3], 4))]), b.copper[t[5]], t[6])
                    in t_had or ((round(t[0], 4), round(t[1], 4)) in arcs and input_board is not None) for t in tracks], bool)

    def split(rule, values, limit, features, tol=TOL, also=None, idx=None):
        """bad() for per-track values, by the track's source (also: a second item's source makes it routing).
        idx: the values are only for these tracks (ascending), the others are far enough."""
        v = np.asarray(values, float)
        if idx is None:
            mine = ~tin if also is None else (~tin | also)
        else:
            if not len(idx):
                return
            mine = ~tin[idx] if also is None else (~tin[idx] | also)
            features = lambda j, f=features: f(idx[j])  # noqa: E731
        bad(rule, "routing", np.where(mine, v, np.inf), limit, features, tol)
        bad(rule, "input", np.where(mine, np.inf, v), limit, features, tol)

    def track(i):
        t = tracks[i]
        return _feature("track", t[6], [b.copper[t[5]]], t, end_mm=list(t[2:4]))

    def via(i):
        return _feature("via", vias[i][4], b.copper, vias[i])

    if len(tracks):
        split("track width", [t[4] for t in tracks], fl["min_track_width"], lambda j: [track(j)])
    for i, ((_, _, size, drill, _), s) in enumerate(zip(vias, vsrc)):
        if (size, drill) in sizes:  # a design via we moved keeps its size; ours are never below the fab
            s = "input"
        bad("via drill", s, drill, fl["min_through_hole_diameter"], lambda _: [via(i)])
        bad("via pad", s, size, fl["min_via_diameter"], lambda _: [via(i)])
        bad("via ring", s, (size - drill) / 2, fl["min_via_annular_width"], lambda _: [via(i)])

    T = np.array([t[:4] for t in tracks], float).reshape(-1, 4)
    tw, tl = np.array([t[4] for t in tracks]), np.array([t[5] for t in tracks], int)
    code: dict = {}
    nc = lambda n: code.setdefault(n, len(code))  # noqa: E731  (a number for each net name: fast to compare)
    tc = np.array([nc(t[6]) for t in tracks], int)
    Tbox = (np.minimum(T[:, :2], T[:, 2:]), np.maximum(T[:, :2], T[:, 2:]))
    twmax = tw.max() if len(tw) else 0.0
    VS = np.array([(v[0], v[1], v[0], v[1]) for v in vias], float).reshape(-1, 4)
    vr, vc = np.array([v[2] / 2 for v in vias]), np.array([nc(v[4]) for v in vias], int)
    Vbox = (VS[:, :2], VS[:, :2])
    vrmax = vr.max() if len(vr) else 0.0
    copper_pads = [p for p in b.pads if p.layers and not p.npth]

    # copper to board edge (a pad reaching the outline is meant to: castellations, edge connectors)
    if b.edges:
        E = np.array(b.edges, float)
        edge = fl["min_copper_edge_clearance"]

        def outline(j):
            return _feature("edge", None, ["Edge.Cuts"], E[j], end_mm=list(E[j, 2:]))

        Ebox = (np.minimum(E[:, :2], E[:, 2:]), np.maximum(E[:, :2], E[:, 2:]))

        def edge_gaps(a, reach):  # to each edge; inf for those too far to matter
            gaps = np.full(len(E), np.inf)
            near = _near(np.minimum(a[:2], a[2:]), np.maximum(a[:2], a[2:]), Ebox, reach)
            gaps[near] = _gaps(a, E[near])
            return gaps

        for i, (t, w) in enumerate(zip(T, tw)):
            gaps = edge_gaps(t, edge + w / 2 + TOL)
            bad("track to board edge", "input" if tin[i] else "routing", gaps.min() - w / 2, edge,
                lambda _: [track(i), outline(gaps.argmin())])
        for i, (v, r, s) in enumerate(zip(VS, vr, vsrc)):
            gaps = edge_gaps(v, edge + r + TOL)
            bad("via to board edge", s, gaps.min() - r, edge, lambda _: [via(i), outline(gaps.argmin())])
        EP, ek = _sample(E)
        for p in copper_pads:
            gaps = pad_dist(p, EP[:, 0], EP[:, 1])
            if gaps.min() > TOL:
                bad("pad to board edge", "input", gaps.min(), edge, lambda _: [_pad(p), outline(ek[gaps.argmin()])])

    # clearance between different nets
    clr = fl["min_clearance"]
    for i in range(len(T)):
        o = (tl == tl[i]) & (tc != tc[i])
        o[:i] = False
        near = np.flatnonzero(o)
        if len(near):
            near = near[_near(Tbox[0][i], Tbox[1][i], (Tbox[0][near], Tbox[1][near]), clr + (tw[i] + twmax) / 2 + TOL)]
            split("track to track clearance", _gaps(T[i], T[near]) - (tw[i] + tw[near]) / 2, clr,
                  lambda j: [track(i), track(j)], also=not tin[i], idx=near)
    for i, (v, r, n) in enumerate(zip(VS, vr, vc)):
        near = _near(Vbox[0][i], Vbox[1][i], Tbox, clr + r + twmax / 2 + TOL)
        near = near[tc[near] != n]
        split("via to track clearance", _gaps(v, T[near]) - r - tw[near] / 2, clr, lambda j: [via(i), track(j)],
              also=vsrc[i] == "routing", idx=near)
    for i in range(len(VS)):
        near = _near(Vbox[0][i], Vbox[1][i], Vbox, clr + vr[i] + vrmax + TOL)
        near = near[(near > i) & (vc[near] != vc[i])]
        if len(near):
            bad("via to via clearance", "routing", _gaps(VS[i], VS[near]) - vr[i] - vr[near], clr,
                lambda j: [via(i), via(near[j])])
    P, pk = _sample(T) if len(T) else (np.zeros((0, 2)), np.zeros(0, int))
    by_x: dict = {}

    def layer_samples(li, lo, hi):
        """Indices (ascending) into P of the samples on layer li inside the box lo..hi."""
        if li not in by_x:
            ids = np.flatnonzero(tl[pk] == li)
            order = ids[np.argsort(P[ids, 0], kind="stable")]
            by_x[li] = order, P[order, 0]
        order, xs = by_x[li]
        part = order[np.searchsorted(xs, lo[0], "left"):np.searchsorted(xs, hi[0], "right")]
        part = part[(P[part, 1] >= lo[1]) & (P[part, 1] <= hi[1])]
        return np.sort(part)

    for li, layer in enumerate(b.copper):
        on = tl[pk] == li
        Q, k = P[on], pk[on]
        for p in copper_pads:
            if layer not in p.layers:
                continue
            reach = math.hypot(p.w, p.h) / 2 + 1.0
            m = (np.abs(Q[:, 0] - p.x) < reach) & (np.abs(Q[:, 1] - p.y) < reach) & (tc[k] != code.get(p.net, -1))
            if m.any():
                d = pad_dist(p, Q[m, 0], Q[m, 1]) - tw[k[m]] / 2
                per = np.full(len(T), np.inf)
                np.minimum.at(per, k[m], d)
                split("track to pad clearance", per, clr, lambda j: [track(j), _pad(p)])
    for p in copper_pads:
        m = np.flatnonzero(vc != code.get(p.net, -1))
        if len(m) and not p.prims:  # (a custom pad can reach past its size, so it keeps all vias)
            centre = np.array([p.x, p.y])
            m = m[_near(centre, centre, (VS[m, :2], VS[m, :2]), math.hypot(p.w, p.h) / 2 + vrmax + clr + TOL)]
        if len(m):
            bad("via to pad clearance", "routing", pad_dist(p, VS[m, 0], VS[m, 1]) - vr[m], clr,
                lambda j: [via(m[j]), _pad(p)])

    # pours (KiCad fills them by the board's own rules)
    for li, polys in fills.items():
        for net, path in polys:
            v = path.vertices
            S = np.hstack([v, np.roll(v, -1, 0)])
            F = _sample(S)[0]
            lo, hi, nn = F.min(0), F.max(0), code.get(net, -1)  # (only copper within reach of this box can matter)

            def pour(k):
                return _feature("pour", net, [b.copper[li]], F[k])

            if b.edges:
                near = _near(lo, hi, Ebox, fl["min_copper_edge_clearance"] + FILL_TOL + TOL)
                if len(near):  # (a point beyond the clearance of every edge is no violation: not worth a look)
                    gap, row, col = _nearest_pair(F, E[near], cap=fl["min_copper_edge_clearance"] + FILL_TOL + TOL)
                    bad("pour to board edge", "input", gap, fl["min_copper_edge_clearance"],
                        lambda _: [pour(row), outline(near[col])], FILL_TOL)
            tree = cKDTree(F)
            reach = clr + twmax / 2 + FILL_TOL + TOL
            o = layer_samples(li, lo - reach, hi + reach)
            o = o[tc[pk[o]] != nn]
            if len(o):
                d, nearest = tree.query(P[o])
                d -= tw[pk[o]] / 2
                ids, inv = np.unique(pk[o], return_inverse=True)
                per = np.full(len(ids), np.inf)
                np.minimum.at(per, inv, d)

                def pour_track(j):
                    samples = np.flatnonzero(pk[o] == j)
                    closest = samples[d[samples].argmin()]
                    return [pour(nearest[closest]), track(j)]

                split("pour to track clearance", per, clr, pour_track, FILL_TOL, idx=ids)
            m = np.flatnonzero(vc != nn)
            m = m[_near(lo, hi, (VS[m, :2], VS[m, :2]), clr + vrmax + FILL_TOL + TOL)]
            if len(m):
                gap, nearest = tree.query(VS[m, :2])
                bad("pour to via clearance", "routing", gap - vr[m], clr, lambda j: [pour(nearest[j]), via(m[j])],
                    FILL_TOL)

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
        Hbox = (np.minimum(H[:, :2], H[:, 2:]), np.maximum(H[:, :2], H[:, 2:]))
        for i, (a, r, kind, n, s) in enumerate(holes):
            near = _near(Hbox[0][i], Hbox[1][i], Hbox, 1.0 + r + hr.max() + TOL)
            d = np.full(len(H), np.inf)
            d[near] = _gaps(a, H[near]) - r - hr[near]
            for j in np.nonzero(d[i + 1:] < 1.0)[0] + i + 1:
                if "via" in (kind, holes[j][2]):
                    src = "routing" if "routing" in (s, holes[j][4]) else "input"
                    bad("hole to hole", src, d[j], fl["min_hole_to_hole"], lambda _: [hole(i), hole(j)])
                elif n != holes[j][3]:
                    bad("pad hole to pad hole", "input", d[j], hl["pad_hole_to_hole"], lambda _: [hole(i), hole(j)])
            key = {"via": "via_hole_to_track", "pth": "pth_to_track", "npth": "npth_to_track"}[kind]
            if key in hl and len(T):
                near = _near(Hbox[0][i], Hbox[1][i], Tbox, hl[key] + r + twmax / 2 + TOL)
                if n:
                    near = near[tc[near] != code.get(n, -1)]
                split(f"{ {'via': 'via', 'pth': 'plated', 'npth': 'unplated'}[kind]} hole to track",
                      _gaps(a, T[near]) - r - tw[near] / 2, hl[key], lambda j, i=i: [hole(i), track(j)],
                      also=s == "routing", idx=near)

    pads = copper_pads
    # Router pads preserve footprint and pad order. Use the actual pad type so a
    # connector finger or a drill-free test aperture does not become an SMD part.
    nodes = [(fp, pad) for fp in root.children("footprint") for pad in fp.children("pad")]
    smd = {id(p): pair for p, pair in zip(b.pads, nodes, strict=True) if pair[1][2] == "smd" and p.layers}
    smd_limit = max(clr, hl.get("smd_pad_gap", 0.0))
    PX = np.array([(p.x, p.y, math.hypot(p.w, p.h) / 2) for p in pads]).reshape(-1, 3)
    for i, p in enumerate(pads):  # the design's own pads against each other
        near = np.nonzero(np.hypot(PX[i + 1:, 0] - p.x, PX[i + 1:, 1] - p.y) < PX[i + 1:, 2] + PX[i, 2] + smd_limit)[0]
        for q in (pads[j + i + 1] for j in near):
            if q.net != p.net and set(p.layers) & set(q.layers) and not q.prims:
                d = _pad_gap(p, q)
                if d > TOL:  # (overlapping pads: one piece of copper, or a short that DRC reports)
                    limit = smd_limit if id(p) in smd and id(q) in smd else clr
                    bad("pad to pad clearance", "input", d, limit, lambda _: [_pad(p), _pad(q)])
    if advisory is not None:
        advisory.update(_supplier_advice(fab.lower(), copper, b, smd))
    for e in found.values():
        e["mm"] = round(e["mm"], 3)
    return sorted(found.values(), key=lambda e: (e["source"], e["rule"]))


def _pad_gap(p, q):
    """Sample q's corner-centre box, then subtract the corner radius."""
    w, h, r = q.w / 2, q.h / 2, min(q.rr, q.w / 2, q.h / 2)
    c = [local_to_board(sx * (w - r), sy * (h - r), q.angle, False) for sx, sy in
         ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
    S = np.array([(*c[k], *c[k + 1]) for k in range(4)]) + [q.x, q.y, q.x, q.y]
    Q = _sample(S)[0]
    return float(pad_dist(p, Q[:, 0], Q[:, 1]).min() - r)


def _package(fp):
    """Recognise conventional KiCad footprint IDs only. Do not infer a package from pad pitch."""
    name = sexpr.unquote(fp[1]).split(":")[-1].upper()
    chip = re.match(r"(?:R|C|L|D|FB)_(0201|0402|0603|0805|1206)(?:_|$)", name)
    if chip:
        return chip[1]
    ic = re.match(r"(?:[A-Z]{0,2}(QFN|QFP|BGA)|(SOIC|SOP|SOT))[-_]", name)
    if ic:
        return "SOIC" if ic[2] == "SOP" else ic[1] or ic[2]
    return None


def _supplier_advice(fab, copper, b, smd):
    """Conditional review using saved pad geometry. No finding here blocks a fab pass."""
    profile = standards.FABS[fab]
    weight = "2oz" if copper and copper >= 0.06 else "1oz"
    assess_web = "mask_web" in profile
    mask = profile["mask_web" if assess_web else "mask_pad_gap"][weight]
    assembly = profile.get("assembly")
    packages, pads, openings, unsupported = {}, [], [], 0
    for p in b.pads:
        if id(p) not in smd:
            continue
        fp, node = smd[id(p)]
        packages[p.fp] = _package(fp) if assembly else None
        if node[3] not in ("circle", "rect", "roundrect", "oval") or node.child("chamfer"):
            unsupported += 1
            continue
        mask_layers = {sexpr.unquote(x) for x in (node.child("layers") or [])[1:]}
        margin = bmod._f(node.child("solder_mask_margin"), 1,
                         bmod._f(fp.child("solder_mask_margin"), 1, b.rules.mask_exp))
        sides = {l for l in p.layers if l.replace(".Cu", ".Mask") in mask_layers or "*.Mask" in mask_layers}
        pads.append(p)
        openings.append((sides, margin))
    findings = {}

    def advise(rule, condition, p, q, gap, limit):
        if gap >= limit - TOL:
            return
        key = (rule, condition, p.fp, q.fp)
        if key not in findings or gap < findings[key]["mm"]:
            findings[key] = dict(rule=rule, condition=condition, features=[_pad(p), _pad(q)], mm=gap, limit=limit)

    # Group by footprint pair so a row of fine-pitch pins produces a single actionable finding.
    radius = [math.hypot(p.w, p.h) / 2 + max(0, m) for p, (_, m) in zip(pads, openings)]
    if pads:
        tree = cKDTree([(p.x, p.y) for p in pads])
        largest = max(radius)
        reach = max(max(mask.values()), max(map(max, assembly["spacing"])) if assembly else 0)
        for i, p in enumerate(pads):
            for j in tree.query_ball_point((p.x, p.y), radius[i] + largest + reach, return_sorted=True):
                if j <= i:
                    continue
                q = pads[j]
                if not set(p.layers).intersection(q.layers):
                    continue
                common = openings[i][0] & openings[j][0]
                dist = math.hypot(q.x - p.x, q.y - p.y) - radius[i] - radius[j]
                package_p, package_q = packages[p.fp], packages[q.fp]
                spacing = 0
                if p.fp != q.fp and package_p and package_q:
                    a, c = sorted(assembly["packages"].index(k) for k in (package_p, package_q))
                    spacing = assembly["spacing"][a][c - a]
                if dist > max(spacing, max(mask.values()) if common else 0):
                    continue
                gap = _pad_gap(p, q)
                if spacing:
                    advise("assembly pad gap", f"{package_p} / {package_q}", p, q, gap, spacing)
                if common and gap > TOL:
                    web = gap - openings[i][1] - openings[j][1]
                    for colour, limit in mask.items():
                        advise("estimated mask web" if assess_web else "mask bridge pad spacing",
                               f"{weight} {colour}", p, q, web if assess_web else gap, limit)
    for item in findings.values():
        item["mm"] = round(item["mm"], 5)
    return {
        "advisory": True, "source": profile["source"], "assembly_source": profile.get("assembly_source"),
        "mask": "Estimated opening gap, PCBWay normal process" if assess_web else "Copper pad spacing for a bridge",
        "mask_limits_mm": mask, "weight_basis": weight, "unsupported_shape_pads": unsupported,
        "recognised_packages": sum(bool(p) for p in packages.values()), "smd_footprints": len(packages),
        "limitations": ["Confirm mask colour, copper weight, merged apertures and the final Gerbers.",
                        "Only same-side SMD pad pairs are screened. Drawn mask graphics and vias are excluded.",
                        "Assembly uses nearest pad edges as a proxy. Check component bodies and rework access."],
        "findings": list(findings.values()),
    }
