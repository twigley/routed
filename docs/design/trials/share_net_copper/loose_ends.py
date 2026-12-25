"""Random crowded boards: which pass leaves a path end on nothing, with the price 1 and 0.2 for the own net's copper.

    loose_ends.py BOARDS

Put the version to test on PYTHONPATH, with its `tests` folder. Each line has the totals so far: `runs with a loose end`, `loose ends`,
`stale` (connections that may still start or end on a cell that has lost its copper), and the passes that left the ends. The counts
read the paths, so the last trim (trim.py) does not hide anything."""
import random
import sys
import tempfile
from pathlib import Path

from copperway.router import route as R  # (first: it loads torch in the right order)
from copperway.router import board as bmod, small_via
import numpy as np
from tests.test_small_via import _board, _pad

R.SPARE, R.RETRY_BEFORE = False, 0  # one negotiation for each board
total, passes = {}, {}


def ends(r):
    """For each connection: itself, and the cells with copper of its net without it."""
    for k, jobs in r.by_net.items():
        pads = {tuple(c) for q, p in enumerate(r.b.pads) if p.net == r.b.nets[k] for c in r.g.pad_cells[q].tolist()}
        paths = [set(map(tuple, j["path"].tolist())) if j["path"] is not None else set() for j in jobs]
        for n, j in enumerate(jobs):
            yield j, pads.union(*(p for m, p in enumerate(paths) if m != n))


def loose(r) -> int:
    return sum(tuple(j["path"][e].tolist()) not in there for j, there in ends(r) if j["path"] is not None for e in (0, -1))


def stale(r) -> int:
    return sum(any(tuple(c) not in there for c in np.concatenate([j["src"], j["dst"]]).tolist()) for j, there in ends(r))


def watch(where, name):
    real = getattr(where, name)

    def one(r, *a, **k):
        before, out = loose(r), real(r, *a, **k)
        if (more := loose(r) - before) > 0:
            passes[R.OWN_COST, name] = passes.get((R.OWN_COST, name), 0) + more
        return out
    setattr(where, name, one)


for name in ("_improve", "_unvia", "_fatten", "_pull", "_tighten", "_last_try", "_repair_planes", "_widen"):
    watch(R.Router, name)
watch(small_via, "connect")
for seed in range(int(sys.argv[1])):
    rng = random.Random(seed)
    spots = [(0.9 + 0.85 * i, 0.9 + 0.78 * j) for i in range(13) for j in range(9)]
    rng.shuffle(spots)
    items = "".join(_pad(f"P{n}", round(x + rng.uniform(-0.1, 0.1), 2), round(y + rng.uniform(-0.1, 0.1), 2), "ABCDEFGHIJKL"[n % 12],
                         layer="F.Cu" if n % 5 else "B.Cu") for n, (x, y) in enumerate(spots[:60]))
    for R.OWN_COST in (1.0, 0.2):
        r = R.Router(bmod.load(_board(Path(tempfile.mkdtemp()), items), "jlcpcb"), 0.08, "cpu")
        rep, n = r.run(12, 60, log=lambda _: None), loose(r)
        t = total.setdefault(R.OWN_COST, dict.fromkeys(("runs", "open", "runs with a loose end", "loose ends", "stale", "joined by smaller vias"), 0))
        for key, v in zip(t, (1, rep["unrouted"], n > 0, n, stale(r), rep.get("joined_by_smaller_vias", 0))):
            t[key] += v
    print(seed + 1, total, passes, flush=True)
