"""PathFinder-style history cost on gcell edges (§6.6): every round, edges inside failure regions gain
present_factor = min(1.15 ** round, 8). History only grows (no decay: OrthoRoute's bug was a decay that
let congestion triple every iteration)."""
from __future__ import annotations

import numpy as np

from ..planner.gcell import GCellGrid

BASE, CAP = 1.15, 8.0


def edge_mask(g: GCellGrid, region: tuple[float, float, float, float]) -> np.ndarray:
    x0, y0, x1, y1 = region
    gy0, gx0 = g.cell(x0, y0)
    gy1, gx1 = g.cell(x1, y1)
    L = len(g.layers)
    h = np.zeros(g.cap_h.shape, bool)
    v = np.zeros(g.cap_v.shape, bool)
    h[:, gy0:gy1 + 1, gx0:max(gx0, gx1)] = True
    v[:, gy0:max(gy0, gy1), gx0:gx1 + 1] = True
    return np.concatenate([h.ravel(), v.ravel()]) if L else np.zeros(0, bool)


def accumulate(g: GCellGrid, history: np.ndarray | None, regions: list, round_idx: int) -> np.ndarray:
    hist = np.zeros(g.n_edges, np.float32) if history is None else history.copy()
    add = min(BASE ** round_idx, CAP)
    for reg in regions:
        hist[edge_mask(g, reg)] += add
    return hist
