# Intel GPU (PyTorch XPU)

Status: current, 2026-12-09. The sections up to "Known limits" describe the first port (eager path, no Triton);
the last section, "Triton scans on XPU", is newer and supersedes their statements that Triton was untested.

The router runs on an Intel GPU through PyTorch XPU and gives the same result as the CPU. For the best speed install
`libze-dev` (Ubuntu: `sudo apt install libze-dev`) so the Triton scan kernels build.
Tested only on one machine: Intel Lunar Lake iGPU (Arc), WSL2 (`/dev/dxg`), torch 2.15.0+xpu, triton 3.9.0.

## Run

The normal way: `pcbroute auto board.kicad_sch --frame board.kicad_pcb --router gpu -o out` (see the README); the
router picks the device itself. To run the router alone on a placed board:

    python -W ignore -m pcbroute.router.route board.kicad_pcb out_dir --device xpu

`--device` defaults to cuda, else xpu, else cpu (`pcbroute check-env` shows what torch sees). Stock torch prints
`UserWarning: Can't initialize Level Zero Sysman` when it starts on Intel; it is harmless (`-W ignore` hides it).

## What works

- Whole router on XPU, eager (no graphs): `tests/fixtures/si` routed 8/8, 0 unconnected, 0 DRC errors, 0 vias.
- Same as CPU: identical relaxation rounds (11537), length (255.2 mm), vias (0), unconnected (0), DRC.
- Speed on `si` (laptop otherwise idle, one job at a time): routing 106.9 s on XPU vs 325.1 s on CPU (3.0x).
  The first measurement saw ~48 s outside the routing timer; a repeat did not (81 s wall for 75.6 s of routing).
  Start-up is small: import torch 1.0 s, GPU init 0.2 s, first kernels 0.1-0.2 s, Router set-up ~1.4 s, Triton trial
  launch 0.7 s. The time is in routing: one cell per round over shifted tensors, ~20 small ops a round. A round is
  launch-bound on small windows (0.36 ms at 1x2x100x100) and memory-bound on large ones (22 ms at 8x2x700x1000,
  3x the CPU), and the si grid is 751x1109 cells, so its rounds are the large kind.
- `ecc83` (bigger): CPU hit the 600 s budget unconverged (4 conflicts left), so it is no fair comparison; rerun on XPU
  in the last section.

## What was changed

| CUDA-only spot | On XPU |
|---|---|
| `torch.cuda.current_stream().cuda_stream` (grid.py relax, route.py `_costs_core`) | only used with the Rust core (`pcbroute_core`), which is NVRTC/CUDA-only; no XPU equivalent. Now gated on a CUDA tensor/device, so XPU never loads it. |
| `torch.cuda.CUDAGraph`, `graph_pool_handle`, `Stream` (grid.py relax) | gated on `D.is_cuda`, XPU launches round by round (eager). torch 2.15+xpu does have `torch.xpu.XPUGraph` (untried): it would only help the launch-bound small windows. |
| Triton kernels (sweep.py) | `available()` now accepts xpu. Triton 3.9 has an intel backend, but compiling the launcher needs `level_zero/ze_api.h` and an unversioned `libze_loader.so` symlink. Without them (no `libze-dev`) the trial launch fails, one warning is printed, and the plain shifted-tensor relaxation is used (same fixed point as CPU). With `libze-dev` installed the Triton scans run: measured in the last section. |
| `--device` default | cuda, else xpu, else cpu. |

CUDA behaviour is unchanged (every new branch is guarded by a device check; the CUDA path was not run here).

## Torch XPU bug and the shim

On this stack `nonzero`, boolean-mask indexing, `masked_select` and `torch.unique` return too few elements
(e.g. `ones(100).nonzero()` gives 0 rows; large sizes trip a device assert and abort the process).
`sort`, `cumsum`, `count_nonzero`, `gather`, `index_add_` are correct.
`pcbroute/router/xpu_compat.py` replaces those ops (only for XPU tensors) with sort-based versions;
`Router.__init__` installs it only when a 0.9 s probe finds a stock op wrong (`PCBROUTE_XPU_SHIM=1` / `0` forces it).
Self-check: `python -m pcbroute.router.xpu_compat` (compares each stock op with the CPU, and says whether the shim is
still needed on your stack). It adds a host sync per call. Compute runtime 26.40 fixes all four ops: see the last section.

## Native Windows (no WSL), researched 2026-12-09, not yet run

PyTorch publishes the same build for Windows: `pip install torch --index-url https://download.pytorch.org/whl/xpu` gives
`torch 2.15.0+xpu` (cp312 win_amd64, runtime libraries come as pip dependencies; only the Intel graphics driver is needed,
32.0.101.9175 or newer is the validated one) and also pulls `triton-xpu 3.9.0` for Windows. `scripts\setup_env.ps1` picks this
build when Windows lists an Intel GPU and no NVIDIA driver works; `scripts\xpu_smoke.py` checks it. The Triton scans there need
MSVC Build Tools and the Level Zero SDK (manual; the Windows analogue of `libze-dev`), otherwise the plain path runs. Whether
the Windows driver has the four stock-op bugs of Linux runtime 26.01 is unknown (the shim probes). Details and sources:
[`NATIVE_WINDOWS.md`](NATIVE_WINDOWS.md), "Intel GPU (XPU) on native Windows".

## Known limits

- No Rust core and no graphs. Without `libze-dev` (no Triton scans) XPU is the slow "shifted tensor" path, only ~3x the
  CPU here; with it, see the last section.
- The pytest router tests that need CUDA still skip on XPU (13 skipped: they test the CUDA/Triton/core paths); no XPU test was added.
- Only one small board compared end to end; bigger boards and other Intel GPUs/drivers untested.

## Triton scans on XPU (measured after installing `libze-dev`)

`sudo apt install libze-dev` (Ubuntu 24.04, Intel graphics PPA; it also moved `libze1` 1.26.2 -> 1.34.0) supplies the
missing `level_zero/ze_api.h`, and the Triton scan kernels then build and run on the Intel GPU:

| board | plain path (XPU) | Triton scans (XPU) | CPU |
|---|---|---|---|
| `si` | 75.6 s, 11,537 rounds | 3.9 s, 70 rounds | 325 s |
| `ecc83` | 43.8 s, 11,639 rounds | 3.9 s, 232 rounds | not converged at 600 s |

Same result each time (si: 8/8, 255.2 mm, 0 vias, 0 DRC errors; ecc83: 20/20, 0 vias, 0 DRC errors).

A fourth stock-XPU bug turned up on ecc83: `torch.repeat_interleave(x, tensor_of_counts)` returns wrong rows
(it aborted in `_foot_group` with a gather out-of-bounds assert). `xpu_compat` now does that op on the CPU. The integer
form, `gather`, `sort` and `cumsum` are right. `tests/test_xpu_compat.py` checks the shim on an XPU machine.

## What the shim costs (esp32_canbus placed board, Intel GPU, Triton on)

Each patched op timed with the GPU drained before and after the call (so queued kernels are not charged to the shim),
outermost calls only. The instrumented run took 21.0 s of routing against 18.0-20.7 s normally.

| patched op | calls | own time |
|---|---|---|
| bool-mask index -> integer index | 9,273 | 3.76 s |
| `torch.unique` | 2,232 | 3.25 s |
| `repeat_interleave` (tensor counts, on the CPU) | 3,240 | 1.04 s |
| `nonzero` (direct) | 7 | 0.60 s |
| total | | 8.64 s (about 40 % of routing) |

the 3070 machine (RTX 3070 Laptop) routes the same board in 8.4 s. This attribution suggested the Intel run would take roughly
12 s without the shim; it measured 15.6 s once the runtime was fixed (last section), so the drained timing overstated
the shim's share (it was about 3-5 s, not 8.6 s). Each call costs 0.2-1.5 ms, mostly a host sync for the data-dependent result size: the
sort-based `nonzero` was benchmarked against a CPU round trip and is as fast or faster from 1 k to 8 M elements
(0.20 / 0.27 / 0.45 / 1.9 / 6.4 ms), so a different implementation will not help. The levers are fewer calls in
`_foot_group` / `dil`, or a compute runtime where the stock ops are right (done: next section).

## Compute runtime 26.40 fixes the stock ops (measured 2026-12-09)

PyTorch was already at its newest Intel build (2.15.0+xpu), so the fix was the driver. Upgrading the Linux user-mode
runtime in WSL (Windows driver unchanged at 32.0.101.9175, Arc 140V):

```
sudo apt install --only-upgrade libze-intel-gpu1 intel-opencl-icd    # 26.01.36711.4 -> 26.40.40196.15
# back: sudo apt install libze-intel-gpu1=26.01.36711.4-1~24.04~ppa1 intel-opencl-icd=26.01.36711.4-1~24.04~ppa1
```

`python -m pcbroute.router.xpu_compat` then reports `nonzero`, `bool index`, `unique` and `repeat_interleave(tensor)`
all `ok` ("shim NOT needed on this stack"), where before it reported all four WRONG. No upstream report of the bug
was found, so a driver fix is an observation, not a documented one. esp32_canbus, same placed board, router only:

| run | routing | search / costs / footprint |
|---|---|---|
| the 3070 machine, RTX 3070 Laptop (CUDA) | 8.4 s | 4.4 / 0.5 / 2.9 s |
| Intel GPU, runtime 26.01 + shim | 18.0-20.7 s | 6.9-9.5 / 2.5-2.6 / 7.6 s |
| Intel GPU, runtime 26.40, no shim | 15.6-15.8 s | 6.6-6.8 / 2.4 / 5.7 s |

All three: 873 segments, 53 vias, 3,388 relax rounds, 0 unconnected, 0 KiCad errors. The Intel GPU is now about 1.9x
slower than the RTX 3070 Laptop; the rest is the Rust core and CUDA graphs it cannot use, and per-call latency in the
costs and footprint stages (not profiled again).
