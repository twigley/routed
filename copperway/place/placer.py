"""Analytical placement (Cypress / DREAMPlace style, small-n version): smooth wirelength + pairwise courtyard
overlap + outline / edge / corner terms, Adam on CPU torch; then rotations, a short re-solve, and legalisation.

Coordinates are board mm (KiCad: y down). A part's position is its footprint origin; `rot` is KiCad's footprint
orientation in degrees; `bottom` places it on B.Cu (mirrored about the footprint x axis).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
import torch
from matplotlib.path import Path as MPath
from matplotlib.transforms import Bbox

from .footprints import Footprint
from .function import Roles
from .netlist import Netlist
from . import experiments, geometry

W_BLOCK = 0.5        # per mm of a functional block's box (a signal net's wirelength counts 1)
BLOCK = "\0block:"   # net-name prefix of a block's cohesion net
GAP = 0.2            # mm between courtyards
EDGE_MARGIN = 0.5    # mm from the board edge to any courtyard
EDGE_BAND = 2.0      # mm: legalising keeps a connector's courtyard this near an edge when a spot there is free
DENSITY_MAX, DENSITY_SLACK = 0.7, 1.25  # target fill: min(max, slack x the board's fill), never below its fill
PAIR_DETACH = True   # affinity pairs move only their follower (mushak: 56 cap pulls dragged U6 to mid-board)
INFLATE_MAX, INFLATE_MM = 2.5, 1.0  # congestion spacing caps: area ratio, margin (mm, x spread)
INFLATE_AT = 1.0  # demand / capacity above which parts get spacing (ratio scaled by 1 / INFLATE_AT)
SEED_SLACK = 0.0     # > 0: among seeds within this share of the shortest weighted wirelength, keep the least congested
MACRO_SEARCH = True  # before that, each big part tries a grid of spots with its owned parts (Problem.macro_search)
MACRO_FIRST = True   # legalise ICs and big parts first, then re-solve the rest round them
MACRO_ROT = False    # macro_search also tries quarter turns (owned parts turn with the IC)
BIG_AREA = 25.0      # mm^2 of footprint box: a part this big is legalised with the ICs
TRACE = None         # optional callable(stage, problem, pos): snapshots for the demo animation (docs/demo)
TIDY = True          # after refine: small 2-pad parts turn to their neighbours' orientation and slide into rows
TIDY_REACH = 1.5     # mm a part may slide to line up with a neighbour
TIDY_SLACK = 0.05    # extra weighted wirelength a tidy move may cost, as a share of the part's own (min 0.5)
DEFAULT_ASSEMBLY_GAP = 1.0  # post-legalisation courtyard spacing kept through refine / tidy (mm, per pair)
DENSITY_FLOOR = 1.0  # density weight from the first step (the overlap ramp starts near 0: all collapses to a clump)
W_DENSITY = 1.0      # density overflow (mm^2) against the overlap term, both ramped by lam
GAMMA = 1.0          # LSE wirelength smoothing (mm)
W_ANCHOR = 3.0       # pull of a released designer's part back to its spot, per mm (a net weighs 1-12 per mm)
STRAY = 1e4            # mm of wire: what a part outside its region costs when the seeds compete (experiments.Regions)
PLANE_PINS = 6         # a ground or supply net with more pads than this is left to a pour (net_weight)


@dataclass
class Item:
    ref: str
    fp: Footprint
    kind: str
    x: float = 0.0
    y: float = 0.0
    rot: float = 0
    bottom: bool = False
    fixed: bool = False
    may_flip: bool = False
    ref_at: tuple[float, float, float] | None = None  # reference label: file-local x, y and font height
    ref_hide: bool = False
    inflate: float = 0.0  # extra clearance (mm per side) for parts in congested areas (Problem.congestion)
    escape: float = 0.0   # fan-out room (mm per side) around fine-pitch ICs (set_escape)
    clear_other: bool = False  # fine-pitch IC: nothing on the other side over its pads (escape vias go through)
    anchor: tuple[float, float] | None = None  # the designer's spot (a hint, not a pin): held while the rest settle,
    # then (unless `hold`) free with a pull back to it; legalising may nudge it if it overlaps or sits off the board
    hold: bool = False  # faces the user or a cable (connector, switch): the placer cannot see the case, so it stays


def overhangs(it: Item, outline: tuple[float, float, float, float]) -> bool:
    """The courtyard reaches past the outline box (an edge connector mounted to stick out)."""
    X0, Y0, X1, Y1 = outline
    cx, cy, hw, hh = rect(it, inflated=False)
    return it.x + cx - hw < X0 or it.x + cx + hw > X1 or it.y + cy - hh < Y0 or it.y + cy + hh > Y1


def mostly_off(it: Item, outline: tuple[float, float, float, float]) -> bool:
    """More of the courtyard lies outside the outline box than inside."""
    X0, Y0, X1, Y1 = outline
    cx, cy, hw, hh = rect(it, inflated=False)
    x0, y0, x1, y1 = it.x + cx - hw, it.y + cy - hh, it.x + cx + hw, it.y + cy + hh
    inside = max(0.0, min(x1, X1) - max(x0, X0)) * max(0.0, min(y1, Y1) - max(y0, Y0))
    return inside < 0.5 * (x1 - x0) * (y1 - y0)


def pads_extent(fp) -> tuple[float, float, float, float]:
    """Footprint-local box round its pads (the courtyard when it has none)."""
    if not fp.pad_boxes:
        return fp.box
    b = np.array(fp.pad_boxes)
    return float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].max()), float(b[:, 3].max())


def edge_spot(it: Item, outline: tuple[float, float, float, float]) -> tuple[float, float]:
    """The item's position moved straight out to the nearest side of the outline box (courtyard EDGE_MARGIN in)."""
    X0, Y0, X1, Y1 = outline
    cx, cy, hw, hh = rect(it, inflated=False)
    x, y = it.x, it.y
    d = {"l": x + cx - hw - X0, "r": X1 - (x + cx + hw), "t": y + cy - hh - Y0, "b": Y1 - (y + cy + hh)}
    side = min(d, key=d.get)
    if side in "lr":
        return (X0 + EDGE_MARGIN + hw - cx if side == "l" else X1 - EDGE_MARGIN - hw - cx), y
    return x, (Y0 + EDGE_MARGIN + hh - cy if side == "t" else Y1 - EDGE_MARGIN - hh - cy)


def local_to_board(lx: float, ly: float, rot: float, bottom: bool) -> tuple[float, float]:
    """Footprint-local point -> offset from the footprint origin on the board (KiCad's RotatePoint, y down)."""
    if bottom:
        ly = -ly
    a = math.radians(rot)
    return lx * math.cos(a) + ly * math.sin(a), -lx * math.sin(a) + ly * math.cos(a)


def rect(it: Item, inflated: bool = True) -> tuple[float, float, float, float]:
    """Courtyard as (centre x offset, centre y offset, half w, half h) at the item's rot/side; with `inflated`,
    grown by the part's congestion allowance (placement spacing, not the real courtyard)."""
    x0, y0, x1, y1 = it.fp.box
    cx, cy = local_to_board((x0 + x1) / 2, (y0 + y1) / 2, it.rot, it.bottom)
    w, h = x1 - x0, y1 - y0
    if it.rot % 90:
        a = math.radians(it.rot % 180)
        c, s = abs(math.cos(a)), abs(math.sin(a))
        w, h = c * w + s * h, s * w + c * h
    elif it.rot % 180:
        w, h = h, w
    m = max(it.inflate, it.escape) if inflated else 0.0
    return cx, cy, w / 2 + m, h / 2 + m


def pin_offset(it: Item, pin: str) -> tuple[float, float]:
    c = it.fp.centres.get(pin)
    if c is None:
        pts = it.fp.pads.get(pin)
        c = it.fp.centres[pin] = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None
    return local_to_board(*c, it.rot, it.bottom) if c else (0.0, 0.0)


def net_weight(net: str, n: int, roles: Roles) -> float:
    if net in roles.ground:
        return 0.02 if n > 6 else 0.3   # pours / planes carry big ground nets
    if net in roles.power:
        return 0.15 if n > 6 else 0.5
    return 1.0


SCOUT_FROM = 2.0  # mm: from this radius the spiral search first looks for the nearest unblocked area
SCOUT_CELL = 0.5  # mm: cell of that look-up grid


class PlacementTimeout(RuntimeError):
    """The hard time limit came before all parts had a legal spot."""


class Problem:
    def __init__(self, items: list[Item], nl: Netlist, roles: Roles, outline: tuple[float, float, float, float],
                 both_sides: bool = False, shape: list | None = None, obstacles: list | None = None, *,
                 clearance: float = 0.2, hole_clearance: float = 0.25, hole_to_hole: float = 0.25,
                 edge_clearance: float = EDGE_MARGIN, net_clearances: dict[str, float] | None = None,
                 regions: experiments.Regions | None = None,
                 openings: list | None = None, mask: tuple[float, float] | None = None,
                 board_pads: list | None = None):
        self.items, self.nl, self.roles, self.outline, self.both = items, nl, roles, outline, both_sides
        self.clearance, self.hole_clearance, self.hole_to_hole = clearance, hole_clearance, hole_to_hole
        self.edge_clearance = edge_clearance
        self.stop: float | None = None  # hard limit (a monotonic time): `_search` then raises PlacementTimeout
        self.regions = regions  # areas between the cut-outs, and the one each part belongs to
        self.pad_nets = {ref: {pin: data[0] for pin, data in p.pins.items()} for ref, p in nl.parts.items()}
        for net, nodes in nl.nets.items():
            for ref, pin in nodes:
                self.pad_nets.setdefault(ref, {}).setdefault(pin, net)
        self.net_clearances = net_clearances or {}
        # Use only as an upper bound when screening a footprint's whole pad box.
        self.part_clearances = {ref: max(clearance, max((self.net_clearances.get(net, 0.0) for net in pins.values()),
                                                        default=0.0))
                                for ref, pins in self.pad_nets.items()} if self.net_clearances else {}
        # obstacles: (side, polygon[, pads only]) frame copper / keep-outs; side False = top, True = bottom, None =
        # both. A via only clashes with pads (the dual_smd designer has vias under driver bodies), the rest with
        # the whole courtyard.
        # (closed: intersects_bbox ignores the edge back to the first point otherwise)
        self.obst = [(o[0], MPath(list(o[1]) + [o[1][0]]), (min(p[0] for p in o[1]), min(p[1] for p in o[1]),
                                          max(p[0] for p in o[1]), max(p[1] for p in o[1])), len(o) > 2 and o[2])
                     for o in obstacles or [] if len(o[1])]  # (a footprint with no outline: nothing to block)
        # (mask expansion, minimum web) of the board, where two pads can keep the copper clearance and still be too near
        # for the solder mask (geometry.mask_bridge). None: the clearance covers it, on most boards
        self.mask = None
        self.board_pads = board_pads or []  # of footprints that only the board has: (geometry, x, y, pad -> net)
        if mask:
            reach = sorted(geometry.mask_reach(g, mask[0]) for g in
                           [*(geometry.at_pose(it.fp, it.rot, it.bottom) for it in items), *(q[0] for q in self.board_pads)])
            if len(reach) > 1 and reach[-1] + reach[-2] + mask[1] > min(clearance, hole_clearance) + 1e-6:
                self.mask = mask
        self.openings = openings or []  # solder mask openings (mask.Opening)
        self.open_box = np.array([o.box for o in self.openings]).reshape(-1, 4)
        # shape: outline loops (largest = board, others = cut-outs); None = the outline rectangle
        self.shape = [MPath(lp) for lp in shape] if shape else None
        self.verts = np.array([p for lp in shape for p in lp]) if shape else None
        self.rings = [MPath(list(lp) + [lp[0]]) for lp in shape] if shape else None  # closed, for edge crossings
        self.hole_box = np.array([[*np.min(lp, 0), *np.max(lp, 0)] for lp in shape[1:]]).reshape(-1, 4) if shape else None
        self.ring_box = np.array([[*np.min(lp, 0), *np.max(lp, 0)] for lp in shape]).reshape(-1, 4) if shape else None
        self.safe = _safe_cells(self.shape, shape) if shape else None
        self.idx = {it.ref: i for i, it in enumerate(items)}
        self.nets = []  # (weight, [(item index, pin)])
        self._net_names = []
        for net, nodes in nl.nets.items():
            pins = [(self.idx[r], p) for r, p in nodes if r in self.idx]
            if len({i for i, _ in pins}) >= 2:
                w = net_weight(net, len(pins), roles)
                self.nets.append((w, pins))
                self._net_names.append(net)
        for name, refs in roles.blocks.items():  # a functional block holds together: a light net over its parts'
            pins = [(self.idx[r], "") for r in refs if r in self.idx]  # centres (no wire: left out of hpwl / RUDY)
            if len(pins) >= 2:
                self.nets.append((W_BLOCK, pins))
                self._net_names.append(BLOCK + name)
        self.pairs = [(self.idx[a], pa, self.idx[b], pb, w) for a, pa, b, pb, w in roles.pairs
                      if a in self.idx and b in self.idx]
        self.mine: list[list] = [[] for _ in items]  # item -> its nets and pairs (local_cost)
        for net in self.nets:
            for i in {j for j, _ in net[1]}:
                self.mine[i].append(net)
        self.my_pairs: list[list] = [[] for _ in items]
        for pr in self.pairs:
            for i in {pr[0], pr[2]}:
                self.my_pairs[i].append(pr)
        self.relaxed: dict[str, tuple[float, bool]] = {}  # IC -> (escape margin, other side clear) it ended with
        self._plain: dict[int, tuple] = {}   # item index -> (pose, courtyard box without margins), see _plain_box
        self._floor_rows: tuple = (None, {})  # the floors matrix of _spacing_ok and its rows as lists

    def _margin(self, it: Item) -> float:
        """The least distance from the board edge or a cut-out to the courtyard of a part."""
        return 0.0 if self.regions and self.regions.small(it.ref) else EDGE_MARGIN

    # --- exact metrics
    def pin_xy(self, i: int, pin: str) -> tuple[float, float]:
        it = self.items[i]
        ox, oy = pin_offset(it, pin)
        return it.x + ox, it.y + oy

    def hpwl(self, weighted: bool = False) -> float:
        tot = 0.0
        for (w, pins), name in zip(self.nets, self._net_names):
            if not weighted and name.startswith(BLOCK):
                continue
            xy = [self.pin_xy(i, p) for i, p in pins]
            xs, ys = [p[0] for p in xy], [p[1] for p in xy]
            tot += (w if weighted else 1.0) * (max(xs) - min(xs) + max(ys) - min(ys))
        if weighted:  # the affinity pairs too (a decoupling cap at its pin), as local_cost and the solve count them
            for a, pa, b, pb, w in self.pairs:
                (x1, y1), (x2, y2) = self.pin_xy(a, pa), self.pin_xy(b, pb)
                tot += w * math.hypot(x1 - x2, y1 - y2)
        return tot

    def local_cost(self, i: int) -> float:
        """Weighted wirelength of item i's nets + its affinity pairs (for rotation / side choice)."""
        c = 0.0
        for w, pins in self.mine[i]:
            xs, ys = zip(*(self.pin_xy(j, p) for j, p in pins))
            c += w * (max(xs) - min(xs) + max(ys) - min(ys))
        for a, pa, b, pb, w in self.my_pairs[i]:
            (x1, y1), (x2, y2) = self.pin_xy(a, pa), self.pin_xy(b, pb)
            c += w * math.hypot(x1 - x2, y1 - y2)
        return c

    def cost_of_moving(self, i: int):
        """local_cost(i) as a function of item i's position alone: the other pins of its nets are boxed once (they
        stay put while it moves), so each try costs only its own pins. Same value as local_cost."""
        it = self.items[i]
        nets = []
        for w, pins in self.mine[i]:
            other = [self.pin_xy(j, p) for j, p in pins if j != i]
            box = (min(q[0] for q in other), max(q[0] for q in other), min(q[1] for q in other),
                   max(q[1] for q in other)) if other else None
            nets.append((w, box, [pin_offset(it, p) for j, p in pins if j == i]))
        pairs = [(w, pin_offset(it, pa if a == i else pb), self.pin_xy(b, pb) if a == i else self.pin_xy(a, pa))
                 if a != b else None for a, pa, b, pb, w in self.my_pairs[i]]
        if any(p is None for p in pairs):  # (a pair within the part: rare, fall back)
            return lambda: self.local_cost(i)

        def cost() -> float:
            c = 0.0
            for w, box, mine in nets:
                xs = [it.x + o[0] for o in mine]
                ys = [it.y + o[1] for o in mine]
                if box:
                    xs += [box[0], box[1]]
                    ys += [box[2], box[3]]
                c += w * (max(xs) - min(xs) + max(ys) - min(ys))
            for w, o, (x2, y2) in pairs:
                c += w * math.hypot(it.x + o[0] - x2, it.y + o[1] - y2)
            return c
        return cost

    # --- smooth solve
    def solve(self, iters: int = 1500, seed: int = 0, lam0: float = 0.05, lam1: float = 200.0, lr: float | None = None,
              init: bool = True, release: bool = False, deadline: float | None = None) -> None:
        """release: designer's parts not on hold move too, pulled back to their spot (the fine solve, after the
        rest settled round them: in the coarse one, overlap forces of up to 500x shove a big module across the board)."""
        torch.manual_seed(seed)
        rng = np.random.default_rng(seed)
        X0, Y0, X1, Y1 = self.outline
        n = len(self.items)
        if not any(not it.fixed for it in self.items):  # nothing to place (every part pinned by the frame)
            return
        mov = torch.tensor([not it.fixed and not (it.anchor and (it.hold or not release)) for it in self.items])
        if init:
            for it in self.items:
                if it.anchor:
                    it.x, it.y = it.anchor
                elif not it.fixed:
                    it.x, it.y = rng.uniform(X0 + 0.3 * (X1 - X0), X1 - 0.3 * (X1 - X0)), \
                        rng.uniform(Y0 + 0.3 * (Y1 - Y0), Y1 - 0.3 * (Y1 - Y0))
        pos = torch.tensor([[it.x, it.y] for it in self.items], dtype=torch.float64, requires_grad=True)
        side = torch.tensor([0.0 if it.bottom else 1.0 for it in self.items], dtype=torch.float64)
        logit = torch.zeros(n, dtype=torch.float64, requires_grad=True) if self.both else None
        flip = torch.tensor([it.may_flip and not it.fixed for it in self.items], dtype=torch.bool)
        if logit is not None:
            with torch.no_grad():
                logit[flip] = 0.5
        geo = torch.tensor([rect(it) for it in self.items], dtype=torch.float64)  # cx cy hw hh
        tht = torch.tensor([it.fp.tht for it in self.items], dtype=torch.bool)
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
        stack_pair = torch.tensor([self.items[a].ref in self.roles.stack and self.items[b].ref in self.roles.stack[self.items[a].ref]
                                   for a, _, b, _, _ in self.pairs], dtype=torch.bool)
        edge = torch.tensor([it.ref in self.roles.edge for it in self.items])
        corner = torch.tensor([it.ref in self.roles.corner for it in self.items])
        iu = torch.triu_indices(n, n, 1)
        anc = torch.tensor([bool(it.anchor) and release and not it.hold for it in self.items])
        A = torch.tensor([it.anchor or (0.0, 0.0) for it in self.items], dtype=torch.float64)
        opt = torch.optim.Adam([pos] + ([logit] if logit is not None else []),
                               lr=lr or 0.01 * math.hypot(X1 - X0, Y1 - Y0))
        big = 1e9
        dens = self._density(geo, tht) if self.density else None

        def lse(v, m):
            v = torch.where(m, v, torch.tensor(-big, dtype=v.dtype))
            return GAMMA * torch.logsumexp(v / GAMMA, dim=1)

        for t in range(iters):
            if deadline is not None and t % 16 == 0 and time.monotonic() >= deadline:
                break
            lam = lam0 * (lam1 / lam0) ** (t / max(1, iters - 1))
            opt.zero_grad()
            p = torch.where(mov[:, None], pos, pos.detach())
            xy = p[ni] + off
            wl = (wts * (lse(xy[..., 0], msk) + lse(-xy[..., 0], msk) + lse(xy[..., 1], msk) + lse(-xy[..., 1], msk))).sum()
            if len(pw):
                q = p[pa[:, 1]] + po[:, 2:]  # a pair is (follower, ..., what it follows, ...): with PAIR_DETACH the
                d = (p[pa[:, 0]] + po[:, :2]) - (q.detach() if PAIR_DETACH else q)  # cap follows its IC, never drags it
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
                if len(pw):  # a pin's satellite on the other side needs a via right under the pin: prefer its side
                    same_side = 0.5 * pw * (s[pa[:, 0]] - s[pa[:, 1]]).abs()
                    # ... except a power-stage driver, which goes under its switches (shortest gate loops)
                    same_side = torch.where(stack_pair, 2.0 * pw * (1 - (s[pa[:, 0]] - s[pa[:, 1]]).abs()), same_side)
                    bottom_cost = bottom_cost + same_side.sum()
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
            hint = W_ANCHOR * torch.sqrt(((p - A)[anc] ** 2).sum(1) + 0.01).sum() if anc.any() else 0.0
            loss = wl + lam * (ov + 10 * bnd) + 5 * (ed + cn) + bottom_cost + hint
            if dens is not None:
                loss = loss + max(lam, DENSITY_FLOOR) * W_DENSITY * dens(c, s if logit is not None else side)
            loss.backward()
            opt.step()
            if TRACE is not None and t % 10 == 0:
                TRACE("solve", self, pos.detach())
        with torch.no_grad():
            for k, it in enumerate(self.items):
                if not it.fixed:
                    it.x, it.y = float(pos[k, 0]), float(pos[k, 1])
                    if logit is not None and bool(flip[k]):
                        it.bottom = float(torch.sigmoid(logit[k])) < 0.5

    def macro_search(self, held: list[Item], sweeps: int = 2, deadline: float | None = None) -> None:
        """Discrete global move the smooth solve cannot make: each big part, with the small parts it owns carried
        along, tries a grid of legal spots (against fixed parts, obstacles and the shape; held parts placed so far)
        and keeps the cheapest weighted wirelength of its group's nets and pairs. A solve starts from one clump, so a
        big IC tends to stay mid-board when its connectors want it at one side (mushak's U6). After `deadline` the
        rest of the big parts stay where they are."""
        X0, Y0, X1, Y1 = self.outline
        step = max(1.0, min(X1 - X0, Y1 - Y0) / 12)
        fixed = [_occ(q) for q in self.items if q.fixed]
        hi = {id(it) for it in held}
        for _ in range(sweeps):
            for it in held:
                if deadline is not None and time.monotonic() >= deadline:
                    return
                if it.anchor:  # a designer's spot (or a held connector) is not the search's to move
                    continue
                g = [self.idx[it.ref]] + [k for k, q in enumerate(self.items) if not q.fixed and id(q) not in hi
                                         and self.roles.owner.get(q.ref, ("",))[0] == it.ref]
                gs = set(g)
                nets = list({id(n): n for k in g for n in self.mine[k]}.values())
                pairs = [pr for pr in self.pairs if pr[0] in gs or pr[2] in gs]

                def cost() -> float:
                    c = 0.0
                    for w, pins in nets:
                        px, py = zip(*(self.pin_xy(j, p) for j, p in pins))
                        c += w * (max(px) - min(px) + max(py) - min(py))
                    for a, pa, b, pb, w in pairs:
                        (x1, y1), (x2, y2) = self.pin_xy(a, pa), self.pin_xy(b, pb)
                        c += w * math.hypot(x1 - x2, y1 - y2)
                    return c
                home = [(self.items[k].x, self.items[k].y, self.items[k].rot) for k in g]
                others = fixed + [_occ(q) for q in held if q is not it]

                def put(x: float, y: float, dr: int) -> None:  # the group, turned dr about the IC, IC origin at x, y
                    for k, (hx, hy, hr) in zip(g, home):
                        ox, oy = local_to_board(hx - home[0][0], hy - home[0][1], dr, False)
                        q = self.items[k]
                        q.x, q.y, q.rot = x + ox, y + oy, (hr + dr) % 360
                best = (cost() if self._free(it, it.x, it.y, others) else math.inf, it.x, it.y, 0)  # an illegal home can't win
                turns = (0, 90, 180, 270) if MACRO_ROT and it.ref not in self.roles.edge and not it.anchor else (0,)
                # nowhere legal on the grid (crowded board, big margins: pico-ice's U2 / U3 / U6): a 3x finer grid
                # rather than an illegal spot the legaliser then drags far from what it connects to
                for f in (1, 3):
                    if f > 1 and best[0] < math.inf:
                        break
                    for dr in turns:
                        for x in np.arange(X0 + step / f / 2, X1, step / f):
                            for y in np.arange(Y0 + step / f / 2, Y1, step / f):
                                put(x, y, dr)
                                if self._free(it, x, y, others):
                                    best = min(best, (cost(), x, y, dr))
                put(*best[1:])

    density = True  # spread parts to a target fill in solve()

    def _density(self, geo, tht):
        """Whitespace spreading (ePlace-lite): each part's courtyard area spread over the bins it overlaps (boxes at
        least 1.5 bins wide, so a part inside one bin still feels the gradient), per side; penalty = squared
        overflow over target x the bin's on-board area. Returns f(centres, top-ness) -> penalty in mm^2."""
        X0, Y0, X1, Y1 = self.outline
        n = len(self.items)
        b = min(5.0, max(1.0, math.sqrt((X1 - X0) * (Y1 - Y0) / max(n, 1))))
        nx, ny = max(1, math.ceil((X1 - X0) / b)), max(1, math.ceil((Y1 - Y0) / b))
        ex = torch.tensor([X0 + b * k for k in range(nx + 1)], dtype=torch.float64)
        ey = torch.tensor([Y0 + b * k for k in range(ny + 1)], dtype=torch.float64)
        inside = np.ones((nx, ny))
        if self.shape:  # on-board share of each bin, 4 x 4 samples
            u = (np.arange(4) + 0.5) / 4
            sx = (X0 + b * (np.arange(nx)[:, None] + u[None])).ravel()
            sy = (Y0 + b * (np.arange(ny)[:, None] + u[None])).ravel()
            gx, gy = np.meshgrid(sx, sy, indexing="ij")
            pts = np.stack([gx.ravel(), gy.ravel()], 1)
            ok = self.shape[0].contains_points(pts)
            for h in self.shape[1:]:
                ok &= ~h.contains_points(pts)
            inside = ok.reshape(nx, 4, ny, 4).mean((1, 3))
        cap_area = float(inside.sum()) * b * b * (2 if self.both else 1)
        area = 4 * geo[:, 2] * geo[:, 3]
        util = float((area * torch.where(tht & self.both, 2.0, 1.0)).sum()) / max(cap_area, 1e-9)
        target = max(min(DENSITY_MAX, DENSITY_SLACK * util), 1.05 * util)
        cap = torch.tensor(inside * b * b * target, dtype=torch.float64)
        hw, hh = geo[:, 2].clamp(min=0.75 * b), geo[:, 3].clamp(min=0.75 * b)
        scale = area / (4 * hw * hh)
        fixed = torch.tensor([it.fixed for it in self.items])

        def ov(c, h, e):  # (n, bins) overlap length of [c - h, c + h] with each bin
            return torch.relu(torch.minimum(c[:, None] + h[:, None], e[None, 1:]) - torch.maximum(c[:, None] - h[:, None], e[None, :-1]))

        def f(c, top):
            c = torch.where(fixed[:, None], c.detach(), c)
            ax, ay = ov(c[:, 0], hw, ex) * scale[:, None], ov(c[:, 1], hh, ey)
            wt = torch.where(tht, 1.0, top) if self.both else torch.ones_like(top)
            pen = (torch.relu(ax.T @ (ay * wt[:, None]) - cap) ** 2).sum()
            if self.both:
                wb = torch.where(tht, 1.0, 1 - top)
                pen = pen + (torch.relu(ax.T @ (ay * wb[:, None]) - cap) ** 2).sum()
            return pen / (b * b)
        return f

    # --- discrete steps
    def choose_rotations(self, sweeps: int = 2) -> None:
        X0, Y0, X1, Y1 = self.outline
        for _ in range(sweeps):
            for i, it in enumerate(self.items):
                if it.fixed or it.anchor:  # (a designer's part keeps the rotation it was drawn with)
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

    def _free(self, it: Item, x: float, y: float, others, pad_neighbors=None, around=None) -> bool:
        b = _box(it, x, y)
        X0, Y0, X1, Y1 = self.outline
        m = self._margin(it)
        if b[0] < X0 + m - 1e-6 or b[1] < Y0 + m - 1e-6 or b[2] > X1 - m + 1e-6 or b[3] > Y1 - m + 1e-6:
            return False
        geom = geometry.at_pose(it.fp, it.rot, it.bottom)
        pbox = geometry.moved(geom.box, x, y)
        if self.regions and not self.regions.accepts(it.ref, [p.box for p in geom.pads], (x, y)).all():
            return False
        net = self.pad_nets.get(it.ref, {})
        clearance = self.part_clearances.get(it.ref, self.clearance)
        pads = None
        for side, path, e, pads_only in self.obst:
            if side is not None and side != it.bottom and not (it.fp.tht or geom.back):
                continue
            if side is not None and side != it.bottom and not pads_only:
                pads_only = "poly"  # other side, met only because the part is THT: only its pins come through
            if pads_only:  # True: a via, its extent is the obstacle; "poly": a pour or track keep-out a body may
                # overlap, only pads may not (dual_smd's gate resistors sit over the LS pour's edge)
                back = side is not None and side != it.bottom and bool(geom.back)
                if isinstance(pads_only, tuple) and pads_only[0] == "copper":
                    half_width = pads_only[1]
                    gap = max(self.clearance, geom.clearance, self.hole_clearance if geom.hole else 0.0)
                    if not _hit(geometry.moved(pbox, 0, 0, half_width + max(gap, clearance)), e):
                        continue
                    layer = geometry.LAYER_BITS["B.Cu" if side else "F.Cu"]
                    side_pads = []
                    for p in geom.pads:
                        if not back or p.layers & layer:
                            pad_gap = max(gap, self.net_clearances.get(net.get(p.number), 0.0))
                            side_pads.append(geometry.moved(p.box, x, y, half_width + pad_gap))
                        elif p.hole:
                            side_pads.append(geometry.moved(p.hole.box, x, y, half_width + gap))
                else:
                    if not _hit(pbox, e):
                        continue
                    if pads is None:
                        pads = [geometry.moved(p.box, x, y) for p in geom.pads]
                    side_pads = [geometry.moved(r, x, y) for r in geom.back] if back else pads
                near = [q for q in side_pads if q[0] < e[2] and e[0] < q[2] and q[1] < e[3] and e[1] < q[3]]
                if near and (pads_only is True or any(path.intersects_bbox(Bbox([[q[0], q[1]], [q[2], q[3]]]), filled=True)
                                                      for q in near)):
                    return False
            elif _hit(b, e) and path.intersects_bbox(Bbox([[b[0], b[1]], [b[2], b[3]]]), filled=True):
                return False
        if self.openings and self._bridges(geom, pbox, x, y, net, *(around or (others, {}))):
            return False
        mine = _through(it, x, y)
        owner = self.roles.owner.get(it.ref, ("",))[0]
        for q in others:
            if q[4] == it.bottom or it.fp.back_courtyard or q[11]:
                owned = q[7] == owner or self.roles.owner.get(q[7], ("",))[0] == it.ref
                g = 0.0 if owned else GAP
                if b[0] < q[2] + g and q[0] < b[2] + g and b[1] < q[3] + g and q[1] < b[3] + g:
                    return False
                continue
            if it.fp.tht and q[5]:  # two THT parts, one each side: only their pads meet (faderbuddy's test points)
                continue
            # other side: only THT pads and a fine-pitch IC's pin centres (+ via ring) must stay uncovered, bodies
            # may overlap (faderbuddy's SMD parts sit under its fader)
            if q[6] and any(_hit(b, r) for r in q[6]) or mine and any(_hit(q, r) for r in mine):
                return False
        if self.mask and any(geometry.mask_bridge(geom, g, gx - x, gy - y, net, names, *self.mask)
                             for g, gx, gy, names in self.board_pads):
            return False
        if geom.pads:
            if not self._pads_in_board(geom, pbox, geometry.moved(b, 0, 0, m), x, y):
                return False
            for q in others if pad_neighbors is None else pad_neighbors:
                other = q[10]
                if not other.pads or not (geom.layers & other.layers or geom.hole or other.hole):
                    continue
                reach = geometry.pair_reach(geom, other, max(clearance, self.part_clearances.get(q[7], self.clearance)),
                                            self.hole_clearance, self.hole_to_hole)
                if geometry.clash(
                        geom, other, q[8] - x, q[9] - y, net, self.pad_nets.get(q[7], {}),
                        self.net_clearances, self.clearance, reach, self.hole_clearance, self.hole_to_hole):
                    return False
                if self.mask and geometry.mask_bridge(geom, other, q[8] - x, q[9] - y, net,
                                                      self.pad_nets.get(q[7], {}), *self.mask):
                    return False
        return self.shape is None or self._in_shape(b, m)  # (last: the dearest test)

    def _bridges(self, geom, pbox, x, y, net, others, known: dict) -> bool:
        """Whether the pads would bring a second net to a solder mask opening (see mask.py). others: the placed parts.
        known: the nets that they and the frame have at each opening, filled on demand."""
        b = self.open_box
        for k in np.flatnonzero((b[:, 0] <= pbox[2]) & (b[:, 2] >= pbox[0]) & (b[:, 1] <= pbox[3]) & (b[:, 3] >= pbox[1])):
            o = self.openings[k]
            layer = geometry.LAYER_BITS["B.Cu" if o.bottom else "F.Cu"]

            def nets(g, gx, gy, names):
                return {n for p in g.pads if p.layers & layer and (n := names.get(p.number)) and
                        geometry.hits(o.box, p.box, gx, gy) and any(o.meets(c, gx, gy) for c in p.copper)}

            mine = nets(geom, x, y, net)
            if not mine:
                continue
            if k not in known:
                known[k] = set(o.nets).union(*(nets(q[10], q[8], q[9], self.pad_nets.get(q[7], {})) for q in others
                                               if geometry.hits(o.box, q[10].box, q[8], q[9])))
            if mine - known[k] and (known[k] or len(mine) > 1):
                return True
        return False

    def _pads_in_board(self, geom, pbox, checked, x, y) -> bool:
        # Usually the already-checked box (the courtyard and its margin) covers the board-edge margin required by
        # every pad and drill.
        margin = max(self.edge_clearance, EDGE_MARGIN if geom.hole else 0.0)
        if _contains(checked, geometry.moved(pbox, 0, 0, margin)):
            return True
        for p in geom.pads:
            for s, m in [(s, self.edge_clearance) for s in p.copper] + ([(p.hole, margin)] if p.hole else []):
                b = geometry.moved(s.box, x, y)
                if not _contains(self.outline, geometry.moved(b, 0, 0, m), tol=geometry.TOL):
                    return False
                if self.shape is not None and not self._in_shape(b, m):
                    return False
        return True

    def _in_shape(self, b, margin: float = EDGE_MARGIN) -> bool:
        gx, gy, c, bad = self.safe  # one box (refine asks millions of times): the safe-cell lookup without numpy
        m = margin
        i0, i1 = int((b[0] - m - gx) // c), int((b[2] + m - gx) // c)
        j0, j1 = int((b[1] - m - gy) // c), int((b[3] + m - gy) // c)
        if i0 >= 0 and j0 >= 0 and i1 < bad.shape[0] - 1 and j1 < bad.shape[1] - 1 and \
                bad[i1 + 1, j1 + 1] - bad[i0, j1 + 1] - bad[i1 + 1, j0] + bad[i0, j0] == 0:
            return True
        return bool(self._in_shape_many(np.array([b], float), margin)[0])

    def _in_shape_many(self, B, margin: float = EDGE_MARGIN) -> np.ndarray:
        """Per box row (x0, y0, x1, y1), grown by the edge margin: inside the board loop, outside every cut-out,
        no outline vertex inside."""
        m = margin
        x0, y0, x1, y1 = B[:, 0] - m, B[:, 1] - m, B[:, 2] + m, B[:, 3] + m
        (gx, gy, c, bad), sure = self.safe, None
        i0, i1 = np.floor((x0 - gx) / c).astype(int), np.floor((x1 - gx) / c).astype(int)
        j0, j1 = np.floor((y0 - gy) / c).astype(int), np.floor((y1 - gy) / c).astype(int)
        grid = (i0 >= 0) & (j0 >= 0) & (i1 < bad.shape[0] - 1) & (j1 < bad.shape[1] - 1)
        if grid.any():  # boxes on cells no edge touches, inside the board: no exact test needed
            k = np.nonzero(grid)[0]
            n = bad[i1[k] + 1, j1[k] + 1] - bad[i0[k], j1[k] + 1] - bad[i1[k] + 1, j0[k]] + bad[i0[k], j0[k]]
            sure = np.zeros(len(B), bool)
            sure[k[n == 0]] = True
            if sure.all():
                return sure
            ok = self._in_shape_exact(x0[~sure], y0[~sure], x1[~sure], y1[~sure])
            sure[~sure] = ok
            return sure
        return self._in_shape_exact(x0, y0, x1, y1)

    def _in_shape_exact(self, x0, y0, x1, y1) -> np.ndarray:
        corners = np.stack([np.stack(c, 1) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1),
                                                       ((x0 + x1) / 2, (y0 + y1) / 2))], 1).reshape(-1, 2)
        ok = self.shape[0].contains_points(corners).reshape(-1, 5).all(1)
        hb = self.hole_box  # only cut-outs whose box meets some box
        for h, e in zip(self.shape[1:], hb):
            if (x0.min() <= e[2]) & (e[0] <= x1.max()) & (y0.min() <= e[3]) & (e[1] <= y1.max()):
                ok &= ~h.contains_points(corners).reshape(-1, 5).any(1)
        v = self.verts
        idx = np.nonzero(ok)[0]
        for c in range(0, len(idx), 2048):  # (chunks keep the box x vertex table small)
            j = idx[c:c + 2048]
            ok[j] = ~((v[None, :, 0] > x0[j, None]) & (v[None, :, 0] < x1[j, None]) &
                      (v[None, :, 1] > y0[j, None]) & (v[None, :, 1] < y1[j, None])).any(1)
        # An edge passing right through (a thin slot with both ends outside the box). Only a loop whose own box
        # meets the box can do that. Before, every box asked every loop: on a board with many holes (am32: 24
        # loops) that was a third of the placement time.
        idx = np.nonzero(ok)[0]
        if len(idx):
            rb = self.ring_box
            meets = (x0[idx, None] <= rb[None, :, 2]) & (rb[None, :, 0] <= x1[idx, None]) & \
                    (y0[idx, None] <= rb[None, :, 3]) & (rb[None, :, 1] <= y1[idx, None])
            for j, near in zip(idx, meets):
                bb = Bbox([[x0[j], y0[j]], [x1[j], y1[j]]])
                ok[j] = not any(self.rings[k].intersects_bbox(bb, filled=False) for k in np.flatnonzero(near))
        return ok

    def _find(self, it: Item, rmax: float, step: float, placed) -> tuple[float, float] | None:
        band = EDGE_BAND if it.ref in self.roles.edge and not overhangs(it, self.outline) else None
        spot = self._search(it, rmax, step, placed, band=band)  # a connector keeps to the edge, else anywhere
        if spot is None and band:
            spot = self._search(it, rmax, step, placed)
        if spot is None and not it.anchor and it.ref not in self.roles.edge and not it.escape and not it.clear_other:
            # turned for wirelength, it may fit (tried once its escape room is gone: each try scans the whole board)
            r0 = it.rot  # nowhere (a Pico module across a 57 mm board): the other quarter turns
            for r in ((r0 + d) % 360 for d in (90, 180, 270)):
                it.rot = r
                if (spot := self._search(it, rmax, step, placed)) is not None:
                    break
            else:
                it.rot = r0
        if spot is None and (it.may_flip or self.both and it.fp.tht and it.kind not in ("connector", "mount")):
            # no room on its side: try the other one (a THT part too, as a last resort: faderbuddy's test points)
            it.bottom = not it.bottom
            spot = self._search(it, rmax, step, placed)
            if spot is None:
                it.bottom = not it.bottom
        return spot

    def _search(self, it: Item, rmax: float, step: float, placed, rings: int = 8,
                band: float | None = None) -> tuple[float, float] | None:
        """First legal spot on the spiral around the part, nearest first."""
        return next(self._spots(it, it.x, it.y, rmax, step, placed, rings, band, self.stop), None)

    def _spots(self, it: Item, ox: float, oy: float, rmax: float, step: float, placed, rings: int = 8,
               band: float | None = None, stop: float | None = None):
        """Legal spots on rings around (ox, oy) (0.05 mm snapped), nearest first: the points `_free` passes, but
        whole batches of rings are screened with numpy (bounds, courtyard overlaps, pin-clear rule) and only the
        survivors get the exact shape / obstacle test."""
        X0, Y0, X1, Y1 = self.outline
        m = self._margin(it)
        cx, cy, hw, hh = rect(it)
        P = np.array([q[:4] for q in placed]).reshape(-1, 4)
        # Reserve the union of the courtyard bounds on both faces for parts
        # with an explicit opposite-side courtyard (e.g. M.2 edge fingers).
        hard = np.array([q[4] == it.bottom or it.fp.back_courtyard or q[11] for q in placed], bool)
        soft = ~hard  # other side: only what reaches through (_through) must stay clear
        if it.fp.tht:  # (THT against THT is pads against pads: left to _free)
            soft &= ~np.array([bool(q[5]) for q in placed], bool).reshape(-1)
        qpins = np.array([r for q, s in zip(placed, soft) if s and q[6] for r in q[6]]).reshape(-1, 4)
        mine = np.array(_through(it, 0.0, 0.0) or []).reshape(-1, 4)
        Ps = P[soft]
        # a satellite may touch its owner's courtyard (KiCad only forbids overlap; dual_smd's gate resistors sit 0.05 mm
        # from their FETs, decoupling caps hug their IC)
        owner = self.roles.owner.get(it.ref, ("",))[0]
        G = np.array([0.0 if q[7] == owner or self.roles.owner.get(q[7], ("",))[0] == it.ref else GAP for q in placed])
        # Ordinary pads on opposite layers cannot interact. On the same side, pads well inside both courtyards
        # are already clear once the courtyards pass the screen below.
        geom = geometry.at_pose(it.fp, it.rot, it.bottom)
        court = _box(it, 0.0, 0.0)
        pad_neighbors, pad_bounds = [], []
        clearance = self.part_clearances.get(it.ref, self.clearance)
        for q in placed if geom.pads else ():
            other = q[10]
            if not other.pads or not (geom.layers & other.layers or geom.hole or other.hole):
                continue
            gap = geometry.pair_reach(geom, other, max(clearance, self.part_clearances.get(q[7], self.clearance)),
                                      self.hole_clearance, self.hole_to_hole)
            if self.mask:
                gap = max(gap, geometry.mask_reach(geom, self.mask[0]) + geometry.mask_reach(other, self.mask[0])
                          + self.mask[1])
            if q[4] == it.bottom and _contains(court, geometry.moved(geom.box, 0, 0, gap / 2)) and \
                    _contains(q, geometry.moved(other.box, q[8], q[9], gap / 2)):
                continue
            pad_neighbors.append(q)
            pad_bounds.append(geometry.moved(other.box, q[8], q[9], gap))
        pad_bounds = np.asarray(pad_bounds).reshape(-1, 4)
        Ph, Gh = P[hard], G[hard]
        if len(Ph):  # (nearest to the start first: the order does not change which points pass)
            near = np.argsort(np.hypot((Ph[:, 0] + Ph[:, 2]) / 2 - ox - cx, (Ph[:, 1] + Ph[:, 3]) / 2 - oy - cy),
                              kind="stable")
            Ph, Gh = Ph[near], Gh[near]
        home = self.regions.limits(it.ref, [p.box for p in geom.pads]) if self.regions else None
        around = (placed, {})
        r, n, scouted, live, cells = 0.0, 0, False, None, None
        while True:
            if stop is not None and time.monotonic() >= stop:
                raise PlacementTimeout
            if not scouted and r >= SCOUT_FROM:  # no spot near: leave out the rings that no point can pass
                scouted = True
                live, cells = self._open_rings(it, ox, oy, Ph, Gh, hw, hh, cx, cy, step, rmax, home)
                if not live.any():
                    return
            chunk = 16
            batch = []
            while len(batch) < rings:  # up to `rings` rings per batch
                if r > rmax + 1e-9:
                    break
                if live is not None and not (live[n] if n < len(live) else False):
                    r += step
                    n += 1
                    continue
                a = 2 * math.pi * np.arange(max(1, int(2 * math.pi * r / step))) / max(1, int(2 * math.pi * r / step))
                batch.append(np.stack([np.round((ox + r * np.cos(a)) / 0.05) * 0.05,
                                       np.round((oy + r * np.sin(a)) / 0.05) * 0.05], 1))
                r += step
                n += 1
            if not batch:
                return
            xy = np.concatenate(batch)
            b0, b1 = xy[:, 0] + cx - hw, xy[:, 1] + cy - hh
            b2, b3 = xy[:, 0] + cx + hw, xy[:, 1] + cy + hh
            ok = (b0 >= X0 + m - 1e-6) & (b1 >= Y0 + m - 1e-6) & (b2 <= X1 - m + 1e-6) & (b3 <= Y1 - m + 1e-6)
            if home:  # a small region: most of the board is outside it
                ok &= (xy[:, 0] >= home[0]) & (xy[:, 1] >= home[1]) & (xy[:, 0] <= home[2]) & (xy[:, 1] <= home[3])
            if band is not None:  # courtyard within `band` of some side of the outline box
                ok &= np.minimum(np.minimum(b0 - X0, b1 - Y0), np.minimum(X1 - b2, Y1 - b3)) <= band
            if len(P) and ok.any():
                # Test only the points that passed the bounds: on a full scan most ring points lie outside the
                # board, and the tests below cost one row per point and one column per placed part. Narrow the
                # rows step by step, and use only the parts that can collide (the same side).
                k = np.flatnonzero(ok)
                if cells is not None:  # points inside a cell that a courtyard covers whole: out at once
                    blocked, lo_x, lo_y, g = cells
                    i = np.floor((xy[k, 0] - lo_x) / g).astype(int)
                    j = np.floor((xy[k, 1] - lo_y) / g).astype(int)
                    inside = (i >= 0) & (j >= 0) & (i < blocked.shape[0]) & (j < blocked.shape[1])
                    inside[inside] = blocked[i[inside], j[inside]]
                    k = k[~inside]
                lo = 0
                while lo < len(Ph) and len(k):  # nearest parts first: most points die on the first few
                    Pc, Gc = Ph[lo:lo + chunk], Gh[lo:lo + chunk]
                    lo += chunk
                    chunk *= 4
                    ov = (b0[k, None] < Pc[None, :, 2] + Gc) & (Pc[None, :, 0] < b2[k, None] + Gc) & \
                         (b1[k, None] < Pc[None, :, 3] + Gc) & (Pc[None, :, 1] < b3[k, None] + Gc)
                    k = k[~ov.any(1)]
                if len(qpins) and len(k):  # other-side THT pads / fine-pitch pins must not meet my courtyard
                    k = k[~((qpins[None, :, 0] <= b2[k, None]) & (qpins[None, :, 2] >= b0[k, None]) &
                            (qpins[None, :, 1] <= b3[k, None]) & (qpins[None, :, 3] >= b1[k, None])).any(1)]
                if len(mine) and len(Ps) and len(k):  # nor mine an other-side courtyard
                    x, y = xy[k, None, None, 0], xy[k, None, None, 1]
                    k = k[~((mine[None, :, None, 0] + x <= Ps[None, None, :, 2]) &
                            (mine[None, :, None, 2] + x >= Ps[None, None, :, 0]) &
                            (mine[None, :, None, 1] + y <= Ps[None, None, :, 3]) &
                            (mine[None, :, None, 3] + y >= Ps[None, None, :, 1])).any((1, 2))]
                ok = np.zeros(len(ok), bool)
                ok[k] = True
            cand = np.nonzero(ok)[0]
            if self.regions:
                cand = cand[self.regions.accepts(it.ref, [p.box for p in geom.pads], xy[cand])]
            for part in (cand[:16], cand[16:]):  # the nearest few exactly, then the rest (a part that fits nowhere:
                if self.shape is not None and len(part) > 16:  # a curved outline refuses thousands) shape-screened
                    part = part[self._in_shape_many(np.stack([b0, b1, b2, b3], 1)[part], m)]
                if len(pad_bounds):
                    pad_xy = xy[part]
                    a, b, c, d = geom.box
                    near = ((pad_xy[:, :1] + a <= pad_bounds[:, 2]) & (pad_xy[:, :1] + c >= pad_bounds[:, 0]) &
                            (pad_xy[:, 1:] + b <= pad_bounds[:, 3]) & (pad_xy[:, 1:] + d >= pad_bounds[:, 1]))
                else:
                    near = [()] * len(part)
                for i, near_i in zip(part, near):
                    neighbors = (pad_neighbors[j] for j in np.flatnonzero(near_i)) if len(near_i) else ()
                    if self._free(it, float(xy[i, 0]), float(xy[i, 1]), (), neighbors, around):
                        yield float(xy[i, 0]), float(xy[i, 1])

    def _open_rings(self, it: Item, ox: float, oy: float, Ph, Gh, hw, hh, cx, cy, step: float, rmax: float,
                    home=None):
        """Which rings (by number, radius `n * step`) of the spiral around (ox, oy) can hold a point that passes the
        bounds and courtyard screens of `_spots`: a boolean array, with the blocked cells. Cells of a coarse grid
        over the allowed centre positions are marked blocked when one courtyard of the same side covers the whole
        cell; a ring is left out when no other cell lies within reach of it. The test is cautious (margins of
        1e-6 mm, the snap of 0.05 mm), so no passing point is left out."""
        X0, Y0, X1, Y1 = self.outline
        m = self._margin(it)
        lo_x, hi_x = X0 + m - 1e-6 - cx + hw - 0.1, X1 - m + 1e-6 - cx - hw + 0.1
        lo_y, hi_y = Y0 + m - 1e-6 - cy + hh - 0.1, Y1 - m + 1e-6 - cy - hh + 0.1
        if home:  # the box that holds the region of the part (Regions.limits)
            lo_x, hi_x = max(lo_x, home[0] - 0.1), min(hi_x, home[2] + 0.1)
            lo_y, hi_y = max(lo_y, home[1] - 0.1), min(hi_y, home[3] + 0.1)
        nr = int(rmax / step) + 4
        if lo_x > hi_x or lo_y > hi_y:
            return np.zeros(nr, bool), None
        g = SCOUT_CELL
        nx, ny = int(math.ceil((hi_x - lo_x) / g)) + 1, int(math.ceil((hi_y - lo_y) / g)) + 1
        blocked = np.zeros((nx, ny), bool)
        if len(Ph):
            e = 1e-6  # a cell counts as covered only when inside the open box of overlap, with margin
            ax0, ax1 = Ph[:, 0] - Gh - cx - hw + e, Ph[:, 2] + Gh - cx + hw - e
            ay0, ay1 = Ph[:, 1] - Gh - cy - hh + e, Ph[:, 3] + Gh - cy + hh - e
            i0 = np.maximum(np.ceil((ax0 - lo_x) / g), 0).astype(int)
            i1 = np.minimum(np.floor((ax1 - lo_x) / g) - 1, nx - 1).astype(int)
            j0 = np.maximum(np.ceil((ay0 - lo_y) / g), 0).astype(int)
            j1 = np.minimum(np.floor((ay1 - lo_y) / g) - 1, ny - 1).astype(int)
            for a, b, c, d in zip(i0.tolist(), i1.tolist(), j0.tolist(), j1.tolist()):
                if a <= b and c <= d:
                    blocked[a:b + 1, c:d + 1] = True
        free = np.argwhere(~blocked)
        dx = np.abs(lo_x + (free[:, 0] + 0.5) * g - ox)
        dy = np.abs(lo_y + (free[:, 1] + 0.5) * g - oy)
        near = np.hypot(np.maximum(dx - g / 2, 0.0), np.maximum(dy - g / 2, 0.0)) - 0.1
        far = np.hypot(dx + g / 2, dy + g / 2) + 0.1
        i0 = np.clip(np.floor(near / step).astype(int) - 1, 0, nr)
        i1 = np.clip(np.ceil(far / step).astype(int) + 1, 0, nr)
        span = np.bincount(i0, minlength=nr + 2)[:nr + 2] - np.bincount(i1 + 1, minlength=nr + 2)[:nr + 2]
        return np.cumsum(span)[:nr] > 0, (blocked, lo_x, lo_y, g)

    def legalize(self, step: float = 0.25, deadline: float | None = None) -> list[str]:
        """Greedy: fixed first, then edge / corner parts, then largest first; each goes to the nearest free spot
        (spiral search; a fine-pitch IC that fits nowhere steps its own escape room down). Returns refs that
        found no place. The first pass runs past `deadline` (a monotonic time), because it gives the legal layout,
        but not past `self.stop` (PlacementTimeout). After `deadline` no repeat pass starts, and the layout of the
        last full pass stays, with its failed refs."""
        X0, Y0, X1, Y1 = self.outline
        rmax = math.hypot(X1 - X0, Y1 - Y0)
        home = [(it.x, it.y, it.bottom, it.escape, it.clear_other) for it in self.items]
        first: list[str] = []
        done: tuple | None = None  # the last full pass: poses, relaxations, failed refs
        best: tuple | None = None  # with regions: the pass that keeps the most parts in their region
        for k in range(4):  # parts that found no room go first next time (a big part boxed in by edge parts)
            if k and deadline is not None and time.monotonic() >= deadline:
                done = best or done
                for it, (x, y, bot, esc, clr, rot) in zip(self.items, done[0]):
                    it.x, it.y, it.bottom, it.escape, it.clear_other, it.rot = x, y, bot, esc, clr, rot
                self.relaxed = done[1]
                return done[2]
            for it, (x, y, bot, esc, clr) in zip(self.items, home):
                it.x, it.y, it.bottom = x, y, bot
                if k < 3:  # escape room restarts full; the last pass keeps the relaxations found so far
                    it.escape, it.clear_other = esc, clr
            if k < 3:
                self.relaxed = {}
            regions, astray = self.regions, []
            order = sorted(self.items, key=lambda it: (not it.fixed, not it.anchor, it.ref not in first,
                                                       not (regions and regions.small(it.ref)),
                                                       it.ref not in self.roles.edge | self.roles.corner, -it.fp.w * it.fp.h))
            placed: list[tuple] = []
            failed = []
            for it in order:
                if it.fixed:
                    placed.append(_occ(it))
                    continue
                spot = self._find(it, rmax, step, placed)
                while spot is None and (it.escape or it.clear_other):
                    # this IC's escape room does not fit: halve the margin, drop it, then allow parts over its pins
                    it.escape = 0.0 if it.escape < 0.1 else round(it.escape / 2, 3)
                    if not it.escape and self.relaxed.get(it.ref, (None, True))[0] == 0.0:
                        it.clear_other = False
                    self.relaxed[it.ref] = (it.escape, it.clear_other)
                    spot = self._find(it, rmax, step, placed)
                if spot is None and regions:  # its region is full: anywhere, and its nets stay open
                    self.regions = None
                    spot = self._find(it, rmax, step, placed)
                    self.regions = regions
                    astray += [it.ref] if spot else []
                if spot is None:
                    failed.append(it.ref)
                    continue
                it.x, it.y = spot
                placed.append(_occ(it))
            if not failed and not astray:
                break
            if deadline is not None or regions:
                done = ([(it.x, it.y, it.bottom, it.escape, it.clear_other, it.rot) for it in self.items],
                        dict(self.relaxed), failed, len(astray))
            if regions:  # the pass that keeps the most parts in their region stays
                best = min(best or done, done, key=lambda d: (len(d[2]), d[3]))
            first = list(dict.fromkeys(first + failed + astray))
        if best and (failed or astray):
            for it, (x, y, bot, esc, clr, rot) in zip(self.items, best[0]):
                it.x, it.y, it.bottom, it.escape, it.clear_other, it.rot = x, y, bot, esc, clr, rot
            self.relaxed, failed = best[1], best[2]
        return failed

    def _spacing_floors(self, cap: float) -> np.ndarray | None:
        """Same-side courtyard gaps to retain during detailed placement, capped at `cap` per pair.

        The starting layout is legal, so these constraints always have at least its positions as a solution. Pairs
        already closer than `cap` keep their current gap instead of forcing a dense board back through legalisation.
        """
        if cap <= 0.0:
            return None
        n = len(self.items)
        floors = np.zeros((n, n))
        for i, a in enumerate(self.items):
            for j in range(i + 1, n):
                b = self.items[j]
                if a.bottom != b.bottom:
                    continue
                owned = self.roles.owner.get(a.ref, ("",))[0] == b.ref or \
                    self.roles.owner.get(b.ref, ("",))[0] == a.ref
                base = 0.0 if owned else GAP
                gap = max(base, min(cap, _courtyard_gap(a, b)))
                floors[i, j] = floors[j, i] = gap
        return floors

    def _spacing_ok(self, i: int, floors: np.ndarray | None) -> bool:
        """Whether item i's current pose retains every pairwise gap in the floors matrix."""
        if floors is None:
            return True
        # The same test as _courtyard_gap(a, b) + 1e-6 >= floors[i, j] for each pair, with the box of each part
        # kept until the part moves. refine() asks this for every spot it tries: on bitaxe-ultra the boxes alone
        # were most of the placement time.
        if self._floor_rows[0] is not floors:
            self._floor_rows = (floors, {})
        row = self._floor_rows[1].get(i)
        if row is None:
            row = self._floor_rows[1][i] = [(int(j), float(floors[i, j])) for j in np.nonzero(floors[i])[0]]
        ab = self._plain_box(i)
        for j, floor in row:
            bb = self._plain_box(j)
            dx = max(bb[0] - ab[2], ab[0] - bb[2], 0.0)
            dy = max(bb[1] - ab[3], ab[1] - bb[3], 0.0)
            if math.hypot(dx, dy) + 1e-6 < floor:
                return False
        return True

    def _plain_box(self, i: int) -> tuple[float, float, float, float]:
        """The courtyard box of item i without margins, at its pose now."""
        it = self.items[i]
        pose = (it.x, it.y, it.rot, it.bottom)
        kept = self._plain.get(i)
        if kept is None or kept[0] != pose:
            cx, cy, hw, hh = rect(it, inflated=False)
            kept = self._plain[i] = (pose, (it.x + cx - hw, it.y + cy - hh, it.x + cx + hw, it.y + cy + hh))
        return kept[1]

    def refine(self, passes: int = 3, step: float = 0.25, assembly_gap: float = 0.0,
               deadline: float | None = None) -> float:
        """Detailed placement on a legal layout: each free part moves toward its optimal spot (weighted median of
        what it connects to) if a legal spot there lowers its cost; then same-size parts swap when that helps.
        Edge, corner and fixed parts stay. `assembly_gap` retains up to that much of each pair's post-legalisation
        courtyard gap, stopping the wirelength pass from collapsing an otherwise spacious layout into a brick.
        Every move keeps the layout legal, so a pass that stops at `deadline` (a monotonic time) leaves a legal layout.
        Returns the weighted wirelength gain."""
        before = self.hpwl(weighted=True)
        floors = self._spacing_floors(assembly_gap)
        inc: dict[int, list] = {i: [] for i in range(len(self.items))}
        for w, pins in self.nets:
            for i in {j for j, _ in pins}:
                inc[i].append((w, pins))
        stay = self.roles.edge | self.roles.corner
        movable = [i for i, it in enumerate(self.items) if not it.fixed and it.ref not in stay and not it.anchor]
        for _ in range(passes):
            moved = 0
            for i in movable:
                if deadline is not None and time.monotonic() >= deadline:
                    return before - self.hpwl(weighted=True)
                it = self.items[i]
                tx, ty = self._target(i, inc[i])
                if tx is None:
                    continue
                others = [_occ(q) for k, q in enumerate(self.items) if k != i]
                cost = self.cost_of_moving(i)
                cost0, home = cost(), (it.x, it.y)
                best = None
                for x, y in self._spots(it, tx, ty, math.hypot(tx - it.x, ty - it.y), step, others):
                    it.x, it.y = x, y
                    if self._spacing_ok(i, floors) and cost() < cost0 - 1e-6:
                        best = (x, y)
                        break
                it.x, it.y = best or home
                moved += best is not None
            for a, i in enumerate(movable):  # swaps of same-footprint-size parts on the same side
                if deadline is not None and time.monotonic() >= deadline:
                    return before - self.hpwl(weighted=True)
                for j in movable[a + 1:]:
                    p, q = self.items[i], self.items[j]
                    if p.bottom != q.bottom or abs(p.fp.w - q.fp.w) > 0.05 or abs(p.fp.h - q.fp.h) > 0.05:
                        continue
                    c0 = self.local_cost(i) + self.local_cost(j)
                    (p.x, p.y, p.rot), (q.x, q.y, q.rot) = (q.x, q.y, q.rot), (p.x, p.y, p.rot)
                    if self.local_cost(i) + self.local_cost(j) < c0 - 1e-6 and self._swap_legal(i, j) and \
                            self._spacing_ok(i, floors) and self._spacing_ok(j, floors):
                        moved += 1
                    else:
                        (p.x, p.y, p.rot), (q.x, q.y, q.rot) = (q.x, q.y, q.rot), (p.x, p.y, p.rot)
            if not moved:
                break
        return before - self.hpwl(weighted=True)

    def tidy(self, passes: int = 2, near: float = 8.0, assembly_gap: float = 0.0,
             deadline: float | None = None) -> int:
        """Designers line small parts up (owner's review: rows, one orientation, easier assembly): each free 2-pad part
        tries its neighbours' orientation (mod 180) and short slides that put its centre on a neighbour's x or y,
        and keeps the legal candidate that lines up with the most neighbours if it costs at most TIDY_SLACK more
        wirelength. `assembly_gap` carries the same pairwise courtyard-spacing constraint as refine(). Returns the
        moves kept."""
        stay = self.roles.edge | self.roles.corner
        floors = self._spacing_floors(assembly_gap)
        small = [i for i, it in enumerate(self.items)
                 if not it.fixed and not it.anchor and it.ref not in stay and len(it.fp.pads) == 2]
        kept = 0
        for _ in range(passes):
            moved = 0
            for i in small:
                if deadline is not None and time.monotonic() >= deadline:
                    return kept + moved
                it = self.items[i]
                nb = [self.items[k] for k in small if k != i and self.items[k].bottom == it.bottom
                      and math.hypot(self.items[k].x - it.x, self.items[k].y - it.y) < near]
                if not nb:
                    continue
                rots = [q.rot % 180 for q in nb]
                maj = max(set(rots), key=rots.count)

                def lined(x, y, r):
                    return sum(abs(q.x - x) < 0.05 or abs(q.y - y) < 0.05 for q in nb) + (r % 180 == maj)
                home = (it.x, it.y, it.rot)
                c0 = self.local_cost(i)
                limit = c0 + max(0.5, TIDY_SLACK * c0)
                best = (lined(*home), -c0, home)
                others = [_occ(q) for k, q in enumerate(self.items) if k != i]
                for r in {it.rot, maj, (maj + 180) % 360}:
                    spots = {(it.x, it.y)} | {(x, y) for q in nb for x, y in ((q.x, it.y), (it.x, q.y))
                                              if math.hypot(x - it.x, y - it.y) <= TIDY_REACH}
                    for x, y in spots:
                        it.x, it.y, it.rot = x, y, r
                        n = lined(x, y, r)
                        if n <= best[0] or not self._free(it, x, y, others) or not self._spacing_ok(i, floors):
                            continue
                        c = self.local_cost(i)
                        if c <= limit and (n, -c) > best[:2]:
                            best = (n, -c, (x, y, r))
                it.x, it.y, it.rot = best[2]
                moved += best[2] != home
            kept += moved
            if not moved:
                break
        return kept

    def _swap_legal(self, i: int, j: int) -> bool:
        """Same-size parts can still differ in origin offset, pads and escape room: check both new spots."""
        rest = [_occ(q) for k, q in enumerate(self.items) if k not in (i, j)]
        p, q = self.items[i], self.items[j]
        return self._free(p, p.x, p.y, rest + [_occ(q)]) and self._free(q, q.x, q.y, rest + [_occ(p)])

    def congestion(self, layers: int, pitch: float) -> tuple[np.ndarray, list[float]]:
        """RUDY routing-demand estimate: each signal net spreads k (w + h) mm of wire evenly over its pin bbox
        (k = 1 + 0.3 sqrt(pins - 2), a Steiner-tree allowance; ground / power nets go to pours and are left out,
        as in the corpus proxy that tracks routing failures); capacity = routing layers / track pitch (mm of wire
        per mm^2). Returns (demand / capacity per bin, per-item peak ratio under its courtyard).
        shortcut: pads blocking tracks are not counted (RUDY only)."""
        X0, Y0, X1, Y1 = self.outline
        b = max(0.5, min(X1 - X0, Y1 - Y0) / 40)
        nx, ny = max(1, math.ceil((X1 - X0) / b)), max(1, math.ceil((Y1 - Y0) / b))
        dem = np.zeros((ny, nx))
        for (w8, pins), net in zip(self.nets, self._net_names):
            if net in self.roles.ground or net in self.roles.power or net.startswith(BLOCK):
                continue
            xy = [self.pin_xy(i, p) for i, p in pins]
            x0, x1 = min(q[0] for q in xy), max(q[0] for q in xy)
            y0, y1 = min(q[1] for q in xy), max(q[1] for q in xy)
            w, h = max(x1 - x0, b), max(y1 - y0, b)
            i0, i1 = int(np.clip((x0 - X0) // b, 0, nx - 1)), int(np.clip((x1 - X0) // b, 0, nx - 1))
            j0, j1 = int(np.clip((y0 - Y0) // b, 0, ny - 1)), int(np.clip((y1 - Y0) // b, 0, ny - 1))
            dem[j0:j1 + 1, i0:i1 + 1] += (1 + 0.3 * max(0, len(pins) - 2) ** 0.5) * (w + h) / (w * h)
        ratio = dem / (layers / pitch)
        if experiments.enabled("CAPACITY"):
            ratio /= experiments.capacity(self, ratio.shape, b, layers, pitch)
        peaks = []
        for it in self.items:
            cx, cy, hw, hh = rect(it, inflated=False)
            i0, i1 = [int(np.clip((v - X0) // b, 0, nx - 1)) for v in (it.x + cx - hw, it.x + cx + hw)]
            j0, j1 = [int(np.clip((v - Y0) // b, 0, ny - 1)) for v in (it.y + cy - hh, it.y + cy + hh)]
            peaks.append(float(ratio[j0:j1 + 1, i0:i1 + 1].max()))
        return ratio, peaks

    def inflate(self, layers: int, pitch: float, cap: float = 1.0) -> float:
        """Grow each free part in an over-subscribed area so its spaced area is `ratio` times its own (margin
        capped at `cap` mm). Returns the peak ratio it saw."""
        ratio, peaks = self.congestion(layers, pitch)
        for it, r in zip(self.items, peaks):
            r /= INFLATE_AT
            if it.fixed or r <= 1.0:
                it.inflate = 0.0
                continue
            _, _, hw, hh = rect(it, inflated=False)
            w, h, k = 2 * hw, 2 * hh, min(r, INFLATE_MAX)
            # (w + 2m)(h + 2m) = k w h  ->  m = (-(w + h) + sqrt((w + h)^2 + 4 (k - 1) w h)) / 4
            it.inflate = min(cap, (-(w + h) + math.sqrt((w + h) ** 2 + 4 * (k - 1) * w * h)) / 4)
        return float(ratio.max())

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


def _courtyard_gap(a: Item, b: Item) -> float:
    """Euclidean separation of two uninflated courtyard rectangles (0 when they touch or overlap)."""
    acx, acy, ahw, ahh = rect(a, inflated=False)
    bcx, bcy, bhw, bhh = rect(b, inflated=False)
    ab = (a.x + acx - ahw, a.y + acy - ahh, a.x + acx + ahw, a.y + acy + ahh)
    bb = (b.x + bcx - bhw, b.y + bcy - bhh, b.x + bcx + bhw, b.y + bcy + bhh)
    dx = max(bb[0] - ab[2], ab[0] - bb[2], 0.0)
    dy = max(bb[1] - ab[3], ab[1] - bb[3], 0.0)
    return math.hypot(dx, dy)


def _box(it: Item, x: float, y: float) -> tuple[float, float, float, float]:
    cx, cy, hw, hh = rect(it)
    return x + cx - hw, y + cy - hh, x + cx + hw, y + cy + hh


def _occ(it: Item) -> tuple:
    return (*_box(it, it.x, it.y), it.bottom, it.fp.tht, _through(it, it.x, it.y), it.ref,
            it.x, it.y, geometry.at_pose(it.fp, it.rot, it.bottom), it.fp.back_courtyard)


def _through(it: Item, x: float, y: float) -> list | None:
    """What of a part reaches the other side: a THT part's pads, a pin-clear IC's pin centres (its escape vias), or
    nothing (an SMD body: other-side parts may sit under it)."""
    back = geometry.at_pose(it.fp, it.rot, it.bottom).back
    if it.clear_other:
        return [geometry.moved(b, x, y) for b in back] + pad_rects(it, x, y)
    return [geometry.moved(b, x, y) for b in back] if back else None


def pad_rects(it: Item, x: float, y: float) -> list[tuple[float, float, float, float]]:
    """Pad centres of a pin-clear IC on the board, as zero-size boxes: the dual_smd designer's above_check rule
    is that no other-side courtyard covers a pin centre (bodies may overlap)."""
    out = []
    for x0, y0, x1, y1 in it.fp.pad_boxes:
        px, py = local_to_board((x0 + x1) / 2, (y0 + y1) / 2, it.rot, it.bottom)
        out.append((x + px, y + py, x + px, y + py))
    return out


def pad_boxes(it: Item, x: float, y: float) -> list[tuple[float, float, float, float]]:
    """The part's pad extents on the board."""
    out = []
    for x0, y0, x1, y1 in it.fp.pad_boxes:
        pts = [local_to_board(px, py, it.rot, it.bottom) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append((x + min(xs), y + min(ys), x + max(xs), y + max(ys)))
    return out


def _safe_cells(paths, loops, c: float = 0.5):
    """(x0, y0, cell, prefix sums of unsafe cells) over the board's box: a safe cell is inside the board loop,
    outside every cut-out, and no outline edge passes through it (edges sampled at c / 4)."""
    pts = np.array([p for lp in loops for p in lp])
    gx, gy = pts[:, 0].min() - c, pts[:, 1].min() - c
    nx, ny = int((pts[:, 0].max() + c - gx) / c) + 1, int((pts[:, 1].max() + c - gy) / c) + 1
    cx, cy = np.meshgrid(gx + c * (np.arange(nx) + 0.5), gy + c * (np.arange(ny) + 0.5), indexing="ij")
    centre = np.stack([cx.ravel(), cy.ravel()], 1)
    ok = paths[0].contains_points(centre)
    for h in paths[1:]:
        ok &= ~h.contains_points(centre)
    ok = ok.reshape(nx, ny)
    samples = []
    for lp in loops:  # cells an edge touches (and their neighbours: a sample may sit on a cell border)
        a = np.array(lp, float)
        p, q = a, np.roll(a, -1, 0)
        k = np.maximum(1, (np.hypot(*(q - p).T) / (c / 4)).astype(int) + 1)
        seg = np.repeat(np.arange(len(a)), k + 1)
        t = np.concatenate([np.linspace(0, 1, n + 1) for n in k])[:, None]
        samples.append(p[seg] + t * (q[seg] - p[seg]))
    s = np.concatenate(samples)
    ii, jj = ((s[:, 0] - gx) / c).astype(int), ((s[:, 1] - gy) / c).astype(int)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ok[np.clip(ii + di, 0, nx - 1), np.clip(jj + dj, 0, ny - 1)] = False
    bad = np.zeros((nx + 1, ny + 1), np.int64)
    bad[1:, 1:] = np.cumsum(np.cumsum(~ok, 0), 1)
    return gx, gy, c, bad


def _hit(a, r) -> bool:
    return a[0] <= r[2] and r[0] <= a[2] and a[1] <= r[3] and r[1] <= a[3]


def _contains(a, b, tol=0.0) -> bool:
    return a[0] - tol <= b[0] and a[1] - tol <= b[1] and b[2] <= a[2] + tol and b[3] <= a[3] + tol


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
        cx, cy, hw, hh = rect(it, inflated=False)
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
        for h in dict.fromkeys((max(h0, min_h), min_h)):  # never below the project's minimum text height
            tw, th = 0.85 * h * len(it.ref) + 0.3, 1.4 * h  # KiCad's stroke font runs wider than 0.75 h
            # candidate centres as board offsets from the part's courtyard (label is horizontal on the board)
            cx, cy, hw, hh = rect(it, inflated=False)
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


def fine_pitch(fp: Footprint, pitch: float = 0.6, min_pads: int = 8) -> bool:
    """>= min_pads pads with neighbours closer than `pitch` mm (QFN / QFP / BGA-like): needs fan-out room."""
    pts = [p for ps in fp.pads.values() for p in ps]
    if len(pts) < min_pads:
        return False
    a = np.array(pts)
    d = np.hypot(a[:, None, 0] - a[None, :, 0], a[:, None, 1] - a[None, :, 1])
    d[d < 1e-6] = np.inf  # a pad and its own duplicates (thermal-pad segments share a number) do not count
    return float(np.median(d.min(axis=1))) < pitch


def carry(items: list[Item], roles: Roles, was: dict[str, tuple[float, float]]) -> None:
    """Parts were moved from `was` (ref -> x, y): what each owns, and what that owns, moves by the same amount, or
    the next solve starts it where its owner was (pico-ice: legalising moved U3 20 mm, its crystal stayed)."""
    by = {it.ref: it for it in items}
    for q in items:
        o, seen = q.ref, set()
        while o not in was and o not in seen:
            seen.add(o)
            o = roles.owner.get(o, ("",))[0]
        if o in was and not q.fixed and q.ref not in was:
            q.x, q.y = q.x + by[o].x - was[o][0], q.y + by[o].y - was[o][1]


LANE = 0.3  # every fine-pitch IC: half a track lane (0.2 track + 2 x 0.2 clearance) past its courtyard, so a pin
# between a neighbour's pad and its row can get out (esp32_canbus: C15 0.575 mm off U1's row sealed USB D- in)


def set_escape(items: list[Item], margin: float, clear_other: bool = True, skip: set[str] = frozenset()) -> list[str]:
    """Fan-out room around fine-pitch ICs on their side, and (clear_other) the other side kept clear above /
    below them (escape vias go through the board: the dual_smd designer's own `above_check` rule). `skip`: the
    ICs that need no room (a gate driver sits under its FETs)."""
    out = []
    for it in items:
        fine = it.kind == "ic" and it.ref not in skip and fine_pitch(it.fp)
        it.escape, it.clear_other = (max(margin, LANE) if fine else 0.0), (clear_other and fine)
        if fine and (margin or clear_other):
            out.append(it.ref)
    return out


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
          shape: list | None = None, layers: int = 2, pitch: float | None = None, obstacles: list | None = None,
          min_text: float = 0.8, escape: float = 0.0, spread: float = 1.0,
          assembly_gap: float = DEFAULT_ASSEMBLY_GAP, deadline: float | None = None, stop: float | None = None, *, openings: list | None = None,
          mask: tuple[float, float] | None = None, board_pads: list | None = None,
          clearance: float = 0.2, hole_clearance: float = 0.25, hole_to_hole: float = 0.25,
          edge_clearance: float = EDGE_MARGIN, net_clearances: dict[str, float] | None = None) -> dict:
    """Full placement. With no outline it auto-sizes one and grows it until everything legalises; then `restarts`
    seeds at that size, keeping the shortest weighted wirelength (single runs vary by ~20 %). With `pitch`
    (track + clearance, mm), parts in areas the RUDY estimate over-subscribes are spaced out before legalising.
    Detailed moves retain up to `assembly_gap` of each legalised pair's courtyard spacing; 0 restores compact,
    wirelength-only refinement."""
    auto = outline is None
    box = outline or auto_outline(items, both_sides, util)

    peak = {}
    trials = [key for key in ("CAPACITY", "ALIGN", "POWER_ANCHORS") if experiments.enabled(key)]
    moves = {}
    soft = {"inflate": True}

    limit = [stop]  # the hard limit of the attempt that runs

    def expired() -> bool:
        return deadline is not None and time.monotonic() >= deadline

    def problem(parts):
        pr = Problem(parts, nl, roles, box, both_sides, shape, obstacles, clearance=clearance,
                       hole_clearance=hole_clearance, hole_to_hole=hole_to_hole, edge_clearance=edge_clearance,
                       net_clearances=net_clearances, regions=regions, openings=openings,
                       mask=mask, board_pads=board_pads)
        pr.stop = limit[0]
        return pr

    regions = None
    regions = experiments.regions(problem(items), pitch, PLANE_PINS)
    start = [(it.x, it.y, it.rot, it.bottom) for it in items]

    def length(pr: Problem) -> float:
        """What the seeds compete on. A part outside its region leaves a net open: the fewest of them wins."""
        return pr.hpwl(weighted=True) + (STRAY * len(regions.strays(items)) if regions else 0.0)

    def finish(pr: Problem, s: int):
        if not expired():
            pr.refine(assembly_gap=assembly_gap, deadline=deadline)
        if TIDY and not expired():
            pr.tidy(assembly_gap=assembly_gap, deadline=deadline)
        if ("ALIGN" in trials or "POWER_ANCHORS" in trials) and not expired():
            moves[s] = experiments.refine(pr, assembly_gap, deadline)

    def attempt(s: int) -> tuple[Problem, list[str]]:
        for it, (x, y, r, b) in zip(items, start):  # each seed from the same state, not the last seed's rotations
            it.x, it.y, it.rot, it.bottom, it.inflate = x, y, r, b, 0.0
        set_escape(items, escape * spread, bool(escape), set(roles.stack))  # each IC steps down on its own in legalize
        pr = problem(items)
        pr.solve(iters, seed=s, deadline=deadline)
        pr.choose_rotations()
        lr2 = 0.002 * math.hypot(box[2] - box[0], box[3] - box[1])
        pr.solve(max(200, iters // 4), seed=s, lam0=5.0, lam1=500.0, init=False, lr=lr2, release=True, deadline=deadline)
        if pitch and soft["inflate"] and not expired():
            peak[s] = pr.inflate(layers, pitch, cap=spread * INFLATE_MM)
            if any(it.inflate for it in items):
                pr = problem(items)  # geometry changed
                pr.solve(max(200, iters // 4), seed=s, lam0=5.0, lam1=500.0, init=False, lr=lr2, release=True, deadline=deadline)
        held = [it for it in items if not it.fixed and (it.kind == "ic" or it.fp.w * it.fp.h >= BIG_AREA)]
        if MACRO_FIRST and held and not expired():
            # the solve knows neither the board's shape nor frame obstacles: legalising everything at once moves ICs
            # 10-25 mm and strands their satellites (mushak +50 % wirelength). Legalise the big parts alone, hold
            # them, re-solve the rest round them.
            if MACRO_SEARCH:
                pr.macro_search(held, deadline=deadline)
            sub = problem([it for it in items if it.fixed or it in held])
            was = {it.ref: (it.x, it.y) for it in held}
            if not sub.legalize(deadline=deadline):
                carry(items, roles, was)
                for it in held:
                    it.fixed = True
                try:
                    pr = problem(items)
                    pr.solve(max(200, iters // 4), seed=s, lam0=5.0, lam1=500.0, init=False, lr=lr2, deadline=deadline)
                    failed = pr.legalize(deadline=deadline)
                finally:
                    for it in held:
                        it.fixed = False
                rel = {**sub.relaxed, **pr.relaxed}  # big parts relaxed in sub, the rest in the full legalise
                pr = problem(items)
                pr.relaxed = rel
                if not failed:
                    finish(pr, s)
                    return pr, failed
        failed = pr.legalize(deadline=deadline)
        if not failed:
            finish(pr, s)
        return pr, failed

    escaped = set_escape(items, escape * spread, bool(escape), set(roles.stack))
    for tries in range(max_grow + 1):
        pr, failed = attempt(seed)
        if not failed or not auto or tries == max_grow or expired():
            break
        x0, y0, x1, y1 = box
        k = math.sqrt(grow)
        box = (x0, y0, x0 + math.ceil((x1 - x0) * k), y0 + math.ceil((y1 - y0) * k))
    snap = lambda: [(it.x, it.y, it.rot, it.bottom) for it in items]  # noqa: E731
    def rudy95(pr: Problem) -> float:
        if not pitch:
            return 0.0
        r = pr.congestion(layers, pitch)[0]
        return float(np.percentile(r[r > 0], 95)) if (r > 0).any() else 0.0
    best = (failed != [], length(pr), snap(), failed, dict(pr.relaxed), rudy95(pr))
    cands = [best]
    if not failed and deadline is not None:  # there is a legal layout: a later attempt must not run past the limit
        limit[0] = deadline
    for s in range(seed + 1, seed + restarts if not failed else seed):
        if expired():
            break
        try:
            pr, f = attempt(s)
        except PlacementTimeout:
            break
        cand = (f != [], length(pr), snap(), f, dict(pr.relaxed), rudy95(pr))
        cands.append(cand)
        best = min(best, cand, key=lambda c: c[:2])
    if SEED_SLACK and not best[3]:  # RUDY p95 tracks routing failures better than wirelength (corpus run 2,
        # Spearman 0.47 vs 0.36): of the seeds about as short as the best, keep the least congested
        best = min((c for c in cands if not c[3] and c[1] <= (1 + SEED_SLACK) * best[1]), key=lambda c: c[5])
    dropped = []
    if best[3]:  # every seed left parts unplaced: soft preferences must not make placement impossible
        if not expired():
            soft["inflate"] = False
            dropped.append("congestion spacing")
            for s in (seed, seed + 1):
                if expired():
                    break
                try:
                    pr, f = attempt(s)
                except PlacementTimeout:
                    break
                best = min(best, (f != [], length(pr), snap(), f, dict(pr.relaxed), 0.0), key=lambda c: c[:2])
    for it, (x, y, r, b) in zip(items, best[2]):
        it.x, it.y, it.rot, it.bottom, it.inflate = x, y, r, b, 0.0
    pr = (problem(items) if "CAPACITY" in trials
          else Problem(items, nl, roles, box, both_sides))
    cong = round(float(pr.congestion(layers, pitch)[0].max()), 2) if pitch else None
    return {"outline": box, "failed": best[3], "hpwl_mm": round(pr.hpwl(), 1), "auto_outline": auto,
            "experiments": {"enabled": trials, "moves_by_seed": moves},
            "regions": regions and {"count": regions.count, "outside": regions.strays(items),
                                    "in_small": sorted(it.ref for it in items
                                                       if not it.fixed and regions.small(it.ref))},
            "placement_limited": expired(),
            "grow_steps": tries, "refs_hidden": place_refs(items, box, min_h=min_text, shape=shape), "congestion_peak": cong,
            "dropped_to_fit": dropped, "assembly_gap_mm": assembly_gap,
            "escape_room": {r: {"margin_mm": best[4].get(r, (round(escape * spread, 3), True))[0],
                                "other_side_clear": best[4].get(r, (0, True))[1]} for r in escaped}}
