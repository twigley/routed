"""Directional min-plus scans for grid.search on a GPU: Nvidia, Intel or AMD (Triton).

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
_OPTS: dict | None = None

if triton is not None:
    @triton.jit
    def _scan_vertical(D, Wt, Flag, H, W, NL, dy: tl.constexpr, dx: tl.constexpr, BLOCK: tl.constexpr):
        """Moves (dy, dx) with dy = +-1: lanes are columns (dx = 0) or diagonals, walking row by row. Wt: the cost
        of entering each cell; a diagonal step costs sqrt 2 times that, and only if both cells beside it are
        passable (no corner cutting). Sets Flag if any distance went down."""
        plane = tl.program_id(0).to(tl.int64)
        b0 = tl.program_id(1) * BLOCK
        lane = b0 + tl.arange(0, BLOCK)
        base = plane * H * W
        prev = tl.full((BLOCK,), float("inf"), tl.float32)
        chg = tl.zeros((BLOCK,), tl.int32)
        t0, t1 = 0, H  # diagonals: only the steps where some lane of this block is inside the window
        if dx == 1:  # col = lane - (H - 1) + t
            t0 = tl.maximum(0, H - 1 - (b0 + BLOCK - 1))
            t1 = tl.minimum(H, H - 1 - b0 + W)
        elif dx == -1:  # col = lane - t
            t0 = tl.maximum(0, b0 - W + 1)
            t1 = tl.minimum(H, b0 + BLOCK)
        for t in range(t0, t1):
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
            if dx != 0:  # the cells beside the diagonal step: (i - dy, col) and (i, col - dx)
                a = tl.load(Wt + base + (i - dy) * W + col, mask=ok & (i - dy >= 0) & (i - dy < H), other=float("inf"))
                c = tl.load(Wt + base + i * W + (col - dx), mask=ok & (col - dx >= 0) & (col - dx < W), other=float("inf"))
                w = tl.where((a < float("inf")) & (c < float("inf")), w * 1.4142135623730951, float("inf"))
            d0 = tl.load(D + off, mask=ok, other=float("inf"))
            d = tl.minimum(d0, prev + w)
            lower = d < d0
            chg = chg | lower.to(tl.int32)
            tl.store(D + off, d, mask=ok & lower)  # (most cells settle after a few rounds: no write)
            prev = d
        tl.atomic_max(Flag, tl.max(chg, axis=0))

    @triton.jit
    def _via(D, CV, HW, L: tl.constexpr, BLOCK: tl.constexpr):
        """Through vias, in place: each cell on every layer takes min(itself, the best layer here + the via cost)."""
        b = tl.program_id(0).to(tl.int64)
        offs = tl.program_id(1) * BLOCK + tl.arange(0, BLOCK)
        ok = offs < HW
        base = b * L * HW
        m = tl.full((BLOCK,), float("inf"), tl.float32)
        for l in tl.static_range(L):
            m = tl.minimum(m, tl.load(D + base + l * HW + offs, mask=ok, other=float("inf")))
        m = m + tl.load(CV + b * HW + offs, mask=ok, other=float("inf"))
        for l in tl.static_range(L):
            d = tl.load(D + base + l * HW + offs, mask=ok, other=float("inf"))
            tl.store(D + base + l * HW + offs, m, mask=ok & (m < d))

    @triton.jit
    def _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, dy: tl.constexpr, dx: tl.constexpr, ln: tl.constexpr, best, nxt, pdy, pdx, tie):
        """Candidate predecessor (i - dy, j - dx) on layer l: keep it if D there + the step into here is lower; the
        last step's direction gets `tie` off, so near-equal predecessors keep a straight run."""
        pi, pj = i - dy, j - dx
        ok = (pi >= 0) & (pi < Hb) & (pj >= 0) & (pj < Wb)
        if dy != 0 and dx != 0:  # no corner cutting: both orthogonal cells passable
            a = tl.load(Cb + l * HW + (i - dy) * Wb + j, mask=ok, other=float("inf"))
            c = tl.load(Cb + l * HW + i * Wb + (j - dx), mask=ok, other=float("inf"))
            ok = ok & (a < float("inf")) & (c < float("inf"))
        idx = l * HW + pi * Wb + pj
        val = tl.load(Db + idx, mask=ok, other=float("inf")) + ln * cc
        val = tl.where((pdy == dy) & (pdx == dx), val - tie, val)
        better = ok & (val < best)
        return tl.where(better, val, best), tl.where(better, idx, nxt)

    @triton.jit
    def _trace(D, C, CV, start, out, n_out, Hb, Wb, MAXLEN, TIE, L: tl.constexpr):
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
        pdy = cur - cur  # the last step's direction (0, 0: none yet, or a via); int64 like the indices
        pdx = cur - cur
        while go & (n < MAXLEN):
            l = cur // HW
            rem = cur % HW
            i = rem // Wb
            j = rem % Wb
            cc = tl.load(Cb + cur)
            best = float("inf")
            nxt = cur
            tie = TIE * (here + 1.0)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, 1, 1.0, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, -1, 1.0, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 0, 1.0, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 0, 1.0, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 1, 1.4142135623730951, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, -1, 1.4142135623730951, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 1, 1.4142135623730951, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, -1, 1.4142135623730951, best, nxt, pdy, pdx, tie)
            cv = tl.load(CVb + rem)
            for ol in tl.static_range(L):
                val = tl.load(Db + ol * HW + rem) + cv
                better = (ol != l) & (val < best)
                best = tl.where(better, val, best)
                nxt = tl.where(better, ol * HW + rem, nxt)
            now = tl.load(Db + nxt)
            same = (nxt // HW) == l
            pdy = tl.where(same, i - (nxt % HW) // Wb, 0)
            pdx = tl.where(same, j - (nxt % HW) % Wb, 0)
            tl.store(out + b * MAXLEN + n, nxt)
            n += 1
            go = (now > 0) & (now < here)
            cur = nxt
            here = now
        tl.store(n_out + b, n)


def via(D: torch.Tensor, CV: torch.Tensor) -> None:
    """The via step of a round (see _via): D (B, L, H, W), CV (B, H, W) contiguous float32."""
    B, L, H, W = D.shape
    _via[(B, triton.cdiv(H * W, 1024))](D, CV, H * W, L, BLOCK=1024)


def trace(D: torch.Tensor, C: torch.Tensor, CV: torch.Tensor, start: torch.Tensor, maxlen: int):
    """Backtrace of every job at once (see _trace): (cells (B, maxlen) int64 flat in (L, H, W), counts (B,))."""
    B, L, H, W = D.shape
    out = torch.empty((B, maxlen), dtype=torch.int64, device=D.device)
    n = torch.empty((B,), dtype=torch.int64, device=D.device)
    from .grid import TIE
    if not _triton_ok(D):  # (Windows: only the Rust core)
        D, C, CV, start = (x.contiguous() for x in (D, C, CV, start))
        _core().trace(D.data_ptr(), C.data_ptr(), CV.data_ptr(), start.data_ptr(), out.data_ptr(), n.data_ptr(), B, H, W, maxlen,
                      float(TIE), L, torch.cuda.current_stream().cuda_stream)
        return out, n
    _trace[(B,)](D, C.contiguous(), CV.contiguous(), start.contiguous(), out, n, H, W, maxlen, TIE, L)
    return out, n


def _core():
    """The Rust core, or None: it has the same scans and backtrace, and needs no Triton."""
    from . import core
    return core.load() if os.environ.get("COPPERWAY_CORE", "1") != "0" else None


def available(D: torch.Tensor) -> bool:
    """Are there directional scans for D: Triton's, or those of the Rust core where Triton is missing (native Windows).
    grid.relax asks for the core first, so relax and via below run only with Triton."""
    return _triton_ok(D) or (D.device.type == "cuda" and D.dtype == torch.float32 and _core() is not None)


def _triton_ok(D: torch.Tensor) -> bool:
    global _OK
    if triton is None or D.device.type not in ("cuda", "xpu") or D.dtype != torch.float32:
        return False
    if _OK is None:  # one trial launch: no compiler, an unsupported GPU ... -> the plain relaxation
        try:
            t = torch.zeros((1, 1, 2, 2), device=D.device)
            relax(t, t.clone(), torch.zeros(1, dtype=torch.int32, device=D.device), {})
            _OK = True
        except Exception as e:  # noqa: BLE001
            warnings.warn(f"Triton scans unavailable, using the plain relaxation: {e}")
            _OK = False
    return _OK


def scan_opts() -> dict:
    """Launch options of _scan_vertical: one hardware thread per lane. The kernel reads and lowers D in place. An AMD
    Instinct wavefront has 64 threads, so Triton's default of 4 would give each lane to two threads: one could read the
    distance that its twin has already lowered, and miss the change (inferred from the compiled layout, not seen). Nvidia (4 x 32) needs no option."""
    global _OPTS
    if _OPTS is None:
        _OPTS = {}
        if triton is not None and getattr(torch.version, "hip", None):  # (no Triton on Windows)
            from triton.runtime import driver
            _OPTS = {"num_warps": max(1, BLOCK // int(driver.active.get_current_target().warp_size))}
    return _OPTS


def relax(D: torch.Tensor, C: torch.Tensor, flag: torch.Tensor, cache: dict) -> None:
    """One round, in place. D (B, L, H, W) contiguous float32; C same shape: the cost of entering each cell (inf:
    impassable); the kernel derives each direction's step (x sqrt 2 diagonally, no corner cutting). flag (1,)
    int32 is set if any distance went down. Horizontal moves run on a transposed copy through the vertical kernel
    (coalesced: lanes walk adjacent columns); cache keeps the transposed costs and buffer."""
    B, L, H, W = D.shape
    P = B * L
    if "T" not in cache:
        cache["T"] = C.transpose(-1, -2).contiguous()
        cache["Dt"] = torch.empty_like(cache["T"])
    Dt, Ct = cache["Dt"], cache["T"]
    opts = scan_opts()
    Dt.copy_(D.transpose(-1, -2))
    for dx in (1, -1):  # (0, dx) in D is (dx, 0) in Dt: H and W swap
        _scan_vertical[(P, triton.cdiv(H, BLOCK))](Dt, Ct, flag, W, H, H, dx, 0, BLOCK=BLOCK, **opts)
    D.copy_(Dt.transpose(-1, -2))
    for dy, dx in ((1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
        nl = W + H - 1 if dx else W
        _scan_vertical[(P, triton.cdiv(nl, BLOCK))](D, C, flag, H, W, nl, dy, dx, BLOCK=BLOCK, **opts)
