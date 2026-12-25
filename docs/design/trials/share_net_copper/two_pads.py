"""Route only the nets with two pads of each board, with and without the price for the own net's copper: the results must be equal.

    two_pads.py BOARD.kicad_pcb ...

The copper of all other nets stays as the designer drew it. The whole run counts: the paths, and the tracks and vias as written."""
import hashlib
import sys
from collections import Counter
from pathlib import Path

from copperway.router import route as R  # (first: it loads torch in the right order)
from copperway.router import board as bmod
import numpy as np

differ = False
for f in map(Path, sys.argv[1:]):
    pads = Counter(p.net for p in bmod.load(f).pads if p.net)
    nets, got = sorted(n for n, k in pads.items() if k == 2), []
    for cost in (1.0, 0.2):
        R.OWN_COST = cost
        r = R.Router(b := bmod.load(f, keep="locked", only=nets), b.rules.pitch(), "cpu")
        most = max(map(len, r.by_net.values()))
        rep = r.run(iters=20, budget_s=1800, log=lambda _: None)
        h = hashlib.sha256()
        for j in r.jobs:
            h.update(b"open" if j["path"] is None else np.ascontiguousarray(j["path"], np.int32).tobytes())
        h.update(repr(r.items()).encode())
        got.append((h.hexdigest()[:12], rep["unrouted"], len(rep["rounds"])))
        print(f"  {f.stem}, price {cost}: {rep['seconds']} s", flush=True)  # (near 1800 s the clock decides, not the code)
    differ |= got[0] != got[1]
    print(f"{f.stem}: {len(nets)} nets, {len(r.jobs)} connections, at most {most} for a net: "
          f"{'equal' if got[0] == got[1] else 'DIFFERENT'} {got}", flush=True)
sys.exit(int(differ))
