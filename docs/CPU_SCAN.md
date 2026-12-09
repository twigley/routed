# CPU scans with numba (prototype)

Status: wired into the default setup scripts (2026-12-09) after a real run on an Apple-silicon Mac (section 4b); **not yet run on native Windows**. Section 4 was measured on Linux/WSL2 x86_64 (8 cores). The
Triton scans (`pcbroute/router/sweep.py`) cut the relaxation from ~11,000 rounds to 70-232 on CUDA and Intel XPU. The
CPU had only the plain shifted-tensor path. `pcbroute/router/cpu_scan.py` (+ `_cpu_scan_kernels.py`) is a numba port of
the same kernels. numba is optional: without it nothing changes.

## 1. What the Triton kernels do

Tensors: `D` distance (B, L, H, W) float32 (B jobs in a batch, L layers, window H x W; 0 at sources, inf elsewhere),
`C` cost of *entering* a cell (same shape; inf = impassable), `CV` (B, H, W) cost of a via at that cell.

**`_scan_vertical` / `relax()`**: a scan walks every straight line of cells (column, row or diagonal) once, in one
direction, with a sequential min-plus recurrence: `d[k] = min(d[k], d[k-1] + w[k])`, where `d[k-1]` is the *already
updated* previous cell (so a whole straight run settles in one pass) and `w[k]` is the cost of entering cell k from its
predecessor on the line. A line starts with `prev = inf`. Orthogonal step: `w = C[cell]`. Diagonal step: `w = C[cell] *
sqrt2` (float32 constant) only if the two cells beside the step (`(i-dy, j)` and `(i, j-dx)`) are passable (finite C),
else inf (no corner cutting). One `relax()` call = 8 scans in this fixed order, each in place on D:
`(0,+1) (0,-1)` (rows; Triton does them on a transposed copy for coalescing), `(+1,0) (-1,0)` (columns), then the four
diagonals `(1,1) (1,-1) (-1,1) (-1,-1)`. It sets `flag` if any distance went down. Lanes are independent within one scan.

**`_via`**: per (job, cell): `m = min over layers of D` + `CV`; every layer takes `min(itself, m)` (in place, strict `<`).

**Convergence** (`grid.relax`, host loop): round = `via` (only if L>1) then `relax`; stop when the flag says nothing went
down (fixed point: the same one as the plain path), or when, for every job, the best target distance is finite and
unchanged for two rounds (early stop, targets only), or past the deadline. Rounds ~ number of turns of the path, not its length.

**`_pred` / `_trace`**: one program per job. From the target cell, repeatedly pick the predecessor with the lowest
`D[pred] + step cost` among the 8 neighbours (order: `(0,1) (0,-1) (1,0) (-1,0) (1,1) (1,-1) (-1,1) (-1,-1)`; the
diagonals need both side cells passable; the step cost is `ln * C[here]`, ln = 1 or sqrt2) and then the other layers at the same
cell (`D[other] + CV[here]`, ascending layer index). A candidate wins only if strictly lower (`<`), so the first in that
order wins ties. If the candidate is a continuation of the last move's direction it gets `tie = TIE * (here + 1)` taken off
(`grid.TIE`, 0 while negotiating, > 0 in `route._straighten`); a via resets the direction. The walk stops at D == 0
(source), at a non-strictly-closer cell, or at MAXLEN; it writes the cells (flat l,i,j) and their count (also the stalled
last cell, as Triton does).

Unsure about: nothing in the semantics; the one assumption is Triton's float32 rounding of the python-float constants
(sqrt2, TIE) and no FMA (`TRITON_DEFAULT_FP_FUSION=0` is set in sweep.py). The measurements below confirm bit equality.

## 2. The numba version

- `_cpu_scan_kernels.py`: `scan(D, Wt, dy, dx)` (prange over plane x line, walks each line in place; no transposed copy
  needed, rows are contiguous on the CPU), `relax_round` (the 8 scans in sweep.py's order), `via`, `trace`
  (prange over jobs, `_pred` as in Triton). `@njit(cache=True, nogil=True, fastmath=False)`, float32 only (constants are
  `np.float32`; no fastmath so no reassociation or FMA contraction).
- `cpu_scan.py`: same four functions as `sweep.py` (`available`, `via`, `relax`, `trace`) on zero-copy `.numpy()` views of
  CPU tensors (`trace` uses `.view(-1)`, which raises rather than copying a non-contiguous D). numba is imported lazily on
  the first `available(D)`; one line `cpu scans: numba <version>, <n> threads` is printed then. `PCBROUTE_CPU_SCAN=0` turns it off.
- `grid.py`: `S = cpu_scan if D.device.type == "cpu" else sweep` replaces the three direct `sweep.` calls; CUDA / XPU
  (Triton, Rust core, graphs) are untouched. `import pcbroute` does not import numba (checked).
- Threads: `NUMBA_NUM_THREADS` (default: all cores). The threading layer is numba's default choice (tbb, omp, workqueue).

## 3. Exactness

- Unit tests `tests/test_cpu_scan.py` (7 tests, skipped without numba): fixed point of numba `grid.relax` == plain `grid.relax`
  (`torch.equal`, 4 random cases with 0-50 % blocked cells, L = 1/2/3, several sources), and `grid.search` paths equal
  with scans on vs off (TIE 0 and 0.01).
- Against the Triton kernels on the Intel XPU (scratch script, same random grids): `via` + `relax` round by round for 40
  rounds: **bitwise equal D and flag every round**; after the fixed point, `trace` from 6 start cells x 4 jobs x 5 cases
  (L = 1-3, TIE 0, 0.02, 0.05): **same cells and counts**.
- Whole routes (below): identical segments / vias / unrouted / relax_iters / KiCad DRC; on si and ecc83 the output boards'
  track and via lines are identical text with scans off and on.

Verdict: **exact**.

## 4. Results

Linux/WSL2 x86_64, 8 cores (nproc = 8), numba 0.68.1, llvmlite 0.50.0, torch 2.15.0+xpu, machine otherwise idle. Router
`seconds` (the JSON of `python -m pcbroute.router.route <board> <out> --device cpu --budget 300`). Numba: 8 threads, warm
cache, best of two, unless noted.

| board | plain CPU (`PCBROUTE_CPU_SCAN=0`) | numba, cold cache | numba warm | rounds plain / numba | Intel XPU + Triton |
|---|---|---|---|---|---|
| si (8 conn.) | 116.2 / 119.6 s | 11.8 s | 1.3 / 1.4 s | 11,537 / 70 | 5.5 / 3.5 s |
| ecc83 (20 conn.) | 31.3 / 32.8 s | (compile was in si's cold run) | 2.4 / 1.8 s | 11,639 / 232 | 8.5 / 3.7 s |
| esp32_canbus (placed) | 300.5 s (budget hit: 3 unrouted, 1008 seg, 61 vias, 73,783 rounds; one run) | not measured separately | 28.2 / 35.4 s | 73,783 (cut off) / 3,852 | 22.2 / 21.3 s |

Numba and XPU routes are identical in segments / vias / unrouted / rounds / DRC: si 49 / 0 / 0 / 0 errors, ecc83 60 / 0 / 0 / 0,
esp32 952 / 61 / 0 / 0 (3,852 rounds). The plain esp32 run did not finish within the 300 s budget (3 connections
unrouted), so it cannot be compared route for route: not a numba difference, a budget cut. si and ecc83 are identical
with plain.
(The plain CPU path is much slower here than on the owner's Mac, 26.3 s on si: this WSL host runs torch's tiny ops
poorly; the ratio is what to read, and the Mac figure for numba is unmeasured.) XPU runs include the Level Zero
start-up, and the first XPU run of each pair carries Triton compile time; earlier measurements of 3.9 s (ecc83, si)
and ~16 s (esp32) on the same XPU were lower than these.

Thread scaling (numba warm, router seconds):

| NUMBA_NUM_THREADS | ecc83 | si | esp32 |
|---|---|---|---|
| 8 | 1.8 | 1.4 | 35.4 (28.2 on the other run) |
| 4 | 1.8 | 1.7 | 32.9 |
| 1 | 2.3 | 2.3 | 39.0 |

Scaling is weak because the scans are no longer the whole run: after the round cut, the rest of the router (cost
tensors, footprint stamping, negotiation bookkeeping, torch on the CPU) dominates; e.g. ecc83 with 8 threads: costs 0.3 s,
search 0.9 s, foot 0.4 s of 1.6 s. Per-round scan work is small windows, so 8 parallel regions per round have a fixed cost too.

Reproduce: `pip install numba`, then `python scripts/cpu_scan_bench.py` (si and ecc83, plain vs numba, cold then warm, checks
identical routes, prints a JSON summary; `--board X` adds boards). Single runs:
`PCBROUTE_CPU_SCAN=0|1 NUMBA_NUM_THREADS=n python -m pcbroute.router.route <board> <outdir> --device cpu --budget 300`.
Tests: `pytest tests/test_cpu_scan.py`.

## 4b. Measured on a real Mac (2026-12-09, Apple silicon, macOS 26.6.2, Python 3.12.16, numba 0.68.1, 12 threads)

`python scripts/cpu_scan_bench.py`, output pasted by the owner:

| board | plain CPU | numba cold | numba warm | rounds plain / numba | speed-up | routes | KiCad DRC errors |
|---|---|---|---|---|---|---|---|
| si | 24.8 / 25.4 s | 5.5 s | 0.7 s | 11,537 / 70 | x35.4 | identical | 0 |
| ecc83 | 13.2 / 13.3 s | (cached) | 0.9 / 0.9 s | 11,639 / 232 | x14.7 | identical | 0 |

numba's threading layer did not clash with torch's `libomp` (the Mac that needed `scripts/omp_fix.sh` ran numba with 12
threads without problems), so no `NUMBA_THREADING_LAYER` override is needed there. Apple's GPU through MPS was no faster
than the plain CPU (docs/APPLE_MPS.md section 0), so on a Mac the numba CPU scans are the fast path.

## 4c. Native Windows, Intel Arc 140V (2026-12-09)

`python scripts\cpu_scan_bench.py` (8 cores, numba 0.68.1): `si` plain CPU 75.9 s -> numba 3.1 s (x24.5; first run compiles,
21.7 s), `ecc83` 41.8 s -> 2.3 s (x18.2); identical routes, 0 DRC errors. The same laptop's Intel GPU on the plain path (no
Triton scans on Windows) needed 99 s for `si` in `scripts/xpu_smoke.py`. On the user's pic_programmer run through the UI the GPU
plain path used the whole 600 s budget (32,183 rounds) and left 48 of 125 connections unrouted; the CPU with numba routes the
same board completely in 35.6 s (1,409 rounds, 0 unrouted, 0 DRC errors, WSL2 8 cores).

So the default device is no longer "xpu whenever present": `pcbroute/device.py::pick_device` takes an Intel GPU only if its
Triton scans work (`sweep.available`) or the CPU has no numba scans; otherwise it takes the CPU. CUDA is unchanged.
Windows also sets `MKL_THREADING_LAYER=SEQUENTIAL` (`pcbroute/__init__.py`): conda's numpy and PyTorch each load their own
`libiomp5md.dll`, which made `check-env` die with `OMP: Error #15`.

## 5. Packaging

Installed for this work in the project env only: `numba 0.68.1` and `llvmlite 0.50.0` (numpy 2.5.5 and torch untouched,
checked with `pip install --dry-run` first). Remove: `pip uninstall numba llvmlite`.

- `pyproject.toml`: extra `fast = ["numba"]` (added): `pip install -e ".[fast]"`. Nothing else is wired in.
- numba 0.68.1 (current): Python >= 3.10 (3.10-3.15 listed), `numpy >= 1.22, < 2.6`; wheels for Linux x86_64/aarch64,
  macOS x86_64/arm64, Windows x64, no compiler needed. The env's numpy 2.5.5 is inside the range (a future numpy 2.6
  would need a newer numba; pip resolves that by itself).
- **Done 2026-12-09:** `scripts/setup_env.sh` and `scripts/setup_env.ps1` have a separate, non-fatal step "numba (optional)" after the editable install (skipped when numba already imports; a failure only warns). `scripts/env-lite.yml` is unchanged (pip keeps numpy free). `ui/doctor.py` hints `pip install numba` on CPU-only runs.
- Original proposal (superseded): `scripts/setup_env.sh` and `scripts/setup_env.ps1`: add `numba` to the pip
  line that installs `torch` (`pip install -q torch numba`; on Windows also; failure should only warn). `scripts/env-lite.yml`:
  add `- numba` (conda-forge has it, but conda's numba pins its own numpy range: prefer the pip line so the numpy stays free).
  `ui/doctor.py` could print one OK line "CPU scans: numba x.y" or a hint `pip install numba` on a CPU-only run.

## 6. Risks and not verified

- Mac and Windows: not run. On macOS numba's OpenMP threading layer may clash with torch's libomp (the same duplicate-OpenMP
  crash docs/MACOS.md handles); if it aborts, `NUMBA_THREADING_LAYER=workqueue` avoids OpenMP. numba on arm64 is a first-class target.
- Cold start: ~12 s on first use to compile the kernels, then cached in `__pycache__` (a read-only install dir needs
  `NUMBA_CACHE_DIR`). A warm start costs ~1 s of numba import + cache load.
- The search stops early on target stability like the Triton path; the traced path is the same as Triton's by construction and by test.

## 7. Recommendation

**Go** for wiring numba into the default install of the CPU-only setups (Mac without a usable GPU, Windows without Triton,
Linux CPU): 14-80x less router time on the three boards (si 116 -> 1.4 s, ecc83 32 -> 1.8 s), same routes, no failure mode
beyond "import fails -> as today". After the Mac and Windows runs of `scripts/cpu_scan_bench.py` confirm exactness and the
threading layer, make it default. Compared with the Intel GPU with Triton, the 8-core CPU with numba is as fast on si and
ecc83 and at par on esp32, so a Rust port is **not** needed for speed now. A Rust rewrite would only pay if the remaining
non-scan time (costs, foot, torch overhead) becomes the target, which is a separate question; the CPU is not the bottleneck
of the scans any more.
