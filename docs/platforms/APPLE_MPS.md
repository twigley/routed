# Apple-silicon GPU (PyTorch `mps`) for the GPU router

Status: research, 2026-12-09, plus one real smoke run on a Mac (section 0). Sections 1 to 6 were written before that
run. They are unmeasured unless section 0 says otherwise.

Each claim has a label: `verified (source, date read)`, `inferred` (reasoned from code or general knowledge) or
`unknown`. The pages [AMD ROCm plan](AMD_ROCM_PLAN.md) and [Intel XPU](INTEL_XPU.md) use the same labels. To turn the
`unknown` rows into facts, run `python scripts/mps_smoke.py` on a Mac and send back the printed summary.

## 0. Measured on a real Mac

Test machine: a MacBook Pro (macOS 26.6.2, arm64, torch 2.15.0, MPS available), 2026-12-09. The owner ran
`scripts/mps_smoke.py` and pasted the copy-back JSON.

- **Correctness.** 20 audited operation groups ran at 100, 1e4, 1e6 and 1e8 elements. (`unique`, `sort`, `argsort` and
  `cumsum` stop at 1e6.) All results match the CPU exactly. There were 0 mismatches, 0 errors and no CPU-fallback
  warnings. The groups include `nonzero`, bool-mask index and setitem, `unique`, `repeat_interleave` with tensor counts,
  `bincount`, `gather`, `index_add_`, `index_put_` with accumulate, pooling and casts. No stock operation is wrong here
  (unlike Intel XPU on the older Linux runtime). So no `mps_compat` shim is needed.
- **Speed of single operations.**
  - Small sizes are dominated by launch latency: the first calls take 20 to 260 ms, later calls 0.2 to 1 ms.
  - At 1e8 elements the GPU is 2 to 120x faster on most operations. Examples: `max_pool2d` 37 ms against 4553 ms,
    `index_put_` with accumulate 181 ms against 1576 ms, `repeat_interleave` 16 ms against 143 ms, `index_add_` 12 ms
    against 107 ms.
  - The GPU is slower on a few operations: `bincount` 269 ms against 46 ms, `nonzero(as_tuple)` 92 ms against 52 ms,
    bool-mask index 110 ms against 65 ms.
- **Whole route, `si` fixture (8 connections), plain path on both devices.** The result is identical: 49 segments,
  0 vias, 0 unrouted, 11,537 rounds. Router time is 23.5 s on MPS and 26.3 s on the CPU. Wall time is 33.8 s on MPS
  (shader start-up) and 27.5 s on the CPU. MPS is correct and about as fast as the CPU of this Mac on a small board.
  It is not faster.
- **Whole route, `ecc83` fixture (20 connections, 11,639 rounds), same Mac, same day.** Router time is 13.1 s on MPS
  and 13.4 s on the CPU (search 12.2 s and 12.9 s). The routes are identical: 60 segments, 0 vias, 0 unrouted and 0 KiCad
  design rule check (DRC) errors. For comparison, the Intel GPU under WSL needed 43.8 s on this board with the plain
  path and 3.9 s with Triton scans (232 rounds).
- **Meaning.** MPS on the plain path is no faster than the CPU on either board. The number of rounds limits the speed,
  not the tensor size. The plain path needs about 11,500 relaxation rounds (CUDA with Triton scans needs 70 to 232 on
  comparable boards). Each round is many small kernels. So a board of this size is launch-bound. The GPU can win only
  with larger tensors or with fewer rounds from a scan kernel. We did not measure a bigger board.

## 1. Short answer

- You can point the router at `--device mps` with a few lines (applied, section 5). It then runs the **plain
  shifted-tensor path**. There is no Triton for Metal, no CUDA graphs and no Rust core. *Inferred from code:
  `sweep.available()` is False for any device other than cuda and xpu. `grid.relax` checks `D.is_cuda` and `scan`
  before it uses graphs and the core.*
- It works end to end and gives the CPU result (section 0). It is not faster than the CPU of the Mac.
- Fast scans on the Apple GPU need new code (a Metal kernel port, section 4). This is not built, because it cannot be
  tested without a Mac.

## 2. Operation audit

How we did the audit: we searched `copperway/router/*.py` with grep (the counts below are call sites in route.py,
grid.py and escape.py). We also ran the router on the CPU with `torch.as_tensor` hooked, to find float64 tensors. The
`si` route created no float64 device tensor (verified by that run, 2026-12-09).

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
| `repeat_interleave` with a tensor of counts | route.py 7 sites (`_foot_group`, `_costs_core`, `_bad`) | unknown. Wrong rows on stock XPU ([Intel XPU](INTEL_XPU.md)); a correctness check is in the smoke script |
| `sort` / `argsort` | `.sort(` is Python list sort in all but one place; `quality.py` argsort 1 | unknown, low relevance (small, per batch) |
| `cumsum`, `cummax`, `cummin`, `scatter*`, `searchsorted`, `bucketize`, `topk`, `masked_select`, `torch.compile`, CUDA streams/graphs on device, pinned memory, `non_blocking`, `.item()` | **not used** in `copperway/router/` (grep: 0 hits) | not needed. (Relevant only for option 4d.) Tracker: `cummax` was requested Aug 2026, no implementation mentioned (verified: tracker text) |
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

## 3. What the plain path means for speed

Measured on Intel XPU ([Intel XPU](INTEL_XPU.md), verified there):

- `si`: 75.6 s and 11,537 rounds on the plain path, 3.9 s and 70 rounds with Triton scans, 325 s on the CPU.
- `ecc83`: 43.8 s and 11,639 rounds on the plain path. The CPU did not converge at 600 s.

So the plain path needs about 160x more rounds than scans. It does one cell per round, and scans do whole straight
runs. But each round is only a few full-grid element-wise operations. That integrated GPU still beat its CPU by about
4x on `si`.

What this suggests for Apple GPUs (all inferred before section 0; section 0 now measures the result):

- Operations that can fall back to the CPU (`nonzero`, `unique`, `repeat_interleave`, `index_put`) run once per batch,
  not in the round loop. The round loop uses `add`, `minimum`, `pad`, `amin`, `clone` and `torch.equal`. These are
  basic operations and probably native.
- The round loop starts about 20 small kernels per round through eager PyTorch (eight direction adds and minimums,
  pad, amin). On a big grid the loop is memory-bandwidth bound. The Apple GPU (100 to 800 GB/s, depending on the chip)
  should beat a CPU that does the same shifted-tensor operations. On small windows the launch overhead dominates and
  the CPU can win.
- A Mac GPU on the plain path is never near a CUDA GPU with Triton scans.
- The CPU path is also the plain path (same `relax`). So "CPU against MPS" compares the same algorithm. There is no
  Apple CPU scan kernel in torch. The numba scans are a different CPU path (see [CPU scans](CPU_SCAN.md)).

## 4. Options for fast scans on the Apple GPU

**Option (a): custom Metal kernels through `torch.mps.compile_shader`.** The function exists (section 2).

- Port the Triton kernels in sweep.py to Metal Shading Language. There are 4 kernels: vertical and diagonal scans,
  via relaxation and backtrace. They use simple masked loads and stores and an int32 atomic-max flag.
- The kernels run on `mps` tensors with no copy. Atomics and simdgroup reductions exist in MSL (inferred). What
  `compile_shader` lets you pass for the grid and threadgroup size is unknown. Check the full API page.
- Effort: **medium**. You need a bit-exactness check against the plain path. You can develop it only on a Mac.
- This is the best option if the owner wants a Mac GPU at all.

**Option (b): MLX as a separate backend.** `mx.fast.metal_kernel` exists (verified:
[MLX custom Metal kernels](https://ml-explore.github.io/mlx/build/html/dev/custom_metal_kernels.html), 2026-12-09; it
takes an MSL body, `grid` and `threadgroup` arguments, `atomic_outputs` and `init_value`). MLX also has `cumsum`,
`cummin` and `cummax`.

- The router uses torch tensors everywhere (route.py, grid.py). MLX would need a port of the whole router, or a tensor
  copy between frameworks in every round.
- Effort: **large**. It has no advantage over option (a) for this code.

**Option (c): stay on the CPU with threads.** This needs no new code. Torch on the CPU already uses intra-op threads.
The Mac CPU is the baseline that the GPU must beat. Effort: **none**. Whether the torch CPU threading fits the
shifted-tensor operations on Apple cores is unknown.

**Option (d): scans from torch primitives** (`cumsum` and `cummin` on `D - prefix(cost)`).

- A one-direction min-plus scan is possible (inferred).
- Impassable (`inf`) cells need segmented resets.
- float32 prefix sums lose the "same fixed point as the plain path" exactness that sweep.py promises.
- MPS support for `cummax` and `cummin` is unknown (the tracker shows an open `cummax` request).
- We do not recommend this option.

**Recommendation.** Keep the guarded plain path (done). Section 0 shows that the plain MPS route is not clearly faster
than the Mac CPU route. So the decision is: document "mps works, but use the CPU" and stop. Start option (a) only if
the owner needs a Mac GPU and wants to spend medium effort. Do not start MLX.

## 5. What the code change did

No behavior changes for cuda, xpu and cpu.

- `copperway/router/mps_env.py` (new, no torch import):
  - `default_device()` returns the result of `device.pick_device`: cuda, else xpu, else cpu. **mps is opt-in**
    (decided 2026-12-09).
  - `prime()` sets `PYTORCH_ENABLE_MPS_FALLBACK=1` (a value that you set wins). It does this only when you give
    `--device mps` or `COPPERWAY_DEVICE=mps`, and never for cuda, xpu or cpu.
- `copperway/router/route.py` calls `mps_env.prime()` before `import torch`. So `python -m copperway.router.route ...`
  sets the variable in time. It uses `default_device()` for `--device`. `Router.__init__` warns when the device is mps
  and the variable was not set before torch loaded. This happens when another process imported torch first. Then set
  the variable in the shell yourself.
- `copperway/device.py` (used by check-env and the planner) returns mps only with `COPPERWAY_DEVICE=mps`. The change did
  not touch `platform_env.py` or the UI.
- `copperway.cli` imports torch before the router. So for a run through the `copperway` command, export
  `PYTORCH_ENABLE_MPS_FALLBACK=1` in the shell and set `COPPERWAY_DEVICE=mps` (inferred need; the warning above says
  the same). The `copperway` command has no `--device` option.
- There is no `mps_compat` shim. The audit found no operation that is wrong or missing. If a smoke run shows a
  mismatch, follow `xpu_compat.py`: a probe-based `needed()` and an install only for `mps` tensors.
- `tests/test_mps_selection.py` tests the device order with monkeypatched availability, the variable only for mps, and
  the plain path.
- `scripts/mps_smoke.py` compares mps with cpu at 1e2, 1e4 and 1e6 elements (1e8 when the recommended memory is 24 GiB or
  more). It reports fallback warnings, then routes `si` on mps and cpu. Without mps it runs only the CPU parts (tested on
  a Linux machine).

## 6. Not verified

- Speed on a board bigger than `ecc83`.
- Buffer and size limits of MPS.
- Whether the fallback variable must be set before `import torch`.
- Whether `compile_shader` can express the scans.
- The per-operation coverage matrix. The fetch returned HTTP 403.
