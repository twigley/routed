"""Clearances between two groups of nets (Rules.apart: an isolation gap, a keep-away) among the routed tracks and vias.

The pads and the kept copper are in the owner maps of each net class (grid.py). This module holds the routed copper: for
each group of nets that others keep away from, a map that counts how many nets of the group stand too near a cell. The
router reads it beside its own occupancy. Without such rules there is no map, and nothing here runs."""
from __future__ import annotations

import math

import numpy as np
import torch


def _discs(cells: np.ndarray, radius: float, shape: tuple) -> np.ndarray:
    """Which cells of `shape` (layers, rows, columns) lie at most `radius` cells from one of `cells`, on its layer. Each
    row of a disc is one span: +1 at its start, -1 after its end, then a running sum. The cost follows the path and not
    the box around it, as a distance transform's does (luxdmx: 4 mm around tracks across the board)."""
    L, h, w = shape
    n = int(radius) + 1
    side = np.arange(n + 1)
    half = (np.hypot(side[:, None], side[None]) <= radius).sum(1) - 1  # the disc's half width in each row, -1: none
    rows = np.arange(-n, n + 1)
    half = half[abs(rows)]
    rows, half = rows[half >= 0], half[half >= 0]
    cells = np.unique(cells, axis=0)
    i = cells[:, 1, None] + rows
    a, b = np.maximum(cells[:, 2, None] - half, 0), np.minimum(cells[:, 2, None] + half + 1, w)
    ok = (i >= 0) & (i < h) & (a < b)
    row = (np.broadcast_to(cells[:, 0, None], i.shape)[ok] * h + i[ok]) * (w + 1)
    size = L * h * (w + 1)
    d = np.bincount(row + a[ok], minlength=size) - np.bincount(row + b[ok], minlength=size)
    return np.cumsum(d.reshape(L, h, w + 1), axis=2, dtype=np.int32)[..., :w] > 0


def _at(cells: tuple, n: int, at: torch.Tensor) -> torch.Tensor:
    """Which of the points `at` (layer, row, column) are in mask n (0: tracks, 1: vias) of `cells`."""
    m, i, j = cells[n], at[:, 1] - cells[2], at[:, 2] - cells[3]
    ok = (i >= 0) & (i < m.shape[1]) & (j >= 0) & (j < m.shape[2])
    out = torch.zeros(len(at), dtype=torch.bool, device=at.device)
    out[ok] = m[at[ok, 0] if n == 0 else torch.zeros_like(i[ok]), i[ok], j[ok]]
    return out


class Apart:
    def __init__(self, router):
        r, g = router.b.rules, router.g
        self.r, self.of, self.maps, self.near, self.parts = router, {}, {}, {}, {}
        for n, k in g.net_id.items() if r.apart else ():
            for names, mm, _, _ in r.far(n):
                nets = frozenset(g.net_id[x] for x in names if x in g.net_id)
                # one map for all nets that keep mm from the same nets, themselves included or not
                group = nets | ({k} if any(n in a.a and n in a.b for a in r.apart) else set())
                key = (frozenset(group), mm, r.via(n)[0])
                if nets and key not in self.of.setdefault(k, []):
                    self.of[k].append(key)
        # nets that are in the same groups share a map, and the map of a group is the sum of its parts: a moved net then
        # changes one map for each distance and via size, not one for each group (espion: 1385 and not 5831 for all nets)
        kinds = {}
        for key in dict.fromkeys(key for keys in self.of.values() for key in keys):
            kinds.setdefault(key[1:], []).append(key[0])
        for kind, groups in kinds.items():
            same = {}
            for k in sorted(set().union(*groups)):
                same.setdefault(tuple(k in q for q in groups), []).append(k)
            for n, group in enumerate(groups):
                self.parts[(group, *kind)] = [(frozenset(ks), *kind) for of, ks in same.items() if of[n]]
        self.reads = {k: [p for key in keys for p in self.parts[key]] for k, keys in self.of.items()}
        for key in {p for parts in self.parts.values() for p in parts}:
            self.maps[key] = (torch.zeros((g.L, g.H, g.W), device=router.dev), torch.zeros((g.H, g.W), device=router.dev))
            for k in key[0]:
                self.near.setdefault(k, {})[key] = None  # the cells that net k has counted in the map

    def cells(self, a: int, b: int) -> int:
        """How many cells the nets a and b keep apart, 0 without a rule: for windows of a batch."""
        return max((math.ceil((mm + 2.0) / self.r.g.pitch) for group, mm, _ in self.of.get(a, ()) if b in group and a != b), default=0)

    def _job(self, j, key) -> tuple:
        """The cells where a net that keeps key's clearance may not put a track centre (L, h, w) and a via (1, h, w),
        because of connection j: masks over a box, and the box's first row and column (track mask, via mask, i0, j0).
        j counts with its full width, so this is never less strict than the rule.
        Keys that differ only in their nets have the same cells: computed once (espion: 74 keys, 7 kinds)."""
        c = j.get("_far")
        if c is None or c[0] is not j["path"]:
            c = j["_far"] = (j["path"], {})
        kind = key[1:]
        if kind not in c[1]:
            c[1][kind] = self._cells(j, *kind)
        return c[1][kind]

    def _cells(self, j, mm: float, via: float) -> tuple:
        r, g, k, P = self.r, self.r.g, j["net"], j["path"]
        width = max(r.width[k], r.b.rules.track)
        V, own = r._vias(j), r.b.rules.via(r.b.nets[k])[0]
        track = lambda half: r._e(mm + half + r.b.rules.track / 2)  # noqa: E731  cells, with the raster's margin
        hole = lambda half: r._e(mm + half + via / 2)  # noqa: E731
        m = math.ceil(max(track(max(width, own) / 2), hole(max(width, own) / 2))) + 1
        i0, i1 = max(0, int(P[:, 1].min()) - m), min(g.H, int(P[:, 1].max()) + m + 1)
        j0, j1 = max(0, int(P[:, 2].min()) - m), min(g.W, int(P[:, 2].max()) + m + 1)
        box = np.array([0, i0, j0])
        t = _discs(P - box, track(width / 2), (g.L, i1 - i0, j1 - j0))
        v = _discs((P - box) * (0, 1, 1), hole(width / 2), (1, i1 - i0, j1 - j0))
        if len(V):
            at = (np.asarray(V).reshape(-1, 3) - box) * (0, 1, 1)
            t |= _discs(at, track(own / 2), (1, i1 - i0, j1 - j0))  # (on every layer)
            v |= _discs(at, hole(own / 2), (1, i1 - i0, j1 - j0))
        return t, v, i0, j0

    def refresh(self, k: int) -> None:
        """Net k's paths changed: count its copper again. Keys that differ only in their nets share the masks."""
        keys = self.near.get(k)
        if not keys:
            return
        jobs = [j for j in self.r.by_net.get(k, []) if j["path"] is not None and len(j["path"])]
        ids, made = tuple(id(j["path"]) for j in jobs), {}
        for key, old in keys.items():
            if old is not None and old[0] == ids:
                continue
            if key[1:] not in made:
                made[key[1:]] = self._net([self._job(j, key) for j in jobs])
            now = made[key[1:]]
            for sign, cells in ((-1, old and old[1]), (1, now)):
                if cells:
                    i, j = cells[2:]
                    for m, x in zip(self.maps[key], cells):
                        h, w = x.shape[-2:]
                        m[..., i:i + h, j:j + w] += sign * (x if m.dim() == 3 else x[0])
            keys[key] = (ids, now, [j["path"] for j in jobs])  # (the paths: an id is unique while they live)

    def _net(self, parts: list) -> tuple | None:
        """The connections' masks as one, on the device: (track mask, via mask, first row, first column)."""
        if not parts:
            return None
        i0, j0 = min(p[2] for p in parts), min(p[3] for p in parts)
        i1, j1 = max(p[2] + p[0].shape[1] for p in parts), max(p[3] + p[0].shape[2] for p in parts)
        out = [np.zeros((n, i1 - i0, j1 - j0), bool) for n in (self.r.g.L, 1)]
        for *masks, i, j in parts:
            for m, x in zip(out, masks):
                m[:, i - i0:i - i0 + x.shape[1], j - j0:j - j0 + x.shape[2]] |= x
        return *(torch.as_tensor(m, device=self.r.dev) for m in out), i0, j0

    def _own(self, k: int, key):
        return self.near[k][key][1] if k in key[0] and self.near[k][key] is not None else None

    def window(self, k: int, win) -> tuple:
        """For net k: how many nets stand too near each cell of the window, for tracks (L, h, w) and vias (h, w)."""
        i0, i1, j0, j1 = win
        out = [0, 0]
        for key in self.reads[k]:
            own = self._own(k, key)
            for n, m in enumerate(self.maps[key]):
                x = m[..., i0:i1, j0:j1]
                if own is not None:
                    i, j = own[2:]
                    h, w = own[n].shape[1:]
                    a, b, c, d = max(i, i0), min(i + h, i1), max(j, j0), min(j + w, j1)
                    if a < b and c < d:
                        x = x.clone()
                        z = own[n][:, a - i:b - i, c - j:d - j]
                        x[..., a - i0:b - i0, c - j0:d - j0] -= (z if m.dim() == 3 else z[0]).float()
                out[n] = out[n] + x
        return tuple(out)

    def hits(self, j) -> tuple:
        """Which path cells and which vias of connection j stand too near a net of its other group."""
        k, P, V = j["net"], j["path"], self.r._vias(j)
        bad = [np.zeros(len(P), bool), np.zeros(len(V), bool)]
        for key in self.reads.get(k, ()):
            own = self._own(k, key)
            for n, (m, at) in enumerate(zip(self.maps[key], (P, V))):
                if len(at):
                    at = torch.as_tensor(at, device=self.r.dev).long()
                    x = m[(at[:, 0],) * (m.dim() == 3) + (at[:, 1], at[:, 2])]
                    if own is not None:
                        x = x - _at(own, n, at).float()
                    bad[n] |= (x > 0).cpu().numpy()
        return tuple(bad)

    def blockers(self, j) -> list:
        """The connections of the other groups that stand too near connection j."""
        k, P, V = j["net"], torch.as_tensor(j["path"]).long(), torch.as_tensor(self.r._vias(j)).long().reshape(-1, 3)
        out = []
        for key in self.of.get(k, ()):
            for q in key[0] - {k}:
                for o in self.r.by_net.get(q, []):
                    if o["path"] is not None and not any(o is x for x in out):
                        t, v, *box = self._job(o, key)
                        cells = torch.as_tensor(t), torch.as_tensor(v), *box
                        if _at(cells, 0, P).any() or _at(cells, 1, V).any():
                            out.append(o)
        return out
