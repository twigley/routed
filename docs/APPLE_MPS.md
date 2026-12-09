# Apple-silicon GPU (PyTorch `mps`) for the GPU router

Status: research, 2026-12-09, plus one real smoke run on a Mac (section 0). **Sections 1-6 below were written before that run and are unmeasured unless section 0 says otherwise.** Every claim is
labelled `verified (source, date read)`, `inferred` (reasoned from code or general knowledge) or `unknown`. Same pattern as
`docs/AMD_ROCM_PLAN.md` and `docs/INTEL_XPU.md`. The Mac user runs `python scripts/mps_smoke.py` and sends the
printed summary back; that turns most "unknown" rows below into facts.

## 0. Measured on a real Mac (2026-12-09, the owner's MacBook Pro, macOS 26.6.2 arm64, torch 2.15.0, MPS available)

`scripts/mps_smoke.py`, copy-back JSON pasted by the owner:

- **Correctness:** all 20 audited op groups, at 100 / 1e4 / 1e6 / 1e8 elements (unique, sort, argsort and cumsum stop at 1e6), came out exact against the CPU. **0 mismatches, 0 errors, no CPU-fallback warnings** (nonzero, bool-mask index and setitem, unique, repeat_interleave with tensor counts, bincount, gather, index_add_, index_put_ accumulate, pooling, casts and the rest). Unlike the Intel XPU on the older Linux runtime, no stock op is wrong here, so no `mps_compat` shim is needed.
- **Speed of single ops:** small sizes are dominated by launch latency (first calls 20-260 ms, then 0.2-1 ms); at 1e8 elements the GPU wins by 2-120x on most ops (max_pool2d 37 ms vs 4553 ms, index_put_ accumulate 181 ms vs 1576 ms, repeat_interleave 16 ms vs 143 ms, index_add_ 12 ms vs 107 ms), is slower on a few (bincount 269 vs 46 ms, nonzero(as_tuple) 92 vs 52 ms, bool-mask index 110 vs 65 ms).
- **Whole route, `si` fixture (8 connections), plain path both ways:** identical result (49 segments, 0 vias, 0 unrouted, 11,537 rounds). Router time **MPS 23.5 s vs CPU 26.3 s**; wall time MPS 33.8 s vs CPU 27.5 s (shader start-up). So MPS is correct and about as fast as this Mac's CPU on a small board, not faster.
- **What it means:** the plain path needs 11,537 relaxation rounds (CUDA/Triton scans: 70-232 on comparable boards), and each round is many small kernels, so a small board is launch-bound. The GPU should pull ahead only where tensors are large (bigger boards) or where the rounds are cut by a scan kernel. Not yet measured on a bigger board.
- **`ecc83` fixture (20 connections, 11,639 rounds), same Mac, same day:** router time **MPS 13.1 s vs CPU 13.4 s**
  (search 12.2 s vs 12.9 s); identical routes (60 segments, 0 vias, 0 unrouted, 0 KiCad DRC errors). So MPS on the plain
  path is no faster than the CPU on either board: the rounds, not the tensor size, are the limit. For comparison the
  Intel GPU under WSL needed 43.8 s on this board with the plain path and 3.9 s with Triton scans (232 rounds).
- **Next (superseded by the two lines above):** (1) run a bigger board on `--device mps` vs `--device cpu` (the `ecc83` fixture, 20 connections, then a real project) to see the trend; (2) if the GPU wins there or the Mac CPU is too slow for the boards you use, port the 4 Triton scan kernels with `torch.mps.compile_shader` (medium effort, section 4).

## 1. Short answer

- The router can be pointed at `--device mps` with a few lines (applied, section 5). It then runs the **plain shifted-tensor
  path**: no Triton (there is none for Metal), no CUDA graphs, no Rust core. *Inferred from code: `sweep.available()` is
  False for any device not cuda/xpu, `grid.relax` gates graphs and the core on `D.is_cuda`/`scan`.*
- Whether it works end to end is **unknown**. Whether it is faster than the Mac's own CPU is **unknown**; it may not be.
- Fast scans on the Apple GPU need new code (a Metal kernel port, section 4). Not built: it cannot be tested here.

## 2. Op audit

How the audit was done: grep of `pcbroute/router/*.py` (counts below are call sites in route.py / grid.py / escape.py), plus
a run of the router on CPU with `torch.as_tensor` hooked to see float64 (none seen: the `si` fixture route created no float64
device tensor; verified by that run, 2026-12-09).

### Platform facts

| Fact | Status |
|---|---|
| PyTorch 2.15.0 is the latest stable, released 28 Oct (2026) | verified (https://github.com/pytorch/pytorch/releases, read 2026-12-09) |
| MPS needs macOS 15+ in 2.15 (`is_available()` is False below) | verified (https://docs.pytorch.org/docs/2.15/notes/mps.html, 2026-12-09) |
| No float64 / complex128 on MPS (Metal has no double); `Tensor.to("mps")` of a double raises; `PYTORCH_ENABLE_MPS_FALLBACK=1` does **not** cover it | verified (same page) |
| `torch.mps.compile_shader(source)` exists: compiles Metal source, kernels are called from Python, e.g. `lib.full(x, 3.14)`; `torch.mps.load_metallib` also exists | verified (https://docs.pytorch.org/docs/2.15/generated/torch.mps.compile_shader.html and .../2.15/mps.html, 2026-12-09). Launch-size / threadgroup / atomics options: unknown (the page excerpt did not show them) |
| 2.15 MPS release highlights: FP8 (`float8_e4m3fn`, `_scaled_mm`), faster MoE decode (`grouped_mm`), public `torch.mps.Stream` | verified (GitHub release page, 2026-12-09; the MPS section was cut off, so per-op fixes in 2.15 are unknown) |
| Env var `PYTORCH_ENABLE_MPS_FALLBACK=1` makes ops MPS lacks run on the CPU with a warning | inferred (long-standing behaviour; the 2.15 notes page fetched here did not describe it). That it is read once at torch load, so it must be set before `import torch`: **inferred**, not documented in what was read |
| 32-bit indexing limit in MPS kernels: batch-matmul outputs > 2^32 elements asserted (fix splits along batch only) | verified for bmm (https://github.com/pytorch/pytorch/pull/133430). No page states a general per-tensor limit: a blanket 2^32-element or 4 GiB-per-buffer limit is **unknown**, not verified |
| macOS 26.4 regression: "MPSGraph does not support tensor dims larger than INT_MAX" | verified that a user reported it (https://developer.apple.com/forums/thread/824753, seen in search results only, not opened) |
| Router sizes: ~1.5e8 cells in a 3388-round run | from the owner's brief. Under 2^32 elements, so a 32-bit index limit is not expected to bite; float32 = 600 MB per such tensor, and the plain path holds ~10 of them (D, candidate, padded D, 8 step tensors): ~6 GB, fine only on a Mac with enough unified memory (inferred) |
| Op coverage tracker | https://github.com/pytorch/pytorch/issues/77764 (open; latest comment seen 8 Oct 2026). It links an external matrix (qqaatw.dev/pytorch-mps-ops-coverage, returned HTTP 403 to the fetch tool): so no per-op current status could be read |

### Per op (router call sites; status for torch 2.15 on MPS)

Status words: supported / caveats / missing (CPU fallback) / known-buggy / unknown. Nothing here was run on MPS, so "unknown"
means "the smoke script must tell"; where the tracker gave a data point it is quoted. Where a stock-XPU-like wrong-result
risk exists the row says so.

| Op / feature | Where in router | MPS status |
|---|---|---|
| `torch.nonzero` (also `as_tuple`) | route.py 5 sites (`_offsets`, cand cells), grid.py 1 | unknown. Tracker: a May 2022 comment saw it fall back to CPU with a warning (verified, issue #77764, old). Current status unknown. If it falls back it runs per batch, not per round: cheap |
| bool-mask indexing / `__setitem__` with masks (the `ok` filters in `_foot*`, `D[...] = 0`) | route.py, grid.py many | unknown (usually lowered through nonzero/index; XPU had wrong results here, see xpu_compat) |
| `torch.unique` (no dim) | route.py 7 sites (`_foot`, `_foot_group`) | unknown. Tracker: `_unique2` missing in May 2022; a July 2026 commit "Fast atomic-free path for flat torch.unique" is referenced (verified: tracker text). So probably native now (inferred) |
| `repeat_interleave` with a tensor of counts | route.py 7 sites (`_foot_group`, `_costs_core`, `_bad`) | unknown. Wrong rows on stock XPU (docs/INTEL_XPU.md); a correctness check is in the smoke script |
| `sort` / `argsort` | `.sort(` is Python list sort in all but one place; `quality.py` argsort 1 | unknown, low relevance (small, per batch) |
| `cumsum`, `cummax`, `cummin`, `scatter*`, `searchsorted`, `bucketize`, `topk`, `masked_select`, `torch.compile`, CUDA streams/graphs on device, pinned memory, `non_blocking`, `.item()` | **not used** in `pcbroute/router/` (grep: 0 hits) | not needed. (Relevant only for option 4d.) Tracker: `cummax` was requested Aug 2026, no implementation mentioned (verified: tracker text) |
| `index_add_` (float, duplicate indices) | route.py 6 sites (occupancy +/-1) | unknown; smoke checks exactness vs CPU with duplicates |
| `index_put_(..., accumulate=True)` (3 index tensors) | route.py 743 (history cost) | unknown. A parallel-kernel determinism fix existed (https://github.com/pytorch/pytorch/pull/97660, via search results); no open correctness issue for accumulate was found in one search (not proof) |
| `bincount`, `gather` (grid.py 9), `torch.where`, `isfinite`, `any/all`, `amin`, `minimum`, `add(out=)`, `masked_fill_`, `clone`, `torch.equal` | grid.py plain-path round loop and `_costs` | unknown but basic elementwise/reduction ops; expected native (inferred) |
| `F.pad` (constant `inf`), `max_pool2d` (stride 1, padding), `avg_pool2d` | grid.py 446, 490; route.py (clearance dilation, corridor) | unknown; expected native (inferred). `value=inf` padding and max_pool2d with `inf` inputs are worth the exact-match test |
| dtypes: float32, int64, int32, int16 (net ids, `tht`), uint8 (masks), bool, int8 | grid.py, route.py | int16/uint8/bool/int64 expected fine on MPS (inferred); smoke checks casts |
| **float64** | none on device (verified by the `as_tensor` hook run). numpy float64 arrays stay on the CPU side | not needed. **Do not** route a float64 numpy array through `torch.as_tensor(..., device="mps")`: it raises (verified, notes page). No code change made |
| Triton kernels (`sweep.py`: `_scan_vertical`, `_via`, `_trace` ...) | sweep.py | **missing**: no Triton for Metal (inferred; Triton backends are CUDA/ROCm/XPU). `triton` import fails or `available()` returns False: plain path |
| Rust CUDA core (`pcbroute_core`) | core.py, grid.py 386, route.py 433/520 | missing; gated on cuda, never loaded on mps (verified by code reading) |
| CUDA graphs, `torch.cuda.stream` | grid.py 421-433 | missing; only reached inside the scan branch and `D.is_cuda` |
| `.cpu()` / `.numpy()` syncs | 13 sites, per batch; one `torch.equal` + the `res` sync every round | work; each is a GPU sync. MPS sync cost: unknown |

## 3. What the plain path implies for speed

Measured on Intel XPU (docs/INTEL_XPU.md, verified there): `si` 75.6 s / 11,537 rounds on the plain path versus 3.9 s / 70
rounds with Triton scans, versus 325 s for the CPU; `ecc83` 43.8 s / 11,639 rounds plain, CPU not converged at 600 s. So
the plain path costs ~160x more rounds than scans (one cell per round instead of whole straight runs), but each round is
a handful of full-grid elementwise ops, and that iGPU still beat its CPU by ~4x on `si`.

What that suggests for Apple GPUs (all inferred, unknown until measured):

- Op groups that could fall back to CPU (nonzero / unique / repeat_interleave / index_put) are called per batch, not in
  the round loop. The round loop uses `add`, `minimum`, `pad`, `amin`, `clone`, `torch.equal`: basic ops, probably native.
  So fallback should cost something per batch (a device-to-CPU copy plus the op, on unified memory) but not dominate.
- The round loop dispatches ~20 small kernels per round through eager PyTorch (eight direction adds + minimums, pad, amin).
  On a big grid that is memory-bandwidth bound and the Apple GPU (100-800 GB/s depending on chip) should beat a CPU
  doing the same shifted-tensor ops; on small windows, launch overhead dominates and the CPU can win.
- The honest bound: ~10^4 rounds per search is what made the XPU plain path 20x slower than its scan path. A Mac GPU
  on the plain path is likely somewhere between "no faster than the Mac CPU" and "a few times faster", and
  **will not** come near a CUDA/Triton scan GPU. Whether it beats the CPU is the one number the smoke script's
  route comparison measures (it prints both times).
- Note the CPU path is also the plain path (same `relax`), so "CPU vs MPS" compares the same algorithm; there is no
  Apple CPU scan kernel.

## 4. Options for fast scans on the Apple GPU

(a) **Custom Metal kernels through `torch.mps.compile_shader`** (verified to exist, section 2). Port the Triton kernels in
sweep.py (vertical/diagonal scans, via relaxation, backtrace: 4 kernels, simple masked loads/stores, an int32 atomic-max
flag) to Metal Shading Language, called on `mps` tensors with no copy. Atomics and simdgroup reductions exist in MSL
(inferred); what `compile_shader` lets you pass for grid/threadgroup size: unknown, check the full API page.
Effort: **medium** (4 small kernels, plus a bit-exactness check against the plain path; can only be developed on a Mac).
Keeps one torch tensor world, so no data movement. Best option if the owner wants a Mac GPU at all.

(b) **MLX as a separate backend.** `mx.fast.metal_kernel` exists (verified: https://ml-explore.github.io/mlx/build/html/dev/custom_metal_kernels.html,
2026-12-09; MSL body, `grid`/`threadgroup` arguments, `atomic_outputs`, `init_value`). MLX also has `cumsum/cummin/cummax`.
But the router is written on torch tensors everywhere (route.py, grid.py), so MLX means either porting the whole router
or copying tensors across frameworks every round. Effort: **large**; no advantage over (a) for this code.

(c) **Stay on the CPU with threads.** Zero new code; torch CPU already uses intra-op threads. The Mac CPU is the
baseline the GPU must beat. Effort: **none**. (Whether torch's CPU threading is a good fit for the shifted-tensor ops
on Apple cores: unknown.)

(d) **Scans from torch primitives** (`cumsum` + `cummin` on `D - prefix(cost)`): inferred as possible for a one-direction
min-plus scan, but impassable (`inf`) cells need segmented resets, float32 prefix sums lose the "same fixed point as
the plain path" exactness promised in sweep.py, and `cummax`/`cummin` MPS support is unknown (tracker shows a `cummax` request
open). Not recommended.

**Recommendation.** Ship the guarded plain path (done), have a Mac user run `mps_smoke.py`. Decide from its numbers:
if the plain MPS route is not clearly faster than the Mac CPU route, document "mps works but use cpu" and stop; if it
is clearly faster, the next step is (a), medium effort, and only then. Do not start MLX.

## 5. What was changed in the code (no behaviour change for cuda / xpu / cpu)

- `pcbroute/router/mps_env.py` (new, torch-free): `default_device()` = cuda > xpu > cpu (**mps is opt-in**, decided 2026-12-09: nothing about
  it is verified on a Mac); `prime()` sets `PYTORCH_ENABLE_MPS_FALLBACK=1` (a user-set value wins) only when
  `--device mps` / `PCBROUTE_DEVICE=mps` is given. Never for cuda / xpu / cpu or when no device is named.
- `pcbroute/router/route.py`: calls `mps_env.prime()` before `import torch` (so `python -m pcbroute.router.route ...` sets
  it in time), uses `default_device()` for `--device`, and `Router.__init__` warns when device is mps and the variable was not
  set before torch loaded (e.g. the router was imported from a process that had already imported torch: then set the variable
  in the shell yourself).
- `pcbroute/device.py` (used by check-env and the planner) no longer returns mps by default either (2026-12-09), only via `PCBROUTE_DEVICE=mps`;
  the agent did not touch `platform_env.py` or the UI. `pcbroute.cli` imports torch before the router, so for `pcbroute route
  --device mps` export `PYTORCH_ENABLE_MPS_FALLBACK=1` in the shell (inferred need; the warning above says so).
- No `mps_compat` shim: the audit found no op proven wrong or missing, so nothing to replace. If the smoke run shows
  a mismatch, follow `xpu_compat.py` (probe-based `needed()`, install only for `mps` tensors).
- Tests: `tests/test_mps_selection.py` (device order with monkeypatched availability, env var only for mps, plain path).
- `scripts/mps_smoke.py`: ops mps vs cpu at 1e2/1e4/1e6 (1e8 when recommended memory >= 24 GiB), fallback warnings,
  then the `si` route on mps and cpu. Exits cleanly without mps (CPU parts only: tested on this Linux machine).

## 6. Not verified

Everything on a real Mac: op support and exactness, fallback warnings, buffer/size limits, speed, whether the fallback
variable must precede `import torch`, whether `compile_shader` can express the scans. The per-op coverage matrix could
not be fetched (HTTP 403).
