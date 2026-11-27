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
                 both_sides: bool = False):
        self.items, self.nl, self.roles, self.outline, self.both = items, nl, roles, outline, both_sides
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

    def legalize(self, step: float = 0.25) -> list[str]:
        """Greedy: fixed first, then edge / corner parts, then largest first; each goes to the nearest free spot
        (spiral search). Returns refs that found no place."""
        X0, Y0, X1, Y1 = self.outline
        placed: list[tuple[float, float, float, float, bool, bool]] = []  # x0 y0 x1 y1 bottom tht

        def box(it, x, y):
            cx, cy, hw, hh = rect(it)
            return x + cx - hw, y + cy - hh, x + cx + hw, y + cy + hh

        def free(it, b):
            if b[0] < X0 + EDGE_MARGIN - 1e-6 or b[1] < Y0 + EDGE_MARGIN - 1e-6 or \
                    b[2] > X1 - EDGE_MARGIN + 1e-6 or b[3] > Y1 - EDGE_MARGIN + 1e-6:
                return False
            for q in placed:
                if (q[4] == it.bottom or q[5] or it.fp.tht) and b[0] < q[2] + GAP and q[0] < b[2] + GAP \
                        and b[1] < q[3] + GAP and q[1] < b[3] + GAP:
                    return False
            return True

        order = sorted(self.items, key=lambda it: (not it.fixed, it.ref not in self.roles.edge | self.roles.corner,
                                                   -it.fp.w * it.fp.h))
        failed = []
        rmax = math.hypot(X1 - X0, Y1 - Y0)
        for it in order:
            if it.fixed:
                placed.append((*box(it, it.x, it.y), it.bottom, it.fp.tht))
                continue
            spot = None
            r = 0.0
            while spot is None and r <= rmax:
                k = max(1, int(2 * math.pi * r / step))
                for a in range(k):
                    x = it.x + r * math.cos(2 * math.pi * a / k)
                    y = it.y + r * math.sin(2 * math.pi * a / k)
                    x, y = round(x / 0.05) * 0.05, round(y / 0.05) * 0.05
                    if free(it, box(it, x, y)):
                        spot = (x, y)
                        break
                r += step
            if spot is None:
                failed.append(it.ref)
                continue
            it.x, it.y = spot
            placed.append((*box(it, it.x, it.y), it.bottom, it.fp.tht))
        return failed


def auto_outline(items: list[Item], both_sides: bool, util: float = 0.5, aspect: float = 1.33,
                 origin: tuple[float, float] = (100.0, 100.0)) -> tuple[float, float, float, float]:
    area = sum((it.fp.w + GAP) * (it.fp.h + GAP) for it in items)
    need = area / (2 if both_sides else 1) / util
    w = max(math.sqrt(need * aspect), max(max(it.fp.w, it.fp.h) for it in items) + 2 * EDGE_MARGIN)
    h = max(need / w, max(min(it.fp.w, it.fp.h) for it in items) + 2 * EDGE_MARGIN)
    w, h = math.ceil(w), math.ceil(h)
    return origin[0], origin[1], origin[0] + w, origin[1] + h


def place(items: list[Item], nl: Netlist, roles: Roles, outline=None, both_sides: bool = False, seed: int = 0,
          iters: int = 1500, grow: float = 1.12, max_grow: int = 6) -> dict:
    """Full placement. With no outline it auto-sizes one and grows it until everything legalises."""
    auto = outline is None
    box = outline or auto_outline(items, both_sides)
    for tries in range(max_grow + 1):
        pr = Problem(items, nl, roles, box, both_sides)
        pr.solve(iters, seed=seed)
        pr.choose_rotations()
        pr.solve(max(200, iters // 4), seed=seed, lam0=5.0, lam1=500.0, init=False,
                 lr=0.002 * math.hypot(box[2] - box[0], box[3] - box[1]))
        failed = pr.legalize()
        if not failed or not auto or tries == max_grow:
            return {"outline": box, "failed": failed, "hpwl_mm": round(pr.hpwl(), 1), "auto_outline": auto,
                    "grow_steps": tries}
        x0, y0, x1, y1 = box
        k = math.sqrt(grow)
        box = (x0, y0, x0 + math.ceil((x1 - x0) * k), y0 + math.ceil((y1 - y0) * k))
