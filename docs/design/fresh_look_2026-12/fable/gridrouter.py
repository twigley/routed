"""Small grid router used by the experiments. CPU only, numba, single thread.

Model: W x H cells, L layers. Node id = l*W*H + y*W + x. Capacity 1 per node.
Moves: 4 neighbours in a layer (cost = node cost), layer change at the same x,y
(cost = via_cost + node cost). A net may not enter a node owned by another net
(owner >= 0) or a blocked node (owner == -2).
"""
import heapq
import numpy as np
from numba import njit


@njit(cache=True)
def astar(src, dst, W, H, L, base, occ, selfshare, owner, net, pf, via_cost,
          g, par, opened, closed, stamp, out):
    """A* from src to dst. Node cost = base[v] * (1 + pf * max(0, occ[v]-selfshare[v])).
    Returns path length (number of nodes) written to out, or 0 when no path."""
    WH = W * H
    dx_ = dst % W
    dy_ = (dst % WH) // W
    dl = dst // WH
    heap = [(0.0, src)]
    g[src] = 0.0
    opened[src] = stamp
    par[src] = -1
    found = False
    while len(heap) > 0:
        f, u = heapq.heappop(heap)
        if closed[u] == stamp:
            continue
        closed[u] = stamp
        if u == dst:
            found = True
            break
        gu = g[u]
        ux = u % W
        uy = (u % WH) // W
        ul = u // WH
        for k in range(6):
            vx = ux
            vy = uy
            vl = ul
            extra = 0.0
            if k == 0:
                vx = ux + 1
            elif k == 1:
                vx = ux - 1
            elif k == 2:
                vy = uy + 1
            elif k == 3:
                vy = uy - 1
            elif k == 4:
                vl = ul + 1
                extra = via_cost
            else:
                vl = ul - 1
                extra = via_cost
            if vx < 0 or vx >= W or vy < 0 or vy >= H or vl < 0 or vl >= L:
                continue
            v = vl * WH + vy * W + vx
            if closed[v] == stamp:
                continue
            ow = owner[v]
            if ow != -1 and ow != net:
                continue
            o = occ[v] - selfshare[v]
            if o < 0.0:
                o = 0.0
            ng = gu + base[v] * (1.0 + pf * o) + extra
            if opened[v] != stamp or ng < g[v] - 1e-12:
                g[v] = ng
                opened[v] = stamp
                par[v] = u
                hh = abs(vx - dx_) + abs(vy - dy_)
                if vl != dl:
                    hh += via_cost
                heapq.heappush(heap, (ng + hh, v))
    if not found:
        return 0
    n = 0
    u = dst
    while u != -1:
        out[n] = u
        n += 1
        u = par[u]
    return n


class Grid:
    def __init__(self, W, H, L, via_cost=3.0):
        self.W, self.H, self.L = W, H, L
        self.N = W * H * L
        self.via_cost = via_cost
        self.owner = np.full(self.N, -1, np.int64)
        self.g = np.zeros(self.N)
        self.par = np.zeros(self.N, np.int64)
        self.opened = np.zeros(self.N, np.int64)
        self.closed = np.zeros(self.N, np.int64)
        self.stamp = 0
        self.out = np.zeros(self.N, np.int64)

    def node(self, x, y, l=0):
        return l * self.W * self.H + y * self.W + x

    def route(self, src, dst, net, base, occ, selfshare, pf):
        self.stamp += 1
        n = astar(src, dst, self.W, self.H, self.L, base, occ, selfshare, self.owner,
                  net, pf, self.via_cost, self.g, self.par, self.opened, self.closed,
                  self.stamp, self.out)
        return self.out[:n].copy()

    def path_cost(self, path):
        """Wire length in steps and via count of a path."""
        if len(path) == 0:
            return 0, 0
        WH = self.W * self.H
        lay = path // WH
        vias = int(np.sum(lay[1:] != lay[:-1]))
        return len(path) - 1 - vias, vias


def pathfinder(grid, nets, max_sweeps=60, pf0=0.5, pf_mult=1.6, hf=0.4, order=None,
               only_conflicted=True):
    """Standard sequential negotiated congestion (Gauss-Seidel).
    nets: list of (src, dst). Returns dict with paths, success, sweeps, routes."""
    N = grid.N
    n = len(nets)
    occ = np.zeros(N)
    hist = np.zeros(N)
    zero = np.zeros(N)
    paths = [None] * n
    pf = pf0
    routes = 0
    order = list(range(n)) if order is None else list(order)
    sweeps = 0
    overuse_trace = []
    for it in range(max_sweeps):
        sweeps += 1
        base = 1.0 + hist
        for i in order:
            p = paths[i]
            if p is not None:
                if only_conflicted and it > 0 and not np.any(occ[p] > 1.0):
                    continue
                occ[p] -= 1.0
            newp = grid.route(nets[i][0], nets[i][1], i, base, occ, zero, pf)
            routes += 1
            if len(newp) == 0:
                return dict(paths=paths, success=False, sweeps=sweeps, routes=routes,
                            overuse=-1, trace=overuse_trace, nopath=True)
            paths[i] = newp
            occ[newp] += 1.0
        over = occ > 1.0
        nover = int(over.sum())
        overuse_trace.append(nover)
        if nover == 0:
            return dict(paths=paths, success=True, sweeps=sweeps, routes=routes,
                        overuse=0, trace=overuse_trace)
        hist[over] += hf * (occ[over] - 1.0)
        pf *= pf_mult
    return dict(paths=paths, success=False, sweeps=sweeps, routes=routes,
                overuse=nover, trace=overuse_trace)


def total_cost(grid, paths):
    wl = 0
    vias = 0
    for p in paths:
        a, b = grid.path_cost(p)
        wl += a
        vias += b
    return wl, vias
