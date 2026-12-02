// Search kernels for pcbroute's grid router: CUDA C ports of pcbroute/router/sweep.py's Triton kernels, same
// arithmetic in the same order (compiled with fmad off, as the Triton build runs without fused multiply-add),
// so distances and paths are bit-identical. Compiled at first use by NVRTC for the GPU present.

#define INF __int_as_float(0x7f800000)
#define SQRT2 1.4142135623730951f

// Moves (dy, dx) with dy = +-1: one thread per lane (a column, dx = 0, or a diagonal), walking row by row.
// Wt: the cost of entering each cell; a diagonal step costs sqrt 2 times that, and only if both cells beside
// it are passable (no corner cutting). Sets *flag if any distance went down. Grid: (planes, ceil(NL / 128)).
extern "C" __global__ void scan_vertical(float *D, const float *Wt, int *flag, long long H, long long W,
                                         long long NL, int dy, int dx) {
    const long long plane = blockIdx.x;
    const long long b0 = (long long)blockIdx.y * blockDim.x;
    const long long lane = b0 + threadIdx.x;
    const long long base = plane * H * W;
    long long t0 = 0, t1 = H;  // diagonals: only the steps where some lane of this block is inside the window
    if (dx == 1) {             // col = lane - (H - 1) + t
        t0 = max(0LL, H - 1 - (b0 + (long long)blockDim.x - 1));
        t1 = min(H, H - 1 - b0 + W);
    } else if (dx == -1) {     // col = lane - t
        t0 = max(0LL, b0 - W + 1);
        t1 = min(H, b0 + (long long)blockDim.x);
    }
    float prev = INF;
    int chg = 0;
    for (long long t = t0; t < t1; ++t) {
        const long long i = dy == 1 ? t : H - 1 - t;
        const long long col = dx == 1 ? lane - (H - 1) + t : dx == -1 ? lane - t : lane;
        const bool ok = lane < NL && col >= 0 && col < W;
        const long long off = base + i * W + col;
        float w = ok ? Wt[off] : INF;
        if (dx != 0) {  // the cells beside the diagonal step: (i - dy, col) and (i, col - dx)
            const bool oka = ok && i - dy >= 0 && i - dy < H, okc = ok && col - dx >= 0 && col - dx < W;
            const float a = oka ? Wt[base + (i - dy) * W + col] : INF;
            const float c = okc ? Wt[base + i * W + (col - dx)] : INF;
            w = (a < INF && c < INF) ? __fmul_rn(w, SQRT2) : INF;
        }
        const float d0 = ok ? D[off] : INF;
        const float d = fminf(d0, __fadd_rn(prev, w));
        if (ok && d < d0) {  // (most cells settle after a few rounds: no write)
            D[off] = d;
            chg = 1;
        }
        prev = d;
    }
    if (__syncthreads_or(chg) && threadIdx.x == 0) atomicMax(flag, 1);
}

// Through vias, in place: each cell on every layer takes min(itself, the best layer here + the via cost).
// Grid: (ceil(HW / blockDim), B): cells on x (up to 2^31 blocks; a big window's HW / 1024 passes y's 65535).
extern "C" __global__ void via(float *D, const float *CV, long long HW, int L) {
    const long long b = blockIdx.y;
    const long long offs = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    if (offs >= HW) return;
    const long long base = b * L * HW;
    float m = INF;
    for (int l = 0; l < L; ++l) m = fminf(m, D[base + l * HW + offs]);
    m = __fadd_rn(m, CV[b * HW + offs]);
    for (int l = 0; l < L; ++l) {
        const long long k = base + l * HW + offs;
        if (m < D[k]) D[k] = m;
    }
}

// Candidate predecessor (i - dy, j - dx) on layer l: keep it if D there + the step into here is lower; the last
// step's direction gets `tie` off, so near-equal predecessors keep a straight run.
__device__ __forceinline__ void pred(const float *Db, const float *Cb, long long l, long long i, long long j,
                                     float cc, long long Hb, long long Wb, long long HW, int dy, int dx, float ln,
                                     float &best, long long &nxt, long long pdy, long long pdx, float tie) {
    const long long pi = i - dy, pj = j - dx;
    bool ok = pi >= 0 && pi < Hb && pj >= 0 && pj < Wb;
    if (dy != 0 && dx != 0) {  // no corner cutting: both orthogonal cells passable
        const float a = ok ? Cb[l * HW + (i - dy) * Wb + j] : INF;
        const float c = ok ? Cb[l * HW + i * Wb + (j - dx)] : INF;
        ok = ok && a < INF && c < INF;
    }
    const long long idx = l * HW + pi * Wb + pj;
    float val = __fadd_rn(ok ? Db[idx] : INF, __fmul_rn(ln, cc));
    if (pdy == dy && pdx == dx) val = __fsub_rn(val, tie);
    if (ok && val < best) {
        best = val;
        nxt = idx;
    }
}

// One thread per job: from its target cell, step to the predecessor with the lowest D + step cost until a source
// (D = 0) or no strictly closer cell; cells (flat l, i, j) into out[b], their count into n_out[b].
extern "C" __global__ void trace(const float *D, const float *C, const float *CV, const long long *start,
                                 long long *out, long long *n_out, long long B, long long Hb, long long Wb,
                                 long long MAXLEN, float TIE, int L) {
    const long long b = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    if (b >= B) return;
    const long long HW = Hb * Wb;
    const float *Db = D + b * L * HW, *Cb = C + b * L * HW, *CVb = CV + b * HW;
    long long cur = start[b];
    float here = Db[cur];
    out[b * MAXLEN] = cur;
    long long n = 1;
    bool go = here > 0 && here < INF;
    long long pdy = 0, pdx = 0;  // the last step's direction (0, 0: none yet, or a via)
    while (go && n < MAXLEN) {
        const long long l = cur / HW, rem = cur % HW, i = rem / Wb, j = rem % Wb;
        const float cc = Cb[cur];
        float best = INF;
        long long nxt = cur;
        const float tie = __fmul_rn(TIE, __fadd_rn(here, 1.0f));
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, 1, 1.0f, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 0, -1, 1.0f, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 0, 1.0f, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 0, 1.0f, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, 1, SQRT2, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, 1, -1, SQRT2, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, 1, SQRT2, best, nxt, pdy, pdx, tie);
        pred(Db, Cb, l, i, j, cc, Hb, Wb, HW, -1, -1, SQRT2, best, nxt, pdy, pdx, tie);
        const float cv = CVb[rem];
        for (int ol = 0; ol < L; ++ol) {
            const float val = __fadd_rn(Db[ol * HW + rem], cv);
            if (ol != l && val < best) {
                best = val;
                nxt = ol * HW + rem;
            }
        }
        const float now = Db[nxt];
        const bool same = nxt / HW == l;
        pdy = same ? i - (nxt % HW) / Wb : 0;
        pdx = same ? j - (nxt % HW) % Wb : 0;
        out[b * MAXLEN + n] = nxt;
        n += 1;
        go = now > 0 && now < here;
        cur = nxt;
        here = now;
    }
    n_out[b] = n;
}
