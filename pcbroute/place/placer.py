"""Analytical placement (Cypress / DREAMPlace style, small-n version): smooth wirelength + pairwise courtyard
overlap + outline / edge / corner terms, Adam on CPU torch; then rotations, a short re-solve, and legalisation.

Coordinates are board mm (KiCad: y down). A part's position is its footprint origin; `rot` is KiCad's footprint
orientation in degrees (0/90/180/270); `bottom` places it on B.Cu (mirrored about the footprint x axis).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import torch
from matplotlib.path import Path as MPath

from .footprints import Footprint
from .function import Roles
from .netlist import Netlist

GAP = 0.2            # mm between courtyards
EDGE_MARGIN = 0.5    # mm from the board edge to any courtyard
GAMMA = 1.0          # LSE wirelength smoothing (mm)


@dataclass
class Item:
    ref: str
    fp: Footprint
    kind: str
    x: float = 0.0
    y: float = 0.0
    rot: int = 0
    bottom: bool = False
    fixed: bool = False
    may_flip: bool = False
    ref_at: tuple[float, float, float] | None = None  # reference label: file-local x, y and font height
    ref_hide: bool = False


def local_to_board(lx: float, ly: float, rot: float, bottom: bool) -> tuple[float, float]:
    """Footprint-local point -> offset from the footprint origin on the board (KiCad's RotatePoint, y down)."""
    if bottom:
        ly = -ly
    a = math.radians(rot)
    return lx * math.cos(a) + ly * math.sin(a), -lx * math.sin(a) + ly * math.cos(a)


def rect(it: Item) -> tuple[float, float, float, float]:
    """Courtyard as (centre x offset, centre y offset, half w, half h) at the item's rot/side."""
    x0, y0, x1, y1 = it.fp.box
    cx, cy = local_to_board((x0 + x1) / 2, (y0 + y1) / 2, it.rot, it.bottom)
    w, h = (x1 - x0, y1 - y0) if it.rot % 180 == 0 else (y1 - y0, x1 - x0)
    return cx, cy, w / 2, h / 2


def pin_offset(it: Item, pin: str) -> tuple[float, float]:
    pts = it.fp.pads.get(pin)
    if not pts:
        return 0.0, 0.0
    lx, ly = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return local_to_board(lx, ly, it.rot, it.bottom)


def net_weight(net: str, n: int, roles: Roles) -> float:
    if net in roles.ground:
        return 0.02 if n > 6 else 0.3   # pours / planes carry big ground nets
    if net in roles.power:
        return 0.15 if n > 6 else 0.5
    return 1.0


class Problem:
    def __init__(self, items: list[Item], nl: Netlist, roles: Roles, outline: tuple[float, float, float, float],
                 both_sides: bool = False, shape: list | None = None):
        self.items, self.nl, self.roles, self.outline, self.both = items, nl, roles, outline, both_sides
        # shape: outline loops (largest = board, others = cut-outs); None = the outline rectangle
        self.shape = [MPath(lp) for lp in shape] if shape else None
        self.verts = np.array([p for lp in shape for p in lp]) if shape else None
        self.idx = {it.ref: i for i, it in enumerate(items)}
        self.nets = []  # (weight, [(item index, pin)])
        for net, nodes in nl.nets.items():
            pins = [(self.idx[r], p) for r, p in nodes if r in self.idx]
            if len({i for i, _ in pins}) >= 2:
                self.nets.append((net_weight(net, len(pins), roles), pins))
        self.pairs = [(self.idx[a], pa, self.idx[b], pb, w) for a, pa, b, pb, w in roles.pairs
                      if a in self.idx and b in self.idx]

    # --- exact metrics
    def pin_xy(self, i: int, pin: str) -> tuple[float, float]:
        it = self.items[i]
        ox, oy = pin_offset(it, pin)
        return it.x + ox, it.y + oy

    def hpwl(self, weighted: bool = False) -> float:
        tot = 0.0
        for w, pins in self.nets:
            xy = [self.pin_xy(i, p) for i, p in pins]
            xs, ys = [p[0] for p in xy], [p[1] for p in xy]
            tot += (w if weighted else 1.0) * (max(xs) - min(xs) + max(ys) - min(ys))
        return tot

    def local_cost(self, i: int) -> float:
        """Weighted wirelength of item i's nets + its affinity pairs (for rotation / side choice)."""
        c = 0.0
        for w, pins in self.nets:
            if any(j == i for j, _ in pins):
                xy = [self.pin_xy(j, p) for j, p in pins]
                c += w * (max(p[0] for p in xy) - min(p[0] for p in xy) + max(p[1] for p in xy) - min(p[1] for p in xy))
        for a, pa, b, pb, w in self.pairs:
            if i in (a, b):
                (x1, y1), (x2, y2) = self.pin_xy(a, pa), self.pin_xy(b, pb)
                c += w * math.hypot(x1 - x2, y1 - y2)
        return c

    # --- smooth solve
    def solve(self, iters: int = 1500, seed: int = 0, lam0: float = 0.05, lam1: float = 200.0, lr: float | None = None,
              init: bool = True) -> None:
        torch.manual_seed(seed)
        rng = np.random.default_rng(seed)
        X0, Y0, X1, Y1 = self.outline
        n = len(self.items)
        mov = torch.tensor([not it.fixed for it in self.items])
        if init:
            for it in self.items:
                if not it.fixed:
                    it.x, it.y = rng.uniform(X0 + 0.3 * (X1 - X0), X1 - 0.3 * (X1 - X0)), \
                        rng.uniform(Y0 + 0.3 * (Y1 - Y0), Y1 - 0.3 * (Y1 - Y0))
        pos = torch.tensor([[it.x, it.y] for it in self.items], dtype=torch.float64, requires_grad=True)
        side = torch.tensor([0.0 if it.bottom else 1.0 for it in self.items], dtype=torch.float64)
        logit = torch.zeros(n, dtype=torch.float64, requires_grad=True) if self.both else None
        flip = torch.tensor([it.may_flip and not it.fixed for it in self.items])
        if logit is not None:
            with torch.no_grad():
                logit[flip] = 0.5
        geo = torch.tensor([rect(it) for it in self.items], dtype=torch.float64)  # cx cy hw hh
        tht = torch.tensor([it.fp.tht for it in self.items])
        area = (4 * geo[:, 2] * geo[:, 3])
        # nets as padded index / offset matrices
        P = max(len(p) for _, p in self.nets) if self.nets else 1
        ni = torch.zeros((len(self.nets), P), dtype=torch.long)
        off = torch.zeros((len(self.nets), P, 2), dtype=torch.float64)
        msk = torch.zeros((len(self.nets), P), dtype=torch.bool)
        wts = torch.tensor([w for w, _ in self.nets], dtype=torch.float64)
        for k, (_, pins) in enumerate(self.nets):
            for m, (i, p) in enumerate(pins):
                ni[k, m] = i
                off[k, m] = torch.tensor(pin_offset(self.items[i], p))
                msk[k, m] = True
        pa = torch.tensor([[a, b] for a, _, b, _, _ in self.pairs], dtype=torch.long).reshape(-1, 2)
        po = torch.tensor([[*pin_offset(self.items[a], x), *pin_offset(self.items[b], y)]
                           for a, x, b, y, _ in self.pairs], dtype=torch.float64).reshape(-1, 4)
        pw = torch.tensor([w for *_, w in self.pairs], dtype=torch.float64)
        edge = torch.tensor([it.ref in self.roles.edge for it in self.items])
        corner = torch.tensor([it.ref in self.roles.corner for it in self.items])
        ap = [(self.idx[a], self.idx[b], d) for a, b, d in self.roles.apart if a in self.idx and b in self.idx]
        iu = torch.triu_indices(n, n, 1)
        opt = torch.optim.Adam([pos] + ([logit] if logit is not None else []),
                               lr=lr or 0.01 * math.hypot(X1 - X0, Y1 - Y0))
        big = 1e9

        def lse(v, m):
            v = torch.where(m, v, torch.tensor(-big, dtype=v.dtype))
            return GAMMA * torch.logsumexp(v / GAMMA, dim=1)

        for t in range(iters):
            lam = lam0 * (lam1 / lam0) ** (t / max(1, iters - 1))
            opt.zero_grad()
            p = torch.where(mov[:, None], pos, pos.detach())
            xy = p[ni] + off
            wl = (wts * (lse(xy[..., 0], msk) + lse(-xy[..., 0], msk) + lse(xy[..., 1], msk) + lse(-xy[..., 1], msk))).sum()
            if len(pw):
                d = (p[pa[:, 0]] + po[:, :2]) - (p[pa[:, 1]] + po[:, 2:])
                wl = wl + (pw * torch.sqrt((d ** 2).sum(1) + 0.01)).sum()
            c = p + geo[:, :2]
            i, j = iu
            ox = torch.nn.functional.softplus(geo[i, 2] + geo[j, 2] + GAP - (c[i, 0] - c[j, 0]).abs(), beta=4)
            oy = torch.nn.functional.softplus(geo[i, 3] + geo[j, 3] + GAP - (c[i, 1] - c[j, 1]).abs(), beta=4)
            if logit is not None:
                s = torch.where(flip, torch.sigmoid(logit), side)
                same = s[i] * s[j] + (1 - s[i]) * (1 - s[j])
                same = torch.where(tht[i] | tht[j], torch.ones_like(same), same)
                bottom_cost = (area * (1 - s)).sum() * 0.05
            else:
                same, bottom_cost = 1.0, 0.0
            ov = (same * ox * oy).sum()
            lo_x, hi_x = c[:, 0] - geo[:, 2] - (X0 + EDGE_MARGIN), (X1 - EDGE_MARGIN) - (c[:, 0] + geo[:, 2])
            lo_y, hi_y = c[:, 1] - geo[:, 3] - (Y0 + EDGE_MARGIN), (Y1 - EDGE_MARGIN) - (c[:, 1] + geo[:, 3])
            dist = torch.stack([lo_x, hi_x, lo_y, hi_y], 1)
            bnd = (torch.relu(-dist) ** 2).sum()
            ed = (dist[edge].clamp(min=0).min(1).values).sum() if edge.any() else 0.0
            cn = (torch.minimum(lo_x, hi_x).clamp(min=0) + torch.minimum(lo_y, hi_y).clamp(min=0))[corner].sum() \
                if corner.any() else 0.0
            apart = sum(torch.relu(dd - torch.norm(p[a] - p[b])) ** 2 for a, b, dd in ap) if ap else 0.0
            loss = wl + lam * (ov + 10 * bnd) + 5 * (ed + cn) + 10 * apart + bottom_cost
            loss.backward()
            opt.step()
        with torch.no_grad():
            for k, it in enumerate(self.items):
                if not it.fixed:
                    it.x, it.y = float(pos[k, 0]), float(pos[k, 1])
                    if logit is not None and bool(flip[k]):
                        it.bottom = float(torch.sigmoid(logit[k])) < 0.5

    # --- discrete steps
    def choose_rotations(self, sweeps: int = 2) -> None:
        X0, Y0, X1, Y1 = self.outline
        for _ in range(sweeps):
            for i, it in enumerate(self.items):
                if it.fixed:
                    continue
                if it.ref in self.roles.edge:
                    it.rot = self._edge_rotation(it)
                    continue
                best = (self.local_cost(i), it.rot)
                for r in (0, 90, 180, 270):
                    it.rot = r
                    best = min(best, (self.local_cost(i), r))
                it.rot = best[1]

    def _edge_rotation(self, it: Item) -> int:
        """Mating face (courtyard side farthest from the pads) toward the nearest board edge."""
        X0, Y0, X1, Y1 = self.outline
        d = {"left": it.x - X0, "right": X1 - it.x, "top": it.y - Y0, "bottom": Y1 - it.y}
        want = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}[min(d, key=d.get)]
        pads = [p for pts in it.fp.pads.values() for p in pts] or [(0.0, 0.0)]
        px, py = sum(p[0] for p in pads) / len(pads), sum(p[1] for p in pads) / len(pads)
        x0, y0, x1, y1 = it.fp.box
        best = None
        for r in (0, 90, 180, 270):
            vx, vy = local_to_board((x0 + x1) / 2 - px, (y0 + y1) / 2 - py, r, it.bottom)
            if math.hypot(vx, vy) < 0.2:  # symmetric (pin header): long side along the edge
                w, h = (x1 - x0, y1 - y0) if r % 180 == 0 else (y1 - y0, x1 - x0)
                score = -(w if want[1] else h)
            else:
                score = -(vx * want[0] + vy * want[1]) / math.hypot(vx, vy)
            best = min(best, (score, r)) if best else (score, r)
        return best[1]

    def _free(self, it: Item, b, others) -> bool:
        X0, Y0, X1, Y1 = self.outline
        if b[0] < X0 + EDGE_MARGIN - 1e-6 or b[1] < Y0 + EDGE_MARGIN - 1e-6 or \
                b[2] > X1 - EDGE_MARGIN + 1e-6 or b[3] > Y1 - EDGE_MARGIN + 1e-6:
            return False
        if self.shape is not None and not self._in_shape(b):
            return False
        for q in others:  # (x0, y0, x1, y1, bottom, tht)
            if (q[4] == it.bottom or q[5] or it.fp.tht) and b[0] < q[2] + GAP and q[0] < b[2] + GAP \
                    and b[1] < q[3] + GAP and q[1] < b[3] + GAP:
                return False
        return True

    def _in_shape(self, b) -> bool:
        """Box (grown by the edge margin) inside the board loop, outside every cut-out, no outline vertex inside."""
        m = EDGE_MARGIN
        x0, y0, x1, y1 = b[0] - m, b[1] - m, b[2] + m, b[3] + m
        corners = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2)])
        if not self.shape[0].contains_points(corners).all():
            return False
        if any(h.contains_points(corners).any() for h in self.shape[1:]):
            return False
        v = self.verts
        return not ((v[:, 0] > x0) & (v[:, 0] < x1) & (v[:, 1] > y0) & (v[:, 1] < y1)).any()

    def legalize(self, step: float = 0.25) -> list[str]:
        """Greedy: fixed first, then edge / corner parts, then largest first; each goes to the nearest free spot
        (spiral search). Returns refs that found no place."""
        X0, Y0, X1, Y1 = self.outline
        rmax = math.hypot(X1 - X0, Y1 - Y0)
        home = [(it.x, it.y) for it in self.items]
        first: list[str] = []
        for _ in range(4):  # parts that found no room go first next time (a big part boxed in by edge parts)
            for it, (x, y) in zip(self.items, home):
                it.x, it.y = x, y
            order = sorted(self.items, key=lambda it: (not it.fixed, it.ref not in first,
                                                       it.ref not in self.roles.edge | self.roles.corner, -it.fp.w * it.fp.h))
            placed: list[tuple] = []
            failed = []
            for it in order:
                if it.fixed:
                    placed.append(_occ(it))
                    continue
                spot = next(((x, y) for x, y in _spiral(it.x, it.y, rmax, step)
                             if self._free(it, _box(it, x, y), placed)), None)
                if spot is None:
                    failed.append(it.ref)
                    continue
                it.x, it.y = spot
                placed.append(_occ(it))
            if not failed:
                break
            first = list(dict.fromkeys(first + failed))
        return failed

    def refine(self, passes: int = 3, step: float = 0.25) -> float:
        """Detailed placement on a legal layout: each free part moves toward its optimal spot (weighted median of
        what it connects to) if a legal spot there lowers its cost; then same-size parts swap when that helps.
        Edge, corner and fixed parts stay. Returns the weighted wirelength gain."""
        before = self.hpwl(weighted=True)
        inc: dict[int, list] = {i: [] for i in range(len(self.items))}
        for w, pins in self.nets:
            for i in {j for j, _ in pins}:
                inc[i].append((w, pins))
        stay = self.roles.edge | self.roles.corner
        movable = [i for i, it in enumerate(self.items) if not it.fixed and it.ref not in stay]
        for _ in range(passes):
            moved = 0
            for i in movable:
                it = self.items[i]
                tx, ty = self._target(i, inc[i])
                if tx is None:
                    continue
                others = [_occ(q) for k, q in enumerate(self.items) if k != i]
                cost0, home = self.local_cost(i), (it.x, it.y)
                best = None
                for x, y in _spiral(tx, ty, math.hypot(tx - it.x, ty - it.y), step):
                    if self._free(it, _box(it, x, y), others):
                        it.x, it.y = x, y
                        c = self.local_cost(i)
                        if c < cost0 - 1e-6:
                            best = (x, y)
                            break
                it.x, it.y = best or home
                moved += best is not None
            for a, i in enumerate(movable):  # swaps of same-footprint-size parts on the same side
                for j in movable[a + 1:]:
                    p, q = self.items[i], self.items[j]
                    if p.bottom != q.bottom or abs(p.fp.w - q.fp.w) > 0.05 or abs(p.fp.h - q.fp.h) > 0.05:
                        continue
                    c0 = self.local_cost(i) + self.local_cost(j)
                    (p.x, p.y, p.rot), (q.x, q.y, q.rot) = (q.x, q.y, q.rot), (p.x, p.y, p.rot)
                    if self.local_cost(i) + self.local_cost(j) < c0 - 1e-6:
                        moved += 1
                    else:
                        (p.x, p.y, p.rot), (q.x, q.y, q.rot) = (q.x, q.y, q.rot), (p.x, p.y, p.rot)
            if not moved:
                break
        return before - self.hpwl(weighted=True)

    def _target(self, i: int, nets) -> tuple[float | None, float | None]:
        xs, ys, ws = [], [], []
        for w, pins in nets:
            pts = [self.pin_xy(j, p) for j, p in pins if j != i]
            if pts:
                for v in (min(pts), max(pts)):
                    xs.append(v[0])
                    ws.append(w)
                ys += [min(p[1] for p in pts), max(p[1] for p in pts)]
        for a, pa, b, pb, w in self.pairs:
            if i in (a, b):
                ox, oy = self.pin_xy(b, pb) if a == i else self.pin_xy(a, pa)
                xs += [ox, ox]
                ys += [oy, oy]
                ws += [w, w]
        if not xs:
            return None, None
        it = self.items[i]
        offs = [pin_offset(it, p) for _, pins in nets for j, p in pins if j == i] or [(0.0, 0.0)]
        mx, my = sum(o[0] for o in offs) / len(offs), sum(o[1] for o in offs) / len(offs)
        return _wmedian(xs, ws) - mx, _wmedian(ys, ws) - my


def _wmedian(v: list[float], w: list[float]) -> float:
    order = sorted(range(len(v)), key=v.__getitem__)
    half, acc = sum(w) / 2, 0.0
    for k in order:
        acc += w[k]
        if acc >= half:
            return v[k]
    return v[order[-1]]


def _box(it: Item, x: float, y: float) -> tuple[float, float, float, float]:
    cx, cy, hw, hh = rect(it)
    return x + cx - hw, y + cy - hh, x + cx + hw, y + cy + hh


def _occ(it: Item) -> tuple:
    return (*_box(it, it.x, it.y), it.bottom, it.fp.tht)


def _spiral(x0: float, y0: float, rmax: float, step: float):
    """Points on rings around (x0, y0), nearest first, snapped to 0.05 mm."""
    r = 0.0
    while r <= rmax + 1e-9:
        k = max(1, int(2 * math.pi * r / step))
        for a in range(k):
            yield (round((x0 + r * math.cos(2 * math.pi * a / k)) / 0.05) * 0.05,
                   round((y0 + r * math.sin(2 * math.pi * a / k)) / 0.05) * 0.05)
        r += step


def _ref_font(it: Item) -> tuple[float, bool]:
    """(font height, on silkscreen and visible) of the footprint's Reference property."""
    for c in it.fp.node.children("property"):
        if c[1] == '"Reference"':
            lay, eff = c.child("layer"), c.child("effects")
            size = eff.child("font").child("size") if eff is not None and eff.child("font") is not None else None
            hidden = c.child("hide") is not None and c.child("hide")[1:2] != ["no"]
            return (float(size[2]) if size is not None else 1.0), (lay is not None and "SilkS" in lay[1] and not hidden)
    return 1.0, False


def place_refs(items: list[Item], outline: tuple[float, float, float, float], min_h: float = 0.8,
               shape: list | None = None) -> int:
    """Reference labels: horizontal, beside their part (above / below / left / right), clear of other courtyards,
    other labels and the edge; at the library size, then at min_h; else hidden. Returns how many were hidden."""
    X0, Y0, X1, Y1 = outline
    court = []
    for it in items:
        cx, cy, hw, hh = rect(it)
        court.append((it, it.x + cx - hw, it.y + cy - hh, it.x + cx + hw, it.y + cy + hh))
    labels: list[tuple[float, float, float, float, bool]] = []
    hidden = 0

    loops = [MPath(lp) for lp in shape] if shape else None

    def clash(b, it):
        if b[0] < X0 + 0.2 or b[1] < Y0 + 0.2 or b[2] > X1 - 0.2 or b[3] > Y1 - 0.2:
            return True
        if loops:
            c = np.array([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
            if not loops[0].contains_points(c, radius=-0.4).all() or any(h.contains_points(c, radius=0.4).any() for h in loops[1:]):
                return True
        for q, *c in court:
            if q is not it and (q.bottom == it.bottom or q.fp.tht) and b[0] < c[2] and c[0] < b[2] and b[1] < c[3] and c[1] < b[3]:
                return True
        return any(s == it.bottom and b[0] < l[2] and l[0] < b[2] and b[1] < l[3] and l[1] < b[3] for *l, s in labels)

    for it in sorted(items, key=lambda i: -i.fp.w * i.fp.h):
        h0, show = _ref_font(it)
        if not show:
            continue
        x0, y0, x1, y1 = it.fp.box
        done = False
        for h in dict.fromkeys((h0, min(h0, min_h))):
            tw, th = 0.75 * h * len(it.ref) + 0.2, 1.3 * h
            # candidate centres as board offsets from the part's courtyard (label is horizontal on the board)
            cx, cy, hw, hh = rect(it)
            for dx, dy in ((0, -(hh + th / 2 + 0.1)), (0, hh + th / 2 + 0.1), (-(hw + tw / 2 + 0.1), 0), (hw + tw / 2 + 0.1, 0)):
                bx, by = it.x + cx + dx, it.y + cy + dy
                b = (bx - tw / 2, by - th / 2, bx + tw / 2, by + th / 2)
                if not clash(b, it):
                    # board offset -> file-local coords (inverse rotation; bottom footprints store mirrored y)
                    a = math.radians(it.rot)
                    ox, oy = bx - it.x, by - it.y
                    lx, ly = ox * math.cos(a) - oy * math.sin(a), ox * math.sin(a) + oy * math.cos(a)
                    it.ref_at = (lx, ly, h)
                    labels.append((*b, it.bottom))
                    done = True
                    break
            if done:
                break
        if not done:
            it.ref_hide = True
            hidden += 1
    return hidden


def auto_outline(items: list[Item], both_sides: bool, util: float = 0.5, aspect: float = 1.33,
                 origin: tuple[float, float] = (100.0, 100.0)) -> tuple[float, float, float, float]:
    area = sum((it.fp.w + GAP) * (it.fp.h + GAP) for it in items)
    need = area / (2 if both_sides else 1) / util
    w = max(math.sqrt(need * aspect), max(max(it.fp.w, it.fp.h) for it in items) + 2 * EDGE_MARGIN)
    h = max(need / w, max(min(it.fp.w, it.fp.h) for it in items) + 2 * EDGE_MARGIN)
    w, h = math.ceil(w), math.ceil(h)
    return origin[0], origin[1], origin[0] + w, origin[1] + h


def place(items: list[Item], nl: Netlist, roles: Roles, outline=None, both_sides: bool = False, seed: int = 0,
          iters: int = 1500, grow: float = 1.12, max_grow: int = 6, restarts: int = 4, util: float = 0.5,
          shape: list | None = None) -> dict:
    """Full placement. With no outline it auto-sizes one and grows it until everything legalises; then `restarts`
    seeds at that size, keeping the shortest weighted wirelength (single runs vary by ~20 %)."""
    auto = outline is None
    box = outline or auto_outline(items, both_sides, util)

    def attempt(s: int) -> tuple[Problem, list[str]]:
        pr = Problem(items, nl, roles, box, both_sides, shape)
        pr.solve(iters, seed=s)
        pr.choose_rotations()
        pr.solve(max(200, iters // 4), seed=s, lam0=5.0, lam1=500.0, init=False,
                 lr=0.002 * math.hypot(box[2] - box[0], box[3] - box[1]))
        failed = pr.legalize()
        if not failed:
            pr.refine()
        return pr, failed

    for tries in range(max_grow + 1):
        pr, failed = attempt(seed)
        if not failed or not auto or tries == max_grow:
            break
        x0, y0, x1, y1 = box
        k = math.sqrt(grow)
        box = (x0, y0, x0 + math.ceil((x1 - x0) * k), y0 + math.ceil((y1 - y0) * k))
    snap = lambda: [(it.x, it.y, it.rot, it.bottom) for it in items]  # noqa: E731
    best = (failed != [], pr.hpwl(weighted=True), snap(), failed)
    for s in range(seed + 1, seed + restarts if not failed else seed):
        pr, f = attempt(s)
        cand = (f != [], pr.hpwl(weighted=True), snap(), f)
        best = min(best, cand, key=lambda c: c[:2])
    for it, (x, y, r, b) in zip(items, best[2]):
        it.x, it.y, it.rot, it.bottom = x, y, r, b
    pr = Problem(items, nl, roles, box, both_sides)
    return {"outline": box, "failed": best[3], "hpwl_mm": round(pr.hpwl(), 1), "auto_outline": auto,
            "grow_steps": tries, "refs_hidden": place_refs(items, box, shape=shape)}
