"""A smaller via for a connection that is still open at the end.

Every connection first uses the via of its net class. When the board is finished, also with the time that was left
(Router._last_try, _spare_time), an open one may try again with a smaller via, if the project and the fab allow one (`size`). The via rasters for it are the levels 3, 4 and 5 of
Grid.owner_vs: the same three steps as the levels 0, 1 and 2 (clear of pads, beside a pad, in a pad), so the rules for a
via in a pad keep their meaning. A connection with such a level has the smaller via, all others keep theirs.

If a connection finds no free way, it may move at most MOVE others. They are routed again with their own via, and all goes
back if one of them finds no way. So this step never opens a connection."""
from __future__ import annotations

import math
import os
import time

import numpy as np
import torch

from .. import stop
from ..constraints import standards
from . import grid as gridmod

ON = os.environ.get("COPPERWAY_SMALL_VIA", "1") != "0"
INF = math.inf
FIRST = 3  # the first level of Grid.owner_vs with the smaller via
RESERVE, RESERVE_S = 0.05, 15.0  # the share of the budget (and at most these seconds) that the steps before leave for this one
TAKE = 0.75  # the share of the time left that the attempts may take: the passes after them need the rest
MOVE = 4  # a connection moves at most this many others
GAIN = 0.01  # mm: a via that needs less than this much less room is not worth another size
PRES = 1000.0  # what a cell of another net costs when a connection looks for the way with the fewest others in it


def least(project: dict, floors: dict | None, custom: list[dict]) -> tuple:
    """The smallest (diameter, drill, annular ring) that the project (.kicad_pro), its custom rules and the fab allow.
    A minimum that the project does not have is KiCad's own, as in KiCad's check. A custom rule for vias counts on the
    whole board, whatever its condition."""
    from .copper_rules import KICAD_MINIMUMS
    own = project.get("board", {}).get("design_settings", {}).get("rules", {})
    out = []
    for key, kind in (("min_via_diameter", "via_diameter"), ("min_through_hole_diameter", "hole_size"),
                      ("min_via_annular_width", "annular_width")):
        mm = own[key] if own.get(key) is not None else KICAD_MINIMUMS[key]
        out.append(max(mm, (floors or {}).get(key, 0.0), *(v for k, v in custom if k == kind)))
    return tuple(out)


def size(rules, net: str) -> tuple[float, float] | None:
    """The smaller via (diameter, drill) for a net, None if there is none. With a fab, only sizes without an extra price."""
    if rules.via_least is None:
        return None
    (low_d, low_h, ring), (d0, h0) = rules.via_least, rules.via(net)
    if min(low_d, low_h, ring) <= 0:  # no minimum is set: nobody said how small a via may be
        return None

    def room(d, h):  # from its centre to the next track
        return max(d / 2 + rules.clr(net), h / 2 + rules.hole_clearance)
    fab = rules.fab if rules.fab in standards.FABS else None
    best = None
    for h, d in standards.FABS[fab]["cheap_vias"] if fab else [(low_h, low_d)]:
        h = round(max(h, low_h), 4)
        d = round(max(d, low_d, h + 2 * ring), 4)
        if d <= d0 + 1e-9 and h <= h0 + 1e-9 and room(d, h) < room(d0, h0) - GAIN + 1e-9:
            best = min(best or (INF,), (room(d, h), h - d, (d, h)))
    return best[2] if best else None


def is_small(j) -> bool:
    return j.get("via_level", 0) >= FIRST


def reserve(r, budget_s: float, nets=None) -> float:
    """The seconds that the steps before leave for this one: 0 if none of `nets` (net ids, None: all) has a smaller via."""
    names = r.b.nets if nets is None else [r.b.nets[k] for k in nets]
    return min(RESERVE * budget_s, RESERVE_S) if ON and any(size(r.b.rules, n) for n in names) else 0.0


class SmallVias:
    """The rasters and footprints of the smaller vias: {net class index: (diameter, drill)}."""

    def __init__(self, r, sizes: dict):
        self.sizes, self._rasters = sizes, r.g.owner_vs
        self._was = {x: getattr(r, x) for x in ("kern", "koff", "vgrow", "via_small", "_wkern")}

    def start(self, r, over) -> bool:
        """Make the maps. False: the time was over first (they take seconds for each net class). If it is not done, or fails
        half way (a full memory), `restore` puts the router back."""
        g, sizes = r.g, self.sizes
        more = [t.clone() for t in g.owner_vs]
        for ci, (d, h) in sizes.items():
            if over():
                return False
            for t, m in zip(more, self._maps(g, ci, d, h)):
                t[ci] = torch.as_tensor(m.astype(np.int16 if t.dtype == torch.int16 else np.int32), device=t.device)
        g.__dict__.pop("_near_masks", None)  # (only the rasters ask for them, as in Grid)
        g.owner_vs = [*g.owner_vs, *more]
        # the footprints say how near another net's via may come, for the smallest via. That one is smaller now
        low = min(r.via_small[0], *(d for d, _ in sizes.values())), min(r.via_small[1], *(h for _, h in sizes.values()))
        r._make_kernels(low)
        self.koff = {ci: r._offsets_of(r._kernel(g.classes[ci], d, h)) for ci, (d, h) in sizes.items()}
        self.vgrow = {ci: r._via_grow(d, h) for ci, (d, h) in sizes.items()}
        self._count_again(r)
        return True

    @staticmethod
    def _maps(g, ci: int, d: float, h: float) -> list:
        """The three via maps of net class ci for this size, as Grid makes them for the class's own via."""
        from .escape import _poly_dist
        from .grid import _claim, _combine, margin
        cl, cp, _, _, cs, far, firm = g.keys[ci]
        b, r = g.board, g.board.rules
        maps = g._raster(cl, cp, d, h, cs, far, firm)[2:]
        for q, (l, pts, w) in g.escapes.items():  # (the exact escapes of fine pins are copper of their net: escape.plan)
            net = b.pads[q].net
            c = max(cl, r.clr(net), r.pair("track", "via"), g.far[ci].get(net, 0.0))
            R = max(c + d / 2, r.hole_clearance + h / 2) + w / 2 + margin(g.pitch, cl + r.track / 2)
            xs, ys = [x for x, _ in pts], [y for _, y in pts]
            sl, px, py = g._window(min(xs) - R, min(ys) - R, max(xs) + R, max(ys) + R)
            for m in maps if sl is not None else ():
                _claim(m[l], sl, _poly_dist(pts, px, py) < R, g.net_id[net])
        return [_combine(m) for m in maps]

    @staticmethod
    def _count_again(r) -> None:
        for j in r.jobs:
            j.pop("_foot", None)
        r._refresh(set(r.by_net))

    def restore(self, r) -> None:
        """The maps and kernels as before the step. The caller counts the footprints again."""
        r.g.owner_vs, r.small = self._rasters, None
        r.g.__dict__.pop("_near_masks", None)
        for x, v in self._was.items():
            setattr(r, x, v)

    def undo(self, r) -> None:
        """No connection has a smaller via: all as before the step."""
        self.restore(r)
        self._count_again(r)

    def at(self, r) -> dict:
        """(net, x, y) -> size of each smaller via as routed. Where a connection with the normal via ends on the same
        cell, the normal one stays."""
        g, small, normal = r.g, {}, set()
        for j in r.jobs:
            net = r.b.nets[j["net"]]
            keys = [(net, *g.xy(int(i), int(c))) for _, i, c in r._vias(j)]
            if is_small(j):
                small.update(dict.fromkeys(keys, self.sizes[int(g.net_cls[j["net"]])]))
            else:
                normal.update(keys)
        return {k: v for k, v in small.items() if k not in normal}


def connect(r, end: float) -> int:
    """Try each open connection with a smaller via. end: when the run ends (time.monotonic()); the step takes at most TAKE of
    the time until then. Returns how many are joined. The step ends at its time limit, after a stop, and when the memory is full (r.oom). It is an extra: if it fails, all is as before it.
    Only connections of the router take part, so a net that the user left out (chosen.py) stays as it is."""
    g = r.g
    todo = [j for j in r.jobs if j["path"] is None]
    now, was = time.monotonic(), gridmod.DEADLINE
    end = min(now + TAKE * (end - now), was or INF)
    over = lambda: time.monotonic() >= end or stop.requested() or r.oom  # noqa: E731
    if not ON or over() or not (todo or r.no_job):
        return 0
    sizes = {}
    for k in {j["net"] for j in todo} | {k for k, _ in r.no_job}:
        if s := size(r.b.rules, r.b.nets[k]):
            sizes[int(g.net_cls[k])] = s
    todo = [j for j in todo if int(g.net_cls[j["net"]]) in sizes]
    lost = [(k, q) for k, q in r.no_job if int(g.net_cls[k]) in sizes]
    if not (todo or lost):
        return 0
    before, no_job = r._keep(), list(r.no_job)
    r.small = SmallVias(r, sizes)
    gridmod.DEADLINE = end  # (one search on the CPU can take long: it stops then too)
    try:
        if not r.small.start(r, over):
            r.small.restore(r)
            return 0
        won = _try(r, todo, lost, over)
        if not any(is_small(j) and j["path"] is not None for j in r.jobs):
            r.small.undo(r)
        return won
    except Exception as e:  # noqa: BLE001: the legal routes stay (Stopped is no Exception)
        if r.small is not None:
            r.small.restore(r)
        r.no_job[:] = no_job
        r._back_to(before, "trying smaller vias", f"{type(e).__name__}: {e}")
        return 0
    finally:
        # (a stop during the step has brought the end forward)
        gridmod.DEADLINE = was if gridmod.DEADLINE == end else gridmod.DEADLINE


def take_back(r, kept, no_job: list) -> None:
    """The board as before `connect` joined something (kept: Router._keep)."""
    r._put_back(kept, refresh=r.small is None)
    r.no_job[:] = no_job
    if r.small is not None:
        r.small.undo(r)


def _try(r, todo: list, lost: list, over) -> int:
    """The attempts of `connect`: the pads without a connection, then the open connections, short ones first."""
    won = 0
    for k, q in lost:  # a pad of a plane net that had no place for its via
        if over():
            break
        j = {**r._fanout(k, q, 6.0, level=FIRST), "end": {"clean": False}}
        r.jobs.append(j)
        r.by_net.setdefault(k, []).append(j)
        if len(j["dst"]) and _alone(r, j, over):
            r.no_job.remove((k, q))
            won += 1
        else:
            r.jobs.pop()
            r.by_net[k].pop()
    for j in sorted(todo, key=lambda j: len(j["src"]) + len(j["dst"])):
        if over():
            break
        old = _state(j)
        if _alone(r, j, over) or not over() and _with_others(r, j, over):
            won += 1
            if not len(r._vias(j)):  # (its way has no via)
                j["via_level"] = old.get("via_level", 0)
        else:
            _back(j, old)
    return won


STATE = "path", "dst", "win", "via_level", "grown"


def _state(j) -> dict:
    return {x: j[x] for x in STATE if x in j}


def _back(j, old: dict) -> None:
    for x in STATE:
        j.pop(x, None)
    j.update(old)


def _level(r, j, level: int) -> bool:
    """Give j the via raster `level`. False: a fan-out has no spot for its via there."""
    if j.get("via_end"):
        new = r._fanout(j["net"], j["pads"][0], *j["fan"], level=level)
        if new["via_level"] != level or not len(new["dst"]):
            return False
        j.update(dst=new["dst"], win=new["win"])
    j["via_level"] = level
    return True


def _alone(r, j, over) -> bool:
    """A way for j around everything that is there, the strictest via raster first."""
    for level in range(FIRST, FIRST + 3):
        if not _level(r, j, level):
            continue
        r.route_batch([j], PRES, hard=True)
        while j["path"] is None and not over() and r._grow(j):
            r.route_batch([j], PRES, hard=True)
        if j["path"] is not None:
            r._refresh({j["net"]})
            return True
        if over():
            break
    return False


def _with_others(r, j, over) -> bool:
    """The way for j that runs into the fewest others. They route again, each with its own via. All goes back if one of
    them finds no way, or leaves a connection that ends on its track."""
    if not is_small(j):
        return False
    r.route_batch([j], PRES)
    if j["path"] is None:
        return False
    pairs = set(r.follow) | set(r.follow.values())
    others = r._blockers(j)
    if len(others) > MOVE or any(o["net"] in pairs or id(o) in r.locked or is_small(o) for o in others):
        j["path"] = None
        return False
    old, hung = [(o, _state(o)) for o in others], [r._hung(o) for o in others]
    nets = {o["net"] for o in others} | {j["net"]}
    for o in others:
        o["path"] = None
    r._refresh(nets)
    for o in others:
        r.route_batch([o], PRES, hard=True)
        while o["path"] is None and not over() and r._grow(o):
            r.route_batch([o], PRES, hard=True)
        while o["path"] is None and not over() and r._loosen(o, 2):
            r.route_batch([o], PRES, hard=True)
        if o["path"] is None:
            break
        r._refresh({o["net"]})
    if all(r._holds(o, h) for o, h in zip(others, hung)):  # (each has a way, and nothing that ends on it hangs loose)
        return True
    j["path"] = None
    for o, was in old:
        _back(o, was)
    r._refresh(nets)
    return False


def report(rules, vias) -> dict | None:
    """The smaller vias of the written board, for report.json, with one sentence for the user. None: there are none."""
    small = [(n, *rules.via(n, x, y)) for x, y, n in vias if (n, x, y) in rules.via_at]
    if not small:
        return None
    sizes = sorted({(d, h) for _, d, h in small})
    nets = sorted({n for n, *_ in small})
    fab = rules.fab if rules.fab in standards.FABS else None
    extra = bool(fab) and any(standards.via_costs_extra(fab, h, d) for d, h in sizes)
    price = (f"This size has an extra price at {fab}" if extra else f"This size has no extra price at {fab}" if fab else
             "Ask your fab if this size costs more")
    names = ", ".join(nets[:8]) + (f" and {len(nets) - 8} more" if len(nets) > 8 else "")
    return {"count": len(small), "sizes_mm": [{"diameter": d, "drill": h, "count": sum(s[1:] == (d, h) for s in small)} for d, h in sizes],
            "nets": nets, "extra_price": extra if fab else None,
            "message": f"{len(small)} via(s) are smaller than their net class asks: "
                       f"{', '.join(f'{d:g} mm with a {h:g} mm hole' for d, h in sizes)}, on {names}. With the normal size, "
                       f"the search had left these connections open. {price}."}
