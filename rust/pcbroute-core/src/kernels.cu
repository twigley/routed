// Search kernels for pcbroute's grid router: CUDA C ports of pcbroute/router/sweep.py's Triton kernels, same
// arithmetic in the same order (compiled with fmad off, as the Triton build runs without fused multiply-add),
// so distances and paths are bit-identical. Compiled at first use by NVRTC for the GPU present.

#define INF __int_as_float(0x7f800000)
#define SQRT2 1.4142135623730951f
#ifndef AFTER_LOADS  // the AMD back end defines one. Nvidia needs none
#define AFTER_LOADS(w, a, c, d)
#endif

// Moves (DY, DX) with DY = +-1: one thread per lane (a column, DX = 0, or a diagonal), walking row by row.
// Wt: the cost of entering each cell; a diagonal step costs sqrt 2 times that, and only if both cells beside
// it are passable (no corner cutting). Sets flag[0] if any distance went down; flag is the round state
// [changed, held, stable, done, rounds] and nothing runs once done. Grid: (planes, ceil(NL / 128)).
// One kernel per direction (DY, DX compile-time, as Triton's constexpr), 32-bit in-plane indices stepped by
// addition: each step moves i by DY and col by DX, so the cell offset moves by DY * W + DX.
template <int DY, int DX>
__device__ __forceinline__ void scan_dir(float *D, const float *Wt, int *flag, int H, int W, int NL) {
    if (flag[3]) return;
    const long long base = (long long)blockIdx.x * H * W;
    float *Dp = D + base;
    const float *Wp = Wt + base;
    const int b0 = blockIdx.y * blockDim.x;
    const int lane = b0 + threadIdx.x;
    int t0 = 0, t1 = H;  // diagonals: only the steps where some lane of this block is inside the window
    if (DX == 1) {       // col = lane - (H - 1) + t
        t0 = max(0, H - 1 - (b0 + (int)blockDim.x - 1));
        t1 = min(H, H - 1 - b0 + W);
    } else if (DX == -1) {  // col = lane - t
        t0 = max(0, b0 - W + 1);
        t1 = min(H, b0 + (int)blockDim.x);
    }
    int i = DY == 1 ? t0 : H - 1 - t0;
    int col = DX == 1 ? lane - (H - 1) + t0 : DX == -1 ? lane - t0 : lane;
    const bool in = lane < NL;
    float prev = INF;
    int chg = 0;
    for (int t = t0; t < t1; ++t, i += DY, col += DX) {
        const bool ok = in && col >= 0 && col < W;
        const int off = i * W + col;
        float w = ok ? Wp[off] : INF;
        float a = INF, c = INF;
        if (DX != 0) {  // the cells beside the diagonal step: (i - DY, col) and (i, col - DX)
            const bool oka = ok && i - DY >= 0 && i - DY < H, okc = ok && col - DX >= 0 && col - DX < W;
            a = oka ? Wp[off - DY * W] : INF;
            c = okc ? Wp[off - DX] : INF;
        }
        float d0 = ok ? Dp[off] : INF;
        if (DX != 0) {  // the arithmetic stays behind all four loads, so that they run at the same time
            AFTER_LOADS(w, a, c, d0);
            w = (a < INF && c < INF) ? __fmul_rn(w, SQRT2) : INF;
        }
        const float d = fminf(d0, __fadd_rn(prev, w));
        if (ok && d < d0) {  // (most cells settle after a few rounds: no write)
            Dp[off] = d;
            chg = 1;
        }
        prev = d;
    }
    if (__syncthreads_or(chg) && threadIdx.x == 0) atomicMax(flag, 1);
}

#define SCAN(NAME, DY, DX) \
    extern "C" __global__ void NAME(float *D, const float *Wt, int *flag, int H, int W, int NL) { \
        scan_dir<DY, DX>(D, Wt, flag, H, W, NL); \
    }
SCAN(scan_p0, 1, 0)
SCAN(scan_m0, -1, 0)
SCAN(scan_pp, 1, 1)
SCAN(scan_pm, 1, -1)
SCAN(scan_mp, -1, 1)
SCAN(scan_mm, -1, -1)

// Through vias, in place: each cell on every layer takes min(itself, the best layer here + the via cost).
// Grid: (ceil(HW / blockDim), B): cells on x (up to 2^31 blocks; a big window's HW / 1024 passes y's 65535).
extern "C" __global__ void via(float *D, const float *CV, long long HW, int L, const int *state) {
    if (state[3]) return;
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

// dst[p, j, i] = src[p, i, j] over planes of H x W, through a 32 x 32 shared tile so reads and writes are both
// coalesced. Block (32, 8); grid (ceil(W / 32), ceil(H / 32), planes).
extern "C" __global__ void transpose(const float *src, float *dst, int H, int W, const int *state) {
    if (state[3]) return;
    __shared__ float tile[32][33];  // (+1: no bank conflicts on the transposed read)
    const long long base = (long long)blockIdx.z * H * W;
    const int x = blockIdx.x * 32 + threadIdx.x;
    for (int k = threadIdx.y; k < 32; k += 8) {
        const int y = blockIdx.y * 32 + k;
        if (x < W && y < H) tile[k][threadIdx.x] = src[base + (long long)y * W + x];
    }
    __syncthreads();
    const int y = blockIdx.y * 32 + threadIdx.x;  // a row of dst is a column of src
    for (int k = threadIdx.y; k < 32; k += 8) {
        const int xx = blockIdx.x * 32 + k;
        if (xx < W && y < H) dst[base + (long long)xx * H + y] = tile[threadIdx.x][k];
    }
}

// The round's target check, per job b: now = the lowest D over its T target cells (flat in its L x H x W);
// flags[1] is cleared unless every job's `now` is finite and equal to its value last round (prev, then updated).
// Grid: ceil(B / blockDim).
extern "C" __global__ void targets(const float *D, const long long *tgt, float *prev, int *flags, long long B, long long T,
                                   long long plane) {
    if (flags[3]) return;
    const long long b = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    if (b >= B) return;
    float m = INF;
    for (long long t = 0; t < T; ++t) m = fminf(m, D[b * plane + tgt[b * T + t]]);
    if (!(m == prev[b]) || !(m < INF)) atomicAnd(flags + 1, 0);  // (prev starts as nan: never held in round one)
    prev[b] = m;
}

// Round bookkeeping on the device, so the host can queue many rounds without waiting on each (rounds queued after
// the search stopped do nothing: results equal a round-by-round loop). state: [changed, held, stable, done, rounds].
extern "C" __global__ void round_begin(int *state) {
    if (state[3]) return;
    state[0] = 0;
    state[1] = 1;
}

// grid.relax's stopping rule: no scan lowered a distance, or (with targets) every job's best target distance held
// for two rounds; or the round cap.
extern "C" __global__ void round_end(int *state, int use_tgt, long long max_iter) {
    if (state[3]) return;
    state[4] += 1;
    const bool changed = state[0] != 0;
    bool stop;
    if (!use_tgt) {
        stop = !changed;
    } else {
        state[2] = state[1] ? state[2] + 1 : 0;
        stop = !changed || state[2] >= 2;
    }
    if (stop || state[4] >= max_iter) state[3] = 1;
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

// ---- per-batch cost maps (route.Router._costs): one thread per window cell, all jobs of a batch at once ----
// job rows (int32 x 10): i0, j0, h, w, net k, class ci, extra e (a wider net: cells each side), d (class widening),
// m (required width: cells it adds each side), dv (widening of others' vias)

// The net's own footprint is no conflict: mark its cells in the job's window. Entries: flat footprint cells (L x H x W
// for tracks, layered = 1; H x W for vias) with the job each belongs to.
extern "C" __global__ void own_mark(const long long *idx, const long long *who, long long n, const int *jobs,
                                    unsigned char *M, int layered, int L, int H, int W, int Hb, int Wb) {
    const long long e = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    if (e >= n) return;
    const long long b = who[e], f = idx[e];
    const int *jb = jobs + b * 10;
    const long long l = layered ? f / ((long long)H * W) : 0, rem = f % ((long long)H * W);
    const int i = (int)(rem / W) - jb[0], j = (int)(rem % W) - jb[1];
    if (i < 0 || i >= jb[2] || j < 0 || j >= jb[3]) return;
    M[((b * (layered ? L : 1) + l) * Hb + i) * Wb + j] = 1;
}

// Others' occupancy in each window: occ minus 1 where our own footprint is. O (B, L, Hb, Wb), Ov (B, Hb, Wb).
extern "C" __global__ void others(const float *occ_t, const float *occ_v, const unsigned char *Mt, const unsigned char *Mv,
                                  const int *jobs, float *O, float *Ov, int B, int L, int H, int W, int Hb, int Wb) {
    const long long c = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    const long long b = blockIdx.y;
    if (c >= (long long)Hb * Wb) return;
    const int *jb = jobs + b * 10;
    const int i = (int)(c / Wb), j = (int)(c % Wb);
    if (i >= jb[2] || j >= jb[3]) return;
    const long long g = (long long)(jb[0] + i) * W + (jb[1] + j);
    for (int l = 0; l < L; ++l) {
        const long long k = (b * L + l) * Hb * Wb + c;
        const float o = occ_t[(long long)l * H * W + g];
        O[k] = Mt[k] ? __fsub_rn(o, 1.0f) : o;
    }
    const float ov = occ_v[g];
    Ov[b * Hb * Wb + c] = Mv[b * Hb * Wb + c] ? __fsub_rn(ov, 1.0f) : ov;
}

template <typename T>
__device__ __forceinline__ bool owned(const T *o, long long at, int k) {
    const int v = (int)o[at];
    return v == -1 || v == k;  // FREE or ours
}

// The cost maps: C (B, L, Hb, Wb) cost of entering each cell (inf: not allowed), CV (B, Hb, Wb) via cost; cells
// beyond a job's own window are left as they are (inf). Same arithmetic and order as the torch version.
template <typename T>
__device__ void costs_impl(const int *jobs, const float *O, const float *Ov, const float *hist, const float *layer_cost,
                           const T *owner_t, const T *owner_n, const T *owner_v, const T *tht, const unsigned char *Z, float *C, float *CV, int L,
                           int H, int W, int Hb, int Wb, float pres, float via_cost, int hard) {
    const long long c = (long long)blockIdx.x * blockDim.x + threadIdx.x;
    const long long b = blockIdx.y;
    if (c >= (long long)Hb * Wb) return;
    const int *jb = jobs + b * 10;
    const int i0 = jb[0], j0 = jb[1], h = jb[2], w = jb[3], k = jb[4], ci = jb[5], e = jb[6], d = jb[7], m = jb[8], dv = jb[9];
    const int i = (int)(c / Wb), j = (int)(c % Wb);
    if (i >= h || j >= w) return;
    const long long HW = (long long)H * W, g = (long long)(i0 + i) * W + (j0 + j);
    const long long ot0 = (long long)ci * L * HW;  // this class's owner maps
    // others' occupancy, widened by r (max over the (2r+1)^2 box inside the window) for a larger clearance, track or via
    auto oth = [&](const float *P, int r) -> float {
        if (r <= 0) return P[(long long)i * Wb + j];
        float top = -INF;
        for (int a = max(0, i - r); a <= min(h - 1, i + r); ++a)
            for (int q = max(0, j - r); q <= min(w - 1, j + r); ++q) top = fmaxf(top, P[(long long)a * Wb + q]);
        return top;
    };
    // full eroded by r on layer l: beyond the window counts as not fitting
    auto room = [&](int l, int r) -> bool {
        for (int a = i - r; a <= i + r; ++a)
            for (int q = j - r; q <= j + r; ++q)
                if (a < 0 || a >= h || q < 0 || q >= w ||
                    !owned(owner_t, ot0 + (long long)l * HW + (long long)(i0 + a) * W + (j0 + q), k)) return false;
        return true;
    };
    // a required width holds everywhere but in the zone beside narrow pads
    const bool zone = m > 0 && Z[b * Hb * Wb + c];
    const int rt = m > 0 && !zone ? d + m : d;
    bool all_ok = true, all_fit = true;
    for (int l = 0; l < L; ++l) {
        const long long at = ot0 + (long long)l * HW + g;
        const bool full = owned(owner_t, at, k);
        bool ok_t = owned(owner_n, at, k);  // (a superset of full: the narrow track fits wherever the full one does)
        if (m > 0) {
            const bool fits = zone || room(l, m);
            ok_t = ok_t && fits;
            all_fit = all_fit && fits;
        }
        const float o = oth(O + (b * L + l) * Hb * Wb, rt);
        if (hard) ok_t = ok_t && o <= 0.0f;
        float fac = full ? 1.0f : 2.0f;  // necked: x2
        if (e > 0) {  // a wider net: its own width x1, the normal width x1.5, the neck x2
            fac = room(l, e) ? 1.0f : (full ? 1.5f : 2.0f);
        }
        float ct = __fmul_rn(__fadd_rn(hist[(long long)l * HW + g], 1.0f), __fadd_rn(__fmul_rn(fmaxf(o, 0.0f), pres), 1.0f));
        ct = __fmul_rn(__fmul_rn(ct, fac), layer_cost[l]);
        C[(b * L + l) * Hb * Wb + c] = ok_t ? ct : INF;
        all_ok = all_ok && ok_t;
    }
    const float ov = oth(Ov + b * Hb * Wb, dv);
    bool ok_v = owned(owner_v, (long long)ci * HW + g, k) && all_fit;  // the wide track ending at a via fits too
    if (hard) ok_v = ok_v && ov <= 0.0f;
    const float cv = __fmul_rn(__fadd_rn(__fmul_rn(fmaxf(ov, 0.0f), pres), 1.0f), via_cost);
    const bool own_tht = (int)tht[g] == k && all_ok;  // own THT pad: ~free, where a track may sit on every layer
    CV[b * Hb * Wb + c] = own_tht ? 0.5f : (ok_v ? cv : INF);
}

#define COSTS(NAME, T) \
    extern "C" __global__ void NAME(const int *jobs, const float *O, const float *Ov, const float *hist, \
                                    const float *layer_cost, const T *owner_t, const T *owner_n, const T *owner_v, \
                                    const T *tht, const unsigned char *Z, float *C, float *CV, int L, int H, int W, int Hb, int Wb, float pres, \
                                    float via_cost, int hard) { \
        costs_impl<T>(jobs, O, Ov, hist, layer_cost, owner_t, owner_n, owner_v, tht, Z, C, CV, L, H, W, Hb, Wb, pres, \
                      via_cost, hard); \
    }
COSTS(costs_i16, short)
COSTS(costs_i32, int)
