"""Global-routing grid (§6.2): gcells over the board, per-layer edge capacities from a fine blockage raster."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..grid import waypoint_astar as wa


@dataclass
class GCellGrid:
    x0: float
    y0: float
    size: float
    nx: int
    ny: int
    layers: list[int]
    cap_h: np.ndarray   # (L, ny, nx-1): capacity of edge (y, x)->(y, x+1)
    cap_v: np.ndarray   # (L, ny-1, nx): capacity of edge (y, x)->(y+1, x)

    def cell(self, x: float, y: float) -> tuple[int, int]:
        return (min(self.ny - 1, max(0, int((y - self.y0) / self.size))),
                min(self.nx - 1, max(0, int((x - self.x0) / self.size))))

    def center(self, gy: int, gx: int) -> tuple[float, float]:
        return (self.x0 + (gx + 0.5) * self.size, self.y0 + (gy + 0.5) * self.size)

    @property
    def n_edges(self) -> int:
        return self.cap_h.size + self.cap_v.size

    def h_index(self, l: int, gy: int, gx: int) -> int:
        return int(np.ravel_multi_index((l, gy, gx), self.cap_h.shape))

    def v_index(self, l: int, gy: int, gx: int) -> int:
        return self.cap_h.size + int(np.ravel_multi_index((l, gy, gx), self.cap_v.shape))

    def capacities(self) -> np.ndarray:
        return np.concatenate([self.cap_h.ravel(), self.cap_v.ravel()]).astype(np.float32)


def build(snap: dict, layers: list[int], bbox: tuple[float, float, float, float], track_pitch: float,
          size: float = 1.0, raster: float = 0.2) -> GCellGrid:
    """track_pitch = default width + clearance. Capacity of an edge = tracks that fit across the gcell side,
    scaled by the free fraction of the two gcells it joins (pads, keep-outs, existing copper are blockage)."""
    x0, y0, x1, y1 = bbox
    nx, ny = max(2, math.ceil((x1 - x0) / size)), max(2, math.ceil((y1 - y0) / size))
    win = wa.Window(x0, y0, x0 + nx * size, y0 + ny * size, raster)
    cu, edge, _ = wa.obstacle_masks(snap, win, layers, net=-1)  # net -1: every pad/track is blockage
    k = max(1, int(round(size / raster)))
    H, W = ny * k, nx * k
    blocked = np.zeros((len(layers), H, W), bool)
    blocked[:, :min(H, cu.shape[1]), :min(W, cu.shape[2])] = cu[:, :H, :W] | edge[None, :H, :W]
    free = 1.0 - blocked.reshape(len(layers), ny, k, nx, k).mean(axis=(2, 4))      # (L, ny, nx)
    base = max(1.0, math.floor(size / track_pitch))
    cap_h = base * np.minimum(free[:, :, :-1], free[:, :, 1:])
    cap_v = base * np.minimum(free[:, :-1, :], free[:, 1:, :])
    return GCellGrid(x0, y0, size, nx, ny, list(layers), cap_h.astype(np.float32), cap_v.astype(np.float32))
