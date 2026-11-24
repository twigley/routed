"""Waypoint compiler (§6.4): fine-grid A* over a window around one connection; the path's turning points
become PNS waypoints. The grid is only a guide — PNS enforces the real clearances when it executes.

Legal cell for net n on layer L: EDT distance to other-net copper/edge >= clearance_n + width_n/2.
Moves: 8-neighbour (orthogonal 1000, diagonal 1414, no corner cutting), via between adjacent copper
layers (via_cost * 1000, both cells legal for a via). Soft corridor: + corridor_k per cell of distance
outside the corridor rectangle. Heuristic: octile distance (admissible).
"""
from __future__ import annotations

import heapq
import math

import numpy as np
from scipy.ndimage import distance_transform_edt

ORTHO, DIAG = 1000, 1414


class Window:
    def __init__(self, x0, y0, x1, y1, pitch):
        self.x0, self.y0, self.pitch = x0, y0, pitch
        self.w = max(2, int(math.ceil((x1 - x0) / pitch)) + 1)
        self.h = max(2, int(math.ceil((y1 - y0) / pitch)) + 1)

    def cell(self, x, y):
        return (min(self.h - 1, max(0, int(round((y - self.y0) / self.pitch)))),
                min(self.w - 1, max(0, int(round((x - self.x0) / self.pitch)))))

    def xy(self, i, j):
        return (self.x0 + j * self.pitch, self.y0 + i * self.pitch)


def _span(win, x0, y0, x1, y1):
    """Cell index ranges covering [x0, x1] x [y0, y1], or None if the box misses the window entirely.
    (Clamping instead would paint out-of-window obstacles onto the window border as false walls.)"""
    i0, i1 = math.floor((y0 - win.y0) / win.pitch), math.ceil((y1 - win.y0) / win.pitch)
    j0, j1 = math.floor((x0 - win.x0) / win.pitch), math.ceil((x1 - win.x0) / win.pitch)
    if i1 < 0 or j1 < 0 or i0 >= win.h or j0 >= win.w:
        return None
    return max(0, i0), min(win.h - 1, i1), max(0, j0), min(win.w - 1, j1)


def _rect(mask, win, x, y, hw, hh):
    sp = _span(win, x - hw, y - hh, x + hw, y + hh)
    if sp:
        i0, i1, j0, j1 = sp
        py = win.y0 + np.arange(i0, i1 + 1)[:, None] * win.pitch
        px = win.x0 + np.arange(j0, j1 + 1)[None, :] * win.pitch
        # inclusive by half a cell, like the rounding raster this replaced: measured, exact-size pads let A* plan
        # paths closer to pads than PNS can follow (D3-C 0400 lost its last connection)
        tol = win.pitch / 2
        mask[i0:i1 + 1, j0:j1 + 1] |= (np.abs(px - x) <= hw + tol) & (np.abs(py - y) <= hh + tol)


def _disc(mask, win, x, y, rad):
    _segment(mask, win, x, y, x, y, rad)


def _segment(mask, win, x1, y1, x2, y2, rad):
    """Cells whose centre lies within `rad` of the segment, in one vectorised pass over its bounding box."""
    sp = _span(win, min(x1, x2) - rad, min(y1, y2) - rad, max(x1, x2) + rad, max(y1, y2) + rad)
    if not sp:
        return
    i0, i1, j0, j1 = sp
    py = win.y0 + np.arange(i0, i1 + 1)[:, None] * win.pitch
    px = win.x0 + np.arange(j0, j1 + 1)[None, :] * win.pitch
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else np.clip(((px - x1) * dx + (py - y1) * dy) / L2, 0.0, 1.0)
    mask[i0:i1 + 1, j0:j1 + 1] |= (px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2 <= rad * rad


def obstacle_masks(snap: dict, win: Window, layers: list[int], net: int):
    """(copper obstacles per layer, edge obstacles on all layers, own-net pad area) for routing `net`."""
    L = len(layers)
    cu = np.zeros((L, win.h, win.w), bool)
    allm = np.zeros((win.h, win.w), bool)
    own = np.zeros((win.h, win.w), bool)
    li = {l: k for k, l in enumerate(layers)}
    half = win.pitch / 2
    for p in snap["pads"]:
        if p.net_code == net and p.net_code != 0:
            _rect(own, win, p.x_mm, p.y_mm, p.width_mm / 2 + half, p.height_mm / 2 + half)
            continue
        # shortcut: non-cardinal pad rotations are treated as axis-aligned (binding bakes 90/270 only)
        targets = range(L) if p.layer not in li else [li[p.layer]]
        for k in targets:
            if p.shape in ("circle",):
                _disc(cu[k], win, p.x_mm, p.y_mm, p.width_mm / 2 + half)
            else:
                _rect(cu[k], win, p.x_mm, p.y_mm, p.width_mm / 2 + half, p.height_mm / 2 + half)
    for t in snap["tracks"]:
        if t.net_code != net and t.layer in li:
            _segment(cu[li[t.layer]], win, t.x1_mm, t.y1_mm, t.x2_mm, t.y2_mm, max(t.width_mm / 2 + half, half))
    for v in snap["vias"]:
        if v.net_code != net:
            for k in range(L):
                _disc(cu[k], win, v.x_mm, v.y_mm, v.diameter_mm / 2 + half)
    for e in snap["edges"]:
        _segment(allm, win, e.x1_mm, e.y1_mm, e.x2_mm, e.y2_mm, max(max(e.width_mm, 0) / 2 + half, half))
    return cu, allm, own


def legal_cells(cu, allm, win, need_mm: float, edge_need_mm: float, via_need_mm: float):
    dist_cu = np.stack([distance_transform_edt(~m) for m in cu]) * win.pitch
    dist_edge = distance_transform_edt(~allm) * win.pitch
    track_ok = (dist_cu >= need_mm) & (dist_edge >= edge_need_mm)[None]
    via_ok = (dist_cu.min(axis=0) >= via_need_mm) & (dist_edge >= edge_need_mm)
    return track_ok, via_ok


def astar(track_ok, via_ok, start, goal, via_cost: int, corridor_pen=None, max_nodes: int = 2_000_000):
    """start/goal: (layer_idx, i, j) or (None, i, j) for any layer. Returns list of (k, i, j) or None."""
    L, H, W = track_ok.shape
    starts = [(k, start[1], start[2]) for k in (range(L) if start[0] is None else [start[0]])]
    goals = {(k, goal[1], goal[2]) for k in (range(L) if goal[0] is None else [goal[0]])}
    gi, gj = goal[1], goal[2]
    min_via = 0 if goal[0] is None else via_cost

    def h(k, i, j):
        di, dj = abs(i - gi), abs(j - gj)
        return ORTHO * (max(di, dj) - min(di, dj)) + DIAG * min(di, dj) + (min_via if k != goal[0] else 0)

    g = {}
    prev = {}
    pq = []
    for s in starts:
        g[s] = 0
        heapq.heappush(pq, (h(*s), 0, s))
    moves = [(0, 1, ORTHO), (0, -1, ORTHO), (1, 0, ORTHO), (-1, 0, ORTHO),
             (1, 1, DIAG), (1, -1, DIAG), (-1, 1, DIAG), (-1, -1, DIAG)]
    expanded = 0
    while pq:
        f, d, u = heapq.heappop(pq)
        if d > g.get(u, 1 << 62):
            continue
        if u in goals:
            path = [u]
            while path[-1] in prev:
                path.append(prev[path[-1]])
            return path[::-1]
        expanded += 1
        if expanded > max_nodes:
            return None
        k, i, j = u
        for di, dj, c in moves:
            ni, nj = i + di, j + dj
            if not (0 <= ni < H and 0 <= nj < W):
                continue
            # endpoints may sit inside clearance (their own pad); everything else must be legal
            if not (track_ok[k, ni, nj] or (k, ni, nj) in goals):
                continue
            if di and dj and not ((track_ok[k, i, nj] or (k, i, nj) in goals) and (track_ok[k, ni, j] or (k, ni, j) in goals)):
                continue
            step = c + (0 if corridor_pen is None else int(corridor_pen[ni, nj]))
            v = (k, ni, nj)
            nd = d + step
            if nd < g.get(v, 1 << 62):
                g[v], prev[v] = nd, u
                heapq.heappush(pq, (nd + h(*v), nd, v))
        if via_ok[i, j]:
            for nk in (k - 1, k + 1):
                if 0 <= nk < L and track_ok[nk, i, j]:
                    v = (nk, i, j)
                    nd = d + via_cost
                    if nd < g.get(v, 1 << 62):
                        g[v], prev[v] = nd, u
                        heapq.heappush(pq, (nd + h(*v), nd, v))
    return None


def turning_points(path):
    """Keep layer changes and direction changes."""
    if len(path) <= 2:
        return list(path)
    out = [path[0]]
    for a, b, c in zip(path, path[1:], path[2:]):
        if b[0] != a[0] or c[0] != b[0]:
            if out[-1] != b:
                out.append(b)
            continue
        if (b[1] - a[1], b[2] - a[2]) != (c[1] - b[1], c[2] - b[2]):
            out.append(b)
    out.append(path[-1])
    return out


def plan_waypoints(snap: dict, layers: list[int], net: int, a, b, la, lb, width: float, clearance: float,
                   via_dia: float, corridor, pad_mm: float = 3.0, pitch: float = 0.1, via_cost_cells: int = 50,
                   corridor_k: int = 100, max_cells: int = 600_000) -> list[tuple[float, float, int]] | None:
    """a, b: (x, y); la/lb: layer id or None (any). Returns [(x, y, layer_id), ...] incl. both endpoints."""
    x0, y0, x1, y1 = corridor
    x0, y0, x1, y1 = x0 - pad_mm, y0 - pad_mm, x1 + pad_mm, y1 + pad_mm
    while ((x1 - x0) / pitch) * ((y1 - y0) / pitch) > max_cells:
        pitch *= 1.5
    win = Window(x0, y0, x1, y1, pitch)
    cu, allm, own = obstacle_masks(snap, win, layers, net)
    edge_need = snap.get("edge_clearance", clearance) + width / 2
    track_ok, via_ok = legal_cells(cu, allm, win, clearance + width / 2, edge_need, clearance + via_dia / 2)
    # Obstacles outside the window are not drawn, so cells within the clearance radius of the window edge may
    # look legal when they are not: keep the search off that rim (the endpoints are re-allowed by astar()).
    m = int(math.ceil((clearance + max(width, via_dia) / 2) / pitch)) + 1
    for arr in (track_ok, via_ok):
        arr[..., :m, :] = False
        arr[..., -m:, :] = False
        arr[..., :, :m] = False
        arr[..., :, -m:] = False
    via_ok &= distance_transform_edt(~own) * pitch >= via_dia / 2  # no via-in-pad on our own pads
    cx0, cy0, cx1, cy1 = corridor
    ii, jj = np.mgrid[0:win.h, 0:win.w]
    px, py = win.x0 + jj * pitch, win.y0 + ii * pitch
    outside = np.hypot(np.maximum(0, np.maximum(cx0 - px, px - cx1)), np.maximum(0, np.maximum(cy0 - py, py - cy1)))
    pen = (outside / pitch * corridor_k).astype(np.int64)
    li = {l: k for k, l in enumerate(layers)}
    s = (li.get(la), *win.cell(*a))
    g = (li.get(lb), *win.cell(*b))
    path = astar(track_ok, via_ok, s, g, via_cost_cells * ORTHO, pen)
    if path is None:
        return None
    pts = turning_points(path)
    out = [(*win.xy(i, j), layers[k]) for k, i, j in pts]
    out[0] = (a[0], a[1], out[0][2])
    out[-1] = (b[0], b[1], out[-1][2])
    return out
