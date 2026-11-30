"""Directional min-plus scans for grid.search on CUDA (Triton).

One lane per straight line of cells (a row, a column or a diagonal) walks it in order: d = min(d, d_prev + w),
w = the cost of entering the cell from its predecessor on the line (inf = no move). A round over the 8
directions relaxes every straight run at once, so a search converges in about as many rounds as its path has
turns, not as many steps as it has cells. Exact float32, same fixed point as the shifted-tensor relaxation.
"""
from __future__ import annotations

import os
import shutil
import sys
import warnings
from pathlib import Path

import torch

# Triton builds a small C launcher: use the env's own compiler when the env is not activated (ssh, cron)
if "CC" not in os.environ and not shutil.which("gcc") and Path(sys.prefix, "bin", "gcc").exists():
    os.environ["CC"] = str(Path(sys.prefix, "bin", "gcc"))
os.environ.setdefault("TRITON_DEFAULT_FP_FUSION", "0")  # Triton 3.10's default; no fused multiply-add in these sums

try:
    import triton
    import triton.language as tl
except ImportError:  # CPU-only installs: grid.search keeps its plain relaxation
    triton = None

BLOCK = 128
_OK: bool | None = None

if triton is not None:
    @triton.jit
    def _scan_vertical(D, Wt, Flag, H, W, NL, dy: tl.constexpr, dx: tl.constexpr, BLOCK: tl.constexpr):
        """Moves (dy, dx) with dy = +-1: lanes are columns (dx = 0) or diagonals, walking row by row. Sets Flag
        if any distance went down."""
        plane = tl.program_id(0).to(tl.int64)
        lane = tl.program_id(1) * BLOCK + tl.arange(0, BLOCK)
        base = plane * H * W
        prev = tl.full((BLOCK,), float("inf"), tl.float32)
        chg = tl.zeros((BLOCK,), tl.int32)
        for t in range(0, H):
            if dy == 1:
                i = t
            else:
                i = H - 1 - t
            if dx == 1:
                col = lane - (H - 1) + t
            elif dx == -1:
                col = lane - t
            else:
                col = lane
            ok = (lane < NL) & (col >= 0) & (col < W)
            off = base + i * W + col
            w = tl.load(Wt + off, mask=ok, other=float("inf"))
            d0 = tl.load(D + off, mask=ok, other=float("inf"))
            d = tl.minimum(d0, prev + w)
            chg = chg | (d < d0).to(tl.int32)
            tl.store(D + off, d, mask=ok)
            prev = d
        tl.atomic_max(Flag, tl.max(chg, axis=0))

    @triton.jit
    def _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, dy: tl.constexpr, dx: tl.constexpr, ln: tl.constexpr, best, nxt):
        """Candidate predecessor (i - dy, j - dx) on layer l: keep it if D there + the step into here is lower."""
        pi, pj = i - dy, j - dx
        ok = (pi >= 0) & (pi < Hb) & (pj >= 0) & (pj < Wb)
        if dy != 0 and dx != 0:  # no corner cutting: both orthogonal cells passable
            a = tl.load(Cb + l * HW + (i - dy) * Wb + j, mask=ok, other=float("inf"))
            c = tl.load(Cb + l * HW + i * Wb + (j - dx), mask=ok, other=float("inf"))
            ok = ok & (a < float("inf")) & (c < float("inf"))
        idx = l * HW + pi * Wb + pj
        val = tl.load(Db + idx, mask=ok, other=float("inf")) + ln * cc
        better = ok & (val < best)
        return tl.where(better, val, best), tl.where(better, idx, nxt)

    @triton.jit
    def _trace(D, C, CV, start, out, n_out, Hb, Wb, MAXLEN, L: tl.constexpr):
        """One program per job: from its target cell, step to the predecessor with the lowest D + step cost until
        a source (D = 0) or no strictly closer cell; cells (flat l, i, j) into out[b], their count into n_out[b]."""
        b = tl.program_id(0).to(tl.int64)
        HW = Hb * Wb
        Db, Cb, CVb = D + b * L * HW, C + b * L * HW, CV + b * HW
        cur = tl.load(start + b)
        here = tl.load(Db + cur)
        tl.store(out + b * MAXLEN, cur)
        n = 1
        go = (here > 0) & (here < float("inf"))
        while go & (n < MAXLEN):
            l = cur // HW
            rem = cur % HW
            i = rem // Wb
            j = rem % Wb
            cc = tl.load(Cb + cur)
            best = float("inf")
            nxt = cur
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, 1, 1.0, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, -1, 1.0, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 0, 1.0, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 0, 1.0, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 1, 1.4142135623730951, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, -1, 1.4142135623730951, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 1, 1.4142135623730951, best, nxt)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, -1, 1.4142135623730951, best, nxt)
            cv = tl.load(CVb + rem)
            for ol in tl.static_range(L):
                val = tl.load(Db + ol * HW + rem) + cv
                better = (ol != l) & (val < best)
                best = tl.where(better, val, best)
                nxt = tl.where(better, ol * HW + rem, nxt)
            now = tl.load(Db + nxt)
            tl.store(out + b * MAXLEN + n, nxt)
            n += 1
            go = (now > 0) & (now < here)
            cur = nxt
            here = now
        tl.store(n_out + b, n)


def trace(D: torch.Tensor, C: torch.Tensor, CV: torch.Tensor, start: torch.Tensor, maxlen: int):
    """Backtrace of every job at once (see _trace): (cells (B, maxlen) int64 flat in (L, H, W), counts (B,))."""
    B, L, H, W = D.shape
    out = torch.empty((B, maxlen), dtype=torch.int64, device=D.device)
    n = torch.empty((B,), dtype=torch.int64, device=D.device)
    _trace[(B,)](D, C.contiguous(), CV.contiguous(), start.contiguous(), out, n, H, W, maxlen, L)
    return out, n


def available(D: torch.Tensor) -> bool:
    global _OK
    if triton is None or not D.is_cuda or D.dtype != torch.float32:
        return False
    if _OK is None:  # one trial launch: no compiler, an unsupported GPU ... -> the plain relaxation
        try:
            t = torch.zeros((1, 1, 2, 2), device=D.device)
            relax(t, {(1, 0): t.clone(), (0, 1): t.clone(), (0, -1): t.clone()}, torch.zeros(1, dtype=torch.int32, device=D.device), {})
            _OK = True
        except Exception as e:  # noqa: BLE001
            warnings.warn(f"Triton scans unavailable, using the plain relaxation: {e}")
            _OK = False
    return _OK


def relax(D: torch.Tensor, step: dict, flag: torch.Tensor, cache: dict) -> None:
    """One round, in place. D (B, L, H, W) contiguous float32; step[(dy, dx)] same shape: cost of entering a cell
    from (i - dy, j - dx). flag (1,) int32 is set if any distance went down. Horizontal moves run on a transposed
    copy through the vertical kernel (coalesced: lanes walk adjacent columns); cache keeps the transposed costs."""
    B, L, H, W = D.shape
    P = B * L
    if "T" not in cache:
        cache["T"] = {dx: step[(0, dx)].transpose(-1, -2).contiguous() for dx in (1, -1)}
    Dt = D.transpose(-1, -2).contiguous()
    for dx, Wt in cache["T"].items():  # (0, dx) in D is (dx, 0) in Dt: H and W swap
        _scan_vertical[(P, triton.cdiv(H, BLOCK))](Dt, Wt, flag, W, H, H, dx, 0, BLOCK=BLOCK)
    D.copy_(Dt.transpose(-1, -2))
    for (dy, dx), Wt in step.items():
        if dy:
            nl = W + H - 1 if dx else W
            _scan_vertical[(P, triton.cdiv(nl, BLOCK))](D, Wt.contiguous(), flag, H, W, nl, dy, dx, BLOCK=BLOCK)
