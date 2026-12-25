"""route_rec.py <placed.kicad_pcb> <out dir> [budget s]: route a placed board, recording every negotiation round's
paths (mm, per layer) to <out>/route.json; the routed board and report.json land in <out>/routed/."""
import json
import sys
import time
from pathlib import Path

from copperway.router import route

board, out = Path(sys.argv[1]), Path(sys.argv[2])
budget = sys.argv[3] if len(sys.argv) > 3 else "300"
out.mkdir(parents=True, exist_ok=True)
rounds = []


def rshot(stage, r):
    paths = []
    for j in r.jobs:
        if j["path"] is not None:
            paths.append([[int(l), *(round(v, 3) for v in r.g.xy(int(i), int(jj)))] for l, i, jj in j["path"]])
    rounds.append({"stage": stage, "paths": paths, "jobs": len(r.jobs)})


route.TRACE = rshot
t0 = time.monotonic()
route.main([str(board), str(out / "routed"), "--budget", budget])
(out / "route.json").write_text(json.dumps({"rounds": rounds}))
rep = json.loads((out / "routed" / "report.json").read_text())
k = rep.get("kicad_drc") or {}
print("rounds", len(rounds), "seconds", round(time.monotonic() - t0), "unconnected", k.get("unconnected", rep.get("unrouted")),
      "errors", k.get("errors"), "routing_errors", k.get("routing_errors"))
