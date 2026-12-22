"""Place one staged board with changed options, without the KiCad check, and print its measures.

    python docs/design/trials/routability/place_variant.py STAGE SLUG OUT [options]

STAGE is a folder from `python -m pcbroute.bench.paired`. The script places the `fixed` arm of board SLUG into OUT
and prints one JSON line: the placer objective, the signal wirelength and the measures of
`pcbroute.place.routability`. Options:

    --seed N              placement seed (default 0)
    --arm replay          use the designer's placement (all parts fixed)
    --spread X            the `spread` of the placer (1.0 is the first attempt of `auto`, 1.6 the second)
    --feedback FILE       a result of probe.py: its open connections go to the placer as feedback
    --warm                start from the designer's poses, then legalise and refine only
    --set NAME=VALUE      set a constant, for example placer.TIDY=false or function.W_DECOUPLE=1.2
    --pairs X             multiply every affinity pair weight by X
    --kw NAME=VALUE       set an argument of placer.place(), for example assembly_gap=0
    --env NAME=VALUE      set an environment variable, for example PCBROUTE_PLACE_CAPACITY=1

This is a research script of docs/design/PLACEMENT_ROUTABILITY.md. It changes module constants in its own process
only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from pathlib import Path

import yaml


def designer_poses(replay: Path, cache: Path) -> dict:
    """ref -> (x, y, rotation, bottom) of the replay board. An older file format is upgraded into `cache` first."""
    from pcbroute.io import sexpr
    from pcbroute.place import run
    poses = run.poses(sexpr.parse(replay.read_text(encoding="utf-8")))
    if len(poses) <= 1:
        done = sorted(cache.rglob("*.kicad_pcb")) if cache.exists() else []
        if not done:
            cache.mkdir(parents=True, exist_ok=True)
            done = [run.upgrade_frame(replay, cache)]
        poses = run.poses(sexpr.parse(Path(done[0]).read_text(encoding="utf-8")))
    return poses


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stage", type=Path)
    ap.add_argument("slug")
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--arm", choices=("fixed", "replay"), default="fixed")
    ap.add_argument("--spread", type=float)
    ap.add_argument("--feedback", type=Path)
    ap.add_argument("--warm", action="store_true")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--pairs", type=float)
    ap.add_argument("--kw", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--env", action="append", default=[], metavar="NAME=VALUE")
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")
    for item in a.env:
        name, value = item.split("=", 1)
        os.environ[name] = value
    from pcbroute.place import function, placer, routability, run
    from pcbroute.router import board as rboard
    for item in a.set:
        name, value = item.split("=", 1)
        module, attr = name.split(".", 1)
        setattr({"placer": placer, "function": function}[module], attr, json.loads(value))
    if a.pairs is not None:
        for name in ("W_DECOUPLE", "W_SATELLITE", "W_CRYSTAL", "W_STACK"):
            setattr(function, name, getattr(function, name) * a.pairs)
    over: dict = {name: json.loads(value) for name, value in (item.split("=", 1) for item in a.kw)}
    if a.spread is not None:
        over["spread"] = a.spread
    if a.feedback:
        sys.path.insert(0, str(Path(__file__).parent))
        from probe import feedback
        over["feedback"] = feedback(json.loads(a.feedback.read_text()))
    case = next(c for c in yaml.safe_load((a.stage / "paired.yaml").read_text())["cases"] if c["name"] == a.slug)
    args = case["args"]
    replay = a.stage / f"{a.slug}_replay.kicad_pcb"
    run._refill_and_check = lambda *_, **__: {"status": "skipped"}  # no KiCad check: only the poses matter here
    real, info = placer.place, {}

    def place(items, nl, roles, outline, both_sides, **kw):
        kw.update(over)
        geometry = {k: kw[k] for k in ("clearance", "hole_clearance", "hole_to_hole", "edge_clearance", "net_clearances")
                    if k in kw}
        if a.warm:
            poses = designer_poses(replay, a.out.parent / "_upgraded" / a.slug)
            for it in items:
                if it.ref in poses:
                    it.x, it.y, it.rot, it.bottom = poses[it.ref]
            pr = placer.Problem(items, nl, roles, outline, both_sides, kw.get("shape"), kw.get("obstacles"), **geometry)
            info["objective_designer"] = round(pr.hpwl(weighted=True), 1)
            failed = pr.legalize()
            pr.refine(assembly_gap=kw.get("assembly_gap", placer.DEFAULT_ASSEMBLY_GAP))
            res = {"outline": outline, "failed": failed, "hpwl_mm": round(pr.hpwl(), 1), "auto_outline": False,
                   "experiments": {}, "placement_limited": False, "grow_steps": 0, "congestion_peak": None,
                   "refs_hidden": placer.place_refs(items, outline, shape=kw.get("shape")), "dropped_to_fit": [],
                   "assembly_gap_mm": 0, "escape_room": {}}
        else:
            res = real(items, nl, roles, outline, both_sides, **kw)
            pr = placer.Problem(items, nl, roles, outline, both_sides)
        info["feedback"] = res.get("feedback")
        info["objective"] = round(pr.hpwl(weighted=True), 1)
        info["signal_hpwl_mm"] = round(sum(
            max(x) - min(x) + max(y) - min(y) for (w, pins), name in zip(pr.nets, pr._net_names)
            if w == 1.0 and not name.startswith(placer.BLOCK) for x, y in [zip(*(pr.pin_xy(i, p) for i, p in pins))]), 1)
        return res

    placer.place = place
    t0 = time.monotonic()
    log = run.place_schematic(Path(case["input"]), a.out, frame=a.stage / f"{a.slug}_{a.arm}.kicad_pcb",
                              both_sides="--both-sides" in args, seed=a.seed,
                              fp_board=Path(args[args.index("--fp-board") + 1]), fab="jlcpcb")
    planes = routability.plane_nets(rboard.load(replay, "jlcpcb"))
    m = routability.measure(Path(log["board"]), planes=planes)
    print(json.dumps({"slug": a.slug, "seed": a.seed, "seconds": round(time.monotonic() - t0, 1),
                      "unplaced": len(log["unplaced"]), **info, **m}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
