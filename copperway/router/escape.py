"""Exact escapes for fine-pitch pins with zero slack.

A 0.2 mm pin at 0.4 mm pitch, with 0.2 mm clearance and a 0.2 mm minimum width (RP2040-style QFNs), lets a track
out one way only: on the pin's own axis. A grid cell is up to half a pitch off that axis and keeps a safety margin,
so such a pin has no legal cell (grid.py then opens its centre cell: a 0.003-0.016 mm clearance error or no way
out at all). Designers fan these pins out with exact geometry: straight along the axis, staggered, then 45 degrees
away. This plans the same per pin: a stub along the axis, a 45-degree leg, and a short jog onto a grid cell centre
that is legal for the net, all checked exactly against the other nets' pads and the escapes already planned. The
escape is then the net's copper in every raster (like a pad), and the pin's connections start at that cell.

Some pins stay shut: a part stands in front of them, or the escape of the next pin bends across. They get a second try
when all others have theirs: the other bend, then inward, below the part (composermidicv's RP2040, mnt-reform2's).
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
from scipy import ndimage

from .grid import FREE, _claim, margin, pad_dist

EPS = 1e-5  # mm; KiCad's DRC allows 0.5 um
SQ2 = math.sqrt(2.0)
SHUT_MM = 1.5  # a pin whose copper cannot get this far away, nor reach a place for a via, is shut
TURNS = 4  # how often to plan the escapes of a board again for the pins that are still shut


def _pt_segs(p, s0, s1):
    """Distance from point(s) p to segments s0-s1 (arrays of (..., 2), broadcast)."""
    v, w = s1 - s0, p - s0
    t = np.clip(np.sum(w * v, -1) / np.maximum(np.sum(v * v, -1), 1e-18), 0, 1)
    return np.hypot(*np.moveaxis(w - t[..., None] * v, -1, 0))


def _seg_segs(a, e, s0, s1):
    """Distance from segment a-e to each segment s0[i]-s1[i] (arrays (n, 2))."""
    def cross(o, p, q):
        return (p[..., 0] - o[..., 0]) * (q[..., 1] - o[..., 1]) - (p[..., 1] - o[..., 1]) * (q[..., 0] - o[..., 0])
    d = np.minimum.reduce([_pt_segs(a, s0, s1), _pt_segs(e, s0, s1), _pt_segs(s0, a, e), _pt_segs(s1, a, e)])
    hit = (cross(a, e, s0) * cross(a, e, s1) < 0) & (cross(s0, s1, a) * cross(s0, s1, e) < 0)
    return np.where(hit, 0.0, d)


def _seg_seg(a, b, c, d) -> float:
    """Distance between segments ab and cd."""
    return float(_seg_segs(np.asarray(a), np.asarray(b), np.asarray(c)[None], np.asarray(d)[None])[0])


def _poly_dist(pts, px, py):
    """Distance from points to a polyline [(x, y), ...]."""
    d = np.full(np.shape(px), np.inf)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        vx, vy = bx - ax, by - ay
        t = np.clip(((px - ax) * vx + (py - ay) * vy) / max(vx * vx + vy * vy, 1e-18), 0, 1)
        d = np.minimum(d, np.hypot(px - ax - t * vx, py - ay - t * vy))
    return d


def plan(g, built, forced: list[int]) -> dict:
    """Escapes for the forced pads that are elongated SMD pins of a routed net: {pad: (layer, points, width)}.
    Sets those pads' cells to the escape's end cell and claims the escape in every raster of `built`."""
    b, r = g.board, g.board.rules
    w = r.neck
    by_fp = defaultdict(list)
    for q, p in enumerate(b.pads):
        by_fp[p.fp].append(q)

    def axis(q):  # an elongated SMD pin of a routed net: (outward direction, middle of its part), else None
        p = b.pads[q]
        if p.drill or p.prims or len(p.layers) != 1 or p.net not in g.net_id or max(p.w, p.h) < 1.5 * min(p.w, p.h):
            return None
        a = math.radians(p.angle)
        u = np.array((math.cos(a), -math.sin(a)) if p.w >= p.h else (math.sin(a), math.cos(a)))  # long axis
        mid = np.mean([(b.pads[o].x, b.pads[o].y) for o in by_fp[p.fp]], 0)
        return (-u if (np.array((p.x, p.y)) - mid) @ u < 0 else u), mid

    def group(some) -> dict:  # one per footprint side: (fp, outward direction) -> pins
        groups = defaultdict(list)
        for q in some:
            if (found := axis(q)) is not None and q not in wait:
                u, mid = found
                groups[(b.pads[q].fp, round(u[0], 2), round(u[1], 2))].append((q, u, mid))
        return groups
    wait: set[int] = set()  # pins that wait for the second try
    if not (groups := group(forced)):
        return {}
    PX, PY = np.array([p.x for p in b.pads]), np.array([p.y for p in b.pads])
    far = max((a.mm for a in r.apart), default=0.0)  # (clearances between two groups of nets)
    PEXT = np.array([math.hypot(p.w, p.h) / 2 + max(r.clr(p.net), p.clearance, r.hole_clearance, far) for p in b.pads]) + w
    # accepted so far, as arrays: segments (start, end, layer, net, net clearance, width) and end points (the same).
    # Kept copper (board.kept) comes first: a track piece by piece, a via as a point on each of its layers. So do the
    # design's vias in pads. A small ring counts as large as the clearance to its hole asks
    ring = lambda size, drill: max(size, drill + 2 * (r.hole_clearance - r.least()))  # noqa: E731
    kept = [((x, y), (x, y), l, net, r.clr(net), ring(size, drill))
            for x, y, size, drill, net, in_pad in b.kept_vias if in_pad for l in range(g.L)]
    for it in b.kept:
        line = it.pts if it.kind == "track" else it.pts * 2  # (a "generated" tuning pattern has no points)
        kept += [(a, e, b.copper.index(lay), it.net, r.clr(it.net), ring(it.width, it.drill) if it.kind == "via" else it.width)
                 for a, e in zip(line, line[1:]) for lay in it.layers]
    S0, S1 = np.array([x[0] for x in kept], float).reshape(-1, 2), np.array([x[1] for x in kept], float).reshape(-1, 2)
    SL, SN = np.array([x[2] for x in kept], int), np.array([x[3] for x in kept] + [None], object)[:-1]
    SC, SW = np.array([x[4] for x in kept], float), np.array([x[5] for x in kept], float)
    E, EL, EN, EC = np.zeros((0, 2)), np.zeros(0, int), np.zeros(0, object), np.zeros(0)
    tt = r.pair("track", "track")

    def room(c):  # how far an end cell's 3 x 3 block keeps from an escape at clearance c (the raster's rule)
        return c + w / 2 + r.neck / 2 + 0.01 + g.pitch ** 2 / (4 * np.maximum(c + r.neck / 2, g.pitch)) + g.pitch * SQ2

    def seg_ok(a, e, net, l) -> bool:
        """Segment a-e (width w, `net`, layer l) clear of other nets' pads and escapes.
        shortcut: edges, keep-outs and copper graphics are only checked at the end cell (the raster); check the
        whole escape against them if a board shows one crossing."""
        lo, hi = np.minimum(a, e), np.maximum(a, e)
        near = np.nonzero((PX > lo[0] - PEXT) & (PX < hi[0] + PEXT) & (PY > lo[1] - PEXT) & (PY < hi[1] + PEXT))[0]
        n = max(2, int(math.dist(a, e) / 0.005) + 2)
        t = np.linspace(0, 1, n)
        X, Y = a[0] + t * (e[0] - a[0]), a[1] + t * (e[1] - a[1])
        for o in near:
            p = b.pads[o]
            if p.net == net and net or b.copper[l] not in p.layers and not p.drill:
                continue
            req = r.own(p, r.firm(net)) or max(r.clr_pad(net), r.clr_pad(p.net), r.pair("pad", "track"),
                                  r.between(net, p.net, pad=True, smd=not p.drill))
            if p.npth:
                req = max(r.hole_clearance, p.clearance, 0 if p.npth else r.pth_clearance)
            if float(pad_dist(p, X, Y).min()) < req + w / 2 - EPS:
                return False
            # (a plated pad barely wider than its hole)
            if p.drill and not p.npth and float(g.hole_dist(p, X, Y).min()) < max(r.hole_clearance, r.pth_clearance) + w / 2 - EPS:
                return False
        m = (SL == l) & (SN != net)
        need = np.maximum(SC[m], max(r.clr(net), tt))
        if r.apart:
            need = np.maximum(need, [r.between(net, n) for n in SN[m]])
        return not m.any() or bool((_seg_segs(a, e, S0[m], S1[m]) >= need + w / 2 + SW[m] / 2 - EPS).all())

    def attempt(q, u, sgn, later):
        p, k = b.pads[q], g.net_id[b.pads[q].net]
        l = b.copper.index(p.layers[0])
        on = built[g.net_cls[k]][1]
        P, v = np.array((p.x, p.y)), np.array((-u[1], u[0]))
        leg = (u + sgn * v) / SQ2
        step, hl = g.pitch / 2, max(p.w, p.h) / 2
        bbs = np.arange(2 * step, 3.0, 2 * step)
        LP = np.array([x for x, _ in later]).reshape(-1, 2)
        Lroom = room(np.maximum(np.array([r.clr(n) for _, n in later]), max(r.clr(p.net), tt)))
        ms, me = (SL == l) & (SN != p.net), (EL == l) & (EN != p.net)
        Sroom, Eroom = room(np.maximum(SC[ms], max(r.clr(p.net), tt))), room(np.maximum(EC[me], max(r.clr(p.net), tt)))
        A0 = P
        for s in np.arange(hl, hl + 3.0, step):
            A = P + u * s
            if not seg_ok(A0, A, p.net, l):  # (only the new piece: the rest passed already)
                return None  # the stub runs into something: longer ones too
            A0 = A
            # every leg length at once (always bend: a straight end would box the next pin in): the end cell and its
            # 8 neighbours legal (a way on in every direction; 4 neighbours and a 5 mm stub cap lost 4-7 connections
            # per board in an A/B), clear of the rays of the pins still to come (their stubs run out along their
            # axes) and of the escapes so far
            B = A + leg * bbs[:, None]
            I, J = np.rint((B[:, 1] - g.y0) / g.pitch).astype(int), np.rint((B[:, 0] - g.x0) / g.pitch).astype(int)
            ok = (I > 0) & (I < g.H - 1) & (J > 0) & (J < g.W - 1)
            Ic, Jc = np.clip(I, 1, g.H - 2), np.clip(J, 1, g.W - 2)
            for di, dj in [(a, c) for a in (-1, 0, 1) for c in (-1, 0, 1)]:
                o = on[l, Ic + di, Jc + dj]
                ok &= (o == FREE) | (o == k)
            C = np.stack([g.x0 + J * g.pitch, g.y0 + I * g.pitch], 1)
            d = C[:, None, :] - LP[None]
            ok &= ~(np.hypot(*np.moveaxis(d - np.maximum(d @ u, 0)[..., None] * u, -1, 0)) < Lroom).any(1)
            ok &= ~(_pt_segs(C[:, None, :], S0[ms][None], S1[ms][None]) < Sroom).any(1)
            for x in np.nonzero(ok)[0]:
                if not seg_ok(A, B[x], p.net, l):
                    break  # the leg runs into something: longer ones too
                if not seg_ok(B[x], C[x], p.net, l):
                    continue
                pts, (i, j) = [P, A, B[x], C[x]], (int(I[x]), int(J[x]))
                if len(Eroom) and (np.min([_pt_segs(E[me], a, e) for a, e in zip(pts, pts[1:])], 0) < Eroom).any():
                    continue  # it would take another escape's end cell
                return l, [tuple(map(float, x)) for x in pts], (i, j)
        return None

    def accept(q, got):
        nonlocal S0, S1, SL, SN, SC, SW, E, EL, EN, EC
        l, pts, (i, j) = got
        net, c = b.pads[q].net, r.clr(b.pads[q].net)
        S0, S1 = np.concatenate([S0, pts[:-1]]), np.concatenate([S1, pts[1:]])
        SL, SN, SC = np.append(SL, [l] * 3), np.append(SN, np.array([net] * 3, object)), np.append(SC, [c] * 3)
        SW = np.append(SW, [w] * 3)
        E, EL, EN, EC = np.concatenate([E, [pts[-1]]]), np.append(EL, l), np.append(EN, np.array([net], object)), np.append(EC, c)
        out[q] = (l, pts, w, (i, j))

    def claim(q):  # the escape of pad q like pad copper, for every clearance class
        l, pts, _, _ = out[q]
        net = b.pads[q].net
        for ci, cl in enumerate(g.classes):
            ot, on, *vias = built[ci]
            half = margin(g.pitch, cl + r.track / 2)
            c = max(cl, r.clr(net), r.pair("track", "track"), g.far[ci].get(net, 0.0))
            cv = max(cl, r.clr(net), r.pair("track", "via"), g.far[ci].get(net, 0.0))
            vd, vh = g.vias[ci]
            Rv = max(cv + vd / 2, r.hole_clearance + vh / 2) + w / 2 + half
            for R, owner in ((c + w / 2 + r.track / 2 + half, ot), (c + w / 2 + r.neck / 2 + margin(g.pitch, c + r.neck / 2), on), *((Rv, o) for o in vias)):
                xs, ys = [x for x, _ in pts], [y for _, y in pts]
                sl, px, py = g._window(min(xs) - R, min(ys) - R, max(xs) + R, max(ys) + R)
                if sl is not None:
                    undo.append((owner[l], sl, owner[l][sl].copy()))
                    _claim(owner[l], sl, _poly_dist(pts, px, py) < R, g.net_id[net])

    def clear():  # take all escapes out again
        nonlocal S0, S1, SL, SN, SC, SW, E, EL, EN, EC
        for owner, sl, was in reversed(undo):
            owner[sl] = was
        undo.clear()
        out.clear()
        S0, S1, SL, SN, SC, SW, E, EL, EN, EC = empty

    def shut(q, cells) -> bool:
        """Whether no track from `cells` of pad q's net gets SHUT_MM away, or to a place for a via."""
        k = g.net_id[b.pads[q].net]
        if not len(cells):
            return False
        _, on, *vias = built[g.net_cls[k]]
        l, m = int(cells[0, 0]), int(math.ceil(SHUT_MM / g.pitch))
        i0, j0 = max(0, int(cells[:, 1].min()) - m), max(0, int(cells[:, 2].min()) - m)
        box = slice(i0, int(cells[:, 1].max()) + m + 1), slice(j0, int(cells[:, 2].max()) + m + 1)
        free = lambda o: (o == FREE) | (o == k)  # noqa: E731
        lab, _ = ndimage.label(free(on[l][box]))
        mine = np.isin(lab, np.unique(lab[cells[:, 1] - i0, cells[:, 2] - j0])) & (lab > 0)
        via = free(vias[-1][(slice(None), *box)]).all(0)
        return not (mine[0].any() or mine[-1].any() or mine[:, 0].any() or mine[:, -1].any() or (mine & via).any())

    def run() -> list[int]:
        """Plans all escapes, into `out`, the arrays and the raster. Returns the pins that are shut in the end."""
        groups = group(forced)
        for items in groups.values():
            mid, u = items[0][2], items[0][1]
            v = np.array((-u[1], u[0]))
            items.sort(key=lambda it: (np.array((b.pads[it[0]].x, b.pads[it[0]].y)) - mid) @ v)
            want = []  # which way each pin's net goes along the row: toward its nearest pad on another footprint
            for q, _, _ in items:
                p = b.pads[q]
                o = [x for x in range(len(b.pads)) if b.pads[x].net == p.net and b.pads[x].fp != p.fp]
                far = min(o, key=lambda x: math.dist((p.x, p.y), (b.pads[x].x, b.pads[x].y))) if o else None
                want.append(0 if far is None else (1 if (np.array((b.pads[far].x - p.x, b.pads[far].y - p.y)) @ v) > 0 else -1))
            n = len(items)
            m = min(range(n + 1), key=lambda m: (sum(1 for i in range(n) if want[i] and want[i] != (-1 if i < m else 1)), abs(2 * m - n)))
            # each half from its outer end in: the outer pin bends first, the next one later and clear of it
            order = [(it, -1) for it in items[:m]] + [(it, 1) for it in reversed(items[m:])]
            for n_, ((q, u, _), sgn) in enumerate(order):
                later = [(np.array((b.pads[o].x, b.pads[o].y)), b.pads[o].net) for (o, _, _), _ in order[n_ + 1:]]
                got = attempt(q, u, sgn, later)
                if got:
                    accept(q, got)
        for q in out:
            claim(q)
        # the pins that are still shut, forced or not, one after the other around all that is there now
        for q in sorted(pins - set(out)):
            if (found := axis(q)) is None or not shut(q, g.pad_cells[q]):
                continue
            for u, sgn in ((found[0], 1), (found[0], -1), (-found[0], 1), (-found[0], -1)):
                if (got := attempt(q, u, sgn, [])) is not None:
                    if not shut(q, np.array([[got[0], *got[2]]])):  # (the raster does not hold this escape yet)
                        accept(q, got)
                        claim(q)
                        break
        return [q for q in sorted(pins) if axis(q) is not None
                and shut(q, np.array([[out[q][0], *out[q][3]]]) if q in out else g.pad_cells[q])]

    # Most boards need one turn. A pin that is still shut then counts from the start: one with room of its own keeps the
    # others off its axis, and one that the later escapes shut in waits for the second try
    pins = {q for fp in {fp for fp, _, _ in groups} for q in by_fp[fp]}
    out, undo, wait, turns = {}, [], set(), []
    empty = S0, S1, SL, SN, SC, SW, E, EL, EN, EC
    forced = list(forced)
    for _ in range(TURNS):
        bad = run()
        turns.append((len(bad), len(turns), list(forced), set(wait)))
        more = set(bad) - set(forced), set(bad) & set(forced) & set(out) - wait
        if not bad or not any(more):
            break
        forced, wait = forced + sorted(more[0]), wait | more[1]
        clear()
    best = min(turns)
    if best is not turns[-1] or not undo:
        clear()
        forced, wait = best[2:]
        run()
    for q, (l, _, _, (i, j)) in list(out.items()):
        k = g.net_id[b.pads[q].net]
        if built[g.net_cls[k]][1][l, i, j] == k:
            g.pad_cells[q] = np.array([[l, i, j]], np.int64)
        else:  # (not expected: the plan keeps every end cell clear) the forced centre stays
            del out[q]
    return {q: (l, pts, w) for q, (l, pts, w, _) in out.items()}
