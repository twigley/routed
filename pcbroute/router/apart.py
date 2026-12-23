"""Clearances between two groups of nets (Rules.apart: an isolation gap, a keep-away) among the routed tracks and vias.

The pads and the kept copper are in the owner maps of each net class (grid.py). This module holds the routed copper: for
each group of nets that others keep away from, a map that counts how many nets of the group stand too near a cell. The
router reads it beside its own occupancy. Without such rules there is no map, and nothing here runs."""
from __future__ import annotations

import math

import numpy as np
import torch
from scipy import ndimage


class Apart:
    def __init__(self, router):
        r, g = router.b.rules, router.g
        self.r, self.of, self.maps, self.near = router, {}, {}, {}
        for n, k in g.net_id.items() if r.apart else ():
            for names, mm, _, _ in r.far(n):
                nets = frozenset(g.net_id[x] for x in names if x in g.net_id)
                # one map for all nets that keep mm from the same nets, themselves included or not
                group = nets | ({k} if any(n in a.a and n in a.b for a in r.apart) else set())
                key = (frozenset(group), mm, r.via(n)[0])
                if nets and key not in self.of.setdefault(k, []):
                    self.of[k].append(key)
        for key in {key for keys in self.of.values() for key in keys}:
            self.maps[key] = (torch.zeros((g.L, g.H, g.W), device=router.dev), torch.zeros((g.H, g.W), device=router.dev))
            for k in key[0]:
                self.near.setdefault(k, {})[key] = None  # the cells that net k has counted in the map

    def cells(self, a: int, b: int) -> int:
        """How many cells the nets a and b keep apart, 0 without a rule: for windows of a batch."""
        return max((math.ceil((mm + 2.0) / self.r.g.pitch) for group, mm, _ in self.of.get(a, ()) if b in group and a != b), default=0)

    def _job(self, j, key) -> tuple:
        """The cells where a net that keeps key's clearance may not put a track centre (flat, all layers) and a via
        (flat), because of connection j. j counts with its full width, so this is never less strict than the rule."""
        c = j.setdefault("_far", {}).get(key)
        if c is not None and c[0] is j["path"]:
            return c[1]
        r, g, k, P = self.r, self.r.g, j["net"], j["path"]
        _, mm, via = key
        width = max(r.width[k], r.b.rules.track)
        V, own = r._vias(j), r.b.rules.via(r.b.nets[k])[0]
        track = lambda half: r._e(mm + half + r.b.rules.track / 2)  # noqa: E731  cells, with the raster's margin
        hole = lambda half: r._e(mm + half + via / 2)  # noqa: E731
        m = math.ceil(max(track(max(width, own) / 2), hole(max(width, own) / 2))) + 1
        i0, i1 = max(0, int(P[:, 1].min()) - m), min(g.H, int(P[:, 1].max()) + m + 1)
        j0, j1 = max(0, int(P[:, 2].min()) - m), min(g.W, int(P[:, 2].max()) + m + 1)

        def dist(cells):
            z = np.ones((i1 - i0, j1 - j0), bool)
            z[cells[:, 1] - i0, cells[:, 2] - j0] = False
            return ndimage.distance_transform_edt(z)
        t, v = np.zeros((g.L, i1 - i0, j1 - j0), bool), np.zeros((i1 - i0, j1 - j0), bool)
        for l in np.unique(P[:, 0]):
            d = dist(P[P[:, 0] == l])
            t[l] |= d <= track(width / 2)
            v |= d <= hole(width / 2)
        if len(V):
            d = dist(V)
            t |= d <= track(own / 2)
            v |= d <= hole(own / 2)
        l, a, b = np.nonzero(t)
        c, d = np.nonzero(v)
        out = l * g.H * g.W + (a + i0) * g.W + b + j0, (c + i0) * g.W + d + j0
        j["_far"][key] = (P, out)
        return out

    def refresh(self, k: int) -> None:
        """Net k's paths changed: count its copper again."""
        for key, old in self.near.get(k, {}).items():
            jobs = [j for j in self.r.by_net.get(k, []) if j["path"] is not None and len(j["path"])]
            ids = tuple(id(j["path"]) for j in jobs)
            if old is not None and old[0] == ids:
                continue
            parts = [self._job(j, key) for j in jobs]
            now = [torch.as_tensor(np.unique(np.concatenate([p[n] for p in parts])) if parts else np.zeros(0, np.int64),
                                   device=self.r.dev) for n in (0, 1)]
            for n, m in enumerate(self.maps[key]):
                if old is not None:
                    m.view(-1).index_add_(0, old[1][n], -torch.ones_like(old[1][n], dtype=torch.float))
                m.view(-1).index_add_(0, now[n], torch.ones_like(now[n], dtype=torch.float))
            self.near[k][key] = (ids, now, [j["path"] for j in jobs])  # (the paths: an id is unique while they live)

    def _own(self, k: int, key, n: int):
        return self.near[k][key][1][n] if k in key[0] and self.near[k][key] is not None else None

    def window(self, k: int, win) -> tuple:
        """For net k: how many nets stand too near each cell of the window, for tracks (L, h, w) and vias (h, w)."""
        i0, i1, j0, j1 = win
        out = [0, 0]
        for key in self.of[k]:
            for n, m in enumerate(self.maps[key]):
                x = m[..., i0:i1, j0:j1]
                if (own := self._own(k, key, n)) is not None:
                    z = torch.zeros_like(m)
                    z.view(-1)[own] = 1.0
                    x = x - z[..., i0:i1, j0:j1]
                out[n] = out[n] + x
        return tuple(out)

    def hits(self, j) -> tuple:
        """Which path cells and which vias of connection j stand too near a net of its other group."""
        g, k, P, V = self.r.g, j["net"], j["path"], self.r._vias(j)
        bad = [np.zeros(len(P), bool), np.zeros(len(V), bool)]
        flat = (P[:, 0] * g.H * g.W + P[:, 1] * g.W + P[:, 2], V[:, 1] * g.W + V[:, 2])
        for key in self.of.get(k, ()):
            for n, m in enumerate(self.maps[key]):
                if len(flat[n]):
                    at = torch.as_tensor(flat[n], device=self.r.dev)
                    x = m.view(-1)[at]
                    if (own := self._own(k, key, n)) is not None:
                        x = x - torch.isin(at, own).float()
                    bad[n] |= (x > 0).cpu().numpy()
        return tuple(bad)

    def blockers(self, j) -> list:
        """The connections of the other groups that stand too near connection j."""
        g, k, P, V = self.r.g, j["net"], j["path"], self.r._vias(j)
        t, v = P[:, 0] * g.H * g.W + P[:, 1] * g.W + P[:, 2], V[:, 1] * g.W + V[:, 2]
        out = []
        for key in self.of.get(k, ()):
            for q in key[0] - {k}:
                for o in self.r.by_net.get(q, []):
                    if o["path"] is not None and not any(o is x for x in out):
                        a, b = self._job(o, key)
                        if np.isin(t, a).any() or np.isin(v, b).any():
                            out.append(o)
        return out
