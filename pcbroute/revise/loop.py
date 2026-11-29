"""Revision loop (§6.6 / §7 anytime): rounds of K candidates; each round's plans carry the accumulated patch
(failed nets first, blockers after, shove first where blocked, widened corridors) and planner history costs.
Stops at the first Clean Pass, after `rounds`, or when the best potential has not improved for `patience` rounds."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from ..executor.worker import Budget, result_dict, route_file
from ..portfolio import candidate
from ..select.potential import rank_key
from . import rules


def revise_board(board: Path, out_dir: Path, k: int = 3, rounds: int = 5, patience: int = 2, seed: int = 0,
                 seconds: float = 300.0, planner: bool = False, device: str = "cpu", planner_iters: int = 300,
                 strip: bool = True, base_plan: dict | None = None, base_patch: dict | None = None,
                 workers: int = 1, budget_s: float | None = None) -> dict:
    """base_plan/base_patch: user/agent guides (agent/guides.py to_executor) applied under the scripted patches.
    budget_s: no new round once it would end past this many seconds (round 0 always runs)."""
    board, out_dir = Path(board), Path(out_dir)
    patch: dict = dict(base_patch or {})
    hist: list = []
    best, stale, log = None, 0, []
    t0 = time.monotonic()
    for rnd in range(rounds):
        if rnd and budget_s is not None and time.monotonic() - t0 + seconds > budget_s:
            break
        plans = None
        if planner:
            from ..planner import diffplan, plan as pplan
            plans = pplan.plan_mixed(board, k, seed=seed + 1000 * rnd, hp=diffplan.Hyper(iters=planner_iters),
                                     device=device, strip=strip, python=sys.executable, history=hist)
        cands = []
        if workers > 1:  # candidates in parallel engine processes (auto / route); bench runs boards in parallel instead
            from .. import portfolio
            # half the candidates stay unpatched (fresh orders): the patch makes candidates alike, and on dense
            # boards best-of-k gains more from variety than from the patch (measured, OpenESC dual_smd)
            fresh = k // 2 if rnd > 0 else 0
            patches = [patch or None] * (k - fresh) + [base_patch or None] * fresh
            cands = [{"round": rnd, **c} for c in portfolio.run(board, out_dir / f"r{rnd}", k, workers,
                                                                 seed + 1000 * rnd, seconds, strip, base_plan,
                                                                 patch or None, plans=plans, patches=patches)]
        for i in range(k if workers <= 1 else 0):
            order, s = candidate(i, seed + 1000 * rnd, planned=plans is not None)
            out = out_dir / f"r{rnd}" / f"c{i}" / board.name
            try:
                plan = {**(plans[i] if plans else {}), **(base_plan or {})}
                res = result_dict(route_file(board, out=out, seed=s, order=order, strip=strip, python=sys.executable,
                                             budget=Budget(seconds=seconds), plan=plan or None, patch=patch or None))
            except Exception as e:  # noqa: BLE001
                res = {"clean_pass": False, "phi": float("-inf"), "error": f"{type(e).__name__}: {e}", "failures": []}
            cands.append({"round": rnd, "candidate": i, "order": order, **res})
            if res.get("clean_pass"):  # anytime: a clean candidate ends the round (and the loop)
                break
        rbest = max(cands, key=rank_key)
        improved = best is None or rank_key(rbest) > rank_key(best)
        if improved:
            best = rbest
        stale = 0 if improved else stale + 1
        log.append({"round": rnd, "best_clean": rbest["clean_pass"], "best_phi": rbest["phi"],
                    "unrouted": rbest.get("unrouted"), "failures": rules.failure_counts(rbest.get("failures", [])),
                    "global_best_phi": best["phi"], "seconds": round(time.monotonic() - t0, 1)})
        if best["clean_pass"] or stale >= patience:
            break
        patch = rules.patch_from_failures(rbest.get("failures", []), patch)
        hist += [(rnd, tuple(r)) for r in patch["history"][len(hist):]]
    return {"best": best, "rounds": log, "patch": patch, "seconds": round(time.monotonic() - t0, 1)}
