# Intel GPU (PyTorch XPU)

Status: current, 2026-12-09. The router runs on an Intel GPU through PyTorch XPU and gives the same result as on the
CPU. This page covers the first port (eager path, no Triton), a shim for wrong XPU operations, and the newer Triton
scans.

Tested on one machine only: Intel Lunar Lake integrated GPU (Arc 140V), WSL2 (`/dev/dxg`), torch 2.15.0+xpu,
triton 3.9.0.

## Summary

- For the best speed, install `libze-dev` (Ubuntu: `sudo apt install libze-dev`). Then the Triton scan kernels build.
- Use Intel compute runtime 26.40 or newer. Older runtimes return wrong results for four torch operations.
  The router then needs a shim (see [the shim](#torch-xpu-bug-and-the-shim)).

## Run

Normal use: `pcbroute auto board.kicad_sch --frame board.kicad_pcb --router gpu -o out` (see the
[README](../../README.md)). The router chooses the device itself.

To run the router alone on a placed board:

    python -W ignore -m pcbroute.router.route board.kicad_pcb out_dir --device xpu

The `--device` option defaults to cuda, else xpu, else cpu. The router takes xpu only if its Triton scans work or the
CPU has no numba scans (`device.pick_device`). `PCBROUTE_DEVICE` overrides the choice. `pcbroute check-env` shows what
torch sees.
Stock torch prints `UserWarning: Can't initialize Level Zero Sysman` when it starts on Intel. The warning is
harmless. `-W ignore` hides it.

## Results of the first port (eager path)

- The whole router runs on XPU without graphs. The board `tests/fixtures/si` routes 8/8 nets, with 0 unconnected,
  0 design rule check (DRC) errors and 0 vias.
- The result equals the CPU result: 11,537 relaxation rounds, length 255.2 mm, 0 vias, 0 unconnected, same DRC.
- Speed on `si` (laptop otherwise idle, one job at a time): routing takes 106.9 s on XPU and 325.1 s on CPU (3.0x).
  The first measurement showed about 48 s outside the routing timer. A repeat did not (81 s wall for 75.6 s of
  routing).
- Start-up is short: import torch 1.0 s, GPU init 0.2 s, first kernels 0.1 to 0.2 s, Router set-up about 1.4 s,
  Triton trial launch 0.7 s.
- The time is in routing. Each round does one cell over shifted tensors, with about 20 small operations. A round is
  launch-bound on small windows (0.36 ms at 1x2x100x100). It is memory-bound on large windows (22 ms at 8x2x700x1000,
  3x the CPU). The `si` grid is 751x1109 cells, so its rounds are the large kind.
- On `ecc83` (a bigger board) the CPU reached the 600 s budget without converging (4 conflicts left). The CPU
  result is not a fair comparison. See [Triton scans on XPU](#triton-scans-on-xpu).

## What the port changed

| CUDA-only spot | On XPU |
|---|---|
| `torch.cuda.current_stream().cuda_stream` (grid.py relax, route.py `_costs_core`) | Used only with the Rust core (`pcbroute_core`), which supports NVRTC and CUDA only. The code now checks for a CUDA tensor or device, so XPU never loads the core. |
| `torch.cuda.CUDAGraph`, `graph_pool_handle`, `Stream` (grid.py relax) | The code checks `D.is_cuda`. XPU launches round by round (eager). torch 2.15+xpu has `torch.xpu.XPUGraph` (not tried). It would help only the launch-bound small windows. |
| Triton kernels (sweep.py) | `available()` now accepts xpu. Triton 3.9 has an Intel backend. Its launcher needs `level_zero/ze_api.h` and an unversioned `libze_loader.so` symlink. Without them (no `libze-dev`) the trial launch fails, the router prints one warning, and it uses the plain shifted-tensor relaxation (same fixed point as the CPU). With `libze-dev` the Triton scans run (see [Triton scans on XPU](#triton-scans-on-xpu)). |
| `--device` default | cuda, else xpu, else cpu (later changed: xpu only when it beats the CPU, see above). |

CUDA behavior is unchanged. Every new branch checks the device. The CUDA path was not run during this work.

## Torch XPU bug and the shim

On the tested stack (compute runtime 26.01) four torch operations return wrong results:

- `nonzero`, boolean-mask indexing, `masked_select` and `torch.unique` return too few elements. Example:
  `ones(100).nonzero()` gives 0 rows. Large sizes trip a device assert and abort the process.
- `torch.repeat_interleave(x, tensor_of_counts)` returns wrong rows. On `ecc83` it aborted in `_foot_group` with a
  gather out-of-bounds assert.
- These operations are correct: `sort`, `cumsum`, `count_nonzero`, `gather`, `index_add_`, and the integer form of
  `repeat_interleave`.

`pcbroute/router/xpu_compat.py` replaces the wrong operations (for XPU tensors only) with sort-based versions.
`repeat_interleave` runs on the CPU. `Router.__init__` installs the shim only when a 0.9 s probe finds a wrong
stock operation. `PCBROUTE_XPU_SHIM=1` or `0` forces the shim on or off.

To check your stack, run `python -m pcbroute.router.xpu_compat`. It compares each stock operation with the CPU and says
whether the shim is still needed. `tests/test_xpu_compat.py` checks the shim on an XPU machine. The shim adds a host
sync to each call. Compute runtime 26.40 fixes all four operations (see
[Compute runtime 26.40](#compute-runtime-2640-fixes-the-stock-operations)).

## Native Windows (no WSL)

Researched 2026-12-09, not yet run.

- PyTorch publishes the same build for Windows. `pip install torch --index-url https://download.pytorch.org/whl/xpu`
  gives `torch 2.15.0+xpu` (cp312 win_amd64). It also pulls `triton-xpu 3.9.0`.
- The runtime libraries come as pip dependencies. You need only the Intel graphics driver. Version 32.0.101.9175 or
  newer is the validated one.
- `scripts\setup_env.ps1` picks this build when Windows lists an Intel GPU and no NVIDIA driver works.
  `scripts\xpu_smoke.py` checks it.
- The Triton scans on Windows need MSVC Build Tools and the Level Zero SDK. This setup is manual. It is the Windows
  equivalent of `libze-dev`. Without it the plain path runs.
- It is unknown whether the Windows driver has the four stock-operation bugs of Linux runtime 26.01. The shim probes
  for them.

Details and sources: [Native Windows](NATIVE_WINDOWS.md), section "Intel GPU (XPU) on native Windows".

## Known limits

- There is no Rust core and there are no graphs on XPU. Without `libze-dev` (no Triton scans) XPU uses the slow
  shifted-tensor path. It is only about 3x the CPU on `si`. With `libze-dev` see the next section.
- The pytest router tests that need CUDA still skip on XPU (13 skipped). They test the CUDA, Triton and core paths.
  No XPU test is added.
- Only one small board was compared end to end. Bigger boards, other Intel GPUs and other drivers are untested.

## Triton scans on XPU

Measured after installing `libze-dev`. On Ubuntu 24.04 with the Intel graphics PPA, `sudo apt install libze-dev`
also moved `libze1` from 1.26.2 to 1.34.0. It supplies the missing `level_zero/ze_api.h`. The Triton scan kernels then
build and run on the Intel GPU.

| board | plain path (XPU) | Triton scans (XPU) | CPU |
|---|---|---|---|
| `si` | 75.6 s, 11,537 rounds | 3.9 s, 70 rounds | 325 s |
| `ecc83` | 43.8 s, 11,639 rounds | 3.9 s, 232 rounds | not converged at 600 s |

The result is the same in each run. `si`: 8/8 nets, 255.2 mm, 0 vias, 0 DRC errors. `ecc83`: 20/20 nets, 0 vias,
0 DRC errors.

## What the shim costs

Test: board `esp32_canbus` (placed), Intel GPU, Triton on. Each patched operation was timed with the GPU drained
before and after the call, so queued kernels are not charged to the shim. Only the outermost calls count. The
instrumented run took 21.0 s of routing. A normal run takes 18.0 to 20.7 s.

| patched operation | calls | own time |
|---|---|---|
| bool-mask index to integer index | 9,273 | 3.76 s |
| `torch.unique` | 2,232 | 3.25 s |
| `repeat_interleave` (tensor counts, on the CPU) | 3,240 | 1.04 s |
| `nonzero` (direct) | 7 | 0.60 s |
| total | | 8.64 s (about 40 % of routing) |

The RTX 3070 Laptop GPU (the 3070 machine) routes the same board in 8.4 s.

This attribution suggested that the Intel run would take about 12 s without the shim. It took 15.6 s after the
runtime fix (next section). So the drained timing overstated the shim: the real cost was about 3 to 5 s, not 8.6 s.

Each call costs 0.2 to 1.5 ms, mostly a host sync for the data-dependent result size. The sort-based `nonzero` is as
fast as a CPU round trip or faster from 1 k to 8 M elements (0.20, 0.27, 0.45, 1.9 and 6.4 ms). A different
implementation does not help. The ways to cut the cost are fewer calls in `_foot_group` and `dil`, or a compute
runtime where the stock operations are right.

## Compute runtime 26.40 fixes the stock operations

Measured 2026-12-09. PyTorch was already at its newest Intel build (2.15.0+xpu), so the fix was the driver. The Linux
user-mode runtime in WSL was upgraded. The Windows driver stayed at 32.0.101.9175 (Arc 140V).

```
sudo apt install --only-upgrade libze-intel-gpu1 intel-opencl-icd    # 26.01.36711.4 -> 26.40.40196.15
# back: sudo apt install libze-intel-gpu1=26.01.36711.4-1~24.04~ppa1 intel-opencl-icd=26.01.36711.4-1~24.04~ppa1
```

After the upgrade, `python -m pcbroute.router.xpu_compat` reports `ok` for `nonzero`, `bool index`, `unique` and
`repeat_interleave(tensor)` ("shim NOT needed on this stack"). Before the upgrade it reported all four as WRONG.
We found no upstream report of the bug, so the driver fix is our observation, not a documented one.

Test: board `esp32_canbus`, same placed board, router only.

| run | routing | search / costs / footprint |
|---|---|---|
| the 3070 machine, RTX 3070 Laptop (CUDA) | 8.4 s | 4.4 / 0.5 / 2.9 s |
| Intel GPU, runtime 26.01 + shim | 18.0 to 20.7 s | 6.9 to 9.5 / 2.5 to 2.6 / 7.6 s |
| Intel GPU, runtime 26.40, no shim | 15.6 to 15.8 s | 6.6 to 6.8 / 2.4 / 5.7 s |

All three runs give 873 segments, 53 vias, 3,388 relax rounds, 0 unconnected and 0 KiCad errors.

The Intel GPU is now about 1.9x slower than the RTX 3070 Laptop. The Intel GPU cannot use the Rust core and the
CUDA graphs. The per-call latency in the costs and footprint stages also adds time. We did not profile this again.
