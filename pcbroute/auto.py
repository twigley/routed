"""`pcbroute auto` (§1, §8): fully unattended. constraints -> scripted revision rounds -> (if still failing)
headless Claude planner escalation -> best candidate spliced into the user's board -> kicad-cli verify -> report.
The agent is optional and never blocks: unavailable, failing or over budget just means no more agent rounds."""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from . import portfolio
from .agent import guides as gmod
from .agent import planner_agent, render
from .constraints.prepare import prepare
from .executor.engine_client import EngineClient
from .executor.worker import copper_layers
from .io.splice import refuse_overwrite, splice_copper
from .revise import rules
from .revise.loop import revise_board
from .select.potential import rank_key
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


def agent_failures(packets: list[dict]) -> str:
    """Failure packets for the agent, one compact line each. The full packets (every attempt logged) ran to ~9000
    lines on dual_smd; the agent read a quarter and only suggested what the scripted rounds already do."""
    r = lambda v: [round(x, 2) if isinstance(x, float) else x for x in v]  # noqa: E731
    rows = [{"net_name": p.get("net_name", p["net"]), "from": r(p["from"]), "to": r(p["to"]),
             "length_mm": p.get("length_mm"), "corridor": r(p.get("corridor", [])),
             "category": p.get("suggested_category"), "tried": len(p.get("attempts", [])),
             "last_reason": (p.get("attempts") or [{}])[-1].get("reason", "")[:80],
             "blocking_nets": [b.get("net_name", b.get("net")) for b in p.get("blocking_nets", [])[:3]]}
            for p in packets]
    return "[\n" + ",\n".join(json.dumps(x) for x in rows) + "\n]\n"


def run_auto(board: Path, out: Path, constraints: str | None = None, guides_path: str | None = None,
             budget_s: float = 1800, workers: int = 6, k: int | None = None, seed: int = 0, agent: bool = True,
             agent_rounds: int = 5, agent_budget_usd: float = 1.0, model: str = planner_agent.DEFAULT_MODEL,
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

    # phase 2: agent escalation (§8)
    cost = 0.0
    if agent and not best["clean_pass"] and not planner_agent.available():
        log["phases"].append({"phase": "agent", "skipped": "claude CLI not available"})
    for a in range(agent_rounds if agent and planner_agent.available() else 0):
        if best["clean_pass"] or left() < 60 or cost >= agent_budget_usd:
            break
        rd = out / f"agent{a}"
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "failures.json").write_text(agent_failures(best.get("failures", [])))
        (rd / "board.json").write_text(json.dumps(bj))
        (rd / "guides.current.json").write_text(json.dumps(g, indent=1))
        if best.get("saved"):
            render.render(best["saved"], rd, best.get("failures", []), python=sys.executable)
        ans = planner_agent.ask(rd, model=model, budget_usd=agent_budget_usd - cost)
        cost += ans.get("cost_usd", 0.0)
        entry = {"phase": "agent", "round": a, "ok": ans["ok"], "cost_usd": round(ans.get("cost_usd", 0.0), 5),
                 "error": ans.get("error"), "errors": ans.get("errors")}
        if ans["ok"]:
            (rd / "patch.json").write_text(json.dumps(ans["patch"], indent=1))
            g = gmod.merge(g, ans["patch"])
            gplan, gpatch, warn = gmod.to_executor(g, codes)
            gplan = {**gplan, **siplan}
            merged = {**patch, **{k2: v for k2, v in gpatch.items() if k2 != "order_first"},
                      "order_first": gpatch["order_first"] + [n for n in patch.get("order_first", [])
                                                              if n not in gpatch["order_first"]]}
            # like `pcbroute revise`: start from the best routing and move only the guided nets (a from-scratch
            # re-route needs the full per-candidate time, which the scripted phase has mostly used up)
            unroute = sorted({codes[n] for n in (g.get("nets") or {}) if n in codes})
            base = Path(best["saved"]) if best.get("saved") and unroute else work
            cands = portfolio.run(base, rd / "candidates", k=k, workers=workers, seed=seed + 7919 * (a + 1),
                                  seconds=max(30.0, min(600.0, left() / 2)), strip=rip_existing and base == work,
                                  plan=gplan, patch=merged, unroute=unroute if base != work else None)
            rb = cands[0]
            entry.update(clean=rb["clean_pass"], unrouted=rb.get("unrouted"), notes=ans["patch"].get("notes"),
                         warnings=warn)
            if rank_key(rb) > rank_key(best):
                best = rb
            patch = rules.patch_from_failures(rb.get("failures", []), merged)
        log["phases"].append(entry)
        if not ans["ok"] and ans.get("error") in ("claude CLI not on PATH",):
            break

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
                   vias=best.get("vias"), wirelength_mm=best.get("wirelength_mm"), agent_cost_usd=round(cost, 5),
                   seconds=round(time.monotonic() - t0, 1), failures=best.get("failures", []),
                   placement_flags=patch.get("flags", []))
        if final.is_file():
            publish_auto(final, out, log)
        else:
            write_summary(out, log)
    return log
