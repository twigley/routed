"""Candidate ranking (§7): PCBWorld potential and a Pareto set.

Phi = -(f_drv + lam_w * wirelength_mm + lam_v * vias),  f_drv = 3 ln(1 + x/2) + sum_i ln(1 + x_i/2)
x = number of nets with violations, x_i = violation count on net i. Unconnected items count as violations
(they are DRC "Missing connection" items), so an incomplete board always ranks below a complete one with
equal geometry.
"""
from __future__ import annotations

import math

LAMBDA_W, LAMBDA_V = 0.002, 0.1


def f_drv(per_net: dict[str, int]) -> float:
    x = sum(1 for c in per_net.values() if c > 0)
    return 3 * math.log1p(x / 2) + sum(math.log1p(c / 2) for c in per_net.values())


def phi(per_net_violations: dict[str, int], wirelength_mm: float, vias: int,
        lam_w: float = LAMBDA_W, lam_v: float = LAMBDA_V) -> float:
    return -(f_drv(per_net_violations) + lam_w * wirelength_mm + lam_v * vias)


def pareto(cands: list[dict], keys=("cp", "drv", "vias", "wirelength_mm")) -> list[dict]:
    """Non-dominated set: cp maximised, the other keys minimised."""
    def better_eq(a, b):
        return all((a[k] >= b[k]) if k == "cp" else (a[k] <= b[k]) for k in keys)
    return [c for c in cands
            if not any(better_eq(o, c) and any(o[k] != c[k] for k in keys) for o in cands if o is not c)]


def rank_key(c: dict) -> tuple:
    """Best-of-k ordering: Clean Pass first, then fewest problems (unrouted connections + DRVs), then Phi.
    Phi alone ranks incomplete boards badly: its per-net log barely counts many misses on one net and it charges
    every via, so on dual_smd it picked 159 unrouted with 90 vias over 94 unrouted with 146 vias. (Phi is still the
    tie-break and stays the benchmark potential.)"""
    problems = (c.get("unrouted") if c.get("unrouted") is not None else math.inf) + (c.get("drv") or 0)
    return (bool(c["clean_pass"]), -problems, c["phi"])
