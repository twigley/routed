# M10 review 2: speed and GPU use (2026-12-01)
Status: historical (review or brief, kept as a record; its recommendations were decided in V5_DECISION.md and may be done, changed or dropped).
The owner asked for a second review by google/gemini-4-neon (OpenRouter), focused on speed and using the GPU
fully. Packet: the router source (grid, sweep, route, escape, quality, board), a brief with measured profiles
(below) and review 1; personal details scrubbed. 59.8k tokens in, 28.6k out, 280 s, $0.61.

## Profiles sent (quiet RTX 3070 Laptop, current code)
| board | grid | route s | search | costs | footprints | GPU busy | GPU mem max |
|---|---|---|---|---|---|---|---|
| buspirate5 (30 rounds) | 4 x 1869 x 1865 | 70.7 | 36.5 | 9.4 | 18.5 | 47 % | 2.0 GB |
| hackrf-one (20 rounds) | 4 x 2408 x 3814 | 139.6 | 101.2 | 12.0 | 22.6 | 74 % | 7.6 GB |
| quiver-main (1 round + passes) | 6 x 4315 x 4743 | 1469.8 | 1434.9 | 11.1 | 7.8 | 99 % | 8.0 GB (full) |

## Our assessment and plan
| # | Point | Verdict | Plan |
|---|---|---|---|
| D1 | quiver-main at 8 GB: WSL2 pages GPU memory to host, 200 ms rounds | **Plausible** (memory full, 30x the bandwidth estimate) | int16 rasters / occupancy, fewer per-batch tensors, cap batch size by free memory |
| 1a | int16 owner maps, int16 occupancy, integer history | Agree, bit-exact | do |
| 1b | Drop `step` / `diag_ok` / `passable` copies: costs and the corner rule computed in the scan kernel | Agree | do, with the trace kernel kept consistent |
| 1c | Full-size target mask + `where(...).amin` every round | **Confirmed** | sparse target indices |
| 1d | Two identical transposed cost copies; `Dt` allocated every round | **Confirmed** | one copy, preallocated |
| 2 | Coarse-to-fine corridors for big windows; CPU A* for B = 1 passes | Agree in direction; changes routes | after the bit-exact work, A/B on the corpus |
| 3 | Conditional stores, diagonal loop bounds, fused via step, fused downward sweeps | Agree, bit-exact | do the first three |
| 4 | Sync every K rounds; Triton dispatch 62 us / call; CUDA graphs | Agree | cache launchers, K-round syncs |
| 5.1 | Footprints refreshed twice per later round (`run` and `route_batch`) | **Confirmed** | drop the second |
| 5.2-5.4 | `_levels` GPU -> CPU -> GPU; unique for one-connection nets; mask syncs per job | **Confirmed** | GPU-only, skip, batch |
| 6 | `_costs` per-job loop; full-board `fm` in the pair pass | **Confirmed** (`fm`) | window-sized `fm` now; fused cost kernel later |
| 7 | Aspect-ratio batch packing; batching the one-by-one passes; tighter windows | Agree | packing now; the rest with item 2 |
| 8 | `_blockers` full-board masks; backtrace copies the whole buffer; setup SDF per class; EDT instead of dilation | **Confirmed** (masks, copy) | do |

Order: the bit-exact items first (1, 3, 4, 5, 6-fm, 7-packing, 8), each checked for identical routes
(round-capped runs: same path cells, same DRC), then the route-changing ones (coarse-to-fine, CPU A*) by
corpus A/B.

## Progress (2026-12-01)
Every change below is checked for identical routes: four boards routed round-capped (veml7700 10 rounds,
mp2-esc 10, buspirate 10, hackrf 4), a digest of every connection's path cells and the written tracks / vias
must equal the one before the changes. All four stayed identical through every step.
- Done (review items 1c, 1d, 3.1, 3.2, 3.3, 5.1-5.3, 6-fm, 8-masks, 8-copy, int16 owner maps): sparse target
  check per round; one transposed cost copy and a preallocated buffer; stores only where a distance drops;
  diagonal scan loops clamped to the steps inside the window; step costs and the corner rule computed in the
  scan kernel (no per-direction cost tensors or masks: about half the per-batch memory); the via step as one
  Triton kernel; footprints refreshed once per round; width levels on the GPU; no union for one-connection
  nets; the pair band, rip-up checks and backtrace copy over windows, not the board; owner maps int16.
- Item 4 (launch overhead): a search still running after 3 rounds records one round (via step, scans, the target
  check) as a CUDA graph and replays it: no per-kernel Python. Captured with capture_begin / capture_end on a
  side stream and one shared memory pool: `torch.cuda.graph()` syncs, garbage-collects and empties the cache on
  every capture, which made hundreds of per-search captures slower than none. A 200 x 200 search: 51 -> 28 ms.
- Item 5.4 (footprints): the footprints of every changed connection are built together before a refresh, per
  group of connections with the same kernels: one dilation and one sort over (connection, cell) keys, chunked at
  about 8M keys (unbounded chunks ran hackrf out of memory and made it slower). Equal to the one-by-one result
  (test). Footprint time halved (buspirate 15.0 -> 7.1 s).
- A single big search (6 x 4500 x 4500, synthetic): 63 -> 45 ms per round, peak memory 5.5 -> 2.5 GB.
- Route time, same rounds, routes identical: veml7700 3.3 -> 2.4 s, mp2-esc 23.6 -> 17.8, buspirate
  54.6 -> 40.6, hackrf 98.5 -> 72.4 (-25 to -27 %).
- quiver-main whole run (1 round + passes): 1470 s before, 1850 s after on one quiet run; the per-search
  benchmark above says the search itself is faster, so this run is not trusted (a laptop GPU at full load for
  30 min throttles; memory still peaks at 8 GB there). To repeat back to back.
- Measured, not done: CPU A* for single searches. Single-connection searches take 5-150 ms on the GPU
  (buspirate: 374 on mid windows at 34 ms; hackrf: 206 on 10M+ cell windows at 150 ms); an A* would have to
  expand millions of cells on congested costs to match, so no clear win.
- Not done yet: batch packing by aspect ratio and convergence checks every K rounds (they change which
  rounds / batches run: A/B), the fused cost kernel, coarse-to-fine for board-sized windows.

## Negotiation stops on a stall, not at 100 rounds (2026-12-01)
The owner: 100 % routed is the goal; a time limit only bounds tests, and the time should not go on connections
that cannot be had. The fixed 100-round cap stopped the dual ESC board at 3 unconnected after 26 of 300 s, while
it was still improving (best 6 -> 5 at round 69, 3 at 196 after 127 flat rounds, 0 at 256). Now negotiation runs
until no new best (conflicted + failed) for max(100, twice the round the best came), or 80 % of the budget; 2000
rounds is only a safety cap. On the 12 boards that hit the old cap (300 s): fully routed 3 -> 5 (buspirate 5 -> 0,
machdyne-werkzeug 4 -> 0, dual ESC 3 -> 0), unconnected 82 -> 65 (imu-array 6 -> 3, ottercast 27 -> 24,
m2-pcie 4 -> 3; lpddr4 0 -> 1, pico-ice 15 -> 16), routing errors no worse; the longest runs take about twice as
long, within budget. Tried and dropped: legalising from the best round instead of the last (total unchanged at
65: the fewest conflicts is not the easiest start for legalisation).

## The review (verbatim)
## 1. Diagnosis: What the Profiles Actually Tell Us

Your three benchmark boards expose **three distinct bottlenecks**, and the numbers point directly to the root causes:

1. **`quiver-main` (1,435 s search, 200 ms/round, 8.0 GB VRAM full): VRAM oversubscription + full-window Bellman-Ford.**
   - Count the memory traffic of **one** round of `grid.py:relax` + `sweep.py:relax` for $N = B \cdot L \cdot H_b \cdot W_b$ cells:
     - Via step (`D.amin` + `+ CVb` + `torch.minimum`): ~12N bytes, 3 kernels
     - Horizontal transpose `Dt = D.transpose(-1, -2).contiguous()` + copy back: **16N bytes**, 2 kernels + dynamic allocation every round
     - 8 directional scans (each reads `Wt`, reads `D`, writes `D` unconditionally): **96N bytes**, 8 kernels
     - `torch.where(tgt, D, INF).amin((1, 2, 3))` (`grid.py:375`): **13N bytes** (allocates a full `(B, L, H, W)` tensor every round just to check ~50 target cells!), 2 kernels
     - Convergence/flag ops (`now == best`, `isfinite`, `stack`, etc.): ~7 tiny kernels + 1 host sync
     - **Total: ~137N bytes and ~23 kernel launches per round.**
   - Even at 137N bytes/round, on an RTX 3070 Laptop (~350 GB/s effective bandwidth), 14M cells/round is 1.92 GB → **~5.5 ms/round**, not **200 ms/round**.
   - Two things explain the 200 ms/round:
     1. **WDDM/WSL2 VRAM paging**: `grid.search()` + `sweep.relax()` hold **~47 bytes/cell** simultaneously (`D`, `C`, `tgt`, `passable`, `pp`, 4× `diag_ok`, 4× `step`, 2× `cache["T"]`, `Dt`, `where` temp). On `quiver-main` (122.8M cells), static rasters are 2.5–4.5 GB, and a single large window (50–100M cells) adds 2.3–4.7 GB → **exceeds 8.0 GB**. Under WSL2/WDDM, CUDA silently pages overflow to host RAM over PCIe (~10–15 GB/s), causing a **20–30× slowdown**.
     2. **Round-weighted window skew**: `STATS["cells"]` counts `B*L*H*W` once per batch, not per round; the huge `B=1` windows in legalisation/`_improve` take far more rounds than tiny batches.
   - *(Uncertainty: without per-batch timing/VRAM logs, I cannot give the exact split between WDDM paging vs. round-weighted window size, but hitting `8.0 GB (full)` is a smoking gun for WDDM paging.)*

2. **`buspirate5` (70.7 s total, 47% GPU busy): CPU, host-sync, and Triton-dispatch bound.**
   - Footprints (`18.5 s`) + `_costs` (`9.4 s`) = **40% of total runtime**.
   - Inside `search` (`36.5 s`): `triton/runtime/jit.py` alone is **8.89 s** (143,699 calls!), `cuda_utils.launch` is **2.38 s**, `relax` Python is **2.16 s**, and `tolist` (17,830 host syncs) is **11.88 s**. Over half of `search` is Python/launch/sync overhead, not GPU math.

3. **`hackrf-one` (139.6 s total, 74% GPU busy, 7.6 GB VRAM): Mixed bandwidth + footprints/costs.**
   - Right at the 8 GB VRAM edge, paying the full 137N bytes/round bandwidth tax (72.1 s in `tolist` waiting on GPU) plus 34.6 s in footprints + `_costs`.

---

## 2. Ranked, Concrete Speed-Ups

### #1. Cut Static & Per-Batch VRAM by 2–5× (Eliminates the `quiver-main` Cliff)
- **Impact:** **5–20×** on `quiver-main` (if WDDM-paging), **1.5–2×** on `hackrf-one`, unlocks 280M-cell boards.
- **Exactness:** **Bit-exact** (zero change to routes).
- **Where:** `grid.py:169-171`, `grid.py:406-421`, `route.py:113-115`, `sweep.py:120-122`.

**Concrete changes:**
1. **Shrink static board tensors (`grid.py:169-171`, `route.py:113-115`):**
   - `owner_t`, `owner_n`, `owner_v`, `tht`: change `np.int32` → **`np.int16`** (`FREE=-1, BLOCKED=-2`, supports up to 32,766 nets; fall back to `int32` only if `len(board.nets) > 32766`).
   - `occ_t`, `occ_v`: change `float32` → **`int16`** (they are exact integer counts).
   - `hist`: change `float32` → **`uint16`** fixed-point counter (increment by `1`, multiply by `hist_inc` in `_costs`; exact and deterministic).
   - **Saves 2× static VRAM** immediately.
2. **Eliminate redundant per-batch tensors in `grid.search` (`grid.py:406-421`):**
   - **Drop `passable`, `pp`, 4× `diag_ok`, and 4× `step[(dy, dx)]`** (saves **22N bytes**!). Pass `C` directly to `_scan_vertical` and compute diagonal validity + `SQ2 * C` on the fly inside the kernel:
     ```python
     # inside _scan_vertical when dx != 0 (diagonal move from (i - dy, col - dx) to (i, col)):
     w = tl.load(C + off, mask=ok, other=float("inf"))
     if dx != 0:
         # no corner cutting: (i - dy, col) and (i, col - dx) must both be finite
         ok_c1 = ok & (i - dy >= 0) & (i - dy < H)
         ok_c2 = ok & (col - dx >= 0) & (col - dx < W)
         c1 = tl.load(C + base + (i - dy) * W + col, mask=ok_c1, other=float("inf"))
         c2 = tl.load(C + base + i * W + (col - dx), mask=ok_c2, other=float("inf"))
         w = tl.where((c1 < float("inf")) & (c2 < float("inf")), w * 1.4142135623730951, float("inf"))
     ```
     Both `c1` and `c2` hit L1/L2 cache (adjacent rows/columns of `C`), while removing **16N bytes of DRAM** for `step` and **6N bytes** for `diag_ok`/`passable`/`pp`.
   - **Drop the full-size `tgt` bool tensor (`grid.py:407`)**: store sparse flat target indices `tgt_idx` `(B, T_max)` (padded with `-1` or duplicated first target) or CSR `(tgt_flat, tgt_job)`. Saves **1N** (`tgt`) + **4N** (`torch.where` temp every round) and **13N bytes/round** of DRAM traffic!
   - **Fix `cache["T"]` (`sweep.py:121`)**: `step[(0, 1)]` and `step[(0, -1)]` are both `C`! You are storing **two identical transposed copies of `C`** (8N bytes). Store `Ct` once (4N), and preallocate `Dt` once in `cache` instead of allocating/freeing `Dt` every round.

Total per-batch VRAM drops from **~47N → ~16N bytes** (or **~8N bytes** if horizontal scans drop `Dt`/`Ct`, see #4).

---

### #2. Coarse-to-Fine Corridor Search + Hybrid CPU A\* for Small Batches / Big Windows
- **Impact:** **5–30×** on large boards (`quiver-main`, 50–280M cells); **2–5×** on late rounds / legalisation / `_improve` on all boards.
- **Exactness:** **100% legal and deterministic**, but **changes routes** (corridor routing may pick a different legal detour than full-window Bellman-Ford; CPU A\* on exact costs produces optimal paths, potentially different tie-breaks).
- **Where:** `grid.py:search`, `route.py:route_batch`, `route.py:run` (legalisation, `_couple`, `_improve`, `_repair_planes`).

Uniform fine-grid Bellman-Ford is the wrong tool for two regimes you spend most of your time in:
- **Regime A: Huge windows (`H * W > ~150k` cells/layer)** — a 60 mm trace on `quiver-main` relaxes 36M–120M cells when 98% of the window is irrelevant.
- **Regime B: Small batches (`B <= 4`)** — legalisation, `_couple`, `_improve`, `_repair_planes`, and late `apart=True` rounds pay 1–5 ms of GPU launch/sync latency per connection to relax millions of cells.

**Two complementary fixes:**
1. **Small C++/Cython A\* (8-neighbor + through-via, octile heuristic) for `B <= 4` and huge `B=1` windows:**
   - A ~150-line C++ extension (`torch.utils.cpp_extension` or `pybind11`) running on your 8-core i7 with a binary/4-ary heap and octile heuristic $h(i,j) = \max(|di|,|dj|) + (\sqrt{2}-1)\min(|di|,|dj|)$ visits $O(\text{path length})$ cells (~2,000–30,000) instead of $O(L \cdot H \cdot W)$ (1M–100M).
   - For `B = 1` legalisation / `_improve` / `_couple`, it runs in **0.2–3 ms** with zero GPU VRAM and zero CUDA launch overhead.
   - Because you have 8 CPU cores, you can dispatch 8 non-overlapping `apart=True` jobs in parallel via OpenMP/C++ threads (no GIL).
   - Keep `C` / `CV` lazily evaluated directly from CPU `int16` copies of `owner_t`/`owner_n`/`owner_v`/`occ_t`/`occ_v`/`hist` (no full-window `C` tensor allocation at all!).
2. **Coarse-to-Fine GPU Corridor Search for large-window batches (round 0 & early rounds):**
   - For any batch where `Hb * Wb > 128*128`:
     1. Downsample `C` and `CV` on GPU by factor $S = 4$ (or $8$ for >2000×2000) using `-F.max_pool2d(-C, S, S)` (min-cost in each $S \times S$ block, `INF` only if all fine cells are blocked). That shrinks the grid by **16×–64×**.
     2. Run `grid.search` on the coarse grid (takes ~1–5 ms).
     3. Route on the fine grid **only inside a ±2–3 coarse-cell corridor** around the coarse path.
   - **Important GPU caveat:** simply setting `C = INF` outside the corridor while keeping the full `(Hb, Wb)` bounding box still scans all `Hb * Wb` cells in `sweep.py`! To actually skip the empty 95%, either:
     - Run the fine corridor search with **CPU A\*** (restricted to the corridor mask — trivial, fast, zero wasted cells), OR
     - Partition the fine grid into `32×32` (or `64×64`) tiles on GPU and only relax active tiles.
   - If a fine corridor search fails (coarse block had a disconnected pinch), widen the corridor or fall back to full-window search.

---

### #3. Fuse & Optimize the Scan Kernels (`sweep.py` + `grid.py:relax`)
- **Impact:** **2–3×** faster `grid.relax` on medium/large windows; **~40–60%** less DRAM traffic per round.
- **Exactness:** **Bit-exact** (except `tl.associative_scan` has 1-ULP float associativity difference, deterministic and already covered by `TIE = 1e-5`).
- **Where:** `sweep.py:35-62`, `sweep.py:114-128`, `grid.py:364-380`.

**Five concrete kernel improvements:**
1. **Conditional global stores in `_scan_vertical` (`sweep.py:59`):**
   ```python
   improved = d < d0
   chg = chg | improved.to(tl.int32)
   tl.store(D + off, d, mask=ok & improved)
   ```
   After the first 2–3 rounds, 80–99% of cells do not change. Skipping unchanged stores eliminates most of the 32N bytes/round of global writes for free.
2. **Clamp the diagonal loop range per thread block (`sweep.py:44-53`):**
   Currently, every block in a diagonal scan (`NL = W + H - 1`) loops `for t in range(0, H)`. On a square window, 50% of iterations are masked out; on a 2000×200 window, **90% of launched blocks/iterations are masked no-ops**. Compute `t0, t1` from the block's lane range `[b0, b0 + BLOCK - 1]`:
   ```python
   b0 = tl.program_id(1) * BLOCK
   if dx == 1:  # col = lane - (H - 1) + t in [0, W)
       t0 = tl.maximum(0, (H - 1) - (b0 + BLOCK - 1))
       t1 = tl.minimum(H, (H - 1) + W - b0)
   elif dx == -1:  # col = lane - t in [0, W)
       t0 = tl.maximum(0, b0 - (W - 1))
       t1 = tl.minimum(H, b0 + BLOCK)
   else:
       t0, t1 = 0, H
   for t in range(t0, t1):
       ...
   ```
   Cuts diagonal work by **2× on square windows and up to 10× on thin windows** (100% bit-identical).
3. **Fused Triton via-step kernel (replaces `grid.py:367`):**
   Currently `torch.minimum(D, D.amin(1, keepdim=True) + CVb, out=D)` launches 3 kernels and moves ~12N bytes. A single Triton kernel over `(B, H, W)` with `tl.static_range(L)` loads `D[l]` into registers, finds `m = min_l D[l] + cv`, and conditionally stores `D[l] = m` only where `m < D[l]`. Cuts via step from **12N bytes & 3 launches → ~4–6N bytes & 1 launch**.
4. **Eliminate the per-round transpose for horizontal scans (or preallocate + fuse):**
   - **Quick win (30 min):** preallocate `Dt` in `cache`, store `Ct` once (not twice), and fuse `(0, 1)` + `(0, -1)` into the same `Dt` lifetime.
   - **Bigger win (saves 16N bytes/round + 8N VRAM):** replace transpose + 2 vertical scans with a **direct coalesced horizontal scan** using `tl.associative_scan` on contiguous row chunks of `TILE = 128` or `256` with the min-plus affine operator $(a_1, b_1) \oplus (a_2, b_2) = (\min(a_2, a_1 + b_2),\ b_1 + b_2)$.
   - *(Uncertainty: Triton 3.x's `tl.associative_scan` on a 2-tuple has register/shuffle overhead; micro-benchmark against preallocated-transpose on 300×300 and 1200×1200 before committing.)*
5. **Fused 3-way downward/upward sweep when `B * L >= 32`:**
   For `(1, 0), (1, 1), (1, -1)`, all three depend only on row `i - 1`. When `B * L >= 32` (round 0 / batched rounds) and `W <= 1024`, a single block per `(b, l)` plane can hold the previous row in shared memory/registers and relax all 3 downward directions in **one** pass (and all 3 upward directions in one pass) — **3× fewer launches, 3× less DRAM traffic, faster convergence, zero data races**. *(Do not split `W` across blocks without a grid barrier, or you introduce a non-deterministic data race.)*

---

### #4. Eliminate Host Syncs & Triton JIT Dispatch Overhead (`grid.py:relax`, `sweep.py`)
- **Impact:** **2–3×** faster `search` on `buspirate5` (cuts ~15–20 s of pure overhead); **15–25%** on `hackrf-one`.
- **Exactness:** Bit-exact if checking fixed point; checking `tgt` every `K=2` or `4` rounds may run 1–3 extra rounds (still legal & deterministic, occasionally slightly more converged).
- **Where:** `grid.py:364-380`, `sweep.py:124-127`.

Look at `buspirate5`'s cProfile:
- `triton/runtime/jit.py`: **8.89 s** (143,699 calls!)
- `cuda_utils.launch`: **2.38 s**
- `tolist`: **11.88 s** (17,830 syncs!)

**Concrete fixes:**
1. **Sparse target convergence kernel (replaces `grid.py:375-378`):**
   Launch one tiny 1-block Triton kernel over `(B, T_max)` that gathers `D[b, tgt_idx[b, t]]` (plus `CV[b, ...]` if `via_end`! Also fixes Review 1's early-stop bug where one unreachable job disables early stop for the whole batch), updates `best[b]` and `stable` on GPU, and writes a single `done` int32 flag. Eliminates **13N bytes/round** and **~8 PyTorch kernel launches/round**.
2. **Check host sync every `K = 2..4` rounds (not every round):**
   Queue `K` rounds of `[via + sweeps + sparse_tgt_check]` asynchronously into the CUDA stream before a single `done.item()` read. Cuts WSL2 host-sync stalls by **2–4×** and keeps the GPU fed while Python runs.
3. **Bypass Triton's Python JIT wrapper on hot calls:**
   143,699 calls to `_scan_vertical[grid](...)` spend **~62 µs per call** in Triton's Python dispatch (`jit.py`: 8.89 s)! Cache the compiled `CompiledKernel` (keyed by `(dy, dx, BLOCK)` — there are only 8 specializations!) and invoke it directly, or capture `K` rounds into a **CUDA Graph** for bucketed `(B, Hb, Wb)` shapes.
   - *(Note: CUDA Graphs work cleanly once `Dt` and `flag` are preallocated and `grid.relax` has no host-dependent control flow inside the `K`-round block, but caching the Triton launcher + kernel fusion + `K`-round sync amortization already removes ~80% of this overhead with far less complexity.)*

---

### #5. Overhaul Footprints (`route.py:_job_foot`, `_net_foot`, `_refresh_nets`, `run`)
- **Impact:** **5–10×** faster footprints (`18.5 s → ~2 s` on `buspirate5`, `22.6 s → ~2–3 s` on `hackrf-one`).
- **Exactness:** **Bit-exact**.
- **Where:** `route.py:209-216`, `260-313`, `481-482`.

**Five concrete fixes (starting with a free bug fix):**
1. **Fix the double-refresh bug (`route.py:481-482`):**
   When `it > 0`, `route_batch(todo, pres, apart=True)` ALREADY calls `self._refresh({j["net"] for j in batch})` after every batch (`route.py:398`), and then `run()` immediately calls `self._refresh({j["net"] for j in todo})` **a second time**! Guard it with `if it == 0: self._refresh(...)` → **instant ~2× cut** in footprint refreshes on rounds 1+.
2. **Stop the CPU↔GPU ping-pong in `_levels` (`route.py:209-216`):**
   `_job_foot` calls `_levels`, which builds CPU index tensors, indexes GPU `owner_t`, copies to CPU (`.cpu().numpy()`), and then `_job_foot` immediately copies back to GPU (`torch.as_tensor(..., device=self.dev)`). Add a GPU-only `_levels_gpu(k, Pt, wide)` that indexes `owner_t` directly with `Pt` on GPU — zero PCIe round-trips.
3. **Skip `torch.unique` for 1-connection nets in `_net_foot` (`route.py:260-265`):**
   ```python
   if len(fs) == 1:
       return fs[0]
   ```
   Most signal nets are 2-pin (1 connection). Right now `_net_foot` re-sorts an already-unique footprint with `torch.unique` every single time!
4. **Eliminate the 5 boolean-mask syncs per job in `_job_foot` (`route.py:287-293`):**
   `Pt[lv == 0]`, `Pt[lv == 1]`, `Pt[lv <= 1]`, `Pt[lv == 2]` each invoke `torch.nonzero` → **full CUDA sync per mask** (and `dil` runs even on empty slices).
   - **Fix:** Replace `dil` + `torch.cat` + `torch.unique` with a **single batched Triton dilation kernel** (or fast GPU bounding-box bitmap per job):
     - For a job whose path fits in bounding box `(h_p, w_p)` (dilated by `k_pad`), stamping disks into a small `uint8` bitmap `(L, h_p, w_p)` (or `torch.bool`) and extracting `nonzero` ONCE is much faster than expanding `len(P) * 80` duplicate offsets and running CUB radix sort (`torch._unique2`), OR even better: stamp directly into a **batched** set of jobs per `_refresh` call so you pay 1 sync per batch instead of 7 syncs per job!
     - *(Caveat: for very long diagonal paths on huge boards, the bounding box `(h_p, w_p)` can be large; only use the bitmap path when `h_p * w_p < 50 * len(P) * len(off)`, otherwise keep sparse dilation — still with `Pt` batched and empty masks skipped.)*
5. **Avoid re-unifying 100 unchanged connections of a power/GND net:**
   In `_net_foot`, when 1 connection of a 50-connection net changes, you currently concat and `torch.unique` all 50 connections (4.7–6.2 s in `_unique2`). Instead, maintain per-net footprints incrementally for multi-job nets (or only recompute the union of jobs whose bounding boxes overlap the changed job, or keep a sparse per-net count map on GPU for nets with `len(by_net[k]) > 4`).

---

### #6. Fuse `_costs` into One Batched Triton Kernel (`route.py:_costs`)
- **Impact:** **5–8×** faster `_costs` (`9.4 s → ~1.5 s` on `buspirate5`, `12.0 s → ~1.5 s` on `hackrf-one`, `11.1 s → ~1.5 s` on `quiver-main`).
- **Exactness:** **Bit-exact**.
- **Where:** `route.py:316-367`.

Currently `_costs` runs a Python loop over `jobs`, executing ~20 PyTorch ops/job, cloning `occ_t`/`occ_v`, doing boolean-mask indexing `tgt[l_[m], ii[m], jj[m]] -= 1` (**2 CUDA syncs per job**!), and calling `_same_net_holes` in numpy.

**Concrete fix:**
1. **Fix the full-board allocation bug in `couple=True` (`route.py:355`):**
   `fm = torch.zeros(g.L * g.H * g.W, ...)` allocates a 122M-byte full-board tensor *inside the per-job loop* on `quiver-main`! Filter `self.foot[pk][0]` to the window `[i0:i1, j0:j1]` and allocate `(L, h, w)` instead.
2. **Round 0 fast path:** on round 0, `occ_t == 0`, `occ_v == 0`, `hist == 0`, `self.foot` is empty — skip all occupancy, footprint subtraction, and `max_pool2d` work.
3. **Single fused Triton kernel `_build_costs` for the whole batch `(B, L, Hb, Wb)`:**
   - For `apart=True` batches (rounds 1+), jobs in the same batch have **non-overlapping windows**, so you can temporarily subtract `self.foot[k]` for all nets in the batch from global `occ_t`/`occ_v` (using `index_add_`), run **one** Triton kernel `_build_costs` that reads `owner_t`, `owner_n`, `owner_v`, `occ_t`, `occ_v`, `hist`, `tht` directly for all `B` jobs using a `(B, 6)` metadata tensor `[i0, i1, j0, j1, net_id, cls_id]`, writes `C` and `CV` directly, and restores `occ_t`/`occ_v` after.
   - Only run the `max_pool2d` / `_wide_ok` / `couple` paths for the specific jobs where `d > 0`, `extra[k] > 0`, or `couple=True` (most nets have `d == 0`, `extra == 0`).
   - Vectorize `_same_net_holes` on GPU (keep `_vias` as a cached GPU tensor).

---

### #7. Smarter Batching for Negotiation, Legalisation, `_couple`, and `_improve`
- **Impact:** **1.5–3×** fewer batches & cells scanned in late rounds and post-route passes.
- **Exactness:** **Exact sequential equivalence** with the prefix rule below; aspect-ratio packing is **bit-exact**.
- **Where:** `route.py:369-399`, `495-512`, `525-545`, `630-700`.

1. **Aspect-ratio-aware batch packing (`route.py:374`):**
   Sorting by `h * w` packs a `600×60` window with a `60×600` window → padded to `600×600` (**10× wasted cells**). Sort by `(max(h, w), min(h, w))` and reject adding `j` to batch `bt` if `(len(bt[0]) + 1) * hb * wb > 1.8 * (sum_area + h * w)`.
2. **Prefix-independent batching for legalisation, `_couple`, `_improve`, `_repair_planes`:**
   All four passes currently call `route_batch([j], ...)` with `B = 1`. To keep **exact** sequential semantics while batching:
   - Pop `j_0` from the queue, then greedily add `j_k` to the batch if `j_k`'s window (padded by `k_pad`) does **not** overlap any earlier item `j_0 .. j_{k-1}` (and for `_improve`, belongs to a different net).
   - Route the whole batch at once (`hard=True`), commit successes, and only handle failures (rip-up) sequentially.
3. **Tighten windows for `_couple` and `_improve`:**
   Jobs that called `_grow()` during negotiation carry huge windows into `_couple` and `_improve`, where they run with `B = 1`. For an already-routed connection in `_couple`, bound the window to its partner's path bbox + margin; in `_improve`, bound it to its current path bbox + margin (not the full grown window). *(Slightly restricts search space in `_improve`, still legal & deterministic.)*

---

### #8. Quick Wins in Backtrace, `_blockers`, and Setup (`grid.py`, `sweep.py`, `route.py`)
- **Impact:** 1–5 s saved + cleaner memory profile on large boards.
- **Exactness:** **Bit-exact**.
- **`grid.py:432` (`sweep.trace` PCIe copy):** `cells` has shape `(B, 8*(Hb+Wb)*L)` (tens of MB of uninitialized tail). Copy `n` first, then slice:
  ```python
  n_np = n.cpu().numpy()
  cells_np = cells[:, :int(n_np.max(initial=1))].cpu().numpy()
  ```
- **`route.py:418-429` (`_blockers`):** Allocates 4 full-board bool masks (`4 * L * H * W` bytes = ~500 MB on `quiver-main`!). Restrict the masks to `j["win"]` expanded by `k_pad`.
- **`grid.py:_raster` & `_near` (setup time on big boards):**
  - If `len(self.classes) > 1`, `_sdf(p, R)` is recomputed for every class. Compute `_sdf(p, max_R)` once per pad and threshold for all classes.
  - In `_near` (`grid.py:324`), replace `ndimage.binary_dilation(inside, structure=_disk_np(r))` with `ndimage.distance_transform_edt(~inside) <= r` — EDT is $O(N)$ independent of disk radius, whereas `binary_dilation` is $O(N \cdot r^2)$.

---

## 3. Scaling to 50–280M-Cell Boards on 8 GB VRAM

Here is the VRAM budget for a **280M-cell board** (e.g. 8 layers × 5000 × 7000) on your 8 GB RTX 3070 Laptop:

| Tensor | Current (`int32`/`fp32`) | Proposed (`int16`/`uint16`) | Notes |
|---|---:|---:|---|
| `owner_t` (1 class) | 1,120 MB | 560 MB | `int16` |
| `owner_n` (1 class) | 1,120 MB | 560 MB | `int16` |
| `owner_v` (1 class) | 140 MB | 70 MB | `int16` |
| `occ_t` + `occ_v` | 1,260 MB | 630 MB | `int16` |
| `hist` | 1,120 MB | 560 MB | `uint16` |
| `tht` | 140 MB | 70 MB | `int16` |
| **Static total (1 class)** | **4,900 MB** | **2,450 MB** | Fits easily in 8 GB! |
| **Static total (3 classes)** | **9,660 MB (OOM!)** | **4,830 MB** | Keep extra classes in pinned host RAM → **2,450 MB** on GPU |
| **Search batch (24M cells)** | **1,128 MB** (~47 B/cell) | **192–384 MB** (8–16 B/cell) | Never spills to WDDM |

**To make 50–280M-cell boards genuinely fast (tens of seconds, not 25 minutes):**
1. **Enforce `int16`/`uint16` rasters** and keep non-default clearance classes (`ci > 0`) in pinned host RAM (transferring only the window slice for the rare HV/high-clearance nets).
2. **Coarse-to-fine (4× or 8× coarse global pass + fine corridor):**
   - On a 280M-cell board, an 8× coarse grid is **4.4M cells** (64× smaller). Round 0 global routing across all 500–2000 nets finishes in **< 5 seconds**.
   - Detailed routing runs inside ±24-cell corridors around the coarse paths using either **multi-threaded CPU A\*** (zero VRAM, 1–5 ms/net) or **tile-sparse GPU search**.
   - This directly solves the 140–460 s round 0 times on 50–150M-cell boards.
3. **Never allow a single search window to exceed VRAM:** cap `max_cells` dynamically based on `torch.cuda.mem_get_info()[0]` (leaving ≥ 1 GB headroom so WDDM never starts paging!). Any single connection whose fine window exceeds the cap automatically routes via coarse-to-fine or CPU A\*.

---

## 4. What Not to Bother With (Yet)

- **Multiple CUDA streams:** On big windows (`quiver-main`, `hackrf-one`), one kernel already saturates DRAM bandwidth; on small windows (`buspirate5`), Python/GIL and Triton's `jit.py` dispatch are the bottleneck, not stream concurrency. Fix dispatch, syncs, and batching first.
- **GPU delta-stepping / frontier queues:** Irregular frontier queues are awkward in Triton, have poor coalescing, and still lose to CPU A\* on `B = 1` and to coarse-to-fine + directional scans on large `B`.

---

## 5. Recommended Implementation Order

1. **Day 1 (Bit-exact, huge ROI, low risk):**
   - Fix double `_refresh` (`route.py:482`), `_levels` GPU-only (`route.py:209`), 1-job `_net_foot` shortcut (`route.py:260`), `fm` window-sized (`route.py:355`), `_blockers` window-sized (`route.py:418`), `cells[:, :n_max]` slice (`grid.py:432`), and aspect-ratio batch packing (`route.py:374`).
   - Switch static rasters to `int16` / `uint16` and remove `step`/`diag_ok`/`passable`/`pp`/duplicate `cache["T"]` (compute diagonal costs on the fly in `_scan_vertical`, clamp diagonal `t0..t1`, conditional stores).
   - **Re-benchmark `quiver-main`, `hackrf-one`, `buspirate5`** — this alone should eliminate the `quiver-main` 8 GB paging cliff and cut `buspirate5` by ~30–40%.
2. **Day 2–3 (Bit-exact kernel & sync cleanup):**
   - Replace `tgt` bool mask with sparse `tgt_idx` + 1-block GPU convergence kernel; sync every `K = 2..4` rounds; cache compiled Triton launchers; fuse the via step into a Triton kernel; fuse `_costs` into a batched Triton kernel; fix `_job_foot` boolean-mask syncs.
3. **Day 4–5 (Algorithmic scaling — unlocks 50–280M-cell boards & `B = 1` speed):**
   - Add a ~150-line C++/OpenMP 8-neighbor + via A\* extension for `B <= 4` and huge `B = 1` windows, plus prefix-independent batching for legalisation/`_couple`/`_improve`.
   - Add 4×/8× coarse-to-fine corridor routing for large windows in round 0 / negotiation.