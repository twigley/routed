"""Make the four variants of a finished board for the escape experiment (README.md).

python variants.py BOARD.kicad_pcb OUT_DIR [--reach 2.0] [--seed 0]

Each variant is OUT_DIR/{A,B,C,D}/BOARD.kicad_pcb with the project files. The copper to keep is locked and the rest of the
designer's copper stays in the file unlocked, so `--keep-tracks locked` (the default) keeps the one and replaces the other.
All four files hold the same copper, so the rules that the router takes from the copper, the stitching vias and the
comparison with the designer are the same. OUT_DIR/variants.json has the numbers. OUT_DIR/only/{B,C,D} hold the locked
copper alone, for a check with KiCad's design rule check."""
from __future__ import annotations

import argparse
import heapq
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from copper import Copper, hull, pad_corners, to_hull  # noqa: E402
from parts import hard_parts  # noqa: E402

from pcbroute.router import board as bmod  # noqa: E402
from pcbroute.router.escape import _seg_segs  # noqa: E402
from pcbroute.router.grid import pad_dist  # noqa: E402

VIA_WAY = 3.0  # mm: variant D keeps the way from a pad to its first via up to this length
REACHES = (2.0, 3.0, 4.5, 7.0, 10.0, 15.0)  # mm around the parts of variant C: the first that gives enough copper
RULES = ("track", "neck", "clearance", "via_d", "via_drill", "hole_clearance", "hole_to_hole", "net_clr", "net_width", "net_via")


class Region:
    """The area within `reach` of the pad fields (the hull of a part's pads) of some parts. A call with points (n, 2) says
    how far inside each point lies, negative outside."""
    hulls: dict = {}  # footprint -> (hull, centre, radius)
    far: dict = {}    # (footprint, the points of a cached call) -> distances

    def __init__(self, b, fps, reach):
        self.fps, self.reach = list(fps), reach
        for f in self.fps:
            if f not in self.hulls:
                h = hull(np.array([c for p in b.pads if p.fp == f for c in pad_corners(p)]))
                c = h.mean(0)
                self.hulls[f] = h, c, float(np.hypot(*(h - c).T).max())
        self.c = np.array([self.hulls[f][1] for f in self.fps])
        self.r = np.array([self.hulls[f][2] for f in self.fps])

    def __call__(self, pts, cache=False):
        if not len(pts):
            return np.zeros(0)
        if cache:  # the same points for many sets of parts
            key = hash(pts.tobytes())
            for f in self.fps:
                if (f, key) not in self.far:
                    self.far[(f, key)] = to_hull(self.hulls[f][0], pts)
            return self.reach - np.min([self.far[(f, key)] for f in self.fps], 0)
        mid = pts.mean(0)
        gap = np.hypot(*(self.c - mid).T) - self.r
        best = np.full(len(pts), np.inf)
        for n in np.argsort(gap):
            if gap[n] - np.hypot(*(pts - mid).T).max() > best.max():
                break
            best = np.minimum(best, to_hull(self.hulls[self.fps[n]][0], pts))
        return self.reach - best


def on_parts(cu: Copper, pieces, fps):
    """(the pieces that kept copper joins to a pad of `fps`, how many of those pads it reaches)."""
    groups, items, _ = cu.joined(pieces)
    mine = {groups[q] for q, p in enumerate(cu.b.pads) if p.fp in fps}
    keep = [p for p, g in zip(pieces, items) if g in mine]
    held = {g for g in items if g in mine}
    return keep, sum(p.fp in fps and groups[q] in held for q, p in enumerate(cu.b.pads))


def to_vias(cu: Copper, pieces, fps) -> list:
    """For each pad of `fps`: the shortest way over `pieces` to a via, up to VIA_WAY, and the via."""
    keep: set = set()
    by = defaultdict(list)
    for p in pieces:
        by[p.net].append(p)
    pads = defaultdict(list)
    for p in cu.b.pads:
        if p.fp in fps and p.net and p.layers and not p.drill:
            pads[p.net].append(p)
    for net, ps in pads.items():
        its = by.get(net, [])
        if not its:
            continue
        S, E = (np.array([p.pts[i] for p in its], float) for i in (0, -1))
        hw = np.array([p.width / 2 for p in its])
        links = []
        for i, p in enumerate(its):
            d = _seg_segs(S[i], E[i], S, E)
            links.append([o for o in np.nonzero(d <= hw + hw[i] + 1e-4)[0] if o != i and set(its[o].layers) & set(p.layers)])
        for pad in ps:
            queue, seen = [], set()
            for i, p in enumerate(its):
                xy = np.array(p.pts, float)
                if set(p.layers) & set(pad.layers) and pad_dist(pad, xy[:, 0], xy[:, 1]).min() <= 0:
                    heapq.heappush(queue, (p.length, i, (i,)))
            while queue:
                d, i, way = heapq.heappop(queue)
                if d > VIA_WAY or i in seen:
                    continue
                seen.add(i)
                if its[i].kind == "via":
                    keep |= {id(its[x]) for x in way}
                    break
                for o in links[i]:
                    if o not in seen:
                        heapq.heappush(queue, (d + its[o].length, int(o), (*way, int(o))))
    return [p for p in pieces if id(p) in keep]


def stats(cu: Copper, keep, total) -> dict:
    groups, _, ends = cu.joined(keep)
    size = Counter(groups)
    return {"tracks": sum(p.kind != "via" for p in keep), "vias": sum(p.kind == "via" for p in keep),
            "length_mm": round(sum(p.length for p in keep), 1), "share_of_length": round(sum(p.length for p in keep) / total, 3),
            "free_ends": len(ends), "pads_joined": sum(n - 1 for n in size.values() if n > 1),
            "nets": len({p.net for p in keep})}


def make(path: Path, out: Path, reach: float = 2.0, seed: int = 0) -> dict:
    cu = Copper(path)
    b, hard = cu.b, hard_parts(cu.b)
    if not hard:
        raise SystemExit(f"{path.name}: no hard part")
    pieces = [p for p in cu.pieces if p.net and "stitch" not in p.tags and not p.locked]
    total = sum(p.length for p in cu.pieces)
    ins, outs = cu.cut(pieces, Region(b, hard, reach))
    B, reached = on_parts(cu, ins, set(hard))
    D = to_vias(cu, B, set(hard))
    # C: other parts in a random order, until their copper is as long as that of B
    goal, rng = sum(p.length for p in B), np.random.default_rng(seed)
    pads_of = Counter(p.fp for p in b.pads if p.net and p.fp >= 0)
    others = [f for f in pads_of if f not in hard and pads_of[f] >= 2]
    for r in REACHES:
        order, C, fps = list(rng.permutation(others)), [], []
        full, _ = on_parts(cu, cu.cut(outs, Region(b, others, r))[0], set(others))
        if sum(p.length for p in full) < goal and r != REACHES[-1]:
            continue
        lo, hi = 1, len(order)  # the smallest number of parts that is enough (the length grows with the number)
        while lo < hi:
            n = (lo + hi) // 2
            fps = {int(f) for f in order[:n]}
            got = on_parts(cu, cu.cut(outs, Region(b, fps, r))[0], fps)[0]
            lo, hi = (lo, n) if sum(p.length for p in got) >= goal else (n + 1, hi)
        fps = {int(f) for f in order[:lo]}
        C, reached_c = on_parts(cu, cu.cut(outs, Region(b, fps, r))[0], fps)
        break
    info = dict(board=path.stem, hard=list(hard.values()), reach_mm=reach, seed=seed, designer_length_mm=round(total, 1),
                designer_locked=sum(p.locked for p in cu.pieces), stitching_vias=len(b.kept_vias), pads=len(b.pads),
                rules_from_copper=bool(b.rules.copper), variants={})
    pairs = pair_nets(b.nets)
    for name, keep in (("A", []), ("B", B), ("C", C), ("D", D)):
        dst = out / name / path.name
        cu.write(dst, keep)
        for ext in (".kicad_pro", ".kicad_dru"):
            if path.with_suffix(ext).exists():
                shutil.copy(path.with_suffix(ext), dst.with_suffix(ext))
                if name != "A":
                    (out / "only" / name).mkdir(parents=True, exist_ok=True)
                    shutil.copy(path.with_suffix(ext), out / "only" / name / dst.with_suffix(ext).name)
        if name != "A":
            cu.write(out / "only" / name / path.name, keep, only=True)
        s = info["variants"][name] = stats(cu, keep, total)
        nets = {p.net for p in keep}
        s["pairs_split"] = sum((x in nets) != (y in nets) for x, y in pairs)
        s["pairs_kept"] = sum(x in nets and y in nets for x, y in pairs)
    info["variants"]["B"]["pads_of_parts"], info["variants"]["C"]["pads_of_parts"] = reached, reached_c
    info["hard_pads"] = sum(p.fp in hard and bool(p.net) for p in b.pads)
    info["variants"]["C"].update(parts=len(fps), reach_mm=r)
    # the same rules in all four?
    from pcbroute.constraints import rules_file
    got = []
    for name in "ABCD":
        p = out / name / path.name
        x = bmod.load(p, "jlcpcb", keep="locked", rules_file=rules_file.inferred(p), rules_name=rules_file.INFERRED, copper_rules="auto")
        got.append({k: getattr(x.rules, k) for k in RULES} | {"pitch": x.rules.pitch()})
        info["variants"][name].update(kept_by_router=sum(k.kind != "generated" for k in x.kept), stitching=len(x.kept_vias))
    info["same_rules"] = all(g == got[0] for g in got)
    info["rules"] = {k: got[0][k] for k in ("track", "neck", "clearance", "via_d", "via_drill", "pitch")}
    (out / "variants.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info


def pair_nets(nets) -> list:
    from pcbroute.router.route import _pairs
    return _pairs(nets)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("board", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--reach", type=float, default=2.0)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    print(json.dumps(make(a.board, a.out, a.reach, a.seed)))
