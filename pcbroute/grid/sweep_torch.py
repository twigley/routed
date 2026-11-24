"""Torch port of grid/sweep_reference.py (§6.4 GPU option): Bellman-Ford over straight runs, each relaxation a
segmented prefix-min done with `torch.cummin`. Same conventions as the reference (int64 costs, entering-cell
cost, no corner cutting, adjacent-layer vias). Exact: tests compare against the reference Dijkstra.
"""
from __future__ import annotations

import numpy as np
import torch

from . import sweep_reference as ref

INF = int(ref.INF)


def _prep(cost: np.ndarray, device: str):
    nl, h, w = cost.shape
    fams = ["H", "V", "D+", "D-"]
    out = []
    for f in fams:
        M = ref.line_index_matrix(h, w, f)
        Ws = []
        for l in range(nl):
            cf = cost[l].ravel()
            Wf = ref.edge_weights(M, cf, f, h, w)
            Wb = ref.edge_weights(M[:, ::-1].copy(), cf, f, h, w)
            Ws.append((Wf, Wb))
        # Boolean-mask indexing (t[mask]) returns wrong elements on XPU (torch 2.15.0+xpu): precompute the
        # valid positions on the CPU and use integer index tensors only.
        pos = np.flatnonzero(M.ravel() >= 0)
        cells = M.ravel()[pos]
        Mt = torch.as_tensor(M, device=device)
        Wf = torch.as_tensor(np.stack([x[0] for x in Ws]), device=device)      # (nl, lines, len)
        Wb = torch.as_tensor(np.stack([x[1] for x in Ws]), device=device)
        out.append((Mt, Wf, Wb, torch.as_tensor(pos, device=device), torch.as_tensor(cells, device=device)))
    via_ok = torch.as_tensor(((cost[:-1] > 0) & (cost[1:] > 0)).reshape(nl - 1, -1), device=device) if nl > 1 else None
    return out, via_ok


def _rev(t):
    """Reverse the last dim. Not Tensor.flip: on XPU (torch 2.15.0+xpu) flip returns wrong elements for short
    last dimensions (e.g. 7), any dtype."""
    return t.index_select(-1, torch.arange(t.shape[-1] - 1, -1, -1, device=t.device))


def _seg_sweep(D, W):
    """Batched segmented forward sweep over the last dim (int64), as ref.segmented_forward_sweep."""
    brk = W >= INF
    Wz = torch.where(brk, torch.zeros_like(W), W)
    S = torch.cumsum(Wz, dim=-1)
    seg = torch.cumsum(brk.to(torch.int64), dim=-1)
    start_S = torch.cummax(torch.where(brk, S, torch.full_like(S, -1)), dim=-1).values
    Sloc = S - start_S
    BIG = 1 << 51
    v = torch.where(D >= INF, torch.full_like(D, INF), D - Sloc)
    cm = torch.cummin(v - seg * BIG, dim=-1).values + seg * BIG
    out = torch.where(cm >= INF, torch.full_like(cm, INF), cm + Sloc)
    return torch.minimum(D, out)


def sweep_shortest_paths(cost: np.ndarray, sources, via_cost: int, device: str = "cpu", max_rounds: int = 10_000):
    nl, h, w = cost.shape
    fams, via_ok = _prep(cost, device)
    dist = torch.full((nl, h * w), INF, dtype=torch.int64, device=device)
    for (l, y, x) in sources:
        dist[l, y * w + x] = 0
    for it in range(1, max_rounds + 1):
        old = dist.clone()
        for M, Wf, Wb, pos, cells in fams:
            pad = M < 0
            idx = M.clamp(min=0)
            D = torch.where(pad, torch.full(M.shape, INF, dtype=torch.int64, device=device)[None], dist[:, idx])
            D = _seg_sweep(D, Wf)
            Db = _rev(_seg_sweep(_rev(D), Wb))
            D = torch.minimum(D, Db)
            vals = D.reshape(nl, -1).index_select(1, pos)
            dist = dist.scatter_reduce(1, cells.expand(nl, -1), vals, reduce="amin")
        if via_ok is not None:
            for l in range(nl - 1):
                a, b = dist[l], dist[l + 1]
                nb = torch.where(via_ok[l] & (a < INF), a + via_cost, torch.full_like(a, INF))
                na = torch.where(via_ok[l] & (b < INF), b + via_cost, torch.full_like(b, INF))
                dist[l + 1] = torch.minimum(b, nb)
                dist[l] = torch.minimum(a, na)
        if torch.equal(dist, old):
            return dist.reshape(nl, h, w).cpu().numpy(), it
    raise RuntimeError("sweep did not converge")
