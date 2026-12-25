"""Numba kernels for copperway.router.cpu_scan (imported lazily, only when numba is installed). Same operations as the
Triton kernels in sweep.py, float32 and no fastmath: the same distances and the same traced paths."""
import numpy as np
from numba import njit, prange

INF = np.float32(np.inf)
SQ2 = np.float32(1.4142135623730951)
F = dict(cache=True, nogil=True, fastmath=False)


@njit(parallel=True, **F)
def scan(D, Wt, dy, dx):
    """One directional scan, in place; D, Wt (B, L, H, W). Returns how many cells went down (see sweep._scan_vertical)."""
    B, L, H, W = D.shape
    nl = W if dx == 0 else (H if dy == 0 else W + H - 1)  # lines: columns, rows, or diagonals
    i0 = 0 if dy >= 0 else H - 1
    j0 = 0 if dx >= 0 else W - 1
    chg = 0
    for t in prange(B * L * nl):
        p = t // nl
        k = t - p * nl
        b = p // L
        l = p - b * L
        if dx == 0:
            i, j = i0, k
        elif dy == 0:
            i, j = k, j0
        elif k < W:
            i, j = i0, k
        else:
            i, j = i0 + dy * (k - W + 1), j0
        prev = INF
        c = 0
        while 0 <= i < H and 0 <= j < W:
            w = Wt[b, l, i, j]
            if dx != 0 and dy != 0:  # no corner cutting: the two cells beside the diagonal step must be passable
                a = Wt[b, l, i - dy, j] if 0 <= i - dy < H else INF
                e = Wt[b, l, i, j - dx] if 0 <= j - dx < W else INF
                w = w * SQ2 if (a < INF and e < INF) else INF
            d0 = D[b, l, i, j]
            x = prev + w
            if x < d0:
                D[b, l, i, j] = x
                c = 1
                prev = x
            else:
                prev = d0
            i += dy
            j += dx
        chg += c
    return chg


@njit(**F)
def relax_round(D, C):
    """Horizontal both ways, vertical both ways, then the four diagonals (sweep.relax's order). Cells that went down."""
    n = scan(D, C, 0, 1)
    n += scan(D, C, 0, -1)
    n += scan(D, C, 1, 0)
    n += scan(D, C, -1, 0)
    n += scan(D, C, 1, 1)
    n += scan(D, C, 1, -1)
    n += scan(D, C, -1, 1)
    n += scan(D, C, -1, -1)
    return n


@njit(parallel=True, **F)
def via(D, CV):
    B, L, H, W = D.shape
    for t in prange(B * H * W):
        b = t // (H * W)
        r = t - b * H * W
        i = r // W
        j = r - i * W
        m = INF
        for l in range(L):
            m = min(m, D[b, l, i, j])
        m = m + CV[b, i, j]
        for l in range(L):
            if m < D[b, l, i, j]:
                D[b, l, i, j] = m


@njit(**F)
def _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, dy, dx, ln, best, nxt, pdy, pdx, tie):
    pi, pj = i - dy, j - dx
    if pi < 0 or pi >= Hb or pj < 0 or pj >= Wb:
        return best, nxt
    if dy != 0 and dx != 0:
        if not (Cb[l * HW + pi * Wb + j] < INF and Cb[l * HW + i * Wb + pj] < INF):
            return best, nxt
    idx = l * HW + pi * Wb + pj
    val = Db[idx] + ln * cc
    if pdy == dy and pdx == dx:
        val = val - tie
    if val < best:
        return val, idx
    return best, nxt


@njit(parallel=True, **F)
def trace(D, C, CV, start, out, n_out, Hb, Wb, MAXLEN, TIE, L):
    """Flat float32 D, C (B*L*HW), CV (B*HW), start (B,), out (B, MAXLEN), n_out (B,): sweep._trace, one job per thread."""
    HW = Hb * Wb
    one = np.float32(1.0)
    for b in prange(start.shape[0]):
        Db = D[b * L * HW:(b + 1) * L * HW]
        Cb = C[b * L * HW:(b + 1) * L * HW]
        CVb = CV[b * HW:(b + 1) * HW]
        cur = start[b]
        here = Db[cur]
        out[b, 0] = cur
        n = 1
        go = here > 0 and here < INF
        pdy = 0
        pdx = 0
        while go and n < MAXLEN:
            l = cur // HW
            rem = cur % HW
            i = rem // Wb
            j = rem % Wb
            cc = Cb[cur]
            best = INF
            nxt = cur
            tie = np.float32(TIE) * (here + one)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, 1, one, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, -1, one, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 0, one, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 0, one, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 1, SQ2, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, -1, SQ2, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 1, SQ2, best, nxt, pdy, pdx, tie)
            best, nxt = _pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, -1, SQ2, best, nxt, pdy, pdx, tie)
            cv = CVb[rem]
            for ol in range(L):
                val = Db[ol * HW + rem] + cv
                if ol != l and val < best:
                    best = val
                    nxt = ol * HW + rem
            now = Db[nxt]
            if nxt // HW == l:
                pdy = i - (nxt % HW) // Wb
                pdx = j - (nxt % HW) % Wb
            else:
                pdy = 0
                pdx = 0
            out[b, n] = nxt
            n += 1
            go = now > 0 and now < here
            cur = nxt
            here = now
        n_out[b] = n
