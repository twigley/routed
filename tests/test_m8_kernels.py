"""M8: GPU-portable grid kernels are exact against their CPU references."""
import warnings

import numpy as np
import pytest
import torch

from pcbroute.grid import sweep_reference as ref
from pcbroute.grid import sweep_torch

DEVICES = ["cpu"] + (["xpu"] if hasattr(torch, "xpu") and torch.xpu.is_available() else [])


@pytest.mark.parametrize("device", DEVICES)
def test_sweep_torch_matches_dijkstra(device):
    rng = np.random.default_rng(0)
    for _ in range(40):
        nl, h, w = int(rng.integers(1, 4)), int(rng.integers(3, 20)), int(rng.integers(3, 20))
        cost = rng.integers(1, 6, size=(nl, h, w)).astype(np.int64)
        cost[rng.random((nl, h, w)) < rng.uniform(0, 0.4)] = 0
        free = np.argwhere(cost > 0)
        if len(free) == 0:
            continue
        srcs = [tuple(int(v) for v in free[i]) for i in rng.choice(len(free), size=min(3, len(free)), replace=False)]
        via = int(rng.integers(500, 20000))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            got, _ = sweep_torch.sweep_shortest_paths(cost, srcs, via, device=device)
        assert np.array_equal(got, ref.dijkstra(cost, srcs, via))


@pytest.mark.parametrize("device", DEVICES)
def test_edt_matches_scipy(device):
    from scipy.ndimage import distance_transform_edt

    from pcbroute.grid.edt import edt
    rng = np.random.default_rng(1)
    for h, w, p in ((7, 9, 0.2), (40, 33, 0.05), (128, 200, 0.01)):
        obs = rng.random((h, w)) < p
        obs[0, 0] = True
        ref_d = distance_transform_edt(~obs)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            got = edt(torch.as_tensor(obs, device=device), chunk_rows=16).cpu().numpy()
        assert np.array_equal(np.round(got.astype(np.float64) ** 2), np.round(ref_d ** 2))
