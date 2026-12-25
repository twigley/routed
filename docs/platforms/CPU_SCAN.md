# CPU scans with numba

Status: current, 2026-12-09. numba scans are in the default setup scripts. They were measured on Linux/WSL2 x86_64
(section 4), on a real Apple-silicon Mac (section 4b) and on native Windows (section 4c).

The Triton scans (`copperway/router/sweep.py`) cut the relaxation from about 11,000 rounds to 70 to 232 on CUDA and
Intel XPU. The CPU had only the plain shifted-tensor path. `copperway/router/cpu_scan.py` (with
`_cpu_scan_kernels.py`) is a numba port of the same kernels. numba is optional. Without it nothing changes.

## 1. What the Triton kernels do

Tensors:

- `D` is the distance, shape (B, L, H, W), float32. B is the number of jobs in a batch, L the number of layers, and
  H x W the window. `D` is 0 at the sources and inf elsewhere.
- `C` is the cost of *entering* a cell (same shape). inf means the cell is impassable.
- `CV` (shape B, H, W) is the cost of a via at that cell.

**`_scan_vertical` and `relax()`.** A scan walks every straight line of cells (column, row or diagonal) once, in one
direction. It uses a sequential min-plus recurrence: `d[k] = min(d[k], d[k-1] + w[k])`.

- `d[k-1]` is the *already updated* previous cell. So a whole straight run settles in one pass.
- `w[k]` is the cost of entering cell k from its predecessor on the line. A line starts with `prev = inf`.
- Orthogonal step: `w = C[cell]`.
- Diagonal step: `w = C[cell] * sqrt2` (float32 constant). This holds only if the two cells beside the step,
  `(i-dy, j)` and `(i, j-dx)`, are passable (finite C). Otherwise `w` is inf. So a track cannot cut a corner.
- One `relax()` call does 8 scans in this fixed order, each in place on D:
  `(0,+1) (0,-1)` (rows; Triton does them on a transposed copy for coalescing), `(+1,0) (-1,0)` (columns), then the
  four diagonals `(1,1) (1,-1) (-1,1) (-1,-1)`.
- It sets `flag` if any distance went down. The lanes in one scan are independent.

**`_via`.** For each (job, cell): `m` is the minimum of D over the layers plus `CV`. Every layer takes
`min(itself, m)` (in place, strict `<`).

**Convergence** (`grid.relax`, host loop). A round is `via` (only if L>1) and then `relax`. The loop stops in one of
three cases:

- The flag says that no distance went down. This is the fixed point, the same as for the plain path.
- For every job, the best target distance is finite and unchanged for two rounds (early stop, targets only).
- The deadline has passed.

The number of rounds is about the number of turns of the path, not its length.

**`_pred` and `_trace`.** There is one program per job. From the target cell, the kernel repeats these steps:

1. Pick the predecessor with the lowest `D[pred] + step cost` among the 8 neighbors. The order is
   `(0,1) (0,-1) (1,0) (-1,0) (1,1) (1,-1) (-1,1) (-1,-1)`. A diagonal needs both side cells passable. The step cost
   is `ln * C[here]`, where ln is 1 or sqrt2.
2. Then check the other layers at the same cell (`D[other] + CV[here]`, ascending layer index).

A candidate wins only if it is strictly lower (`<`). So the first candidate in the order wins ties. If the candidate
continues the direction of the last move, the kernel takes `tie = TIE * (here + 1)` off its cost. `grid.TIE` is 0
while negotiating and above 0 in `route._straighten`. A via resets the direction.

The walk stops at D == 0 (a source), at a cell that is not strictly closer, or at MAXLEN. It writes the cells (flat
l,i,j) and their count. The count includes the stalled last cell, as in Triton.

One assumption remains: Triton rounds the python-float constants (sqrt2, TIE) in float32 and uses no FMA
(`TRITON_DEFAULT_FP_FUSION=0` is set in sweep.py). The measurements below confirm bit equality.

## 2. The numba version

- `_cpu_scan_kernels.py` holds these kernels. All use `@njit(cache=True, nogil=True, fastmath=False)` and float32 only.
  The constants are `np.float32`. Without fastmath there is no reassociation or FMA contraction.
  - `scan(D, Wt, dy, dx)`: `prange` over plane and line. It walks each line in place. It needs no transposed copy,
    because rows are contiguous on the CPU.
  - `relax_round`: the 8 scans in the order of sweep.py.
  - `via`.
  - `trace`: `prange` over jobs, with `_pred` as in Triton.
- `cpu_scan.py` has the same four functions as `sweep.py` (`available`, `via`, `relax`, `trace`). They work on
  zero-copy `.numpy()` views of CPU tensors. `trace` uses `.view(-1)`, which raises an error instead of copying a
  non-contiguous D. numba is imported on the first `available(D)`. At that point the code prints one line:
  `cpu scans: numba <version>, <n> threads`. `COPPERWAY_CPU_SCAN=0` turns the scans off.
- `grid.py` uses `S = cpu_scan if D.device.type == "cpu" else sweep` in place of the three direct `sweep.` calls.
  CUDA and XPU (Triton, Rust core, graphs) are not changed. `import copperway` does not import numba (checked).
- Threads: `NUMBA_NUM_THREADS` (default: all cores). The threading layer is the default choice of numba (tbb, omp,
  workqueue).

## 3. Exactness

- The unit tests are in `tests/test_cpu_scan.py` (7 tests, skipped without numba). They check two things:
  - The fixed point of numba `grid.relax` equals the plain `grid.relax` (`torch.equal`). The tests use 4 random cases
    with 0 to 50 % blocked cells, L = 1, 2 and 3, and several sources.
  - The `grid.search` paths are equal with scans on and off (TIE 0 and 0.01).
- A scratch script compared numba with the Triton kernels on the Intel XPU (same random grids):
  - `via` and `relax` round by round for 40 rounds: **bitwise equal D and flag in every round**.
  - After the fixed point, `trace` from 6 start cells x 4 jobs x 5 cases (L = 1 to 3, TIE 0, 0.02, 0.05): **same cells
    and counts**.
- Whole routes (section 4): identical segments, vias, unrouted, relax_iters and KiCad DRC. On `si` and `ecc83` the track
  and via lines of the output boards are identical text with scans off and on.

Verdict: **exact**.

## 4. Results on Linux and WSL2

Test setup: Linux/WSL2 x86_64, 8 cores (nproc = 8), numba 0.68.1, llvmlite 0.50.0, torch 2.15.0+xpu, machine otherwise
idle. The table shows the router `seconds` from the JSON of
`python -m copperway.router.route <board> <out> --device cpu --budget 300`. numba used 8 threads and a warm cache. Each
value is the best of two runs, unless noted.

| board | plain CPU (`COPPERWAY_CPU_SCAN=0`) | numba, cold cache | numba warm | rounds plain / numba | Intel XPU + Triton |
|---|---|---|---|---|---|
| si (8 conn.) | 116.2 / 119.6 s | 11.8 s | 1.3 / 1.4 s | 11,537 / 70 | 5.5 / 3.5 s |
| ecc83 (20 conn.) | 31.3 / 32.8 s | (compile was in si's cold run) | 2.4 / 1.8 s | 11,639 / 232 | 8.5 / 3.7 s |
| esp32_canbus (placed) | 300.5 s (budget hit: 3 unrouted, 1008 seg, 61 vias, 73,783 rounds; one run) | not measured separately | 28.2 / 35.4 s | 73,783 (cut off) / 3,852 | 22.2 / 21.3 s |

Notes on the table:

- The numba and XPU routes are identical in segments, vias, unrouted and DRC. `si`: 49 segments, 0 vias, 0 unrouted,
  0 errors. `ecc83`: 60 / 0 / 0 / 0. `esp32_canbus`: 952 / 61 / 0 / 0 (3,852 rounds).
- The plain `esp32_canbus` run did not finish within the 300 s budget (3 connections unrouted). So the routes cannot
  be compared one to one. The difference comes from the budget cut, not from numba. On `si` and `ecc83` the plain
  routes are identical.
- The plain CPU path is much slower here than on the Mac of the owner (26.3 s on `si`). This WSL host runs the tiny
  torch operations poorly. Read the ratio, not the absolute time.
- The XPU runs include the Level Zero start-up. The first XPU run of each pair includes the Triton compile time.
  Earlier measurements on the same XPU were lower: 3.9 s (`ecc83`, `si`) and about 16 s (`esp32_canbus`).

Thread scaling (numba warm, router seconds):

| NUMBA_NUM_THREADS | ecc83 | si | esp32 |
|---|---|---|---|
| 8 | 1.8 | 1.4 | 35.4 (28.2 on the other run) |
| 4 | 1.8 | 1.7 | 32.9 |
| 1 | 2.3 | 2.3 | 39.0 |

The scaling is weak, because the scans are no longer the whole run. After the round cut, the rest of the router
dominates: cost tensors, footprint stamping, negotiation bookkeeping and torch on the CPU. Example, `ecc83` with 8
threads: costs 0.3 s, search 0.9 s, footprint 0.4 s, of 1.6 s in total. The scan work per round is small windows, so
8 parallel regions per round also have a fixed cost.

To reproduce the results:

1. Run `pip install numba`.
2. Run `python scripts/cpu_scan_bench.py`. It runs `si` and `ecc83`, plain against numba, cold then warm. It checks
   that the routes are identical and prints a JSON summary. `--board X` adds boards.
3. For single runs, use
   `COPPERWAY_CPU_SCAN=0|1 NUMBA_NUM_THREADS=n python -m copperway.router.route <board> <outdir> --device cpu --budget 300`.
4. Run the tests with `pytest tests/test_cpu_scan.py`.

## 4b. Measured on a real Mac

Test machine: Apple silicon, macOS 26.6.2, Python 3.12.16, numba 0.68.1, 12 threads, 2026-12-09. The owner pasted the
output of `python scripts/cpu_scan_bench.py`.

| board | plain CPU | numba cold | numba warm | rounds plain / numba | speed-up | routes | KiCad DRC errors |
|---|---|---|---|---|---|---|---|
| si | 24.8 / 25.4 s | 5.5 s | 0.7 s | 11,537 / 70 | x35.4 | identical | 0 |
| ecc83 | 13.2 / 13.3 s | (cached) | 0.9 / 0.9 s | 11,639 / 232 | x14.7 | identical | 0 |

The threading layer of numba did not clash with the `libomp` of torch. The Mac that needed `scripts/omp_fix.sh` ran
numba with 12 threads without problems. So no `NUMBA_THREADING_LAYER` override is needed there. The Apple GPU through
MPS was no faster than the plain CPU (see [Apple GPU (MPS)](APPLE_MPS.md), section 0). So on a Mac the numba CPU scans
are the fast path.

## 4c. Native Windows, Intel Arc 140V

Test: `python scripts\cpu_scan_bench.py` on 2026-12-09 (8 cores, numba 0.68.1).

- `si`: plain CPU 75.9 s, numba 3.1 s (x24.5). The first run compiles for 21.7 s.
- `ecc83`: plain CPU 41.8 s, numba 2.3 s (x18.2).
- The routes are identical, with 0 DRC errors.
- The Intel GPU of the same laptop on the plain path (no Triton scans on Windows) needed 99 s for `si` in
  `scripts/xpu_smoke.py`.
- On the pic_programmer board of the user, run through the UI, the GPU plain path used the whole 600 s budget
  (32,183 rounds) and left 48 of 125 connections unrouted. The CPU with numba routes the same board completely in
  35.6 s (1,409 rounds, 0 unrouted, 0 DRC errors, WSL2, 8 cores).

So the default device is no longer "xpu whenever present". `copperway/device.py::pick_device` takes an Intel GPU only if
its Triton scans work (`sweep.available`) or the CPU has no numba scans. Otherwise it takes the CPU. CUDA is not
changed.

Windows also sets `MKL_THREADING_LAYER=SEQUENTIAL` (`copperway/__init__.py`). The numpy of conda and PyTorch each load
their own `libiomp5md.dll`. This made `check-env` stop with `OMP: Error #15`.

## 5. Packaging

- `pyproject.toml` has the extra `fast = ["numba"]`. Install it with `pip install -e ".[fast]"`.
- `scripts/setup_env.sh` and `scripts/setup_env.ps1` have a separate step "numba (optional)" after the editable
  install. The step is not fatal: a failure prints only a warning. The step is skipped when numba already imports.
- `scripts/env-lite.yml` is not changed, so that pip keeps numpy free.
- `ui/doctor.py` hints `pip install numba` on CPU-only runs.
- numba 0.68.1 needs Python 3.10 or newer (3.10 to 3.15 are listed) and `numpy >= 1.22, < 2.6`. It has wheels for
  Linux x86_64 and aarch64, macOS x86_64 and arm64, and Windows x64. It needs no compiler. The numpy 2.5.5 of the
  environment is in range. A future numpy 2.6 needs a newer numba. pip resolves this by itself.
- To remove numba, run `pip uninstall numba llvmlite`.

## 6. Risks

- On macOS the OpenMP threading layer of numba can clash with the `libomp` of torch (the same duplicate-OpenMP crash
  that [macOS](MACOS.md) describes). The one Mac we tried had no clash (section 4b). If it aborts on your Mac, set
  `NUMBA_THREADING_LAYER=workqueue`. This avoids OpenMP.
- Cold start: the first use takes about 12 s to compile the kernels. The compiled code is cached in `__pycache__`. A
  read-only install folder needs `NUMBA_CACHE_DIR`. A warm start costs about 1 s for the numba import and the cache
  load.
- The search stops early on target stability, like the Triton path. The traced path is the same as the Triton path, by
  construction and by test.

## 7. Decision

Done: numba is in the default install of the CPU-only setups (Mac without a usable GPU, Windows without Triton, Linux
CPU). The router needs 14 to 80x less time on the three boards (`si` 116 s to 1.4 s, `ecc83` 32 s to 1.8 s). The routes
are the same. The only new failure mode is "the import fails", which gives the old behavior.

The 8-core CPU with numba is as fast as the Intel GPU with Triton on `si` and `ecc83`, and about the same on
`esp32_canbus`. So a Rust port is **not** needed for speed now. A Rust port would pay only if the remaining non-scan
time (costs, footprint, torch overhead) becomes the target. That is a separate question. The CPU is no longer the
bottleneck of the scans.
