"""Differentiable global plan (§6.2, DGR-style), batched over M restarts on XPU/CUDA/MPS/CPU.

Per connection c, candidate k: logits theta[m, c, k]; p = softmax((theta + Gumbel) / tau).
Expected demand d_e = sum_{c,k} p[c,k] * usage[c,k,e]; loss = w_o * sum_e sigmoid(sharp * (d_e - cap_e - shift))
+ w_v * E[vias] + w_l * E[wirelength_mm]. Adam(lr), tau *= decay every `decay_every` iterations.
Gumbel noise is drawn on the CPU from a seeded generator and moved to the device, so CPU and GPU runs see
identical noise and agree within float tolerance.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass

import numpy as np
import torch

from ..device import pick_device
from .candidates import Candidate


@dataclass
class Hyper:
    w_overflow: float = 500.0     # DGR starting values (§6.2); retuned values are logged per run
    w_via: float = 4.0
    w_wl: float = 0.5
    lr: float = 0.3
    iters: int = 1000
    tau0: float = 1.0
    decay: float = 0.9
    decay_every: int = 100
    stop_rel: float = 1e-3        # early stop: loss improved < stop_rel over the last `stop_every` iterations
    stop_every: int = 50
    sharp: float = 6.0            # PCB retune (M4): DGR's sigmoid(d - c) charged ~50 per track *under* capacity
    shift: float = 0.5
    w_hist: float = 20.0          # history cost weight per unit of demand on failure-region edges (M5)            # (500 x 0.1), more than a via; a sharp step at c + 0.5 makes in-capacity use ~free


@dataclass
class Problem:
    usage_rows: np.ndarray        # flat candidate index c*K + k, one entry per used gcell edge
    usage_cols: np.ndarray        # gcell edge index
    vias: np.ndarray              # (C, K)
    wl: np.ndarray                # (C, K)
    mask: np.ndarray              # (C, K) bool: candidate exists
    cap: np.ndarray               # (E,)
    hist: np.ndarray | None = None  # (E,) PathFinder history cost

    @classmethod
    def build(cls, cands: list[list[Candidate]], cap: np.ndarray, hist: np.ndarray | None = None) -> "Problem":
        C, K = len(cands), max(1, max((len(c) for c in cands), default=1))
        rows, cols = [], []
        vias, wl, mask = np.zeros((C, K), np.float32), np.zeros((C, K), np.float32), np.zeros((C, K), bool)
        for c, cl in enumerate(cands):
            for k, cand in enumerate(cl):
                mask[c, k] = True
                vias[c, k], wl[c, k] = cand.vias, cand.wl_mm
                rows += [c * K + k] * len(cand.edges)
                cols += cand.edges
        return cls(np.asarray(rows, np.int64), np.asarray(cols, np.int64), vias, wl, mask, cap.astype(np.float32),
                   None if hist is None else hist.astype(np.float32))


def _terms(p, prob_t, hp: Hyper):
    M = p.shape[0]
    rows, cols, vias, wl, cap, hist = prob_t
    flat = p.reshape(M, -1)
    demand = torch.zeros((M, cap.shape[0]), device=p.device, dtype=p.dtype).index_add_(1, cols, flat[:, rows])
    over = torch.sigmoid(hp.sharp * (demand - cap - hp.shift)).sum(dim=1)
    ev = (p * vias).sum(dim=(1, 2))
    ewl = (p * wl).sum(dim=(1, 2))
    eh = (demand * hist).sum(dim=1)
    return demand, over, ev, ewl, eh


def optimise(prob: Problem, restarts: int = 8, seed: int = 0, hp: Hyper | None = None,
             device: str | None = None) -> dict:
    hp = hp or Hyper()
    dev = device or pick_device()
    M, (C, K) = restarts, prob.mask.shape
    gen = torch.Generator().manual_seed(seed)
    to = lambda a, dt=torch.float32: torch.as_tensor(a, dtype=dt).to(dev)
    hist = prob.hist if prob.hist is not None else np.zeros_like(prob.cap)
    prob_t = (to(prob.usage_rows, torch.int64), to(prob.usage_cols, torch.int64), to(prob.vias), to(prob.wl),
              to(prob.cap), to(hist))
    neg = to(np.where(prob.mask, 0.0, -1e9))
    theta = (0.01 * torch.randn((M, C, K), generator=gen)).to(dev).requires_grad_(True)
    # foreach=False: the multi-tensor Adam kernel hits UR_RESULT_ERROR_DEVICE_LOST on Arc 140V under WSL2
    # (driver 32.0.101.9150, torch 2.15.0+xpu); the per-tensor path is stable.
    opt = torch.optim.Adam([theta], lr=hp.lr, foreach=False)
    tau, t0, hist = hp.tau0, time.monotonic(), []
    for it in range(hp.iters):
        if it and it % hp.decay_every == 0:
            tau *= hp.decay
        u = torch.rand((M, C, K), generator=gen).clamp_(1e-10, 1 - 1e-10)
        g = (-torch.log(-torch.log(u))).to(dev)
        p = torch.softmax((theta + g + neg) / tau, dim=2)
        _, over, ev, ewl, eh = _terms(p, prob_t, hp)
        loss = (hp.w_overflow * over + hp.w_via * ev + hp.w_wl * ewl + hp.w_hist * eh).sum()
        opt.zero_grad()
        loss.backward()
        opt.step()
        if it % hp.stop_every == 0 or it == hp.iters - 1:
            cur = float(loss.detach().cpu()) / M
            if hist and hp.stop_rel > 0 and hist[-1][1] - cur < hp.stop_rel * abs(hist[-1][1]):
                hist.append((it, cur))
                break
            hist.append((it, cur))
    with torch.no_grad():
        choice = torch.argmax(theta + neg, dim=2)                           # (M, C)
        # not F.one_hot: on XPU (torch 2.15.0+xpu) it returns all-zero rows for some entries
        hard = (choice.unsqueeze(-1) == torch.arange(K, device=choice.device)).to(torch.float32)
        demand, over, ev, ewl, _ = _terms(hard, prob_t, hp)
        overflow_edges = (demand > prob_t[4] + 1e-6).sum(dim=1)
    return {"choice": choice.cpu().numpy(), "demand": demand.cpu().numpy(), "overflow_edges": overflow_edges.cpu().numpy(),
            "vias": ev.cpu().numpy(), "wl_mm": ewl.cpu().numpy(), "loss_history": hist, "device": dev,
            "seconds": round(time.monotonic() - t0, 3), "hyper": asdict(hp), "theta": theta.detach().cpu().numpy()}
