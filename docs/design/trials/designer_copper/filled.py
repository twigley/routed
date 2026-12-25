"""For connections that other nets block: what fills the designer's way out in our result? And how much of a board is near a pad?

    python docs/design/trials/designer_copper/filled.py exits WORK BOARD ROUTED.kicad_pcb REPORT.json      one JSON line for each connection
    python docs/design/trials/designer_copper/filled.py area WORK BOARD [BOARD ...]                        one JSON line for each board

exits: the blocked pad is the end nearest to the contested place of the report. A way out is a chain of the designer's tracks from this
pad to its first via, or to 1 mm from the pad. Of several, the one with the fewest foreign nets counts.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "escape"))
from static import load  # noqa: E402

from copperway.router import board as bmod, grid as gridmod, why  # noqa: E402
from copperway.router.grid import pad_dist  # noqa: E402

NEAR = 1.0
from study import line_points  # noqa: E402


def chains(b, items, q):
    """The ways out of pad q: lists of items, each from the pad to a via or to NEAR."""
    p, out = b.pads[q], []
    P = [line_points(it.pts) if it.kind == "track" else np.array(it.pts, float) for it in items]
    d = [pad_dist(p, a[:, 0], a[:, 1]) for a in P]
    near = [i for i in range(len(items)) if d[i].min() <= NEAR]
    on = [i for i in near if d[i].min() <= items[i].width / 2 + 1e-3 and set(items[i].layers) & set(p.layers)]

    def touch(i, o):
        return bool(set(items[i].layers) & set(items[o].layers)) and np.hypot(
            P[i][:, None, 0] - P[o][None, :, 0], P[i][:, None, 1] - P[o][None, :, 1]).min() <= (items[i].width + items[o].width) / 2
    first = {i: None for i in on}
    todo = list(on)
    while todo:  # (breadth first: the shortest chain to each item)
        i = todo.pop(0)
        if items[i].kind == "via" or d[i].max() >= NEAR:
            c = []
            while i is not None:
                c.append((items[i], P[i][d[i] <= NEAR]))
                i = first[i]
            out.append(c)
            continue
        for o in near:
            if o not in first and touch(i, o):
                first[o] = i
                todo.append(o)
    return out


def exits(work, board, routed, report):
    path = next((work / board).glob("*.kicad_pcb"))
    b = load(path)
    was, ours = (bmod.load(x, None, keep="all").kept for x in (path, routed))
    R = b.rules
    rep = json.loads(Path(report).read_text(encoding="utf-8"))
    for n, c in enumerate(rep["open_reasons"]["connections"]):
        if c["category"] not in ("congestion", "ripped") or c.get("where") != "pad escape" or not c.get("at"):
            continue
        ends = [e for e in c["ends"] if e["kind"] == "pad"]
        if not ends:
            continue
        e = min(ends, key=lambda e: math.dist((e["x"], e["y"]), (c["at"]["x"], c["at"]["y"])))
        q = min((q for q, p in enumerate(b.pads) if p.net == c["net"]), key=lambda q: math.dist((b.pads[q].x, b.pads[q].y), (e["x"], e["y"])))
        best = None
        for chain in chains(b, [it for it in was if it.net == c["net"] and it.kind != "generated"], q):
            held = {}
            for it, pts in chain:
                for o in ours:
                    if o.net == c["net"] or not len(pts) or not set(o.layers) & set(it.layers):
                        continue
                    lo, hi = np.min(o.pts, 0) - 2, np.max(o.pts, 0) + 2
                    if (pts.max(0) < lo).any() or (pts.min(0) > hi).any():
                        continue
                    need = max(R.clr(c["net"]), R.clr(o.net))
                    if why._line_dist(o.pts, pts[:, 0], pts[:, 1]).min() - o.width / 2 - it.width / 2 < need - 2e-3:
                        held.setdefault(o.net, set()).add(o.kind)
            if best is None or len(held) < len(best[1]):
                best = chain, held
        row = dict(board=board, run=Path(report).stem, connection=n, net=c["net"], why=c["category"], pad=f"{b.pads[q].ref}.{b.pads[q].num}")
        if best:
            row.update(via=best[0][0][0].kind == "via", nets={k: sorted(v) for k, v in best[1].items()})
        print(json.dumps(row), flush=True)


def area(work, board):
    b = load(next((work / board).glob("*.kicad_pcb")))
    g = gridmod.Grid(b, 0.1, "cpu")  # (a coarse cell is enough for a share of the area)
    free = near = total = 0
    outer = [0, g.L - 1] if g.L > 1 else [0]
    owner = (g.owner_n[int(np.bincount(g.net_cls).argmax())]).numpy()
    for l in outer:
        copper = np.zeros((g.H, g.W), bool)
        for (sl, d, li, _) in g.inside_pad:
            if sl is not None and l in li:
                copper[sl] |= d <= 0
        close = ndimage.distance_transform_edt(~copper) * g.pitch <= NEAR
        ok = owner[l] == gridmod.FREE
        free, near = free + int(ok.sum()), near + int((ok & close).sum())
        band = next(iter(g._edge_masks.values()))[0] if g.__dict__.get("_edge_masks") else np.zeros_like(ok)
        total += int((~band).sum())
    kept = [it for it in bmod.load(b.path, None, keep="all").kept if it.kind == "track" and it.layers[0] in (b.copper[0], b.copper[-1])]
    long = short = 0
    b.pads = [p for p in b.pads if p.layers]
    P = np.array([(p.x, p.y, math.hypot(p.w, p.h) / 2) for p in b.pads if p.layers])
    for it in kept:
        for a, c in zip(it.pts, it.pts[1:]):
            m = max(2, int(math.dist(a, c) / 0.2) + 1)
            for t in np.linspace(0, 1, m):
                x, y = a[0] + t * (c[0] - a[0]), a[1] + t * (c[1] - a[1])
                w = math.dist(a, c) / m
                hit = any(it.layers[0] in b.pads[q].layers and pad_dist(b.pads[q], np.float64(x), np.float64(y)) <= NEAR
                          for q in np.nonzero(np.hypot(P[:, 0] - x, P[:, 1] - y) - P[:, 2] <= NEAR)[0] if b.pads[q].layers)
                long, short = long + w, short + w * hit
    print(json.dumps(dict(board=board, free_share=round(free / max(total, 1), 3), free_near_pad=round(near / max(free, 1), 3),
                          designer_track_near_pad=round(short / max(long, 1e-9), 3))), flush=True)


if __name__ == "__main__":
    torch.set_num_threads(4)
    if sys.argv[1] == "area":
        for name in sys.argv[3:]:
            area(Path(sys.argv[2]), name)
    else:
        exits(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), sys.argv[5])
