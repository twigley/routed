"""One run of a board with a price for the own net's copper, and what the nets with three or more pads take.

    measure.py BOARD.kicad_pcb OUT --cost 0.2 [--order 1] [--rounds 0] [--budget 2400] [--device cpu]

--cost 1 is the router without the change. --order: another order of the connections, as in scripts/compare_versions.py. --rounds N:
stop after N rounds of the negotiation. OUT.jsonl gets one line for each round, and a last line with the result: `silent` names each
net that KiCad finds open although the router has a path for all of its connections. Plane nets are not in `silent`: other tracks
can cut a plane."""
import argparse
import json
import os
import random
import sys
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("board")
ap.add_argument("out", type=Path)
ap.add_argument("--cost", required=True)
ap.add_argument("--order", type=int, default=0)
ap.add_argument("--rounds", type=int, default=0)
ap.add_argument("--budget", default="2400")
ap.add_argument("--device", default="cpu")
a = ap.parse_args()
os.environ["COPPERWAY_OWN_COST"] = a.cost

from copperway.router import route as R  # noqa: E402  (after the price is set)
import numpy as np  # noqa: E402

a.out.parent.mkdir(parents=True, exist_ok=True)
log = a.out.with_suffix(".jsonl").open("w", encoding="utf-8")
pairs_first, router, count = R.Router._pairs_first, None, 0


def many(r) -> list:
    """The nets that the change is for: two or more connections, no pair, no plane."""
    return [k for k, jobs in r.by_net.items() if len(jobs) > 1 and k not in r.partner and k not in r.g.plane_mask]


def say(**row) -> None:
    log.write(json.dumps(row) + "\n")
    log.flush()


def first(self, *args):
    global router
    router = self
    if a.order:
        pair = set(self.follow) | set(self.follow.values())
        at = [n for n, j in enumerate(self.jobs) if j["net"] not in pair]
        jobs = [self.jobs[n] for n in at]
        random.Random(a.order).shuffle(jobs)
        for n, j in zip(at, jobs):
            self.jobs[n] = j
    pairs_first(self, *args)
    ks = many(self)
    say(connections=len(self.jobs), nets=len(ks), connections_of_these_nets=sum(len(self.by_net[k]) for k in ks))


def trace(stage, r):
    global count
    if stage != "round":
        return
    jobs = [j for k in many(r) for j in r.by_net[k] if j["path"] is not None]
    cells = [{(j["net"], *c) for c in j["path"].tolist()} for j in jobs]
    say(round=count, conflicted=sum(len(c) > 0 for c in r.all_conflicts()), failed=len(r._open()),
        path_cells=sum(map(len, cells)), track_cells=len(set().union(*cells)),
        room=sum(len(r.foot[k][0]) for k in many(r) if k in r.foot))
    count += 1
    if count == a.rounds:
        log.close()
        sys.stdout.flush()
        os._exit(0)


R.Router._pairs_first, R.TRACE = first, trace
code = R.main([a.board, str(a.out), "--budget", a.budget, "--device", a.device])
rep = json.loads((a.out / "report.json").read_text(encoding="utf-8"))
plain = lambda n: str(n).replace("{slash}", "/")  # noqa: E731  (KiCad prints this escape as the character)
opened = {router.b.nets[j["net"]] for j in router.jobs if j["path"] is None} | {router.b.nets[k] for k, _ in router.no_job}
planes = {router.b.nets[k] for k in router.g.plane_mask}
kicad = rep.get("kicad_drc") or {}
found = {o.get("net") for o in rep.get("open_connections", [])}
say(result=code, open=kicad.get("unconnected"), router=rep["unrouted"], errors=kicad.get("routing_errors"), by_type=kicad.get("routing_by_type"),
    rounds=sum("iter" in x for x in rep["rounds"]), length=rep["quality"].get("length_mm"), vias=rep["vias"], rejoined=rep.get("rejoined", 0),
    silent=sorted(set(map(plain, found)) - set(map(plain, opened | planes))), failures=rep.get("step_failures", []), seconds=rep["seconds"], costs_s=rep["profile"]["costs_s"],
    search_s=rep["profile"]["search_s"])
