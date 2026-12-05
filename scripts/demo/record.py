"""record.py <slug> <out dir> [--device cpu|cuda]: place a corpus board under the ground rules (frame keeps connectors,
edge parts, holes, LEDs, logos and the designer's ICs), then route it, recording snapshots for the demo animation.
Writes <out>/place.json, <out>/route.json and the placed / routed boards."""
import argparse
import json
import os
import time
from pathlib import Path

from pcbroute.bench.corpus import make_frame
from pcbroute.place import placer
from pcbroute.place.run import place_schematic, edge_loops, poses
from pcbroute.io import sexpr

ap = argparse.ArgumentParser()
ap.add_argument("slug")
ap.add_argument("out", type=Path)
ap.add_argument("--device", default=None)
ap.add_argument("--budget", type=float, default=300)
a = ap.parse_args()
corpus = Path.home() / "routed/.work/corpus"
e = {e["slug"]: e for e in json.loads((corpus / "manifest.json").read_text())}[a.slug]
board = (corpus / a.slug / e["local_pcb"]).resolve()
a.out.mkdir(parents=True, exist_ok=True)

# ---- placement ----
frames, parts = [], {}


def shot(stage, pr, pos=None):
    if not parts:  # static geometry once: courtyard box and pad centres in footprint coordinates
        for it in pr.items:
            parts[it.ref] = {"box": list(it.fp.box), "pads": [list(c) for cs in it.fp.pads.values() for c in cs],
                             "fixed": bool(it.fixed), "kind": it.kind}
    xy = {}
    for k, it in enumerate(pr.items):
        x, y = (float(pos[k, 0]), float(pos[k, 1])) if pos is not None and not it.fixed else (it.x, it.y)
        xy[it.ref] = [round(x, 3), round(y, 3), it.rot, bool(it.bottom)]
    frames.append({"stage": stage, "xy": xy})


placer.TRACE = shot
for name in ("legalize", "refine", "tidy", "macro_search"):
    f = getattr(placer.Problem, name)

    def wrap(self, *args, _f=f, _n=name, **kw):
        r = _f(self, *args, **kw)
        shot(_n, self)
        return r
    setattr(placer.Problem, name, wrap)
P = placer.place


def one(items, nl, roles, *args, **kw):
    kw["restarts"] = 1
    return P(items, nl, roles, *args, **kw)


placer.place = one
import pcbroute.place.run as run  # noqa: E402
run.placer.place = one

d = a.out / a.slug
info = make_frame(board, a.out / "frame.kicad_pcb", ics=True)
log = place_schematic(board.with_suffix(".kicad_sch"), d, frame=a.out / "frame.kicad_pcb", both_sides=info["both_sides"],
                      agent=False, seed=int(os.environ.get("PLACE_SEED", 0)), fp_board=board)
placed = Path(log["board"])
root = sexpr.parse(placed.read_text())
outline = [[list(p) for p in lp] for lp in edge_loops(root)]
final = {r: [p[0], p[1], p[2], p[3]] for r, p in poses(root).items()}
(a.out / "place.json").write_text(json.dumps({"outline": outline, "parts": parts, "frames": frames, "final": final,
                                              "pinned": info["pinned"]}))
print("placement frames", len(frames), "parts", len(parts), "board", placed, flush=True)

# ---- routing ----
from pcbroute.router import route  # noqa: E402
rounds = []


def rshot(stage, r):
    g = r.g
    paths = []
    for j in r.jobs:
        if j["path"] is None:
            continue
        cells = [(int(l), *g.xy(int(i), int(jj))) for l, i, jj in j["path"]]
        paths.append([[c[0], round(c[1], 3), round(c[2], 3)] for c in cells])
    rounds.append({"stage": stage, "paths": paths, "jobs": len(r.jobs)})


route.TRACE = rshot
t0 = time.monotonic()
argv = [str(placed), str(a.out / "routed"), "--budget", str(int(a.budget))] + (["--device", a.device] if a.device else [])
route.main(argv)
rep = json.loads((a.out / "routed" / "report.json").read_text())
(a.out / "route.json").write_text(json.dumps({"rounds": rounds}))
print("routing rounds", len(rounds), "seconds", round(time.monotonic() - t0), "unconnected",
      (rep.get("kicad_drc") or {}).get("unconnected", rep.get("unrouted")), "errors", (rep.get("kicad_drc") or {}).get("errors"))
