"""Exact Euclidean distance transform in PyTorch (§6.4; CPU reference: scipy.ndimage.distance_transform_edt).

Separable, exact on the grid: pass 1 gives each cell's distance to the nearest obstacle in its column (running
max/min of obstacle row indices); pass 2 is the exact row minimisation d2[i,j] = min_k (j-k)^2 + g[i,k]^2,
done brute force in row chunks (O(W^2) per row: simple tensor ops, the regime where a GPU can help).
Returns distances in cells (float32) to the nearest True cell of `obstacles`.
"""
from __future__ import annotations

import torch

BIG = 1 << 30


def edt(obstacles: torch.Tensor, chunk_rows: int = 64) -> torch.Tensor:
    obs = obstacles.to(torch.bool)
    H, W = obs.shape
    dev = obs.device
    rows = torch.arange(H, device=dev).unsqueeze(1).expand(H, W)
    # pass 1: nearest obstacle above (running max of obstacle row) and below (running min, done top-down on reversed rows)
    last_above = torch.cummax(torch.where(obs, rows, torch.full_like(rows, -BIG)), dim=0).values
    rrows = rows.index_select(0, torch.arange(H - 1, -1, -1, device=dev))
    robs = obs.index_select(0, torch.arange(H - 1, -1, -1, device=dev))
    first_below_r = torch.cummin(torch.where(robs, rrows, torch.full_like(rows, BIG)), dim=0).values
    first_below = first_below_r.index_select(0, torch.arange(H - 1, -1, -1, device=dev))
    g = torch.minimum(rows - last_above, first_below - rows).clamp(max=BIG // 4)       # (H, W) column distance
    g2 = g.to(torch.int64) ** 2
    # pass 2: exact row minimisation
    cols = torch.arange(W, device=dev)
    dx2 = (cols.unsqueeze(0) - cols.unsqueeze(1)).to(torch.int64) ** 2                   # (W_out j, W_in k)
    out = torch.empty((H, W), dtype=torch.int64, device=dev)
    for i0 in range(0, H, chunk_rows):
        blk = g2[i0:i0 + chunk_rows]                                                       # (h, W_in)
        out[i0:i0 + chunk_rows] = (dx2.unsqueeze(0) + blk.unsqueeze(1)).min(dim=2).values
    return out.to(torch.float32).sqrt()
