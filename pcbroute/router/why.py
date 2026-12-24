"""Why a connection is open: one reason for each connection that the router left without a path.

explain() runs once, after the board is written, so it cannot change a route. It asks two questions about each open
connection, on the maps that the search used:

1. Is there a way past the fixed obstacles only (pads, keep-outs, kept copper, the board edge, the rules)?
2. Is there a way around the other nets' tracks and vias too, as they are now ("hard")?

Both are questions of reachability, not of distance. A step to one of 8 neighbours that cuts no corner reaches the same
cells as steps to 4 neighbours, so labelled regions (scipy) answer them without a search. A region that ends inside a
small box is a proof, so most pads need only a few mm of the board. attach() then matches the reasons to KiCad's list of
open connections. The categories are in verify/opens.py (REASONS) and docs/design/OPEN_REASONS.md.
"""
from __future__ import annotations

import copy
import math
import time
from collections import Counter
from dataclasses import replace

import numpy as np
import torch
from matplotlib.path import Path as MplPath
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from ..verify.opens import by_category
from . import grid as gridmod
from .grid import FREE, margin, pad_dist

CAP_SHARE, CAP_MIN_S, CAP_MAX_S = 0.05, 3.0, 30.0  # time limit: a share of the run's budget, within these seconds
BOXES_MM = (1.5, 4.0, 12.0)  # how far around an end to look before the whole area (the search window: the first two)
ESCAPE_MM = 1.0  # a pocket or a contested cell this close to a pad is its escape (route.NECK_REACH)
POCKET_MM = 12.0  # rule trials (opens_with) only for a pocket up to this size
SAMPLE = 400  # cells of a pocket's border whose obstacles are named
SAME_LAYER = np.zeros((3, 3, 3), bool)  # a cell's 4 neighbours on its own layer
SAME_LAYER[1] = [[0, 1, 0], [1, 1, 1], [0, 1, 0]]
POUR_END = {"kind": "pour", "part": None, "pad": None, "layer": None, "x": None, "y": None}


class _Late(Exception):
    """The time limit of explain() has passed."""


class _Explain:
    def __init__(self, r, until: float):
        self.r, self.g, self.b, self.until = r, r.g, r.b, until
        self.trials: dict = {}  # (pad, net) -> opens_with
        self.open_maps: dict = {}  # (class, required width, via level) -> open_map
        self.whole: tuple = (None, None)  # the last (net, ...) and its look at the whole board

    def check(self) -> None:
        if time.monotonic() > self.until:
            raise _Late

    # --- which cells a connection may pass
    def masks(self, j, box, level: int, hard: bool, must: bool = True):
        """(tracks (L, h, w), vias (h, w)) as bool arrays over `box`: where j's track centre and via may be. As in
        Router._costs, with the neck width. hard: other nets' footprints, the vias of j's own net and the via neck
        rules block too. must False: without the required width of the net's class."""
        r, g, k = self.r, self.g, j["net"]
        ci, m = g.net_cls[k], r.must[k] if must else 0
        e = m + (max(r.grow) + max(r.vgrow) + 1 if hard else 0)  # (what lies outside the box reaches into it)
        i0, i1, j0, j1 = box
        w = (max(0, i0 - e), min(g.H, i1 + e), max(0, j0 - e), min(g.W, j1 + e))
        at, every = (slice(w[0], w[1]), slice(w[2], w[3])), slice(None)
        own = lambda t: (t == FREE) | (t == k)  # noqa: E731
        ok_t, ok_v, zone = own(g.owner_n[ci][(every, *at)]), own(g.owner_vs[level][ci][at]), None
        if m:
            zone = r._escape(k)[at]
            fits = wide_ok(own(g.owner_t[ci][(every, *at)]), m) | zone
            ok_t, ok_v = ok_t & fits, ok_v & fits.all(0)
        if hard:
            others_t, others_v = r._others(k, w)
            taken = others_t > 0
            if m:
                taken = torch.where(zone, taken, gridmod.widen(taken, m))
            ok_t, ok_v = ok_t & ~taken, ok_v & (others_v <= 0)
            win, j["win"] = j["win"], w
            try:
                near = r._same_net_holes(j)
            finally:
                j["win"] = win
            if near is not None:
                ok_v[near[:, 0], near[:, 1]] = False
            for bus, per in r.neck_ban:
                if bus != k:
                    ok_v = ok_v & ~per[ci][at]
        ok_v = ok_v | ((g.tht[at] == k) & ok_t.all(0))  # an own through-hole pad joins the layers
        cut = (slice(i0 - w[0], i1 - w[0]), slice(j0 - w[2], j1 - w[2]))
        return ok_t[(every, *cut)].cpu().numpy(), ok_v[cut].cpu().numpy()

    def way(self, j, level: int, hard: bool, limits=None, must: bool = True):
        """(True, None) if a way joins j's ends inside the window `limits` (None: the whole board), else (False, the
        closed pocket around one end: {end, box, cells}). Looks around each end in growing boxes: a region that touches
        no inner side of its box is all that the end reaches."""
        g, lim = self.g, limits or (0, self.g.H, 0, self.g.W)
        ends = [("src", j["src"], j["dst"])] + ([] if j.get("via_end") else [("dst", j["dst"], j["src"])])
        for name, start, _ in ends:
            if not len(start):
                return False, {"end": name, "box": lim, "cells": np.zeros((g.L, 1, 1), bool)}
        near = {}
        for mm in BOXES_MM if limits is None else BOXES_MM[:2]:
            if mm == BOXES_MM[-1] and not hard and self.joined(j, near, level, must):
                return True, None
            for name, start, goal in ends:
                n, lo, hi = int(mm / g.pitch), start[:, 1:].min(0), start[:, 1:].max(0) + 1
                box = (max(lim[0], int(lo[0]) - n), min(lim[1], int(hi[0]) + n),
                       max(lim[2], int(lo[1]) - n), min(lim[3], int(hi[1]) + n))
                lab, ok_v = self.look(j, box, level, hard, must)
                got = region(lab, start - [0, box[0], box[2]])
                if self.meets(j, got, ok_v, goal, box, limits is None):
                    return True, None
                sides = ((box[0] > lim[0], got[:, 0]), (box[1] < lim[1], got[:, -1]),
                         (box[2] > lim[2], got[:, :, 0]), (box[3] < lim[3], got[:, :, -1]))
                if not any(inner and side.any() for inner, side in sides):
                    return False, {"end": name, "box": box, "cells": got}
                near[name] = (box, got)
        key = (j["net"], level, hard, must, limits)  # the whole area, once for both ends and for the net's next connection
        if self.whole[0] != key:
            self.whole = (key, self.look(j, lim, level, hard, must))
        lab, ok_v = self.whole[1]
        got = [region(lab, start - [0, lim[0], lim[2]]) for _, start, _ in ends]
        if self.meets(j, got[0], ok_v, ends[0][2], lim, limits is None):
            return True, None
        n = min(range(len(ends)), key=lambda n: int(got[n].sum()))  # the smaller region is the closed one
        return False, {"end": ends[n][0], "box": lim, "cells": got[n]}

    def joined(self, j, near: dict, level: int, must: bool) -> bool:
        """Do the regions around j's ends (near: end -> (box, cells)) touch one region of the cells that are free for
        every net? Such cells are free for j's net too, so yes is a proof. No proves nothing. One map serves all nets of
        a class: a map of the whole board for each net takes seconds on a large board."""
        g, k = self.g, j["net"]
        key = (int(g.net_cls[k]), int(self.r.must[k]) if must else 0, level)
        if key not in self.open_maps:
            self.check()
            ci, m, _ = key
            ok_t, ok_v = g.owner_n[ci] == FREE, g.owner_vs[level][ci] == FREE
            if m:
                fits = wide_ok(g.owner_t[ci] == FREE, m)
                ok_t, ok_v = ok_t & fits, ok_v & fits.all(0)
            ok_v = ok_v.cpu().numpy()
            self.open_maps[key] = regions(ok_t.cpu().numpy(), ok_v), ok_v
        lab, ok_v = self.open_maps[key]
        ids = [np.setdiff1d(lab[:, b[0]:b[1], b[2]:b[3]][got], [0]) for b, got in near.values()]
        if j.get("via_end"):
            area = j["fan"][1] if j["fan"][1] is not None else g.plane_mask[k]
            ids.append(np.unique(lab[:, area.cpu().numpy() & ok_v]))
        return len(np.intersect1d(ids[0], ids[1])) > 0

    def look(self, j, box, level, hard, must):
        self.check()
        ok_t, ok_v = self.masks(j, box, level, hard, must)
        return regions(ok_t, ok_v), ok_v

    def meets(self, j, got, ok_v, goal, box, anywhere: bool) -> bool:
        """Does the region `got` of `box` hold a goal cell of j? A pad to its pour: a goal with a legal via; anywhere:
        any via in the pour, not only where the router looked."""
        if j.get("via_end"):
            got = got & ok_v[None]
            if anywhere:
                area = j["fan"][1] if j["fan"][1] is not None else self.g.plane_mask[j["net"]]
                return bool((got.any(0) & area[box[0]:box[1], box[2]:box[3]].cpu().numpy()).any())
        c = goal - [0, box[0], box[2]]
        c = c[(c[:, 1] >= 0) & (c[:, 1] < got.shape[1]) & (c[:, 2] >= 0) & (c[:, 2] < got.shape[2])]
        return bool(len(c) and got[c[:, 0], c[:, 1], c[:, 2]].any())

    # --- what closes a pocket
    def pocket(self, j, p) -> dict:
        """The report fields for a pocket of way(): which end, its size and layers, where, the obstacles around it."""
        g, b, got, start = self.g, self.b, p["cells"], j[p["end"]]
        i0, _, j0, _ = p["box"]
        n = 0 if p["end"] == "src" else 1
        q = j["pads"][n]
        x, y = self.r.where[q]
        far, on = 0.0, np.unique(start[:, 0]) if len(start) else []
        if got.any():
            on = np.nonzero(got.any((1, 2)))[0]
            ii, jj = np.nonzero(got.any(0))
            some = slice(None, None, 1 + len(ii) // 20_000)  # (a large area: about its size is enough)
            xs, ys = g.x0 + (jj[some] + j0) * g.pitch, g.y0 + (ii[some] + i0) * g.pitch
            d = pad_dist(b.pads[q], xs, ys) if q < len(b.pads) else np.hypot(xs - x, ys - y)
            far = max(0.0, float(d.max()))
            edge = np.zeros_like(got)  # the cells beside the region
            edge[:, 1:] |= got[:, :-1]
            edge[:, :-1] |= got[:, 1:]
            edge[:, :, 1:] |= got[:, :, :-1]
            edge[:, :, :-1] |= got[:, :, 1:]
            wall = np.argwhere(edge & ~got) + [0, i0, j0]
        else:  # the end's own cells are taken
            wall = start
        layers = [b.copper[a] for a in on]
        return {"closed_end": n, "pocket_mm": round(far, 2), "layers": layers, "where": "pad escape" if far <= ESCAPE_MM else "area",
                "at": {"layer": layers[0] if len(layers) == 1 else None, "x": round(x, 3), "y": round(y, 3)},
                "blocked_by": self.obstacles(j["net"], wall)}

    def obstacles(self, k: int, wall: np.ndarray, most: int = 6) -> list[dict]:
        """The fixed obstacles that hold the cells `wall` for net k: [{kind, name, net, share}], most cells first.
        A cell counts for every obstacle that reaches it, so the shares can add up to more than 1."""
        g, b, r = self.g, self.b, self.b.rules
        if not len(wall):
            return []
        wall = wall[np.linspace(0, len(wall) - 1, min(len(wall), SAMPLE)).astype(int)]
        L, X, Y = wall[:, 0], g.x0 + wall[:, 2] * g.pitch, g.y0 + wall[:, 1] * g.pitch
        net, cl = b.nets[k], g.classes[g.net_cls[k]]
        reach = lambda c: c + r.neck / 2 + g.pitch + margin(g.pitch, c + r.neck / 2)  # noqa: E731  (+ a cell: rounding)
        layer = lambda names: np.isin(L, [b.copper.index(x) for x in names])  # noqa: E731
        held: dict = {}  # (kind, name, net) -> the cells it holds

        def add(kind, name, of, m):
            if m.any():
                key = (kind, name, of or None)
                held[key] = held[key] | m if key in held else m
        for p in b.pads:
            of = r.clr_pad if p.drill else r.clr_smd
            c = r.own(p, r.firm(net)) or max(of(net), of(p.net), r.pair("pad", "track"), r.between(net, p.net, pad=True, smd=not p.drill))
            c = max(c, r.hole_clearance if p.drill else 0.0)
            e = math.hypot(p.w, p.h) / 2 + reach(c)
            if p.net == net or p.x < X.min() - e or p.x > X.max() + e or p.y < Y.min() - e or p.y > Y.max() + e:
                continue
            add("pad", f"{p.ref}.{p.num}" if p.num else p.ref, p.net,
                (layer(p.layers) | bool(p.drill)) & (pad_dist(p, X, Y) < reach(c)))
        for bt, _ in list(getattr(g, "_edge_masks", {}).values())[:1]:
            add("board edge", None, None, bt[wall[:, 1], wall[:, 2]])
        for names, no_track, _, poly in b.keepouts:
            if no_track:
                add("keep-out", None, None, layer(names) & _in_reach(poly, X, Y, r.track / 2 + 2 * g.pitch))
        for it in b.kept:
            if it.kind != "generated" and it.net != net:
                add("kept copper", it.kind, it.net, layer(it.layers) & (
                    _line_dist(it.pts, X, Y) < it.width / 2 + reach(max(cl, r.clr(it.net), r.between(net, it.net)))))
        for vx, vy, size, hole, vnet, in_pad in b.kept_vias:
            if in_pad and vnet != net:
                add("kept copper", "via", vnet, np.hypot(X - vx, Y - vy) < max(
                    size / 2 + reach(max(cl, r.clr(vnet), r.between(net, vnet))), hole / 2 + reach(r.hole_clearance)))
        for n, (name, poly, sw, nets) in enumerate(b.copper_shapes):
            if gridmod.shape_net(b, n) != net:  # (its tracks may cross it)
                add("copper graphic", None, ", ".join(sorted(nets)), layer([name]) & _in_reach(poly, X, Y, sw / 2 + reach(max(cl, r.clearance))))
        for side, poly, sw, _ in b.mask_openings:
            add("mask opening", None, None, (L == (0 if side == "F" else g.L - 1))
                & _in_reach(poly, X, Y, sw / 2 + r.mask_exp + r.mask_web + r.track / 2 + 2 * g.pitch))
        for q, (l, pts, w) in g.escapes.items():
            p = b.pads[q]
            if p.net != net:
                add("pin escape", f"{p.ref}.{p.num}", p.net, (L == l) & (_line_dist(pts, X, Y) < w / 2 + reach(max(cl, r.clr(p.net)))))
        rest = ~np.logical_or.reduce([np.zeros(len(wall), bool), *held.values()])
        add("other", None, None, rest)
        hits = Counter({key: int(m.sum()) for key, m in held.items()})
        return [{"kind": a, "name": n, "net": o, "share": round(c / len(wall), 2)} for (a, n, o), c in hits.most_common(most)]

    def opens_with(self, j, p) -> list[str] | None:
        """Which single change lets a track or via leave a small pocket, tried on maps drawn again around it: "finer
        grid" (half the cell), "narrower track", "smaller clearance", "smaller via" (half the value each). None: not
        tried (a large pocket, or the maps drawn again do not show it closed)."""
        g, k, got, c = self.g, j["net"], p["cells"], j[p["end"]][:, 1:]
        q = j["pads"][0 if p["end"] == "src" else 1]
        if (q, k) in self.trials:
            return self.trials[(q, k)]
        if got.any():
            c = np.argwhere(got.any(0)) + [p["box"][0], p["box"][2]]
        out = None
        if len(c) and q < len(self.b.pads) and np.ptp(c, axis=0).max() * g.pitch <= POCKET_MM:
            n, lo, hi = int(1.0 / g.pitch), c.min(0), c.max(0) + 1
            box = (max(0, int(lo[0]) - n), min(g.H, int(hi[0]) + n), max(0, int(lo[1]) - n), min(g.W, int(hi[1]) + n))
            if not self._leaves(k, q, box):
                tries = [("finer grid", {"div": 2}), ("narrower track", {"track": 0.5}), ("smaller clearance", {"clr": 0.5})]
                if g.L > 1:
                    tries.append(("smaller via", {"via": 0.5}))
                out = [name for name, how in tries if self._leaves(k, q, box, **how)]
        self.trials[(q, k)] = out
        return out

    def _leaves(self, k: int, q: int, box, div: int = 1, track: float = 1.0, clr: float = 1.0, via: float = 1.0) -> bool:
        """With the maps of `box` drawn again (cell / div, sizes x the factors): does the region of pad q reach a side
        of the box? The planned escapes of the pins are not drawn."""
        self.check()
        g, b, r0, (i0, i1, j0, j1), net = self.g, self.b, self.b.rules, box, self.b.nets[k]
        s = copy.copy(g)
        s.pitch, s.x0, s.y0 = g.pitch / div, g.x0 + j0 * g.pitch, g.y0 + i0 * g.pitch
        s.H, s.W = (i1 - i0 - 1) * div + 1, (j1 - j0 - 1) * div + 1
        scale = lambda d: {n: v * clr for n, v in d.items()}  # noqa: E731
        rules = replace(r0, track=r0.track * track, neck=r0.neck * track, clearance=r0.clearance * clr,
                        net_clr=scale(r0.net_clr), net_pad_clr=scale(r0.net_pad_clr),
                        net_smd_clr=scale(r0.net_smd_clr), pair_clr=scale(r0.pair_clr))
        reach = max([r0.clearance, r0.hole_clearance, *r0.net_clr.values(), *(a.mm for a in r0.apart)]) + r0.via_d + 1.0
        x1, y1 = s.x0 + s.W * s.pitch, s.y0 + s.H * s.pitch
        size = lambda p: math.hypot(p.w, p.h) + reach + p.clearance  # noqa: E731
        near = {p.fp for p in b.pads if s.x0 - size(p) < p.x < x1 + size(p) and s.y0 - size(p) < p.y < y1 + size(p)}
        vd, vh = g.vias[g.net_cls[k]]
        bands = g.__dict__.get("_edge_masks", {}).get(vd)
        s.board = replace(b, rules=rules, pads=[p for p in b.pads if p.fp in near], edges=b.edges if bands else [])
        s._edge_masks = {vd * via: tuple(m[i0:i1, j0:j1].repeat(div, 0).repeat(div, 1)[:s.H, :s.W] for m in bands)} if bands else {}
        _, on, _, _, ov = s._raster(r0.clr(net) * clr, r0.clr_pad(net) * clr, vd * via, vh * via, r0.clr_smd(net) * clr,
                                    tuple((names, mm * clr, *rest) for names, mm, *rest in r0.far(net)), r0.firm(net))
        ok_t, vias = (on == FREE) | (on == k), gridmod._combine(ov)
        pad = b.pads[q]
        li = [b.copper.index(x) for x in pad.layers]
        start = np.zeros((g.L, s.H, s.W), bool)
        sl, d = s._sdf(pad, 0.0)
        if sl is not None:
            for l in li:
                start[l][sl] = d <= 0
        start &= ok_t
        ci, cj = s.cell(pad.x, pad.y)
        if not start.any() and 0 <= ci < s.H and 0 <= cj < s.W:  # as in Grid: the centre cell is opened
            start[li, ci, cj] = ok_t[li, ci, cj] = True
        got = flood(ok_t, (vias == FREE) | (vias == k), np.argwhere(start))
        return bool(got[:, 0].any() or got[:, -1].any() or got[:, :, 0].any() or got[:, :, -1].any())

    # --- who holds the way
    def contested(self, j) -> dict:
        """The path with the least overlap (a soft search) and the nets that it runs into."""
        r, g, copper = self.r, self.g, self.b.copper
        keep = ("path", "blocked", "unreachable", "tries")
        old = {x: j[x] for x in keep if x in j}
        out = {"nets": [], "at": None, "where": None}
        try:
            r.route_batch([j], 1000.0)
            P = j["path"]
            if P is None:
                return out
            hold = Counter(v["net"] for v in r._blockers(j))
            i0, _, j0, _ = j["win"]
            t, v = (x.cpu().numpy() for x in r._others(j["net"], j["win"]))
            V = r._vias(j)
            on = t[P[:, 0], P[:, 1] - i0, P[:, 2] - j0] > 0
            bad = np.concatenate([P[on], V[v[V[:, 1] - i0, V[:, 2] - j0] > 0]])
            out.update(nets=[{"net": self.b.nets[n], "connections": c} for n, c in hold.most_common()],
                       contested_mm=round(float(on.sum()) * g.pitch, 2), layers=[copper[a] for a in np.unique(bad[:, 0])])
            if len(bad):
                x, y = g.xy(int(bad[0, 1]), int(bad[0, 2]))
                out["at"] = {"layer": copper[int(bad[0, 0])], "x": round(x, 3), "y": round(y, 3)}
                tips = P[:1] if j.get("via_end") else P[[0, -1]]
                d = np.hypot(*np.moveaxis(bad[:, None, 1:] - tips[None, :, 1:], -1, 0)).min() * g.pitch
                out["where"] = "pad escape" if d <= ESCAPE_MM else "channel"
            return out
        finally:
            for x in keep:
                j.pop(x, None)
            j.update(old)

    # --- one connection
    def classify(self, j) -> tuple[dict, dict | None]:
        """(the category and what was proved, the pocket that fixed obstacles close, or None)."""
        end = j.get("end") or {}
        if end.get("removed"):
            return {"category": "removed", "rule": end["removed"]}, None
        inside, _ = self.way(j, j.get("via_level", 0), False, j["win"])
        if not inside:
            anywhere, pocket = self.way(j, 2, False)
            if not anywhere:
                out = {"category": "no_way"}
                if self.r.must[j["net"]] and self.way(j, 2, False, must=False)[0]:
                    out["opens_with"] = ["narrower net class width"]
                return out, pocket
        if end.get("waiting") or not j.get("tries"):
            return {"category": "time"}, None  # (explain adds legal_way_now: many wait when the time is short)
        now, _ = self.way(j, 2, True, j["win"])
        if now:
            return {"category": "way_left", "legal_way_now": True}, None
        beyond, _ = self.way(j, 2, True)
        if beyond or not inside:
            return {"category": "outside_window", "legal_way_now": beyond}, None
        proof = {"legal_way_now": False, "rip_limit": bool(end.get("rip_limit"))}
        if end.get("clean") and end.get("ripped_by") is not None:
            return {"category": "ripped", **proof, "ripped_by": self.b.nets[end["ripped_by"]]}, None
        return {"category": "congestion", **proof}, None

    def step(self, j) -> str:
        """The step of the run that left the connection open."""
        end = j.get("end") or {}
        return "via neck repair" if end.get("removed") else "pour repair" if j.get("island") else \
            "not searched" if not j.get("tries") else "legalisation"

    def ends(self, j) -> list[dict]:
        a, c = j["pads"]
        return [self.end(a), dict(POUR_END) if j.get("via_end") or j.get("island") else self.end(c)]

    def end(self, q: int) -> dict:
        x, y = self.r.where[q]
        p = self.b.pads[q] if q < len(self.b.pads) else None  # (else a free end of kept copper)
        return {"kind": "pad" if p else "track", "part": p.ref if p else None, "pad": (p.num or None) if p else None,
                "layer": p.layers[0] if p and len(p.layers) == 1 else None, "x": round(x, 3), "y": round(y, 3)}


def wide_ok(full: torch.Tensor, e: int) -> torch.Tensor:
    """Router._wide_ok: where a track e cells wider on each side still fits (beyond the window counts as not)."""
    ok = ~gridmod.widen(~full, e)
    ok[..., :e, :] = ok[..., -e:, :] = ok[..., :, :e] = ok[..., :, -e:] = False
    return ok


def regions(ok_t: np.ndarray, ok_v: np.ndarray) -> np.ndarray:
    """Per cell (L, h, w) the number of its connected region, 0 where nothing may pass: over passable track cells ok_t
    (L, h, w), and through a via where ok_v (h, w) allows one. A cell with a legal via counts as passable on each layer,
    as in the search."""
    L = len(ok_t)
    if L == 1 or not ok_v.any():
        return ndimage.label(ok_t, structure=SAME_LAYER)[0]
    lab, n = ndimage.label(ok_t | ok_v[None], structure=SAME_LAYER)
    at = lab[:, ok_v].astype(np.int64)  # (layers, vias): the regions that each via joins
    pairs = np.unique((at[:1] * (n + 1) + at[1:]).ravel())
    a, c = np.divmod(pairs, n + 1)
    _, comp = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, c)), (n + 1, n + 1)), directed=False)
    comp = comp + 1
    comp[0] = 0  # (label 0 is blocked: no via joins it)
    return comp[lab]


def region(lab: np.ndarray, start: np.ndarray) -> np.ndarray:
    """The cells of the regions `lab` that `start` ((n, 3) cells; those outside or blocked do not count) lies in."""
    s = start[(start[:, 1] >= 0) & (start[:, 1] < lab.shape[1]) & (start[:, 2] >= 0) & (start[:, 2] < lab.shape[2])].astype(int)
    ids = np.unique(lab[s[:, 0], s[:, 1], s[:, 2]])
    ids = ids[ids > 0]
    return lab == ids[0] if len(ids) == 1 else np.isin(lab, ids)


def flood(ok_t: np.ndarray, ok_v: np.ndarray, start: np.ndarray) -> np.ndarray:
    """The cells that `start` reaches (regions, region)."""
    return region(regions(ok_t, ok_v), start)


def _line_dist(pts, X, Y) -> np.ndarray:
    """The distance from points (X, Y) to a polyline, or to one point."""
    d = np.hypot(X - pts[0][0], Y - pts[0][1])
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        vx, vy = bx - ax, by - ay
        t = np.clip(((X - ax) * vx + (Y - ay) * vy) / max(vx * vx + vy * vy, 1e-18), 0, 1)
        d = np.minimum(d, np.hypot(X - ax - t * vx, Y - ay - t * vy))
    return d


def _in_reach(poly, X, Y, R: float) -> np.ndarray:
    """Which points lie inside the polygon or within R of its outline."""
    if len(poly) < 3:
        return np.zeros(len(X), bool)
    return MplPath(poly).contains_points(np.stack([X, Y], 1)) | (_line_dist([*poly, poly[0]], X, Y) < R)


def explain(r, budget_s: float = 600.0, cap_s: float | None = None) -> dict:
    """One reason for each connection that the finished router `r` left open (docs/REFERENCE.md, open_reasons). First
    the category of each, then the details, until the time limit: a connection not reached by then is "unknown"."""
    t0 = time.monotonic()
    cap = cap_s if cap_s is not None else min(CAP_MAX_S, max(CAP_MIN_S, CAP_SHARE * budget_s))
    jobs = [j for j in r.jobs if j["path"] is None]
    out = {"by_category": {}, "seconds": 0.0, "complete": True, "connections": []}
    if not jobs and not r.no_job:
        return out
    x, rows, pockets = _Explain(r, t0 + cap), [], []
    prof, stats = dict(r.prof), dict(gridmod.STATS)
    before, gridmod.DEADLINE = gridmod.DEADLINE, t0 + cap
    try:
        for j in jobs:
            try:
                why, pocket = x.classify(j)
            except _Late:
                why, pocket = {"category": "unknown"}, None
            rows.append({**why, "net": r.b.nets[j["net"]], "ends": x.ends(j), "step": x.step(j), "tries": j.get("tries", 0)})
            pockets.append(pocket)
        for detail in ("pocket", "nets", "rules", "time"):
            for j, row, p in zip(jobs, rows, pockets):
                try:
                    x.check()
                    if detail == "pocket" and p:
                        row.update(x.pocket(j, p))
                    elif detail == "nets" and row.get("legal_way_now") is False:
                        row.update(x.contested(j))
                    elif detail == "time" and row["category"] == "time":
                        row["legal_way_now"] = x.way(j, 2, True, j["win"])[0]
                        if not row["legal_way_now"]:
                            row.update(x.contested(j))
                    elif detail == "rules" and p and "opens_with" not in row:
                        row["opens_with"] = x.opens_with(j, p)
                except _Late:
                    out["complete"] = False
                    break
    finally:
        gridmod.DEADLINE = before
        r.prof.update(prof)
        gridmod.STATS.update(stats)
    for k, q in r.no_job:
        e = x.end(q)
        rows.append({"category": "no_via_spot", "net": r.b.nets[k], "ends": [e, dict(POUR_END)], "step": "not searched",
                     "tries": 0, "at": {a: e[a] for a in ("layer", "x", "y")}})
    out["complete"] &= not any(row["category"] == "unknown" for row in rows)
    out.update(by_category=by_category(row["category"] for row in rows), connections=rows, seconds=round(time.monotonic() - t0, 2))
    return out


# --- KiCad's list
def attach(r, opens: list[dict], reasons: dict) -> None:
    """Give each row of KiCad's open connections (verify.opens.open_connections) its `reason`: {category, connection
    (an index into reasons["connections"], or None), match}. match "ends": the same two pieces of copper, "one end", or
    "net": only the net is the same. A row with no connection left is "settled": the router joined it, but KiCad finds
    it open. Counts go into reasons["kicad_by_category"], and each connection gets `in_kicad`."""
    g, b, rows = r.g, r.b, reasons["connections"]
    todo = [(j["net"], j["pads"], bool(j.get("via_end") or j.get("island"))) for j in r.jobs if j["path"] is None]
    todo += [(k, (q, q), True) for k, q in r.no_job]
    used: set = set()
    for o in opens:
        o["reason"] = {"category": "settled", "connection": None, "match": None}
    for net in sorted({o["net"] for o in opens if o["net"] in g.net_id}):
        k = g.net_id[net]
        cand = [n for n, t in enumerate(todo) if t[0] == k]
        if not cand:
            continue
        root: dict = {}  # the pieces of copper of this net: pad groups and "pour", joined by the routed connections

        def find(a):
            while root.setdefault(a, a) != a:
                a = root[a]
            return a
        points = []  # (x, y, pad group)
        for q, xy in enumerate(r.where):
            p = b.pads[q] if q < len(b.pads) else None
            if (p.net if p else r.terminal_net[q - len(b.pads)]) == net:
                points.append((*xy, r.group[q]))
                if p and k in g.plane_mask and p.drill and len(p.layers) == g.L:
                    root[find(r.group[q])] = find("pour")
        for j in r.by_net.get(k, []):
            if j["path"] is not None:
                a, c = (r.group[q] for q in j["pads"])
                root[find(a)] = find("pour" if j.get("via_end") or j.get("island") else c)
                points += [(*g.xy(int(i), int(c)), a) for _, i, c in j["path"]]
        at = np.array([p[:2] for p in points], float)

        def piece(e):  # the piece of copper that KiCad's end belongs to
            if e["kind"] == "pour" or e["x"] is None or e["y"] is None:
                return find("pour")
            own = [q for q, p in enumerate(b.pads) if e["kind"] == "pad" and p.net == net and p.ref == e["part"] and (p.num or None) == e["pad"]]
            if own:
                return find(r.group[min(own, key=lambda q: math.dist(r.where[q], (e["x"], e["y"])))])
            return find(points[int(np.hypot(at[:, 0] - e["x"], at[:, 1] - e["y"]).argmin())][2])
        mine, score = [o for o in opens if o["net"] == net], []
        for a, o in enumerate(mine):
            have = {piece(e) for e in o["ends"]}
            for n in cand:
                _, (p0, p1), pour = todo[n]
                both = {find(r.group[p0]), find("pour" if pour else r.group[p1])}
                score.append((0 if have == both else 1 if have & both else 2, a, n))
        done: set = set()
        for s, a, n in sorted(score):  # the best match first, one connection for each row
            if a not in done and n not in used:
                done.add(a)
                used.add(n)
                mine[a]["reason"] = {"category": rows[n]["category"], "connection": n, "match": ("ends", "one end", "net")[s]}
    for n, row in enumerate(rows):
        row["in_kicad"] = n in used
    reasons["kicad_by_category"] = by_category(o["reason"]["category"] for o in opens)
