"""Open connections of routed variants on one ruler (README.md, "Score").

As a module: Ruler(variants_dir).score(routed_board). From the command line:
python score.py VARIANTS_DIR [ROUTED.kicad_pcb ...]   (no board: a self-check on the designer's finished board)

A ruler takes the pads that some kept copper joins as joined, in every variant. Ruler "B" uses the kept copper of B, and so
on; ruler "all" uses that of B, C and D together. What is still open is counted twice: as the router counts (tracks, vias and the planes) and as KiCad counts (tracks, vias and the filled pours)."""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MplPath

sys.path.insert(0, str(Path(__file__).parent))
from copper import Copper  # noqa: E402  (sets the import path)
from parts import hard_parts  # noqa: E402

from copperway.io import sexpr  # noqa: E402
from copperway.router import board as bmod  # noqa: E402
from copperway.router.escape import _seg_segs  # noqa: E402
from copperway.router.grid import pad_dist  # noqa: E402


class Join:
    def __init__(self):
        self.up: dict = {}

    def root(self, a):
        while self.up.setdefault(a, a) != a:
            self.up[a] = a = self.up[self.up[a]]
        return a

    def add(self, a, b):
        self.up[self.root(a)] = self.root(b)


def load(path: Path, keep: str = "all"):
    return bmod.load(Path(path), None, keep=keep)


def fills(path: Path) -> list:
    """The filled pours of a board: [(net, layer, outline (n, 2), zone number)]."""
    root = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    out = []
    for number, z in enumerate(root.children("zone")):
        name = z.child("net_name")
        net = sexpr.unquote(name[1]) if name is not None and len(name) > 1 else bmod._net(z, codes)
        for f in z.children("filled_polygon"):
            lay = f.child("layer") or z.child("layer")
            pts = f.child("pts")
            if net and pts is not None:
                out.append((net, sexpr.unquote(lay[1]), np.array([(float(p[1]), float(p[2])) for p in pts.children("xy")]), number))
    return out


def join(b, pours: list | None) -> Join:
    """The pads of a loaded board (kept copper: b.kept) joined by its copper. Nodes: pad indices, ("item", group) and,
    with pours None (the router's view), ("plane", net); else each filled piece of a pour (KiCad's view)."""
    up = Join()
    groups, items, _ = bmod.kept_joins(b)
    for q, g in enumerate(groups):
        up.add(q, ("g", g))
    by = defaultdict(list)
    for q, p in enumerate(b.pads):
        if p.net and p.layers:
            by[p.net].append(q)
    copper = defaultdict(list)
    for it, g in zip(b.kept, items):
        if it.pts and it.net:
            copper[it.net].append((it, g))
    for net, qs in by.items():  # pads of one part that overlap
        for n, q in enumerate(qs):
            for o in qs[n + 1:]:
                a, c = b.pads[q], b.pads[o]
                if a.fp == c.fp and set(a.layers) & set(c.layers) and min(
                        float(pad_dist(a, np.float64(c.x), np.float64(c.y))), float(pad_dist(c, np.float64(a.x), np.float64(a.y)))) <= 0:
                    up.add(q, o)
    if pours is None:
        for net, areas in bmod.planes(b).items():
            node = ("plane", net)
            up.root(node)
            shapes = [(lay, MplPath(poly), [MplPath(c) for c in cuts]) for lay, poly, cuts in areas]
            hit = lambda x, y, lays: any(lay in lays and s.contains_point((x, y)) and not any(c.contains_point((x, y)) for c in cs)  # noqa: E731, B023
                                         for lay, s, cs in shapes)  # noqa: B023
            for q in by[net]:
                p = b.pads[q]
                if p.drill and len(p.layers) == len(b.copper):
                    up.add(q, node)
            for it, g in copper[net]:
                if it.kind == "via" and hit(*it.pts[0], it.layers):
                    up.add(("g", g), node)
        return up
    # copper drawn on the board with the net of the pads under it joins them, as a pour does (pocketmage)
    pours = pours + [(nets[0], lay, np.array(poly), -1 - n) for n, (lay, poly, _, nets) in enumerate(b.copper_shapes) if len(nets) == 1]
    for n, (net, lay, poly, zone) in enumerate(pours):
        if len(poly) < 3:
            continue
        for m, (net2, lay2, other, zone2) in enumerate(pours[:n]):  # two pours of a net that overlap or touch
            if zone2 != zone and net2 == net and lay2 == lay and len(other) > 2 and (poly.min(0) <= other.max(0) + 1e-3).all() \
                    and (other.min(0) <= poly.max(0) + 1e-3).all() and _touch(poly, other):
                up.add(("pour", n), ("pour", m))
        node, area = ("pour", n), MplPath(poly)
        lo, hi = poly.min(0), poly.max(0)
        S, E = poly, np.roll(poly, -1, 0)
        for q in by.get(net, ()):
            p = b.pads[q]
            r = math.hypot(p.w, p.h) / 2
            if lay not in p.layers or p.x < lo[0] - r or p.x > hi[0] + r or p.y < lo[1] - r or p.y > hi[1] + r:
                continue
            ok = area.contains_point((p.x, p.y))
            if not ok:  # (a thermal relief: only the spokes enter the pad)
                d = _seg_segs(np.array((p.x, p.y)), np.array((p.x, p.y)), S, E)
                k = np.nonzero(d <= r)[0]
                if len(k):
                    t = np.linspace(0, 1, 41)[:, None]
                    P = (S[k][:, None] + t[None] * (E[k] - S[k])[:, None]).reshape(-1, 2)
                    ok = bool((pad_dist(p, P[:, 0], P[:, 1]) <= 1e-3).any())
            if ok:
                up.add(q, node)
        done = set()
        for it, g in copper.get(net, ()):
            if g in done or lay not in it.layers:
                continue
            for x, y in (it.pts[0], it.pts[-1]):
                if lo[0] - 1 <= x <= hi[0] + 1 and lo[1] - 1 <= y <= hi[1] + 1 and (
                        area.contains_point((x, y)) or _seg_segs(np.array((x, y)), np.array((x, y)), S, E).min() <= it.width / 2):
                    up.add(("g", g), node)
                    done.add(g)
                    break
    return up


def _touch(a: np.ndarray, c: np.ndarray) -> bool:
    for p, q in ((a, c), (c, a)):
        near = p[((p >= q.min(0) - 1e-3) & (p <= q.max(0) + 1e-3)).all(1)]
        if len(near) and (MplPath(q).contains_points(near).any() or
                          any(_seg_segs(x, x, q, np.roll(q, -1, 0)).min() <= 1e-3 for x in near)):
            return True
    return False


class Ruler:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        info = self.info = json.loads((self.folder / "variants.json").read_text())
        self.name = info["board"] + ".kicad_pcb"
        a = load(self.folder / "A" / self.name, "locked")
        self.pads = a.pads
        self.hard = {q for q, p in enumerate(a.pads) if p.fp in hard_parts(a)}
        self.nets = defaultdict(list)
        for q, p in enumerate(a.pads):
            if p.net and p.layers:
                self.nets[p.net].append(q)
        # a pad with no way out when nothing is kept is not a question of the escape: it counts as connected everywhere
        shut = set(info.get("closed_pads", ()))
        self.closed = [(q, min((x for x in qs if x not in shut), default=qs[0])) for qs in self.nets.values() for q in qs if q in shut]
        self.planes = bmod.planes(a)
        done = fills(self.folder / "A" / self.name)  # the designer's own pours
        self.given = {view: Join() for view in ("router", "kicad")}
        self.complete = {}
        for v in "BCD":
            b = load(self.folder / v / self.name, "locked")
            for view in self.given:
                up = join(b, None if view == "router" else done)
                self._add(self.given[view], up, view)
                one = Join()
                self._add(one, up, view)
                self.complete[(v, view)] = one
        self.base = {view: self.count(None, view) for view in self.given}
        self.base_of = {k: sum(self.count(None, k[1], given=up)) for k, up in self.complete.items()}
        self.all = sum(self.count(None, "router", given=Join())), sum(self.count(None, "kicad", given=Join()))

    def _nodes(self, net, view) -> list:
        return self.nets[net] + ([("plane", net)] if view == "router" and net in self.planes else [])

    def _add(self, to: Join, up: Join, view) -> None:
        for net in self.nets:
            first: dict = {}
            for q in self._nodes(net, view):
                r = up.root(q)
                to.add(q, first.setdefault(r, q))

    def count(self, up: Join | None, view: str, given: Join | None = None) -> tuple[int, int]:
        """(open connections at the hard parts, the others) after the given joins and those of `up`."""
        both = Join()
        for a, q in self.closed:
            both.add(a, q)
        self._add(both, given if given is not None else self.given[view], view)
        if up is not None:
            self._add(both, up, view)
        hard = rest = 0
        for net in self.nets:
            nodes = self._nodes(net, view)
            roots = {both.root(q) for q in nodes}
            n = len(roots) - 1
            h = min(n, len({both.root(q) for q in self.nets[net] if q in self.hard}))
            hard, rest = hard + h, rest + n - h
        return hard, rest

    def score(self, board: Path) -> dict:
        b = load(board)
        if len(b.pads) != len(self.pads):
            raise ValueError(f"{board}: not a board of {self.folder}")
        out = {}
        for view, pours in (("router", None), ("kicad", fills(board))):
            up = join(b, pours)
            out[view] = {"raw": sum(self.count(up, view, given=Join()))}
            for ruler in ("B", "C", "D", "all"):
                h, r = self.count(up, view, given=None if ruler == "all" else self.complete[(ruler, view)])
                out[view][ruler] = {"open": h + r, "hard": h, "rest": r}
        return out


if __name__ == "__main__":
    r = Ruler(Path(sys.argv[1]))
    print(json.dumps({"connections (router, kicad)": r.all, "comparable (hard, rest)": r.base,
                      "left after the kept copper": {f"{v} {view}": n for (v, view), n in r.base_of.items()}}))
    for p in sys.argv[2:] or [r.folder / "A" / r.name]:
        print(p, json.dumps(r.score(Path(p))))
