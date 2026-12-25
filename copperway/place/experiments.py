"""Opt-in placement trials. Geometry checks and the final route still decide acceptance."""
from __future__ import annotations

import math
import os
import time

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree


def enabled(name):
    return os.environ.get("COPPERWAY_PLACE_" + name) == "1"


class Regions:
    """The parts of a board that cut-outs divide: the necks between them are too narrow for tracks.

    `reach` is half the width of a neck that counts as closed. The cells of a grid that are farther than that from
    each edge fall into regions. A net with pads in two regions has no way, or shares one with all others. `home`
    holds the region for each part: that of its nets, as the pads of the fixed parts show it."""
    CELL = 0.05      # mm
    LEAST = 1.0      # mm^2: a smaller region is ignored
    MOST = 4_000_000  # cells: a larger board gets larger cells

    def __init__(self, shape, reach):
        lo, hi = np.min(shape[0], 0), np.max(shape[0], 0)
        self.cell = u = max(self.CELL, math.sqrt(float(np.prod(hi - lo)) / self.MOST))
        self.origin = lo - u
        n = np.ceil((hi - lo) / u).astype(int) + 3
        edge = []
        for loop in shape:
            a = np.asarray(loop, float)
            for p, q in zip(a, np.roll(a, -1, 0)):
                edge.append(p + np.linspace(0, 1, int(math.dist(p, q) / (u / 4)) + 2)[:, None] * (q - p))
        edge = np.concatenate(edge)
        free = np.ones(n, bool)
        free[tuple(np.clip(np.rint((edge - self.origin) / u).astype(int), 0, n - 1).T)] = False
        far = ndimage.distance_transform_edt(free) * u
        near = np.argwhere(np.abs(far - reach) < 1.5 * u)  # the grid is too coarse for these: ask the edge itself
        far[tuple(near.T)] = cKDTree(edge).query(near * u + self.origin)[0]
        label, count = ndimage.label(far > reach)
        size = np.bincount(label.ravel(), minlength=count + 1) * u * u
        from matplotlib.path import Path
        loops = [Path(lp) for lp in shape]
        keep = []
        for k in range(1, count + 1):
            if size[k] >= self.LEAST:
                at = np.argwhere(label == k)[0] * u + self.origin
                if loops[0].contains_point(at) and not any(h.contains_point(at) for h in loops[1:]):
                    keep.append(k)
        self.main = max(keep, key=lambda k: size[k], default=0)  # until `assign` knows where the fixed parts are
        self.area = {k: float(size[k]) for k in keep}  # mm^2
        self.count = len(keep)
        if self.count > 1:  # each point belongs to its nearest region
            i, j = ndimage.distance_transform_edt(~np.isin(label, keep), return_distances=False, return_indices=True)
            self.label = label[i, j]
            self.span = {}  # region -> the box round its cells
            for k in keep:
                at = np.argwhere(self.label == k)
                self.span[k] = (*(at.min(0) * u + self.origin - u), *(at.max(0) * u + self.origin + u))
        self.home = {}

    def at(self, x, y):
        """The region at a point (or at each point of two arrays)."""
        i = np.rint((x - self.origin[0]) / self.cell).astype(int)
        j = np.rint((y - self.origin[1]) / self.cell).astype(int)
        n, m = self.label.shape
        return self.label[np.clip(i, 0, n - 1), np.clip(j, 0, m - 1)]

    def _join(self, groups):
        """Make one region of the regions in each group."""
        to = {k: k for k in self.area}
        for group in groups:
            old = {to[k] for k in group}
            to.update({k: min(old) for k, r in to.items() if r in old})
        if all(k == r for k, r in to.items()):
            return
        table = np.arange(self.label.max() + 1)
        area, span = {}, {}
        for k, r in to.items():
            table[k] = r
            area[r] = area.get(r, 0.0) + self.area[k]
            a, b = span.get(r, self.span[k]), self.span[k]
            span[r] = min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])
        self.label, self.area, self.span, self.count = table[self.label], area, span, len(area)
        self.main = to[self.main]

    def assign(self, problem, plane_pins):
        """Set `main` and `home` from the pads of the fixed parts. `main` is the region with the most of them, out of
        those with at least half the area of the largest: on a panel, another board can be a little larger. The home
        of a free part comes from the nets that it shares with fixed parts, then on through the nets of the parts
        that have a home. A ground or supply net with more than
        `plane_pins` pads tells nothing. A part with no such net belongs to the main region.

        Where the fixed parts put one net, or one part, into two regions, a track must pass the neck: the two are
        one region. A free part whose own nets lead to two regions stands between them (an optocoupler over a
        slot): its home is None, and it can go anywhere. So can a part with no connection (a fiducial on the rail of
        a panel)."""
        items, roles = problem.items, problem.roles
        pads, groups = {}, {}  # region -> pads of fixed parts; net or part -> its regions
        for net, nodes in problem.nl.nets.items():
            plane = (net in roles.ground or net in roles.power) and len(nodes) > plane_pins
            for r, p in nodes:
                if r in problem.idx and items[problem.idx[r]].fixed:
                    region = int(self.at(*problem.pin_xy(problem.idx[r], p)))
                    pads[region] = pads.get(region, 0) + 1
                    groups.setdefault(("part", r), set()).add(region)
                    if not plane:
                        groups.setdefault(("net", net), set()).add(region)
        large = [k for k, a in self.area.items() if a >= max(self.area.values()) / 2]
        self.main = max(large, key=lambda k: (pads.get(k, 0), self.area[k]))
        self._join(groups.values())
        votes = {}  # net -> {region: pads there}
        nets = {}
        for net, nodes in problem.nl.nets.items():
            if (net in roles.ground or net in roles.power) and len(nodes) > plane_pins:
                continue
            nets[net] = pins = [(problem.idx[r], p) for r, p in nodes if r in problem.idx]
            for i, p in pins:
                if items[i].fixed:
                    count = votes.setdefault(net, {})
                    region = int(self.at(*problem.pin_xy(i, p)))
                    count[region] = count.get(region, 0) + 1
        most = lambda count: max(sorted(count), key=lambda k: count[k])  # noqa: E731
        while votes:
            found = {}  # part -> {region: nets that ask for it}
            for net, count in votes.items():
                for i, _ in nets[net]:
                    if not items[i].fixed and items[i].ref not in self.home:
                        part = found.setdefault(items[i].ref, {})
                        part[most(count)] = part.get(most(count), 0) + 1
            self.home.update({ref: most(count) if len(count) == 1 else None for ref, count in found.items()})
            votes = {}
            for net, pins in nets.items():
                for i, _ in pins:
                    if items[i].ref in found and self.home[items[i].ref] is not None:
                        count = votes.setdefault(net, {})
                        count[self.home[items[i].ref]] = count.get(self.home[items[i].ref], 0) + 1
        wired = {r for nodes in problem.nl.nets.values() if len({r for r, _ in nodes}) > 1 for r, _ in nodes}
        for it in items:
            if not it.fixed:
                self.home.setdefault(it.ref, self.main if it.ref in wired else None)

    def small(self, ref):
        """Whether the part belongs to a region other than the main one. There is little room, so its courtyard can
        reach the edge. Its pads and holes keep their own clearance to the edge (Problem._pads_in_board)."""
        return self.home.get(ref, self.main) not in (None, self.main)

    def strays(self, items):
        """The free parts with a pad outside their region: a net of each stays open."""
        from .placer import pad_boxes
        return [it.ref for it in items if not it.fixed and not self.accepts(it.ref, pad_boxes(it, it.x, it.y)).all()]

    def accepts(self, ref, boxes, xy=((0.0, 0.0),)):
        """For each offset in xy: whether the centres of the pads of a part, as boxes, are then all in its region."""
        xy, home = np.asarray(xy, float).reshape(-1, 2), self.home.get(ref)
        if home is None or not boxes:
            return np.ones(len(xy), bool)
        b = np.asarray(boxes)
        return (self.at(xy[:, :1] + (b[:, 0] + b[:, 2]) / 2, xy[:, 1:] + (b[:, 1] + b[:, 3]) / 2) == home).all(1)


    def limits(self, ref, boxes):
        """A box (x0, y0, x1, y1) that holds every position of the part that `accepts` can pass, or None for a part
        of the main region: there the box does not leave out much."""
        if not self.small(ref) or not boxes:
            return None
        b, (x0, y0, x1, y1) = np.asarray(boxes), self.span[self.home[ref]]
        x, y = (b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2
        return x0 - x.min(), y0 - y.min(), x1 - x.max(), y1 - y.max()


def regions(problem, pitch, plane_pins):
    """The Regions of the board with a home for each free part, or None: COPPERWAY_PLACE_REGIONS=0, the board is one
    region, or run.edge_loops could not read its edge as closed loops (then nobody can say what is inside: such
    boards gave regions that their designers route through). A neck is closed when two tracks do not fit side by side. With
    room for one track only, a single net or pad blocks it (`mushak-micromouse` has two such necks, and the router
    found no way through them)."""
    if os.environ.get("COPPERWAY_PLACE_REGIONS") == "0" or not problem.shape or not pitch:
        return None
    if any(math.dist(p.vertices[0], p.vertices[-1]) > 0.05 for p in problem.shape):  # as run.edge_loops chains them
        return None
    # two tracks and the clearance between them are 2 x pitch - clearance wide
    found = Regions([p.vertices for p in problem.shape], problem.edge_clearance + pitch - problem.clearance / 2)
    if found.count < 2:
        return None
    found.assign(problem, plane_pins)
    return found if found.count > 1 else None


def capacity(problem, shape, step, layers, pitch):
    """Available fraction of candidate tracks per bin, estimated on a 4x4 subgrid.

    The caller already discounts plane layers. Reserve pad copper and frame obstacles
    once per affected layer, including overlapping obstructions and board cutouts.
    """
    from .placer import pad_boxes

    x0, y0, x1, y1 = problem.outline
    h, w = shape
    k = 4
    unit = step / k
    xs = x0 + (np.arange(w * k) + 0.5) * unit
    ys = y0 + (np.arange(h * k) + 0.5) * unit
    points = np.stack(np.meshgrid(xs, ys), axis=-1).reshape(-1, 2)
    valid = (points[:, 0] <= x1) & (points[:, 1] <= y1)
    if problem.shape:
        valid &= problem.shape[0].contains_points(points)
        for hole in problem.shape[1:]:
            valid &= ~hole.contains_points(points)
    free = np.tile(valid.reshape(h*k, w*k), (layers, 1, 1))

    def sides(bottom):
        return slice(None) if bottom is None else (-1 if bottom else 0)

    for side, polygon, _, _ in problem.obst:
        free[sides(side)] &= ~polygon.contains_points(points).reshape(h*k, w*k)
    for it in problem.items:
        available = free[sides(None if it.fp.tht else it.bottom)]
        for a, b, c, d in pad_boxes(it, it.x, it.y):
            left, right = np.searchsorted(xs, [a - pitch / 2, c + pitch / 2])
            top, bottom = np.searchsorted(ys, [b - pitch / 2, d + pitch / 2])
            available[..., top:bottom, left:right] = False
    # Keep the denominator finite even when a bin contains only pad copper.
    return np.maximum(free.reshape(layers, h, k, w, k).mean(axis=(0, 2, 4)), 1 / (layers * k * k))


def targets(problem, align, power):
    """Associate movable pads with signal mates or declared supply outputs."""
    result = {}
    for (_, pins), net in zip(problem.nets, problem._net_names):
        if net.startswith("\0") or net in problem.roles.ground:
            continue
        if net in problem.roles.power:
            if not power:
                continue
            sources = []
            for j, pad in pins:
                part = problem.nl.parts.get(problem.items[j].ref)
                if part and part.pins.get(pad, ("", "", ""))[1] == "power_out":
                    sources.append((j, pad))
            if not sources:
                sources = [(j, p) for j, p in pins if problem.items[j].fixed and problem.items[j].kind == "connector"]
            for i, pad in pins:
                if (i, pad) in sources:
                    continue
                choices = [(j, p) for j, p in sources if j != i]
                if choices:
                    j, p = min(choices, key=lambda q: math.dist(problem.pin_xy(i, pad), problem.pin_xy(*q)))
                    result.setdefault(i, []).append((pad, j, p, "power"))
        elif align and len(pins) == 2 and pins[0][0] != pins[1][0]:
            for (i, pad), (j, p) in (pins, pins[::-1]):
                result.setdefault(i, []).append((pad, j, p, "align"))
    return result


def refine(problem, assembly_gap, deadline):
    """One legal move per free part, at most 1 mm. Keep protected spacing and allow
    at most 5% extra local wire cost. These are experimental weights, not rules.
    """
    from .placer import _occ

    links = targets(problem, enabled("ALIGN"), enabled("POWER_ANCHORS"))
    floors = problem._spacing_floors(assembly_gap)
    moved = 0
    for i, goals in links.items():
        if deadline is not None and time.monotonic() >= deadline:
            break
        it = problem.items[i]
        if it.fixed or it.hold or it.anchor or it.ref in problem.roles.edge | problem.roles.corner:
            continue
        home = it.x, it.y
        others = [_occ(q) for j, q in enumerate(problem.items) if i != j]
        cost = problem.cost_of_moving(i)
        initial = cost()
        vectors = []
        moves = set()
        for pad, j, other, kind in goals:
            x, y = problem.pin_xy(i, pad)
            a, b = problem.pin_xy(j, other)
            dx, dy = a - x, b - y
            vectors.append((dx, dy, kind))
            if kind == "align":
                moves.add((dx, 0) if abs(dx) <= abs(dy) else (0, dy))
            else:
                # Leave room for rounding both axes to the 0.05 mm placement grid.
                scale = max(1, math.hypot(dx, dy) / 0.95)
                moves.add((dx / scale, dy / scale))

        def penalty(x, y):
            return sum(0.75 * math.hypot(a - x, b - y) if kind == "power"
                       else min(abs(a - x), abs(b - y)) for a, b, kind in vectors)

        best, pos = initial + penalty(0, 0), home
        for dx, dy in sorted(moves):
            x, y = round((home[0] + dx) * 20) / 20, round((home[1] + dy) * 20) / 20
            if math.dist(home, (x, y)) > 1.000001 or not problem._free(it, x, y, others):
                continue
            it.x, it.y = x, y
            wire = cost()
            score = wire + penalty(x - home[0], y - home[1])
            if score < best - 1e-6 and wire <= initial * 1.05 and problem._spacing_ok(i, floors):
                best, pos = score, (x, y)
        it.x, it.y = pos
        moved += pos != home
    return moved
