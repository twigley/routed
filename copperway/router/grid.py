"""Rasterised board and batched GPU search for copperway's own router.

Cells hold, per copper layer, which net may put a track centre there: FREE, one net, or BLOCKED. A cell is
taken by a pad's net when its centre is closer than clearance + track/2 (+ a small margin, see Grid) to that
pad; cells two nets claim, other-net holes, keep-outs and the board edge band are BLOCKED. Inner-plane layers stay
routable (designers run signals through them; the pour flows around) at a higher cost (layer_cost).
Through vias get the same map with via radius, combined over all layers; narrow (neck-down) tracks another
map with the rules' neck width, used where the full width does not fit.

search(): many connections at once, each in its own window, padded into one tensor (B, L, H, W). Distances
relax over 8 neighbours (no corner cutting) and through vias until nothing changes (Bellman-Ford, updated in
place); paths are traced back for the whole batch in lockstep.
"""
from __future__ import annotations

import math
import os
import re
import time
from dataclasses import replace

import numpy as np
import torch
import torch.nn.functional as F
from matplotlib.path import Path as MplPath
from scipy import ndimage

from ..device import graphs_default
from . import core as _core
from . import cpu_scan, sweep
from .board import Board, Pad, pads_touching
from .board import planes as bmod_planes

FREE, BLOCKED = -1, -2
STATS = {"relax_iters": 0, "batches": 0, "cells": 0}  # search() totals, for profiling
INF = float("inf")
VIA_PAD_GAP = 0.1  # mm of ring-to-SMD-pad-edge our vias keep: with no mask dam, solder runs down the hole
OUTER_POUR_COST = 1.5  # a track cell on the one outer layer with a large ground pour
GROUND = re.compile(r"GND|VSS", re.I)
PLANE_COST = 2.0  # a track cell on an inner-plane layer costs this much (corpus: pico-ice runs 1/3 of its tracks on one)
SQ2 = math.sqrt(2.0)
GRAPHS = graphs_default()  # replay each search's rounds as a CUDA graph (off on AMD; COPPERWAY_GRAPHS=1 / 0)
DEADLINE: float | None = None  # time.monotonic() after which a search stops relaxing (Router.run sets it from its budget)
_POOL = None
TIE = 0.0  # relative: predecessors this close to the best count as equal in the backtrace and the previous direction
# wins (straight runs); off while negotiating (it packs routes into the same channels), on in route._straighten
DIRS = [(0, 1, 1.0), (0, -1, 1.0), (1, 0, 1.0), (-1, 0, 1.0), (1, 1, SQ2), (1, -1, SQ2), (-1, 1, SQ2), (-1, -1, SQ2)]


def _disk_np(r: float) -> np.ndarray:
    n = int(math.ceil(r))
    y, x = np.mgrid[-n:n + 1, -n:n + 1]
    return x * x + y * y <= r * r


def _claim(owner: np.ndarray, sl, mask: np.ndarray, k: int) -> None:
    o = owner[sl]
    if k == BLOCKED:
        o[mask] = BLOCKED
        return
    clash = mask & (o != FREE) & (o != k)
    o[mask & (o == FREE)] = k
    o[clash] = BLOCKED


def widen(cells: torch.Tensor, e: int) -> torch.Tensor:
    """bool (..., h, w): the cells within e cells of `cells` on both axes. The same cells as max_pool2d with a kernel of
    2 e + 1, which takes seconds for a whole board on the CPU."""
    for d in (-2, -1):
        n, r = cells.shape[d], 0  # r: how far it reaches so far; a step of at most r + 1 leaves no gap
        while r < min(e, n - 1):
            a, old = min(r + 1, e - r), cells
            if a < n:
                cells = old.clone()
                cells.narrow(d, a, n - a).logical_or_(old.narrow(d, 0, n - a))
                cells.narrow(d, 0, n - a).logical_or_(old.narrow(d, a, n - a))
            r += a
    return cells


def shape_net(board: Board, n: int) -> str | None:
    """The net whose tracks may cross the drawn copper shape n of the board and run beside it: the one net of a shape
    drawn on the board, or of a net tie. None: no net may. KiCad gives other copper of a footprint no net, and a net tie
    can join several nets. A shape that covers a pad of another net has no clear net. The DRC results are in
    docs/design/OPEN_REASONS.md."""
    layer, poly, _, nets = board.copper_shapes[n]
    if len(nets) != 1 or len(poly) < 3 or n in board.closed_shapes:
        return None
    on = [(p.x, p.y) for p in board.pads if layer in p.layers and p.net != nets[0]]
    return None if on and MplPath(poly).contains_points(on).any() else nets[0]


def _combine(owner: np.ndarray) -> np.ndarray:
    """Per-layer owners -> one owner for a through via (all layers must agree)."""
    blocked = (owner == BLOCKED).any(0)
    nets = np.where(owner >= 0, owner, np.iinfo(np.int32).max)
    lo, hi = nets.min(0), np.where(owner >= 0, owner, -1).max(0)
    out = np.where(hi < 0, FREE, np.where(lo == hi, lo, BLOCKED)).astype(np.int32)
    out[blocked] = BLOCKED
    return out


def _prim_sdf(x, y, kind, q, width):
    """Signed distance from points (x, y) to one custom-pad shape (see board.Pad.prims)."""
    if kind == "disk":
        return np.hypot(x - q[0], y - q[1]) - q[2] - width / 2
    pts = np.asarray(q, float)
    segs = np.stack([pts, np.roll(pts, -1, 0)], 1) if kind == "poly" else np.stack([pts[:-1], pts[1:]], 1)
    d = np.full(x.shape, np.inf)
    for (ax, ay), (bx, by) in segs:
        vx, vy = bx - ax, by - ay
        t = np.clip(((x - ax) * vx + (y - ay) * vy) / max(vx * vx + vy * vy, 1e-18), 0, 1)
        d = np.minimum(d, np.hypot(x - ax - t * vx, y - ay - t * vy))
    if kind == "poly":
        inside = MplPath(pts).contains_points(np.stack([x.ravel(), y.ravel()], 1)).reshape(x.shape)
        d = np.where(inside, -d, d)
    return d - width / 2


def inside_polygon(poly, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Which points of the grid xs x ys (rising) lie inside the polygon: (len(ys), len(xs)) mask. The same as matplotlib's
    contains_points, but row by row: each edge that crosses a row turns over the cells left of the crossing. The time does
    not grow with cells x corners (bm-badge: 250 s for its drawn artwork)."""
    P = np.asarray(poly, float)[:, :2]
    a, b = P, np.roll(P, -1, 0)
    i0 = np.searchsorted(ys, np.minimum(a[:, 1], b[:, 1]), side="right")  # the rows with min < y <= max
    i1 = np.searchsorted(ys, np.maximum(a[:, 1], b[:, 1]), side="right")
    n = i1 - i0
    e = np.repeat(np.arange(len(P)), n)
    row = np.arange(len(e)) - np.repeat(np.cumsum(n) - n, n) + i0[e]
    (x0, y0), (x1, y1), y = a[e].T, b[e].T, ys[row]
    up, lhs, d = y1 >= y, (y1 - y) * (x0 - x1), y0 - y1
    left = lambda c: (lhs >= (x1 - xs[c]) * d) == up  # noqa: E731  (matplotlib's own test, so also a point on an edge agrees)
    c = np.searchsorted(xs, x1 + (y - y1) * (x0 - x1) / d)  # how many cells are left of the crossing, but for rounding
    for _ in range(2):
        c = np.where((c > 0) & ~left(np.maximum(c - 1, 0)), c - 1, c)
        c = np.where((c < len(xs)) & left(np.minimum(c, len(xs) - 1)), c + 1, c)
    w = len(xs) + 1
    turn = np.bincount(row * w + c, minlength=len(ys) * w).reshape(len(ys), w)  # (c = 0: turns over nothing)
    return (np.cumsum(turn[:, ::-1], axis=1)[:, ::-1][:, 1:] & 1).astype(bool)


def pad_dist(p: Pad, px, py):
    """Signed distance from points (px, py) to the pad's copper (rounded rectangle, or a custom pad's shapes)."""
    a = math.radians(p.angle)
    c, s = math.cos(a), math.sin(a)
    dx, dy = px - p.x, py - p.y
    lx, ly = c * dx - s * dy, s * dx + c * dy  # inverse of placer.local_to_board's rotation
    if p.prims:  # custom pad: union of its shapes
        return np.min([_prim_sdf(lx, ly, *q) for q in p.prims], axis=0)
    rr = min(p.rr, p.w / 2, p.h / 2)
    qx, qy = np.abs(lx) - (p.w / 2 - rr), np.abs(ly) - (p.h / 2 - rr)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rr


def exposed_pads(pads: list[Pad]) -> set[int]:
    """id() of the SMD pads taken as exposed thermal pads: large (short side >= 1.5 mm, 6+ pads) and either central
    (inside the box of the footprint's other pads: connector shield / mount pads and module castellations are not) or
    larger than all other pads together (a power package's tab, which sits off to one side)."""
    fps: dict[int, list[Pad]] = {}
    for p in pads:
        fps.setdefault(p.fp, []).append(p)
    out = set()
    on = lambda p, q: pad_dist(p, np.float64(q.x), np.float64(q.y)) <= 0  # noqa: E731  (q's centre lies on p)
    for ps in fps.values():
        big = []
        for p in ps:
            if p.drill or min(p.w, p.h) < 1.5 or len(ps) < 6:
                continue
            o = [q for q in ps if q.layers and not on(p, q)]
            central = bool(o) and (min(q.x for q in o) < p.x - 0.05 and p.x + 0.05 < max(q.x for q in o)
                                   and min(q.y for q in o) < p.y - 0.05 and p.y + 0.05 < max(q.y for q in o))
            if central or p.w * p.h > sum(q.w * q.h for q in o):
                big.append(p)
        out.update(id(p) for p in ps if any(on(e, p) for e in big))  # a tab drawn in parts: the parts too
    return out


def _poly_area(q) -> float:
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]))) / 2


def _box_area(b: Board) -> float:
    xs = [e[i] for e in b.edges for i in (0, 2)] or [p.x for p in b.pads]
    ys = [e[i] for e in b.edges for i in (1, 3)] or [p.y for p in b.pads]
    return max((max(xs) - min(xs)) * (max(ys) - min(ys)), 1e-9)


def far_mm(far: tuple, kind: str = "track") -> dict[str, float]:
    """Rules.far as {net: mm} for tracks and vias, or for a "pad" through the board or an "smd" pad of the net."""
    out: dict[str, float] = {}
    for names, mm, pads, smd in far:
        if kind == "track" or pads and (smd or kind == "pad"):
            out.update({n: max(mm, out.get(n, 0.0)) for n in names})
    return out


def margin(pitch: float, R: float) -> float:
    """A segment between two legal cell centres (no corner cutting) comes at most pitch^2 / (8 R) closer to an
    obstacle than its ends; cell legality uses exact distances, so that bound + 0.01 mm is the margin."""
    return 0.01 + pitch * pitch / (4 * max(R, pitch))


class Grid:
    def __init__(self, board: Board, pitch: float, device: str = "cpu"):
        self.board, self.pitch, self.device = board, pitch, device
        r = board.rules
        xs = [p.x for p in board.pads] + [e[i] for e in board.edges for i in (0, 2)]
        ys = [p.y for p in board.pads] + [e[i] for e in board.edges for i in (1, 3)]
        self.x0, self.y0 = min(xs) - 1.0, min(ys) - 1.0
        self.W = int(math.ceil((max(xs) + 1.0 - self.x0) / pitch)) + 1
        self.H = int(math.ceil((max(ys) + 1.0 - self.y0) / pitch)) + 1
        self.L = len(board.copper)
        self.net_id = {n: k for k, n in enumerate(board.nets)}
        L, H, W = self.L, self.H, self.W
        # one raster set per netclass clearance in use: a track of class c keeps max(c, the pad's class) from a pad,
        # or the pad's own clearance if it has one (as KiCad: Rules.own)
        # (a rule can raise a net's clearance to tracks and vias but not to pads: a class is the pair)
        key = lambda n: (r.clr(n), r.clr_pad(n), *r.via(n), r.clr_smd(n), r.far(n), r.firm(n))  # noqa: E731
        keys = sorted({key(n) for n in board.nets}) or [(r.clearance, r.clearance, r.via_d, r.via_drill, r.clearance, (), r.firm(""))]
        self.keys, self.classes = keys, [k[0] for k in keys]  # the track / via clearance of each
        self.vias = [(k[2], k[3]) for k in keys]  # its via (diameter, drill)
        self.far = [far_mm(k[5]) for k in keys]  # the nets that it keeps farther from (Rules.apart)
        self.net_cls = np.array([keys.index(key(n)) for n in board.nets], np.int64)
        planes = bmod_planes(board)
        built = [self._raster(*k) for k in keys]
        self.__dict__.pop("_near_masks", None)  # (only the rasters ask for them)
        self.layer_cost = torch.ones(L, device=device)  # per-layer cost factor: plane layers cost more
        for polys in planes.values():
            for layer, _, _ in polys:
                self.layer_cost[board.copper.index(layer)] = PLANE_COST
        # an outer layer that carries a large ground pour (2-layer boards: the return path of the other side's
        # signals) costs a little more for signals, so they keep it whole where the other side has room; when both
        # outer layers carry one, neither is preferred
        area = _box_area(board)
        poured = [l for l in (0, L - 1) if L > 1 and any(
            board.copper[l] in lays and GROUND.search(net or "") and _poly_area(poly) >= 0.4 * area
            for net, lays, poly, _ in board.zones)]
        if len(poured) == 1:
            self.layer_cost[poured[0]] = torch.maximum(self.layer_cost[poured[0]], torch.tensor(OUTER_POUR_COST, device=device))
        self.plane_mask: dict[int, torch.Tensor] = {}  # vias of a plane's net land inside its outline
        self.plane_layers: dict[int, dict[int, np.ndarray]] = {}  # net -> {layer: its pour outline}
        for net, polys in planes.items():
            pm = np.zeros((H, W), bool)
            for layer, poly, cuts in polys:
                lm = np.zeros((H, W), bool)
                sl, m = self._poly(poly)
                if sl is not None:
                    lm[sl] = m
                for q in cuts + [o for lays, o in board.no_pour if layer in lays]:  # no fill there
                    sl, m = self._poly(q)
                    if sl is not None:
                        lm[sl] &= ~m
                pm |= lm
                if net in self.net_id:
                    self.plane_layers.setdefault(self.net_id[net], {})[board.copper.index(layer)] = lm
            if net in self.net_id:
                self.plane_mask[self.net_id[net]] = torch.as_tensor(pm, device=device)
        self.pad_cells: list[np.ndarray] = []  # per pad: (n, 3) array of (layer, i, j) inside the pad, legal for its net
        self.inside_pad = inside_pad = []
        for p in board.pads:
            sl, d = self._sdf(p, 0.0)
            inside_pad.append((sl, d, [board.copper.index(l) for l in p.layers], self.net_id.get(p.net, BLOCKED)))
        forced = []  # pads with no legal cell of their own (zero-slack fine pitch): exact escapes below
        for q, ((sl, d, li, k), p) in enumerate(zip(inside_pad, board.pads)):
            cells = []
            on = built[self.net_cls[k]][1] if k >= 0 else None
            if sl is not None and k >= 0:
                # end cells at least half a track inside the pad (else the track's round end pokes out of it into
                # a neighbour's clearance); small pads: their deepest cells
                deep = min(-r.neck / 2, float(d.min()) + pitch) if d.size else 0.0
                for inside in (deep, 0.0):  # deep cells, else any legal cell on the pad (sethernet: a pad half under a
                    ii, jj = np.nonzero(d <= inside)  # keep-out, whose centre is too near it for a track to start)
                    ii, jj = ii + sl[0].start, jj + sl[1].start
                    for l in li:
                        ok = on[l, ii, jj] == k
                        if board.copper[l] in p.ringless:  # no copper there before a track reaches the hole
                            ok &= self._in_hole(p, ii, jj)
                        cells.append(np.stack([np.full(ok.sum(), l), ii[ok], jj[ok]], 1))
                    if sum(len(c) for c in cells):
                        break
            cells = np.concatenate(cells) if cells else np.zeros((0, 3), np.int64)
            if not len(cells) and k >= 0:  # no legal cell centre inside a tiny pad: its centre cell, opened for its net
                i, j = self.cell(p.x, p.y)
                if 0 <= i < H and 0 <= j < W:
                    for l in li:
                        on[l, i, j] = k
                    cells = np.array([[l, i, j] for l in li], np.int64)
                    forced.append(q)
            self.pad_cells.append(cells)
        from .escape import plan  # (it imports this module)
        self.escapes = plan(self, built, forced)  # pad -> (layer, points, width); its connections start at the end
        tht = np.full((H, W), FREE, np.int32)  # inside a plated through-hole pad: free layer change for its net
        for (sl, d, li, k), p in zip(inside_pad, board.pads):
            if sl is not None and k >= 0 and p.drill and len(li) == L:
                ii, jj = np.nonzero(d <= 0)
                ii, jj = ii + sl[0].start, jj + sl[1].start
                on_pad = self._in_hole(p, ii, jj) if p.ringless else slice(None)
                tht[ii[on_pad], jj[on_pad]] = k
        # the design's own via in a pad joins the layers too (the pads of a plane net reach the plane through it: Router). It stays
        # on the board: route.stitching_that_fits keeps it, and route.loose_kept_vias only takes out one that joins nothing
        neck = board.rules.neck
        for x, y, size, _drill, net, in_pad in board.kept_vias:
            k = self.net_id.get(net)
            if in_pad and k is not None and k not in self.plane_mask:
                R = min(max(size / 2 - neck / 2, 0.75 * pitch), size / 2)  # a track end there lies on the via's copper
                sl, px, py = self._window(x - R, y - R, x + R, y + R)
                if sl is not None:
                    here = np.hypot(px - x, py - y) <= R
                    tht[sl][here & (tht[sl] == FREE)] = k
        self.tht = torch.as_tensor(tht.astype(np.int16 if len(board.nets) < 32000 else np.int32), device=device)
        # (classes, L, H, W) / (classes, H, W)
        small = np.int16 if len(board.nets) < 32000 else np.int32  # (net ids, FREE, BLOCKED: half the memory)
        self.owner_t = torch.as_tensor(np.stack([b[0] for b in built]).astype(small), device=device)
        self.owner_n = torch.as_tensor(np.stack([b[1] for b in built]).astype(small), device=device)
        # where a via may go, strictest first: VIA_PAD_GAP clear of SMD pads; hole beside the pad (the ring may overlap);
        # anywhere, in a pad too. A connection moves down only when it has no other way (route.py "via_level")
        self.owner_vs = [torch.as_tensor(np.stack([_combine(b[i]) for b in built]).astype(small), device=device) for i in (2, 3, 4)]
        self.owner_v = self.owner_vs[0]

    def _raster(self, cl: float, cp: float, vd: float, vh: float, cs: float | None = None, far: tuple = (),
                firm: tuple = (0.0, ())):
        """(track, narrow track, via) owner maps for routing nets of clearance cl (cp to pads, cs to SMD pads: cp if
        None). far: the nets that they keep a larger clearance from (Rules.far). firm: Rules.firm."""
        cs = cp if cs is None else cs
        far_t, far_p, far_s = (far_mm(far, kind).get for kind in ("track", "pad", "smd"))
        board, r, pitch = self.board, self.board.rules, self.pitch
        L, H, W = self.L, self.H, self.W
        ot = np.full((L, H, W), FREE, np.int32)
        on = np.full((L, H, W), FREE, np.int32)  # narrow tracks
        ov = np.full((L, H, W), FREE, np.int32)
        marg = lambda R: margin(pitch, R)  # noqa: E731
        half = marg(cl + r.track / 2)
        for p in board.pads:
            k = self.net_id.get(p.net, BLOCKED)
            li = [board.copper.index(l) for l in p.layers]
            c = max(cp, r.clr_pad(p.net)) if p.drill else max(cs, r.clr_smd(p.net))
            c = max(c, (far_p if p.drill else far_s)(p.net, 0.0) if p.layers else 0.0)  # (a bare hole is no copper)
            cv, c = max(c, r.pad_pair(p, "via")), max(c, r.pad_pair(p, "track"))  # custom rules by item type
            wide = half
            if own := r.own(p, firm):  # a pad's or footprint's own clearance replaces all of these (mounting holes: often 1-2 mm)
                cv = c = own
                wide = max(half, marg(c + r.track / 2))  # (nearer than cl: a little more margin)
            Rv = max(cv + vd / 2, r.hole_clearance + vh / 2) + half  # copper clearance or hole clearance
            Rt, Rn = c + r.track / 2 + wide, c + r.neck / 2 + marg(c + r.neck / 2)
            for R, owner in ((Rt, ot), (Rv, ov), (Rn, on)):
                sl, d = self._sdf(p, R)
                if sl is None:
                    continue
                for l in li:
                    _claim(owner[l], sl, d < R, k)
            if p.drill:  # holes: hole-to-hole for vias (any net), and hole clearance for tracks if no copper (NPTH)
                hc = max(r.hole_clearance, p.clearance, 0 if p.npth else r.pth_clearance)
                hv = p.drill / 2 + max(r.hole_to_hole + vh / 2, hc + vd / 2 if p.npth else 0) + half
                self._hole_all(ov, p, hv - p.drill / 2)
                # every layer, for other nets (a plated pad barely wider than its drill: copper clearance alone lets
                # a track nearer the hole than the hole clearance; cm5-minima's USB shield pins)
                keep = None if p.npth else k
                self._hole_all(ot, p, hc + r.track / 2 + half, None, keep)
                self._hole_all(on, p, hc + r.track / 2 + half, None, keep)
                if p.npth:
                    for o, R in ((ot, Rt), (on, Rt), (ov, Rv)):  # a local clearance counts from the pad's shape
                        sl, d = self._sdf(p, R)
                        if sl is not None:
                            for l in range(L):
                                o[l][sl][d < R] = BLOCKED
        self._edges(ot, ov, on, vd)
        for lays, no_t, no_v, poly in board.keepouts:  # no copper inside: centres kept half a width (+ margin) out
            for flag, R, maps in ((no_t, r.track / 2 + 0.01, (ot, on)), (no_v, vd / 2 + 0.01, (ov,))):
                sl, m = self._near(poly, R) if flag else (None, None)
                for l in (board.copper.index(x) for x in lays) if sl is not None else ():
                    for o in maps:
                        o[l][sl][m] = BLOCKED
        # copper drawn as graphics. Vias (holes) keep clear of it; tracks too, except the shape's own net (shape_net) and,
        # in the cells that their pads already hold, the nets that a net tie joins
        for n, (layer, poly, sw, nets) in enumerate(board.copper_shapes):
            l, own = board.copper.index(layer), [self.net_id[n] for n in nets if n in self.net_id]
            net = self.net_id.get(shape_net(board, n))
            c = max([cl, r.clearance, *(far_t(x, 0.0) for x in nets)])  # (KiCad gives a shape without a net Default's)
            # KiCad lets the nets of a net tie touch its copper. The map holds one net for each cell, so only a way out
            # of each pad opens (tobycm: an antenna drawn wider than its pads closed both)
            tie = pads_touching(poly, sw, [p for p in board.pads if p.net in nets and p.net in self.net_id and layer in p.layers]) \
                if (len(own) > 1 or own and board.chosen and len(nets) > 1) and n not in board.closed_shapes else []
            for o, w in ((ot, r.track), (on, r.neck)):
                R = c + w / 2 + sw / 2 + half
                sl, m = self._near(poly, R)
                for p in tie:
                    ps, d = self._sdf(p, R + 3 * pitch)
                    if ps is not None:
                        v = o[l][ps]
                        v[(d < R + 3 * pitch) & (v == FREE)] = self.net_id[p.net]
                if sl is not None and net is not None:
                    _claim(o[l], sl, m, net)
                elif sl is not None:
                    v = o[l][sl]
                    v[m & ~np.isin(v, own)] = BLOCKED
            sl, m = self._near(poly, max(c + vd / 2, r.hole_clearance + vh / 2) + sw / 2 + half)
            if sl is not None:
                ov[l][sl][m] = BLOCKED
        # solder-mask openings drawn as shapes: no track on that side inside them (+ w/2), no via (+ via/2)
        for side, poly, sw, nets in board.mask_openings:
            l = 0 if side == "F" else L - 1
            gap = sw / 2 + r.mask_exp + r.mask_web + 0.01  # stroke and expansion widen the opening; thin webs bridge
            own = [self.net_id[n] for n in nets or () if n in self.net_id]
            sl, m = self._near(poly, r.track / 2 + gap)
            for o in (ot, on) if sl is not None else ():  # a footprint's own opening: its pad's net may still reach it
                v = o[l][sl]
                if len(own) == 1 and not (board.chosen and len(nets) > 1):  # (a net left out has a pad there too)
                    v[m & (v == FREE)] = own[0]  # (the ring around it too)
                v[m & ~np.isin(v, own)] = BLOCKED
            sl, m = self._near(poly, vd / 2 + gap)
            if sl is not None:
                ov[:, sl[0], sl[1]][:, m] = BLOCKED
        for x, y, size, drill, net, in_pad in board.kept_vias:  # the design's thermal vias: copper and a hole
            if not in_pad:
                continue
            k, base = self.net_id.get(net, BLOCKED), max(cl, r.clr(net), far_t(net, 0.0))  # (the larger class: moteus-r5)
            # a small ring: the clearance to the hole reaches farther than the one to the copper (imu-array-sensor)
            c = max(max(base, r.pair("track", "via")) + size / 2, r.hole_clearance + drill / 2)
            cv = max(base, r.pair("via", "via"))
            for owner, R in ((ot, c + r.track / 2 + half), (on, c + r.neck / 2 + marg(c - size / 2 + r.neck / 2))):
                sl, px, py = self._window(x - R, y - R, x + R, y + R)
                if sl is not None:
                    for l in range(L):
                        _claim(owner[l], sl, np.hypot(px - x, py - y) < R, k)
            R = max(size / 2 + cv + vd / 2, drill / 2 + r.hole_to_hole + vh / 2,
                    drill / 2 + r.hole_clearance + vd / 2, size / 2 + r.hole_clearance + vh / 2) + half
            sl, px, py = self._window(x - R, y - R, x + R, y + R)  # no via of ours beside it, whatever the net
            if sl is not None:
                ov[:, sl[0], sl[1]][:, np.hypot(px - x, py - y) < R] = BLOCKED
        self._kept(ot, on, ov, cl, vd, vh, half, far_t)
        # no via drilled into an SMD pad, its own net's included (solder wicks down it): ov_near keeps just the hole out
        # of the pad, ov the whole ring VIA_PAD_GAP from it. Under exposed thermal pads vias may go (not straddling one)
        ov_any, ov_near = ov.copy(), ov.copy()
        thermal = exposed_pads(board.pads)
        near, under = np.zeros((L, H, W), bool), np.zeros((L, H, W), bool)
        gap = vd / 2 + VIA_PAD_GAP + 0.001  # (+ rounding of the written coordinates)
        for p in board.pads:
            if p.drill:
                continue
            sl, d = self._sdf(p, gap)
            for l in (board.copper.index(x) for x in p.layers) if sl is not None else ():
                if id(p) in thermal:
                    near[l][sl] |= (d > 0) & (d < gap)
                    under[l][sl] |= d <= 0
                else:
                    near[l][sl] |= d < gap
                    ov_near[l][sl][d <= vh / 2] = BLOCKED
        ov[near & ~under] = BLOCKED
        if r.via_hole_pad:  # a custom rule: a via's hole keeps this from every SMD pad, its own net's and exposed ones too
            R = vh / 2 + r.via_hole_pad + half
            for p in board.pads:
                sl, d = self._sdf(p, R) if not p.drill else (None, None)
                # (a pad of paste only counts for KiCad too; a through via is refused if one layer refuses it)
                for l in [board.copper.index(x) for x in p.layers] or [0] if sl is not None else ():
                    for o in (ov, ov_near, ov_any):
                        o[l][sl][d < R] = BLOCKED
        return ot, on, ov, ov_near, ov_any

    def _kept(self, ot, on, ov, cl: float, vd: float, vh: float, half: float, far_t=lambda net, none: none) -> None:
        """Kept copper (board.kept) as fixed copper of its net, like a pad: its net may come close, other nets keep
        the larger clearance of the two nets (and the hole clearance from a kept via's hole). No via of ours, of any
        net, comes nearer than hole-to-hole to a kept via's hole. A track of a net we do not route is no net's."""
        board, r, L = self.board, self.board.rules, self.L
        marg = lambda R: margin(self.pitch, R)  # noqa: E731
        for it in board.kept:
            if it.kind == "generated":
                continue
            k = self.net_id.get(it.net, BLOCKED)
            c = max(cl, r.clr(it.net), far_t(it.net, 0.0))
            li = [board.copper.index(x) for x in it.layers]
            w = it.width / 2  # a track's half width, a via's radius
            if it.kind == "track":
                ct, cv = max(c, r.pair("track", "track")), max(c, r.pair("track", "via"))
                rt = ct + w
                rv = max(cv + w + vd / 2, r.hole_clearance + vh / 2 + w)
            else:
                ct, cv = max(c, r.pair("track", "via")), max(c, r.pair("via", "via"))
                rt = max(ct + w, r.hole_clearance + it.drill / 2)
                rv = max(cv + w + vd / 2, r.hole_clearance + vh / 2 + w, r.hole_clearance + it.drill / 2 + vd / 2)
            for owner, R in ((ot, rt + r.track / 2 + half), (on, rt + r.neck / 2 + marg(rt + r.neck / 2)), (ov, rv + half)):
                sl, d = self._line(it.pts, R)
                if sl is not None:
                    for l in li:
                        _claim(owner[l], sl, d < R, k)
            if it.kind == "via":
                R = it.drill / 2 + r.hole_to_hole + vh / 2 + half
                sl, d = self._line(it.pts, R)
                if sl is not None:
                    ov[:, sl[0], sl[1]][:, d < R] = BLOCKED

    def _line(self, pts, R: float):
        """Distance from the cells within R of a polyline (one point: a disk) to it: (window slices, distances)."""
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        sl, px, py = self._window(min(xs) - R, min(ys) - R, max(xs) + R, max(ys) + R)
        if sl is None:
            return None, None
        if len(pts) == 1:
            return sl, np.hypot(px - xs[0], py - ys[0])
        d = np.full(np.broadcast_shapes(px.shape, py.shape), np.inf)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            vx, vy = bx - ax, by - ay
            t = np.clip(((px - ax) * vx + (py - ay) * vy) / max(vx * vx + vy * vy, 1e-18), 0, 1)
            d = np.minimum(d, np.hypot(px - ax - t * vx, py - ay - t * vy))
        return sl, d

    # --- rasterising helpers (numpy, once per board)
    def cell(self, x: float, y: float) -> tuple[int, int]:
        return int(round((y - self.y0) / self.pitch)), int(round((x - self.x0) / self.pitch))

    def xy(self, i: int, j: int) -> tuple[float, float]:
        return self.x0 + j * self.pitch, self.y0 + i * self.pitch

    def _window(self, x0, y0, x1, y1):
        i0, i1 = max(0, int((y0 - self.y0) / self.pitch)), min(self.H, int(math.ceil((y1 - self.y0) / self.pitch)) + 1)
        j0, j1 = max(0, int((x0 - self.x0) / self.pitch)), min(self.W, int(math.ceil((x1 - self.x0) / self.pitch)) + 1)
        if i0 >= i1 or j0 >= j1:
            return None, None, None
        py = self.y0 + np.arange(i0, i1)[:, None] * self.pitch
        px = self.x0 + np.arange(j0, j1)[None, :] * self.pitch
        return (slice(i0, i1), slice(j0, j1)), px, py

    def _sdf(self, p: Pad, R: float):
        """Signed distance to the pad's rounded rectangle over the cells within R of it."""
        ext = math.hypot(p.w, p.h) / 2 + R
        sl, px, py = self._window(p.x - ext, p.y - ext, p.x + ext, p.y + ext)
        if sl is None:
            return None, None
        return sl, pad_dist(p, px, py)

    def _in_hole(self, p: Pad, i, j) -> np.ndarray:
        """Which of the cells lie in the pad's hole (round, or a slot). A pad with "remove unused layers" gets its ring
        on such a layer only if a track reaches the hole: KiCad finds a track that ends on the missing ring open."""
        return self.hole_dist(p, self.x0 + j * self.pitch, self.y0 + i * self.pitch) <= 0

    @staticmethod
    def hole_dist(p: Pad, x, y):
        """Signed distance from points (x, y) to the wall of the pad's hole (round, or a slot)."""
        hw, hh = p.hole
        return pad_dist(replace(p, x=p.x + p.hole_off[0], y=p.y + p.hole_off[1], w=hw, h=hh, rr=min(hw, hh) / 2, prims=()), x, y)

    def _hole_all(self, owner, p: Pad, R, layers=None, keep=None):
        """Cells within R of the pad's drill (round, or a slot), on every layer (or the given ones), blocked; with
        `keep` (the pad's own net) claimed for it instead, like pad copper: its net may come close, others not."""
        hw, hh = p.hole
        sl, d = self._sdf(replace(p, x=p.x + p.hole_off[0], y=p.y + p.hole_off[1], w=hw, h=hh, rr=min(hw, hh) / 2, prims=()), R)
        if sl is not None:
            for l in range(owner.shape[0]) if layers is None else layers:
                if keep is None:
                    owner[l][sl][d < R] = BLOCKED
                else:
                    _claim(owner[l], sl, d < R, keep)

    def _near(self, poly, R: float):
        """Cells inside the polygon or within R (+ a cell) of it, over the polygon's own box: (window slices, mask).
        The same for every net class: kept (espion: 23 classes, most of the time to read the board)."""
        kept, key = self.__dict__.setdefault("_near_masks", {}), (tuple(map(tuple, poly)), R)
        if key not in kept:
            kept[key] = self._near_mask(poly, R)
        return kept[key]

    def _near_mask(self, poly, R: float):
        if len(poly) < 3:
            return None, None
        xs, ys = [q[0] for q in poly], [q[1] for q in poly]
        e = R + self.pitch
        sl, px, py = self._window(min(xs) - e, min(ys) - e, max(xs) + e, max(ys) + e)
        if sl is None:
            return None, None
        inside = inside_polygon(poly, px[0], py[:, 0])
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):  # the outline too (a line has no inside)
            t = np.linspace(0, 1, max(2, int(math.hypot(x1 - x0, y1 - y0) / (self.pitch / 2)) + 2))
            ii = np.rint((y0 + t * (y1 - y0) - self.y0) / self.pitch).astype(int) - sl[0].start
            jj = np.rint((x0 + t * (x1 - x0) - self.x0) / self.pitch).astype(int) - sl[1].start
            k = (ii >= 0) & (ii < inside.shape[0]) & (jj >= 0) & (jj < inside.shape[1])
            inside[ii[k], jj[k]] = True
        return sl, ndimage.binary_dilation(inside, structure=_disk_np(R / self.pitch + 1)) if inside.any() else inside

    def _poly(self, poly):
        if len(poly) < 3:  # (an outline drawn only with arcs we do not read, say)
            return None, None
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        sl, px, py = self._window(min(xs), min(ys), max(xs), max(ys))
        if sl is None:
            return None, None
        return sl, inside_polygon(poly, px[0], py[:, 0])

    def _edges(self, ot, ov, on, vd):
        """Outside the outline and the edge-clearance band are blocked. Inside = the regions holding pads."""
        if not self.board.edges:
            return
        masks = self.__dict__.setdefault("_edge_masks", {})  # the same for every class of one via size: once
        if vd not in masks:
            masks[vd] = self._edge_bands(vd)
        bt, bv = masks[vd]
        ot[:, bt] = BLOCKED
        on[:, bt] = BLOCKED
        ov[:, bv] = BLOCKED

    def _edge_bands(self, vd):
        H, W, p = self.H, self.W, self.pitch
        em = np.zeros((H, W), bool)
        for x1, y1, x2, y2 in self.board.edges:
            n = max(2, int(math.hypot(x2 - x1, y2 - y1) / (p / 2)) + 2)
            t = np.linspace(0, 1, n)
            ii = np.clip(np.round((y1 + t * (y2 - y1) - self.y0) / p).astype(int), 0, H - 1)
            jj = np.clip(np.round((x1 + t * (x2 - x1) - self.x0) / p).astype(int), 0, W - 1)
            em[ii, jj] = True
        lab, _ = ndimage.label(~em)
        keep = {lab[self.cell(q.x, q.y)] for q in self.board.pads if 0 <= self.cell(q.x, q.y)[0] < H and 0 <= self.cell(q.x, q.y)[1] < W}
        inside = np.isin(lab, [k for k in keep if k > 0])
        dist = ndimage.distance_transform_edt(~em) * p
        r = self.board.rules
        return ~inside | (dist < r.edge + r.track / 2 + p), ~inside | (dist < r.edge + vd / 2 + p)


def relax(D, step, CVb, max_iter: int, scan: bool = False, tgt=None) -> int:
    """Relax D (B, L, H, W) in place to the fixed point; returns the rounds used. scan: directional scans on
    CUDA (sweep.py, one round covers whole straight runs), else one cell per round over shifted tensors.
    tgt (B, T) flat target cells per job (padded by repeats): with scans, stop once every job's best target distance
    is finite and has not changed for two rounds (the rest of the window may still be settling; the traced path is
    valid, rarely not the best)."""
    B, L, Hb, Wb = D.shape
    pc = _core.load() if scan and D.is_cuda and os.environ.get("COPPERWAY_CORE", "1") != "0" else None
    if pc is not None:  # the whole loop in the Rust core: same rounds and stopping rule, no Python per round
        # shortcut: DEADLINE is not checked inside the Rust loop (CUDA, ms per search); add it there if a GPU
        # search is ever seen to overrun a budget
        cv = CVb.reshape(B, Hb, Wb).contiguous()
        C = step.contiguous()
        Ct, Dt = torch.empty_like(C), torch.empty_like(D)
        t = tgt.contiguous() if tgt is not None else torch.zeros((B, 1), dtype=torch.int64, device=D.device)
        prev = torch.full((B,), float("nan"), device=D.device)
        state = torch.zeros(5, dtype=torch.int32, device=D.device)  # [changed, held, stable, done, rounds]
        return pc.relax(D.data_ptr(), C.data_ptr(), Ct.data_ptr(), Dt.data_ptr(), cv.data_ptr(), t.data_ptr(), prev.data_ptr(),
                        state.data_ptr(), B, L, Hb, Wb, t.shape[1] if tgt is not None else 0, max_iter,
                        torch.cuda.current_stream().cuda_stream)
    S = cpu_scan if D.device.type == "cpu" else sweep  # (scan is only set when S.available(D))
    if scan:  # one host read per round: did any scan lower a distance, and have the targets held
        flag, cache = torch.zeros(1, dtype=torch.int32, device=D.device), {}
        cv = CVb.reshape(B, Hb, Wb).contiguous()
        res = torch.zeros(2, dtype=torch.bool, device=D.device)  # (changed, targets held)
        prev = torch.full((B,), float("nan"), device=D.device)  # (nan: nothing held before the first round)

        def one_round():
            if L > 1:  # vias first, so "the scans changed nothing" means a fixed point
                S.via(D, cv)
            flag.zero_()
            S.relax(D, step, flag, cache)  # (scans: `step` is the cost tensor C itself)
            res[0] = flag[0] > 0
            if tgt is not None:
                now = D.view(B, -1).gather(1, tgt).amin(1)  # (a gather of the targets, not a full-size pass)
                res[1] = (now == prev).all() & torch.isfinite(now).all()
                prev.copy_(now)
        stable, graph = 0, None
        for it in range(max_iter):
            if graph is not None:
                graph.replay()
            else:
                one_round()
                if it == 2 and GRAPHS and D.is_cuda:  # a search still going after 3 rounds: record one round, replay it (no
                    global _POOL      # per-launch Python); one memory pool for every recorded round (CUDA only)
                    try:  # (capture_begin / end directly: torch.cuda.graph() also syncs, garbage-collects and
                        _POOL = _POOL or torch.cuda.graph_pool_handle()  # empties the cache on every capture)
                        graph, side = torch.cuda.CUDAGraph(), torch.cuda.Stream()
                        side.wait_stream(torch.cuda.current_stream())
                        with torch.cuda.stream(side):
                            graph.capture_begin(pool=_POOL)
                            one_round()
                            graph.capture_end()
                        torch.cuda.current_stream().wait_stream(side)
                    except Exception:  # noqa: BLE001  (capture unsupported here: launch round by round)
                        graph = None
            changed, held = res.tolist()
            if tgt is None:
                if not changed or _late(it):
                    break
                continue
            stable = stable + 1 if held else 0
            if not changed or stable >= 2 or _late(it):
                break
        return it + 1
    cand = torch.empty_like(D)
    for it in range(max_iter):
        old = D.clone() if it % 8 == 0 else None
        Dp = F.pad(D, (1, 1, 1, 1), value=INF)
        for dy, dx, _ in DIRS:
            torch.add(Dp[..., 1 - dy:1 - dy + Hb, 1 - dx:1 - dx + Wb], step[(dy, dx)], out=cand)
            torch.minimum(D, cand, out=D)
        if L > 1:  # through via: from the best layer at this cell to every other layer
            torch.minimum(D, D.amin(1, keepdim=True) + CVb, out=D)
        if old is not None and it and torch.equal(D, old) or _late(it):
            break
    return it + 1


def _late(it: int) -> bool:
    """Past the run's deadline (checked every 8 rounds): stop relaxing; targets not reached yet come back unrouted
    rather than the search overrunning the user's budget (a slow CPU host ran 100 s searches on a 60 s budget)."""
    return DEADLINE is not None and it % 8 == 7 and time.monotonic() > DEADLINE


def search(grid: Grid, jobs: list[dict], cost_t: torch.Tensor, cost_v: torch.Tensor, max_iter: int | None = None,
           settle: bool = False):
    """jobs: {net (id), win (i0, i1, j0, j1), src, dst ((n, 3) global cells)}; cost_t (L, H, W) / cost_v (H, W):
    cost of entering a cell (inf = impassable) for this batch's nets — shape (B, L, H, W) / (B, H, W) per job.
    Returns per job a list of (l, i, j) from src to dst, or None. Sets each job's "unreachable": True when the
    relaxation reached its fixed point and no target has a finite distance. settle: relax to the fixed point, without
    the early stop once every target holds (as a batch with a job that cannot reach its target does)."""
    dev = grid.device
    B, L = len(jobs), grid.L
    Hb, Wb = cost_t.shape[-2:]  # (at least the largest window: route_batch may size it for a larger batch)
    C = cost_t  # (B, L, Hb, Wb)
    CV = cost_v  # (B, Hb, Wb)
    D = torch.full((B, L, Hb, Wb), INF, device=dev)
    tgt = torch.zeros((B, L, Hb, Wb), dtype=torch.bool, device=dev)
    # every job's sources / targets in one transfer each: (b, l, i, j) window-local
    def local(key):
        return torch.as_tensor(np.concatenate([np.column_stack([np.full(len(j[key]), b), j[key][:, 0], j[key][:, 1] - j["win"][0],
                                                                j[key][:, 2] - j["win"][2]]) for b, j in enumerate(jobs)]), device=dev)
    s, t = local("src"), local("dst")
    D[s[:, 0], s[:, 1], s[:, 2], s[:, 3]] = 0.0
    tgt[t[:, 0], t[:, 1], t[:, 2], t[:, 3]] = True
    D.masked_fill_(~torch.isfinite(C), INF)  # a blocked source is no start (hard routing: a pad cell in another net's footprint)
    max_iter = max_iter or 4 * (Hb + Wb) * L
    CVb = CV[:, None]
    S = cpu_scan if D.device.type == "cpu" else sweep
    scan = S.available(D)
    diag_ok = {}
    if scan:  # the kernels derive each direction's step from C (no per-direction copies: memory)
        step = C
    else:
        pp = F.pad(torch.isfinite(C), (1, 1, 1, 1), value=False)
        for dy, dx, _ in DIRS[4:]:  # entering (i, j) from (i-dy, j-dx): (i-dy, j) and (i, j-dx) must be passable too
            diag_ok[(dy, dx)] = pp[..., 1 - dy:1 - dy + Hb, 1:1 + Wb] & pp[..., 1:1 + Hb, 1 - dx:1 - dx + Wb]
        step = {(dy, dx): (C if not (dy and dx) else torch.where(diag_ok[(dy, dx)], ln * C, INF)) for dy, dx, ln in DIRS}
    T = max(len(j["dst"]) for j in jobs)
    ti = np.empty((B, T), np.int64)  # flat target cells per job, padded by repeating its first
    for b, j in enumerate(jobs):
        f = j["dst"][:, 0] * Hb * Wb + (j["dst"][:, 1] - j["win"][0]) * Wb + j["dst"][:, 2] - j["win"][2]
        ti[b, :len(f)], ti[b, len(f):] = f, f[0]
    tgt_idx = torch.as_tensor(ti, device=dev)
    rounds = relax(D, step, CVb, max_iter, scan, None if settle else tgt_idx)
    # a fixed point: the relaxation stopped by itself, not at the round cap or the deadline
    settled = rounds < max_iter and not (DEADLINE is not None and time.monotonic() > DEADLINE)
    STATS["relax_iters"] += rounds
    STATS["batches"] += 1
    STATS["cells"] += B * L * Hb * Wb
    # trace back, all jobs in lockstep
    Df = D.reshape(B, -1)
    endv = torch.tensor([bool(j.get("via_end")) for j in jobs], device=dev)[:, None, None, None]
    # a plane fan-out ends in a via: its end cell pays (and must allow) one
    dist_t = torch.where(tgt, D + torch.where(endv, CVb, 0.0), INF).reshape(B, -1)
    cur = dist_t.argmin(1)
    ok = torch.isfinite(dist_t.gather(1, cur[:, None]))[:, 0]
    # no target reached at a fixed point: no way at all through these costs' passable cells (route.Router uses this to
    # skip a search that cannot succeed). A walk that stalls on a reached target is not marked
    for j, reached in zip(jobs, ok.tolist()):
        j["unreachable"] = settled and not reached
    HW = Hb * Wb
    if scan:
        maxlen = 8 * (Hb + Wb) * L
        cells, n = S.trace(D, C, CV, cur, maxlen)
        at_src = Df.gather(1, cells.gather(1, (n - 1)[:, None]))[:, 0] == 0
        n, okn = n.cpu().numpy(), (ok & at_src).cpu().numpy()
        cells = cells[:, :max(int(n.max()), 1)].cpu().numpy()  # (only the walked part of the buffer)
        out = []
        for b, j in enumerate(jobs):
            seq = cells[b, :n[b]]
            if not okn[b]:  # no target reached, or the walk stalled (maxlen, guard)
                out.append(None)
                continue
            out.append(_path(seq, j["win"], HW, Wb))
        return out
    Cf, CVf = C.reshape(B, -1), CV.reshape(B, -1)
    steps = [cur.clone()]
    active = ok & (Df.gather(1, cur[:, None])[:, 0] > 0)
    bi = torch.arange(B, device=dev)
    prev = torch.full((B,), -1, dtype=torch.long, device=dev)  # direction of the last step (index into DIRS), -1 none
    for _ in range(Hb * Wb):
        if not bool(active.any()):
            break
        l, rem = cur // HW, cur % HW
        i, j = rem // Wb, rem % Wb
        cands, costs = [], []
        here = Df.gather(1, cur[:, None])[:, 0]
        tie = TIE * (here.clamp(max=1e30) + 1)  # near-equal predecessors: keep the direction (straight runs, no staircase)
        for d, (dy, dx, ln) in enumerate(DIRS):
            pi, pj = i - dy, j - dx
            valid = (pi >= 0) & (pi < Hb) & (pj >= 0) & (pj < Wb)
            if dy and dx:
                valid &= diag_ok[(dy, dx)].reshape(B, -1).gather(1, cur[:, None])[:, 0]
            idx = torch.where(valid, l * HW + pi.clamp(0, Hb - 1) * Wb + pj.clamp(0, Wb - 1), cur)
            val = Df.gather(1, idx[:, None])[:, 0] + ln * Cf.gather(1, cur[:, None])[:, 0]
            cands.append(idx)
            costs.append(torch.where(valid, val - torch.where(prev == d, tie, 0.0), INF))
        for ol in range(L):
            idx = ol * HW + rem
            val = Df.gather(1, idx[:, None])[:, 0] + CVf.gather(1, rem[:, None])[:, 0]
            cands.append(idx)
            costs.append(torch.where(ol != l, val, INF))
        costs_t, cands_t = torch.stack(costs, 1), torch.stack(cands, 1)
        k = costs_t.argmin(1)
        nxt = cands_t[bi, k]
        prev = torch.where(k < len(DIRS), k, -1)
        cur = torch.where(active, nxt, cur)
        steps.append(cur.clone())
        now = Df.gather(1, cur[:, None])[:, 0]
        active &= (now > 0) & (now < here)  # reached a source, or no strictly closer predecessor (guard)
    st = torch.stack(steps, 1).cpu().numpy()
    okn = (ok & (Df.gather(1, cur[:, None])[:, 0] == 0)).cpu().numpy()  # a walk stopped short is not a path
    out = []
    for b, j in enumerate(jobs):
        if not okn[b]:
            out.append(None)
            continue
        seq = st[b]
        out.append(_path(seq[np.concatenate([[True], seq[1:] != seq[:-1]])], j["win"], HW, Wb))  # frozen tail dropped
    return out


def _path(seq: np.ndarray, win, HW: int, Wb: int) -> np.ndarray:
    """Backtrace cells (flat in the window, target first) -> (n, 3) global (l, i, j), source first."""
    l, rem = seq // HW, seq % HW
    return np.stack([l, rem // Wb + win[0], rem % Wb + win[2]], 1)[::-1].copy()
