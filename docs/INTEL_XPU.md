# Intel GPU (PyTorch XPU)

The router runs on an Intel GPU through PyTorch XPU, on the pure-torch path, and gives the same result as the CPU.
Tested only on one machine: Intel Lunar Lake iGPU (Arc), WSL2 (`/dev/dxg`), torch 2.15.0+xpu, triton 3.9.0.

## Run

    python -W ignore -m pcbroute.router.route board.kicad_pcb out_dir --device xpu

`--device` now defaults to cuda, else xpu, else cpu. The "Level Zero Sysman" warning is harmless.

## What works

- Whole router on XPU, eager (no graphs): `tests/fixtures/si` routed 8/8, 0 unconnected, 0 DRC errors, 0 vias.
- Same as CPU: identical relaxation rounds (11537), length (255.2 mm), vias (0), unconnected (0), DRC.
- Speed on `si` (laptop otherwise idle, one job at a time): routing 106.9 s on XPU vs 325.1 s on CPU (3.0x).
  Whole process wall 154.9 s vs 330.2 s (2.1x): XPU spends ~48 s outside the routing timer
  (device start, kernel JIT; not investigated).
- `ecc83` (bigger): CPU hit the 600 s budget unconverged (4 conflicts left), so it is no fair comparison; not rerun on XPU after the fix.

## What was changed

| CUDA-only spot | On XPU |
|---|---|
| `torch.cuda.current_stream().cuda_stream` (grid.py relax, route.py `_costs_core`) | only used with the Rust core (`pcbroute_core`), which is NVRTC/CUDA-only; no XPU equivalent. Now gated on a CUDA tensor/device, so XPU never loads it. |
| `torch.cuda.CUDAGraph`, `graph_pool_handle`, `Stream` (grid.py relax) | torch has no SYCL-graph API here; gated on `D.is_cuda`, XPU launches round by round (eager). |
| Triton kernels (sweep.py) | `available()` now accepts xpu. Triton 3.9 has an intel backend, but compiling the launcher needs `level_zero/ze_api.h` (not installed) and an unversioned `libze_loader.so` symlink. Both missing, so the trial launch fails, one warning is printed, and the plain shifted-tensor relaxation is used (same fixed point as CPU). With the level-zero dev package installed the Triton scans would be tried; **untested**. |
| `--device` default | cuda, else xpu, else cpu. |

CUDA behaviour is unchanged (every new branch is guarded by a device check; the CUDA path was not run here).

## Torch XPU bug and the shim

On this stack `nonzero`, boolean-mask indexing, `masked_select` and `torch.unique` return too few elements
(e.g. `ones(100).nonzero()` gives 0 rows; large sizes trip a device assert and abort the process).
`sort`, `cumsum`, `count_nonzero`, `gather`, `index_add_` are correct.
`pcbroute/router/xpu_compat.py` replaces those ops (only for XPU tensors) with sort-based versions;
`Router.__init__` installs it when the device is xpu. Self-check: `python -m pcbroute.router.xpu_compat`
(compares against CPU, also prints whether the stock op is wrong on your stack). It adds a host sync per call.
Delete the module once a newer torch/driver passes the self-check.

## Known limits

- No Rust core, no Triton scans, no graphs: XPU is the slow "shifted tensor" path, only ~3x the CPU here.
- The pytest router tests that need CUDA still skip on XPU (13 skipped: they test the CUDA/Triton/core paths); no XPU test was added.
- Only one small board compared end to end; bigger boards and other Intel GPUs/drivers untested.
