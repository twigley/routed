"""Plan portfolio (§7 P1): K candidates = (net order, seed) jobs over N engine worker processes, ranked by
Clean Pass then PCBWorld's potential. Results are committed in job-id order, so seed + K give the same
answer regardless of worker count."""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .executor.worker import Budget, result_dict, route_file
from .select.potential import rank_key

# Candidate i = (net order, seed + i). Index 0 is the PCBRouteAgent baseline (shortest-first).
ORDER_SCHEDULE = ("shortest", "random", "shortest", "longest", "random")


PLANNED_SCHEDULE = ("plan", "plan", "shortest", "random", "longest")  # with planner restarts: plan i is used by candidate i


def candidate(i: int, seed: int, planned: bool = False) -> tuple[str, int]:
    sched = PLANNED_SCHEDULE if planned else ORDER_SCHEDULE
    return sched[i % len(sched)], seed + i


def _job(args) -> dict:
    board, out, i, seed, seconds, strip, plan, patch, unroute = args
    order, s = candidate(i, seed, planned=bool(plan and plan.get("hints")))
    try:
        res = result_dict(route_file(Path(board), out=Path(out), seed=s, order=order, strip=strip,
                                     budget=Budget(seconds=seconds), python=sys.executable, plan=plan, patch=patch,
                                     unroute=unroute))
    except Exception as e:  # noqa: BLE001 — a crashed candidate just loses
        res = {"clean_pass": False, "phi": float("-inf"), "error": f"{type(e).__name__}: {e}"}
    return {"candidate": i, "order": order, "cand_seed": s, **res}


def run(board: Path, out_dir: Path, k: int, workers: int, seed: int = 0, seconds: float = 600.0,
        strip: bool = False, plan: dict | None = None, patch: dict | None = None,
        plans: list[dict] | None = None, first: int = 0, unroute: list[int] | None = None,
        patches: list | None = None) -> list[dict]:
    """Returns candidates best-first. `plan`/`patch` (guides, revision) apply to every candidate; `plans[j]`
    (planner restarts) is merged into candidate first + j; `patches[j]`, if given, replaces `patch` for it."""
    out_dir = Path(out_dir)
    jobs = [(str(board), str(out_dir / f"c{i}" / Path(board).name), i, seed, seconds, strip,
             ({**plans[i - first], **(plan or {})} if plans else plan) or None,
             patches[i - first] if patches else patch, unroute)
            for i in range(first, first + k)]
    with ProcessPoolExecutor(max_workers=max(1, min(workers, k))) as ex:
        results = list(ex.map(_job, jobs))  # map preserves job order
    return sorted(results, key=lambda r: (rank_key(r), -r["candidate"]), reverse=True)


def run_waves(board: Path, out_dir: Path, k: int, workers: int, seed: int = 0, seconds: float = 600.0,
              strip: bool = False, plan: dict | None = None, patch: dict | None = None, planner: bool = True,
              planner_iters: int = 300) -> list[dict]:
    """Anytime portfolio (§7): one unplanned candidate; only if it is not clean, plan k-1 restarts (mixed gcell
    sizes, CPU) and run them in parallel. Returns all candidates best-first."""
    first = run(board, out_dir, 1, workers, seed, seconds, strip, plan, patch)
    if first[0]["clean_pass"] or k <= 1:
        return first
    plans = None
    if planner:
        from .planner import diffplan
        from .planner.plan import plan_mixed
        plans = plan_mixed(Path(board), k - 1, seed=seed, hp=diffplan.Hyper(iters=planner_iters), strip=strip,
                           python=sys.executable)
    rest = run(board, out_dir, k - 1, workers, seed, seconds, strip, plan, patch, plans=plans, first=1)
    return sorted(first + rest, key=lambda r: (rank_key(r), -r["candidate"]), reverse=True)
