"""`pcbroute auto` with the legacy (portfolio) router (§1): constraints -> scripted revision rounds -> best candidate
spliced into the user's board -> kicad-cli verify -> report."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from .agent import guides as gmod
from .constraints.prepare import prepare
from .executor.engine_client import EngineClient
from .executor.worker import copper_layers
from .io.splice import refuse_overwrite, splice_copper
from .revise.loop import revise_board
from .verify import drc_kicad, practice


def board_json(board: Path) -> dict:
    with EngineClient(python=sys.executable) as eng:
        eng.construct(Path(board).resolve(), engine_seed=0)
        r = eng.r
        bb = r.get_board_bbox()
        layers = copper_layers(r.get_copper_layer_count())
        nets: dict[str, dict] = {}
        for p in r.get_pads():
            if p.net_code > 0:
                n = nets.setdefault(p.net_name, {"code": p.net_code, "pads": []})
                if len(n["pads"]) < 24:
                    n["pads"].append([round(p.x_mm, 3), round(p.y_mm, 3), p.layer, f"{p.footprint_ref}.{p.pad_name}"])
    names = {0: "F.Cu", 2: "B.Cu"}
    return {"copper_layers": [names.get(l, f"In{(l - 4) // 2 + 1}.Cu") for l in layers],
            "bbox_mm": [bb.x_mm, bb.y_mm, bb.x_mm + bb.width_mm, bb.y_mm + bb.height_mm], "nets": nets}


def run_auto(board: Path, out: Path, constraints: str | None = None, guides_path: str | None = None,
             budget_s: float = 1800, workers: int = 6, k: int | None = None, seed: int = 0,
             rip_existing: bool = False, verify: bool = True, planner: bool = True, fab: str | None = None) -> dict:
    t0 = time.monotonic()
    board, out = Path(board).resolve(), Path(out)
    from .verify import si_rules
    refuse_overwrite(board, out / "best" / board.name, out / "work" / board.name)  # before hours of routing
    w, crep = prepare(board, constraints, out, fab)
    siplan = si_rules.si_plan(crep)
    work = w["board"]
    k = k or workers
    left = lambda: budget_s - (time.monotonic() - t0)  # noqa: E731
    bj = board_json(work)
    codes = {n: v["code"] for n, v in bj["nets"].items()}
    g = gmod.load(Path(guides_path)) if guides_path else {"version": 1, "nets": {}}
    gplan, gpatch, warn = gmod.to_executor(g, codes)
    gplan = {**gplan, **siplan}
    log: dict = {"board": str(board), "guides_warnings": warn, "phases": []}

    # phase 1: scripted revision (§6.6)
    per_cand = max(30.0, min(600.0, left() / 4))
    sres = revise_board(work, out / "scripted", k=k, rounds=5, seed=seed, seconds=per_cand, strip=rip_existing,
                        base_plan=gplan, base_patch=gpatch, workers=workers, planner=planner,
                        budget_s=left())
    best, patch = sres["best"], sres["patch"]
    log["phases"].append({"phase": "scripted", "rounds": sres["rounds"], "seconds": sres["seconds"],
                          "clean": best["clean_pass"]})

    # output (§1: the original file is never modified)
    import tempfile
    from .io.outputs import publish_auto, write_summary
    with tempfile.TemporaryDirectory(dir=out, prefix=".portfolio-") as td:
        final = Path(td) / board.name
        if best.get("saved"):
            splice_copper(board, Path(best["saved"]), final)
            shutil.copy(w["pro"], final.with_suffix(".kicad_pro"))
            shutil.copy(w["dru"], final.with_suffix(".kicad_dru"))
            (out / "guides.final.json").write_text(json.dumps(g, indent=1))
        if best.get("saved"):
            log["si"] = si_rules.si_report(Path(best["saved"]), crep, crep.get("stackup", {}))
        if verify and final.exists() and drc_kicad.find_kicad_cli():
            d = drc_kicad.run_drc(final, save=True)
            log["kicad_cli"] = {"version": d.kicad_version, "errors": len(d.errors), "unconnected": len(d.unconnected),
                                "clean": d.clean, "agrees_with_engine": d.clean == best["clean_pass"]}
        if final.exists():
            log["practice"] = practice.check(final, crep["fab"]["profile"])
            if must := log["practice"]["must"]:
                log["fab"] = {"profile": crep["fab"]["profile"], "violations": must}
        log.update(output=str(out / "best" / board.name), best_engine_board=best.get("saved"), work_board=str(work), clean_pass=best["clean_pass"], unrouted=best.get("unrouted"), drv=best.get("drv"),
                   vias=best.get("vias"), wirelength_mm=best.get("wirelength_mm"),
                   seconds=round(time.monotonic() - t0, 1), failures=best.get("failures", []),
                   placement_flags=patch.get("flags", []))
        if final.is_file():
            publish_auto(final, out, log)
        else:
            write_summary(out, log)
    return log
