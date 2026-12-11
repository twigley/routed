"""PCBWorld-Bench harness: D2-A (synthetic, 128 test boards) and D3-A/B/C (PCBench real boards).

Split lists are PCBWorld's (BSD-3-Clause) `d2a.json` / `d3.json`. Boards live under $PCBROUTE_DATA
(default .work/data), built by PCBWorld's own scripts (see docs/history/M2_REPORT.md).
Clean Pass (CP) = engine reports 0 unrouted and 0 non-connectivity DRC violations; with --verify the saved
board must also be clean under the user's kicad-cli (errors + unconnected), disagreements are recorded.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..executor.worker import Budget, result_dict, route_file
from ..portfolio import candidate
from ..verify import drc_kicad

SPLITS_DIR = Path(__file__).parent / "splits"
ROOT = Path(__file__).resolve().parents[2]
SPLITS = {"D2-A": ("d2a.json", "easy"), "D3-A": ("d3.json", "easy"), "D3-B": ("d3.json", "medium"),
          "D3-C": ("d3.json", "hard")}


def data_root() -> Path:
    return Path(os.environ.get("PCBROUTE_DATA", ROOT / ".work" / "data"))


def boards(split: str, part: str = "test") -> list[tuple[str, Path]]:
    fname, diff = SPLITS[split]
    spec = json.loads((SPLITS_DIR / fname).read_text())
    ids = spec[diff][part]
    if os.environ.get("PCBROUTE_BOARD_LIST"):  # experiments: restrict to the ids listed in this file
        keep = {l.strip() for l in Path(os.environ["PCBROUTE_BOARD_LIST"]).read_text().splitlines() if l.strip()}  # ids may contain spaces
        ids = [b for b in ids if b in keep]
    if fname == "d2a.json":
        d = Path(spec["dataset_dirs"][part].replace("${PCBWORLD_DATA_ROOT}", str(data_root())))
        return [(b, d / f"{b}.kicad_pcb") for b in ids]
    base = data_root() / "pcbench" / "exacad_sorted"
    bf = spec.get("board_filename")
    out = []
    for b in ids:
        p = base / b / bf if bf else next((base / b).glob("*.kicad_pcb"), base / b / "missing.kicad_pcb")
        out.append((b, p))
    return out


def _copy_project(src_board: Path, dst_board: Path) -> None:
    for ext in (".kicad_pro", ".kicad_dru"):
        s = src_board.with_suffix(ext)
        if s.exists():
            shutil.copy(s, dst_board.with_suffix(ext))


def _one(args) -> dict:
    bid, board, out_dir, ci, seed, seconds, plan = args
    order, s = candidate(ci, seed, planned=plan is not None)
    out = Path(out_dir) / bid / f"c{ci}" / Path(board).name
    base = {"board_id": bid, "candidate": ci, "order": order, "cand_seed": s}
    if plan is not None:
        base["plan"] = {k: plan[k] for k in ("restart", "overflow_edges", "exp_vias", "exp_wl_mm", "plan_seconds") if k in plan}
    try:
        bud = Budget(seconds=seconds, **json.loads(os.environ.get("PCBROUTE_BUDGET", "{}")))  # experiments
        res = result_dict(route_file(Path(board), out=out, seed=s, order=order, budget=bud,
                                     python=sys.executable, plan=plan))
    except Exception as e:  # noqa: BLE001 — one bad board must not kill the run
        return {**base, "board": str(board), "clean_pass": False, "phi": float("-inf"), "error": f"{type(e).__name__}: {e}"}
    return {**base, **res}


def _plan_job(args) -> tuple[str, list]:
    """Planner as an ordinary CPU worker job (one torch thread), so planning runs in parallel with routing."""
    bid, board, restarts, seed, iters = args
    import torch
    torch.set_num_threads(1)
    from ..planner import diffplan, plan as pplan
    import os
    # experiments: PCBROUTE_PLAN_OPTS='{"gcell_mm": 0.5, "w_via": 2}' (Hyper fields + gcell_mm)
    opts = json.loads(os.environ.get("PCBROUTE_PLAN_OPTS", "{}"))
    sizes = opts.pop("gcell_mix", [opts.pop("gcell_mm")] if "gcell_mm" in opts else list(pplan.DEFAULT_SIZES))
    hp = diffplan.Hyper(**({"iters": iters} if iters else {}), **opts)
    ordered = pplan.plan_mixed(board, restarts, seed=seed, hp=hp, sizes=sizes, python=sys.executable)
    return bid, ordered


def _verify(row: dict, board: Path) -> dict:
    out = Path(row["saved"])
    _copy_project(board, out)
    try:
        d = drc_kicad.run_drc(out, save=True)
    except Exception as e:  # noqa: BLE001
        return {"kicad_cli": {"error": str(e)}}
    return {"kicad_cli": {"version": d.kicad_version, "errors": len(d.errors), "unconnected": len(d.unconnected),
                          "by_type": d.by_type()},
            "cp_verified": row["clean_pass"] and d.clean, "drc_disagree": row["clean_pass"] != d.clean}


def _stats(rows: list[dict]) -> dict:
    n, ok = len(rows), [r for r in rows if "error" not in r]
    return {
        "cp": sum(r["clean_pass"] for r in rows) / n if n else 0.0,
        "routability": sum(r["unrouted"] == 0 for r in ok) / n if n else 0.0,
        "drv_mean": sum(r["drv"] for r in ok) / len(ok) if ok else None,
        "vias_mean": sum(r["vias"] for r in ok) / len(ok) if ok else None,
        "wirelength_mean_mm": sum(r["wirelength_mm"] for r in ok) / len(ok) if ok else None,
        "board_seconds_mean": sum(r["seconds"] for r in ok) / len(ok) if ok else None,
    }


def run(split: str, out_dir: Path, workers: int = 1, seed: int = 0, limit: int | None = None,
        seconds: float = 600.0, verify: bool = False, part: str = "test", ks: tuple[int, ...] = (1,),
        planner: bool = False, planner_device: str | None = None, planner_iters: int | None = None,
        early_stop: bool = False) -> dict:
    from concurrent.futures import ThreadPoolExecutor
    from ..select.potential import rank_key
    out_dir = Path(out_dir) / ((split if part == "test" else f"{split}-{part}") + ("-planner" if planner else "")
                               + ("-waves" if early_stop else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    items = boards(split, part)[:limit]
    missing = [b for b, p in items if not p.exists()]
    items = [(b, p) for b, p in items if p.exists()]
    paths = dict(items)
    K = max(ks)
    t0 = time.monotonic()
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as ex, open(out_dir / "results.jsonl", "w") as f:
        if early_stop:
            # anytime waves (§7): candidate i only for boards no earlier candidate made clean. With the planner,
            # candidate 0 is the unplanned baseline and only boards it fails are planned (in parallel jobs).
            remaining, plans = list(items), {}
            for ci in range(K):
                if not remaining:
                    break
                if planner and ci == 1:
                    plans = dict(ex.map(_plan_job, [(b, str(p), K - 1, seed, planner_iters) for b, p in remaining]))
                jobs = [(b, str(p), str(out_dir), ci, seed, seconds, plans[b][ci - 1] if planner and ci >= 1 else None)
                        for b, p in remaining]
                for row in ex.map(_one, jobs):
                    rows.append(row)
                    f.write(json.dumps({k: v for k, v in row.items() if k != "failures"}) + "\n")
                    f.flush()
                done = {r["board_id"] for r in rows if r.get("clean_pass")}
                remaining = [(b, p) for b, p in remaining if b not in done]
            futs = []
        elif planner:
            # the main process owns the GPU: plan board b, submit its K candidates, plan b+1 while they route
            from ..planner import diffplan, plan as pplan
            hp = diffplan.Hyper(iters=planner_iters) if planner_iters else None
            futs = []
            for b, p in items:
                tp = time.monotonic()
                out = pplan.plan_board(p, restarts=K, seed=seed, hp=hp, device=planner_device, python=sys.executable)
                for pl in out["plans"]:
                    pl["plan_seconds"] = round(time.monotonic() - tp, 2)
                futs += [ex.submit(_one, (b, str(p), str(out_dir), ci, seed, seconds, out["plans"][ci])) for ci in range(K)]
        else:
            # candidate-major order so a partial run still has candidate 0 for every board
            futs = [ex.submit(_one, (b, str(p), str(out_dir), ci, seed, seconds, None)) for ci in range(K) for b, p in items]
        for fut in as_completed(futs):
            row = fut.result()
            rows.append(row)
            f.write(json.dumps({k: v for k, v in row.items() if k != "failures"}) + "\n")
            f.flush()
    wall = round(time.monotonic() - t0, 1)
    by_board: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (r["board_id"], r["candidate"])):  # commit order = job id order
        by_board.setdefault(r["board_id"], []).append(r)
    best = {k: [max(c[:k], key=rank_key) for c in by_board.values()] for k in ks}
    final = best[K]
    if verify:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as tp:
            for r, v in zip(final, tp.map(lambda r: _verify(r, paths[r["board_id"]]) if r.get("saved") else {}, final)):
                r.update(v)
    (out_dir / "failures.json").write_text(json.dumps({r["board_id"]: r.get("failures", []) for r in final
                                                       if not r.get("clean_pass")}, indent=1))
    (out_dir / "best.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "failures"} for r in final],
                                                  indent=1))
    summ = {"split": split, "boards": len(by_board), "missing_boards": missing,
            "errors": sorted({r["board_id"] for r in rows if "error" in r}),
            **_stats(best[min(ks)]),
            "cp_at_k": {str(k): _stats(best[k])["cp"] for k in ks},
            "candidate_jobs": len(rows), "wall_seconds": wall, "workers": workers, "seed": seed}
    if verify:
        v = [r for r in final if "cp_verified" in r]
        summ[f"cp_verified_at_{K}"] = sum(r["cp_verified"] for r in v) / len(final) if final else 0.0
        summ["drc_disagreements"] = [r["board_id"] for r in v if r["drc_disagree"]]
    (out_dir / "summary.json").write_text(json.dumps(summ, indent=2))
    return summ


def _revise_job(args) -> dict:
    bid, board, out_dir, k, rounds, seed, seconds, planner, iters = args
    import torch
    torch.set_num_threads(1)
    from ..revise.loop import revise_board
    try:
        res = revise_board(Path(board), Path(out_dir) / bid, k=k, rounds=rounds, seed=seed, seconds=seconds,
                           planner=planner, device="cpu", planner_iters=iters or 300)
    except Exception as e:  # noqa: BLE001
        return {"board_id": bid, "clean_pass": False, "error": f"{type(e).__name__}: {e}", "rounds": []}
    best = {k2: v for k2, v in res["best"].items() if k2 != "failures"}
    return {"board_id": bid, **best, "rounds": res["rounds"], "revise_seconds": res["seconds"],
            "flags": res["patch"].get("flags", []), "failures": res["best"].get("failures", [])}


def run_revise(split: str, out_dir: Path, workers: int = 1, seed: int = 0, limit: int | None = None,
               seconds: float = 300.0, part: str = "test", k: int = 3, rounds: int = 5, planner: bool = False,
               planner_iters: int | None = None) -> dict:
    """§6.6 scripted revision per board (one worker job per board); CP after each round."""
    out_dir = Path(out_dir) / ((split if part == "test" else f"{split}-{part}") + f"-revise{rounds}x{k}"
                               + ("-planner" if planner else ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    items = [(b, p) for b, p in boards(split, part)[:limit] if p.exists()]
    t0 = time.monotonic()
    rows = []
    with ProcessPoolExecutor(max_workers=max(1, workers)) as ex, open(out_dir / "results.jsonl", "w") as f:
        jobs = [(b, str(p), str(out_dir), k, rounds, seed, seconds, planner, planner_iters) for b, p in items]
        for fut in as_completed([ex.submit(_revise_job, j) for j in jobs]):
            row = fut.result()
            rows.append(row)
            f.write(json.dumps({k2: v for k2, v in row.items() if k2 != "failures"}, default=str) + "\n")
            f.flush()
    rows.sort(key=lambda r: r["board_id"])
    n = len(rows)
    # CP after round r: clean in any round <= r (rounds stop at the first clean one)
    cp_round = {str(r): sum(any(x["best_clean"] for x in row["rounds"][:r + 1]) for row in rows) / n if n else 0.0
                for r in range(rounds)}
    (out_dir / "failures.json").write_text(json.dumps({r["board_id"]: r.get("failures", []) for r in rows
                                                       if not r.get("clean_pass")}, indent=1))
    summ = {"split": split, "boards": n, "k": k, "rounds": rounds, "planner": planner,
            "cp": sum(r.get("clean_pass", False) for r in rows) / n if n else 0.0, "cp_after_round": cp_round,
            "errors": [r["board_id"] for r in rows if "error" in r],
            "placement_flags": sum(len(r.get("flags", [])) for r in rows),
            "wall_seconds": round(time.monotonic() - t0, 1), "workers": workers, "seed": seed}
    (out_dir / "summary.json").write_text(json.dumps(summ, indent=2))
    return summ


def run_auto_bench(split: str, out_dir: Path, workers: int = 6, seed: int = 0, limit: int | None = None,
                   part: str = "test", budget_s: float = 900, k: int = 3, agent: bool = True,
                   agent_rounds: int = 3, agent_budget_usd: float = 0.05) -> dict:
    """M6: `pcbroute auto` end to end per board (boards one at a time, candidates in parallel). Board rules only."""
    from ..auto import run_auto
    out_dir = Path(out_dir) / ((split if part == "test" else f"{split}-{part}") + ("-auto" if agent else "-auto-noagent"))
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    t0 = time.monotonic()
    with open(out_dir / "results.jsonl", "w") as f:
        for bid, p in [(b, p) for b, p in boards(split, part)[:limit] if p.exists()]:
            tb = time.monotonic()
            try:
                rep = run_auto(p, out_dir / bid, constraints="none", budget_s=budget_s, workers=workers, k=k,
                               seed=seed, agent=agent, agent_rounds=agent_rounds, agent_budget_usd=agent_budget_usd,
                               rip_existing=True, verify=False)
                agent_phases = [x for x in rep["phases"] if x["phase"] == "agent" and "round" in x]
                row = {"board_id": bid, "clean_pass": rep["clean_pass"], "unrouted": rep["unrouted"], "drv": rep["drv"],
                       "scripted_clean": rep["phases"][0]["clean"], "agent_rounds": len(agent_phases),
                       "agent_ok": sum(x["ok"] for x in agent_phases), "agent_cost_usd": rep["agent_cost_usd"],
                       "seconds": round(time.monotonic() - tb, 1), "human_interaction": 0}
            except Exception as e:  # noqa: BLE001
                row = {"board_id": bid, "clean_pass": False, "error": f"{type(e).__name__}: {e}",
                       "seconds": round(time.monotonic() - tb, 1)}
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
    n = len(rows)
    summ = {"split": split, "boards": n, "agent": agent,
            "cp": sum(r["clean_pass"] for r in rows) / n if n else 0.0,
            "scripted_cp": sum(r.get("scripted_clean", False) for r in rows) / n if n else 0.0,
            "agent_cost_usd_total": round(sum(r.get("agent_cost_usd", 0) for r in rows), 4),
            "agent_cost_usd_per_board": round(sum(r.get("agent_cost_usd", 0) for r in rows) / n, 5) if n else 0.0,
            "seconds_per_board": round(sum(r["seconds"] for r in rows) / n, 1) if n else 0.0,
            "errors": [r["board_id"] for r in rows if "error" in r], "wall_seconds": round(time.monotonic() - t0, 1)}
    (out_dir / "summary.json").write_text(json.dumps(summ, indent=2))
    return summ
