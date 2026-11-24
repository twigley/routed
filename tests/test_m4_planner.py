"""M4 planner: candidates, optimisation behaviour, CPU/XPU agreement."""
import warnings

import numpy as np
import pytest
import torch

from pcbroute.planner import candidates, diffplan, gcell


def _grid(nx=10, ny=8, L=2, cap=2.0):
    return gcell.GCellGrid(0, 0, 1.0, nx, ny, [0, 2][:L], np.full((L, ny, nx - 1), cap, np.float32),
                           np.full((L, ny - 1, nx), cap, np.float32))


def _random_problem(seed=0, C=30, K=12, E=400):
    rng = np.random.default_rng(seed)
    cands = [[candidates.Candidate("x", [], [], list(rng.choice(E, 8, replace=False)), int(rng.integers(0, 3)), 10.0)
              for _ in range(K)] for _ in range(C)]
    return diffplan.Problem.build(cands, rng.integers(1, 3, E).astype(np.float32))


def test_candidates_shapes_layers_and_pin_access():
    g = _grid()
    cs = candidates.build(g, (0.5, 0.5), (6.5, 4.5), [0], [0])
    shapes = {c.shape for c in cs}
    assert {"L-hv", "L-vh"} <= shapes and any(s.startswith("Z-") for s in shapes)
    same = [c for c in cs if c.seg_layers == [0] * len(c.seg_layers)]
    assert all(c.vias == 0 for c in same)
    l_hv = next(c for c in same if c.shape == "L-hv")
    assert len(l_hv.edges) == 6 + 4 - 2          # manhattan gcell edges minus the two pin-access edges
    assert all(c.wl_mm == 10.0 for c in cs)
    assert candidates.build(g, (0.2, 0.2), (0.7, 0.7), [0], [0])[0].shape == "local"


def test_optimiser_removes_overflow():
    g = _grid(cap=1.0)
    # 4 parallel connections over the same rows: only spreading across rows/layers avoids overflow
    cl = [candidates.build(g, (0.5, 3.5), (8.5, 3.5 + d), [0], [0]) for d in (0, 0, 1, 1)]
    res = diffplan.optimise(diffplan.Problem.build(cl, g.capacities()), restarts=2, seed=0,
                            hp=diffplan.Hyper(iters=300), device="cpu")
    assert res["overflow_edges"].min() == 0


@pytest.mark.skipif(not (hasattr(torch, "xpu") and torch.xpu.is_available()), reason="no XPU")
def test_cpu_and_xpu_agree():
    prob = _random_problem()
    hp = diffplan.Hyper(iters=300)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        a = diffplan.optimise(prob, 4, 0, hp, "cpu")
        b = diffplan.optimise(prob, 4, 0, hp, "xpu")
    assert (a["choice"] == b["choice"]).mean() >= 0.95
    assert abs(a["loss_history"][-1][1] - b["loss_history"][-1][1]) / abs(a["loss_history"][-1][1]) < 1e-3
    np.testing.assert_allclose(a["vias"], b["vias"])        # regression: F.one_hot on XPU drops rows
