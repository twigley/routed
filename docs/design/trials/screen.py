"""Reproduce the single-restart development screen in a fresh staged directory."""
import copy
import json
import os
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import yaml

from pcbroute.bench.paired import SWITCHES
from pcbroute.io import sexpr
from pcbroute.place import netlist, placer, run


def screen(case):
    root = Path("screen", case["name"])
    root.mkdir(parents=True)
    sch = Path(case["input"])
    fp = Path(case["args"][case["args"].index("--fp-board") + 1])
    nl = netlist.from_schematic(sch, root / "source")
    frame = run.upgrade_frame(Path(case["variant_args"]["fixed"][1]), root)
    original = placer.place

    def once(*args, **kwargs):
        return original(*args, **kwargs, restarts=1)

    for arm in ("fixed", *SWITCHES):
        switches = {flag: str(int(key == arm)) for key, flag in SWITCHES.items()}
        start = time.monotonic()
        with (patch.dict(os.environ, switches),
              patch.object(placer, "place", once),
              patch.object(netlist, "from_schematic", return_value=copy.deepcopy(nl))):
            log = run.place_schematic(
                sch, root / arm, frame=frame, agent=False, seed=0, iters=400,
                fp_board=fp, fab="jlcpcb", both_sides="--both-sides" in case["args"],
            )
        board = Path(log["board"])
        written = sexpr.parse(board.read_text())
        poses = run.poses(written)
        footprints = sum(1 for _ in written.children("footprint"))
        if arm == "fixed":
            base = poses
        if base.keys() != poses.keys():
            raise ValueError(f"{board} has different references from fixed")
        check = log["kicad_check"]
        if check["status"] not in {"passed", "failed"}:
            raise RuntimeError(f"{board} has no usable DRC result: {check}")
        drc = json.loads(board.with_suffix(".drc.json").read_text())
        findings = drc["violations"] + drc.get("schematic_parity", [])
        errors = Counter(v["type"] for v in findings if v["severity"] == "error")
        if errors != check["error_counts"] or len(drc["unconnected_items"]) != check["unconnected"]:
            raise ValueError(f"{board} placement summary disagrees with KiCad")
        row = dict(case=case["name"], arm=arm, board=str(board), parts=len(poses),
                   footprints=footprints,
                   errors=errors, blocking=check["blocking_error_counts"],
                   missing=log["no_footprint"], relaxed=log["dropped_to_fit"],
                   moved=sum(base[k] != p for k, p in poses.items()),
                   unplaced=len(log["unplaced"]), checked=log["frame_checked"],
                   hpwl=log["hpwl_mm"], experiments=log.get("experiments"),
                   seconds=round(time.monotonic() - start, 2))
        (root / f"{arm}.json").write_text(json.dumps(row))
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    cases = yaml.safe_load(Path("stage/paired.yaml").read_text())["cases"]
    with ProcessPoolExecutor(3) as pool:
        list(pool.map(screen, cases))
