"""Teardrops in a KiCad board.

KiCad 7 and later store a teardrop as a small zone with the attribute `(attr (teardrop (type padvia)))` (a pad or a
via) or `(attr (teardrop (type track_end)))` (where two tracks of different width meet). KiCad also gives such a zone
the name `$teardrop_padvia$` or `$teardrop_track_end$`. The official file format pages do not describe the attribute:
it comes from boards that KiCad 8 and 10 wrote. Older boards (KiCad 6, or the `legacy_teardrops` option) have no
teardrop zones.

A teardrop is no pour. It belongs to the tracks that it joins: when the router removes a track, the teardrop of that
track must go with it.
"""
from __future__ import annotations

import math

from . import sexpr

STEP = 0.05  # mm, the spacing of the points that stand for a track when it is tested against a teardrop
SLACK = 0.01  # mm, a track that is this close to the teardrop touches it


def is_teardrop(zone) -> bool:
    """Whether a parsed `zone` node is a teardrop: by its attribute (the name alone is not enough, a user can set it)."""
    attr = zone.child("attr")
    return attr is not None and attr.child("teardrop") is not None


def mentions(text: str) -> bool:
    """A cheap test on the file text: false means that the board has no teardrop, so no zone needs a parse."""
    return "(teardrop" in text


def _outline(zone) -> list[tuple[float, float]]:
    poly = zone.child("polygon")
    pts = poly.child("pts") if poly is not None else None
    return [(float(p[1]), float(p[2])) for p in pts.children("xy")] if pts is not None else []


def _layers(zone) -> set[str]:
    lay = zone.child("layers") or zone.child("layer")
    return {sexpr.unquote(x) for x in lay[1:]} if lay is not None else set()


def _inside(pt, poly) -> bool:
    x, y, odd = pt[0], pt[1], False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            odd = not odd
    return odd


def _edge_dist(pt, poly) -> float:
    best = math.inf
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        dx, dy = x1 - x0, y1 - y0
        t = 0.0 if not (dx or dy) else max(0.0, min(1.0, ((pt[0] - x0) * dx + (pt[1] - y0) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(pt[0] - x0 - t * dx, pt[1] - y0 - t * dy))
    return best


def touches(poly, pts, width: float) -> bool:
    """Whether a track (its centre line `pts`, its `width`) touches the teardrop outline `poly`."""
    if len(poly) < 3 or not pts:
        return False
    reach = width / 2 + SLACK
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    if (max(p[0] for p in pts) < min(xs) - reach or min(p[0] for p in pts) > max(xs) + reach
            or max(p[1] for p in pts) < min(ys) - reach or min(p[1] for p in pts) > max(ys) + reach):
        return False
    for a, b in zip(pts, pts[1:]) if len(pts) > 1 else [(pts[0], pts[0])]:
        n = max(1, int(math.dist(a, b) / STEP))
        for i in range(n + 1):
            q = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
            if _inside(q, poly) or _edge_dist(q, poly) <= reach:
                return True
    return False


def decide(zones, kept, gone, net_of) -> list[str]:
    """For each teardrop zone node of `zones`: "remove", "keep" (it touches a kept track and no removed one) or
    "doubt" (it touches a kept track and a removed one: it stays). A teardrop that touches a kept via only goes with
    its removed track. kept: board.Kept tracks. gone: (net, layer, pts, width) of the tracks that go away.
    net_of(node): the net name of a node."""
    out = []
    for z in zones:
        poly, lay, net = _outline(z), _layers(z), net_of(z)
        hit = lambda net_, layer, pts, w: net_ == net and layer in lay and touches(poly, pts, w)  # noqa: E731
        keeps = any(hit(k.net, k.layers[0], k.pts, k.width) for k in kept if k.kind == "track" and k.layers)
        out.append("remove" if not keeps else
                   "doubt" if any(hit(*g) for g in gone) else "keep")
    return out
