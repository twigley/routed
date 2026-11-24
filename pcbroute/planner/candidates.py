"""Path candidates per 2-pin connection (§6.2): L-shapes (both orientations) and Z-shapes (2 offsets each way),
each with a layer assignment (one layer throughout, or H/V on different layers with vias at the bends).
A candidate = gcell-edge usage + via count + wirelength + its geometry (for corridors and waypoints)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .gcell import GCellGrid


@dataclass
class Candidate:
    shape: str
    corners: list[tuple[int, int]]       # gcell (gy, gx) of start, bends, end
    seg_layers: list[int]                # layer index per segment
    edges: list[int] = field(default_factory=list)
    vias: int = 0
    wl_mm: float = 0.0


def _shapes(s, t):
    (sy, sx), (ty, tx) = s, t
    out = {"L-hv": [s, (sy, tx), t], "L-vh": [s, (ty, sx), t]}
    for f in (1 / 3, 2 / 3):
        mx, my = sx + round(f * (tx - sx)), sy + round(f * (ty - sy))
        out[f"Z-hvh{f:.2f}"] = [s, (sy, mx), (ty, mx), t]
        out[f"Z-vhv{f:.2f}"] = [s, (my, sx), (my, tx), t]
    uniq, seen = {}, set()
    for k, pts in out.items():
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]   # drop zero-length segments
        key = tuple(pts)
        if key not in seen:
            seen.add(key)
            uniq[k] = pts
    return uniq


def _seg_edges(g: GCellGrid, a, b, l) -> list[int]:
    (ay, ax), (by, bx) = a, b
    if ay == by:
        lo, hi = sorted((ax, bx))
        return [g.h_index(l, ay, x) for x in range(lo, hi)]
    lo, hi = sorted((ay, by))
    return [g.v_index(l, y, ax) for y in range(lo, hi)]


def build(g: GCellGrid, s_xy, t_xy, s_layers: list[int] | None, t_layers: list[int] | None) -> list[Candidate]:
    """s_layers/t_layers: allowed layer *indices* at each end (None = any, e.g. THT)."""
    s, t = g.cell(*s_xy), g.cell(*t_xy)
    L = len(g.layers)
    if s == t:  # same gcell: a single local candidate per layer, no global usage
        return [Candidate("local", [s, t], [l], [], 0, 0.0) for l in range(L)
                if (s_layers is None or l in s_layers) and (t_layers is None or l in t_layers)] or \
               [Candidate("local", [s, t], [0], [], 1, 0.0)]
    out = []
    for name, pts in _shapes(s, t).items():
        segs = list(zip(pts, pts[1:]))
        horiz = [a[0] == b[0] for a, b in segs]
        assigns = {(l,) * len(segs) for l in range(L)}
        if L > 1:
            for lh in range(L):
                for lv in range(L):
                    if lh != lv:
                        assigns.add(tuple(lh if h else lv for h in horiz))
        for la in sorted(assigns):
            c = Candidate(name, pts, list(la))
            for (a, b), l in zip(segs, la):
                c.edges += _seg_edges(g, a, b, l)
            # pin access (the gcell edges leaving/entering the pads' own gcells) is the detailed router's job:
            # counting it would charge every connection for its own pads' blockage
            c.edges = c.edges[1:-1]
            c.vias = sum(1 for x, y in zip(la, la[1:]) if x != y)
            c.vias += int(s_layers is not None and la[0] not in s_layers)    # via at the pad to reach the layer
            c.vias += int(t_layers is not None and la[-1] not in t_layers)
            c.wl_mm = g.size * (abs(s[0] - t[0]) + abs(s[1] - t[1]))
            out.append(c)
    return out
