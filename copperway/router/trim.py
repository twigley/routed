"""Cut the loose ends off the routed tracks, before the board is written.

A track end is loose when it touches nothing of its net: KiCad's DRC reports it as track_dangling. `trim` shortens the track up to
the last place where other copper of the net touches it, or takes it out. That copper joins nothing, so no connection opens.
Only our own tracks change. Kept copper, pads, vias, pours and copper shapes of the net count as things that a track can touch."""
from __future__ import annotations

import math

import numpy as np
from matplotlib.path import Path as MplPath

from .grid import pad_dist

STEP = 0.02  # mm between the points of a track that are tested against pads, pours and shapes
TINY = 1e-6


def trim(b, segs: list, vias: list, hold=()) -> list:
    """segs: (x1, y1, x2, y2, layer, net, width), cut at the tees (route.split_at_tees). vias: (x, y, net). hold: points that stay as
    they are. The result has the same tracks where no end is loose."""
    groups: dict = {}
    for s in segs:
        groups.setdefault((s[4], s[5]), []).append(s)
    out = []
    for (layer, net), own in groups.items():
        out += _group(b, layer, net, own, [v for v in vias if v[2] == net], hold)
    return sorted(out)


def _group(b, layer: str, net: str, own: list, vias: list, hold) -> list:
    at: dict = {}  # each end point -> the tracks that end there
    key = lambda p: (round(p[0], 4), round(p[1], 4))  # noqa: E731
    for n, s in enumerate(own):
        for p in (s[:2], s[2:4]):
            at.setdefault(key(p), set()).add(n)
    todo = [p for p, ns in at.items() if len(ns) == 1]
    if not todo:
        return own
    live, holds = dict(enumerate(own)), {key(p) for p in hold}
    # (centre, radius) of our vias and the kept ones, and the kept tracks as (x1, y1, x2, y2, width)
    round_ = [(x, y, b.rules.via(n, x, y)[0] / 2) for x, y, n in vias] + [(v[0], v[1], v[2] / 2) for v in b.kept_vias if v[4] == net]
    lines = []
    for it in b.kept:
        if it.net == net and layer in it.layers:
            if it.kind == "via":
                round_.append((*it.pts[0], it.width / 2))
            elif it.kind == "track":
                lines += [(*p, *q, it.width) for p, q in zip(it.pts, it.pts[1:])]
    pads = [p for p in b.pads if p.net == net and layer in p.layers]
    areas = [MplPath(poly) for n, ls, poly, _ in b.zones if n == net and layer in ls and len(poly) >= 3]
    areas += [MplPath(poly) for l, poly, _, nets in b.copper_shapes if l == layer and net in nets and len(poly) >= 3]

    def touched(P, r: float) -> np.ndarray:
        """Which of the points P of a track with half-width r lie on a pad, a pour, a shape or a kept track."""
        x, y = P.T
        hit = np.zeros(len(P), bool)
        for p in pads:
            if math.hypot(p.x - x[0], p.y - y[0]) <= math.hypot(p.w, p.h) + r + math.dist(P[0], P[-1]) or p.prims:
                hit |= pad_dist(p, x, y) <= r
        for path in areas:
            hit |= path.contains_points(P, radius=r) | path.contains_points(P, radius=-r)  # (the sign depends on the direction)
        for x1, y1, x2, y2, w in lines:
            hit |= _dist(P, np.array([[x1, y1, x2, y2]]))[:, 0] <= r + w / 2
        return hit

    while todo:
        p = todo.pop()
        if len(ns := at[p]) != 1 or p in holds:
            continue
        n = next(iter(ns))
        s = live[n]
        a, c = np.array(s[:2]), np.array(s[2:4])
        if key(s[:2]) != p:
            a, c = c, a  # a: the loose end, c: the other one
        size, r = math.dist(a, c), s[6] / 2
        rest = np.array([[*o[:4], o[6] / 2] for m, o in live.items() if m != n], float).reshape(-1, 5)
        if size < TINY:
            continue
        if any(math.dist(a, v[:2]) <= v[2] for v in round_):
            continue
        if len(rest):  # (a wide track that goes on from c can cover a short piece: KiCad calls the end loose all the same)
            on_c = (np.abs(rest[:, :4].reshape(-1, 2, 2) - c).max(-1) < 1e-4).any(1)
            if (_dist(a[None], rest[:, :4])[0] <= rest[:, 4])[~on_c].any():
                continue
        # how far from c the track is in use: up to the last point that lies on something, or that another track ends on or crosses
        t = np.linspace(0, 1, max(2, int(size / STEP) + 2))  # (at 1: the end itself)
        on = t[touched(c + t[:, None] * (a - c), r)]
        need = on.max() if len(on) else 0.0
        for x, y, vr in round_:  # a via: up to the point nearest to its centre
            u = min(max(float((np.array([x, y]) - c) @ (a - c)) / size ** 2, 0.0), 1.0)
            if math.dist((x, y), c + u * (a - c)) <= vr + r:
                need = max(need, u)
        if len(rest):
            E = rest[:, :4].reshape(-1, 2)
            u = np.clip((E - c) @ (a - c) / size ** 2, 0, 1)
            need = max(need, u[np.hypot(*(E - c - u[:, None] * (a - c)).T) <= r + TINY].max(initial=0.0), _crossing(c, a, rest[:, :4]))
        if need * size >= size - TINY:
            continue
        at[p].discard(n)
        if need * size <= TINY:
            del live[n]
            q = key(c)
            at[q].discard(n)
            todo.append(q)
        else:
            end = tuple(float(v) for v in c + need * (a - c))
            live[n] = (*s[:2], *end, *s[4:]) if key(s[2:4]) == p else (*end, *s[2:])
            at.setdefault(key(end), set()).add(n)
    return list(live.values())


def _dist(P, S) -> np.ndarray:
    """(n, m) distances from the points P to the tracks S (x1, y1, x2, y2)."""
    v = S[:, 2:] - S[:, :2]
    t = np.clip(((P[:, None] - S[None, :, :2]) * v).sum(-1) / np.maximum((v * v).sum(-1), 1e-18), 0, 1)
    return np.hypot(*np.moveaxis(P[:, None] - S[None, :, :2] - t[..., None] * v, -1, 0))


def _crossing(c, a, S) -> float:
    """The largest share of the way from c to a at which one of the tracks S crosses it (0: none does)."""
    d, v, w = a - c, S[:, 2:] - S[:, :2], S[:, :2] - c
    det = d[0] * v[:, 1] - d[1] * v[:, 0]
    ok = np.abs(det) > 1e-12
    t = (w[ok, 0] * v[ok, 1] - w[ok, 1] * v[ok, 0]) / det[ok]
    u = (w[ok, 0] * d[1] - w[ok, 1] * d[0]) / det[ok]
    return float(t[(t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)].max(initial=0.0))
