# AMD (ROCm / HIP) plan for the GPU router

Status: plan, untested, 2026-12-09. This is an audit only.

- Nobody here has an AMD GPU. **Nothing in this plan ran on AMD.** The patch in section 5 is not applied.
- Line numbers are those of the audit. They can have moved.
- On AMD the router runs on the CPU today, unless the ROCm torch wheel makes the GPU visible as `cuda`. This is not
  verified.
- Statements about ROCm behavior come from documents and general knowledge. We mark them "unverified" where it matters.

Premise: the ROCm build of PyTorch reports itself as `torch.cuda` and the device `"cuda"` (`torch.version.hip` is set,
`torch.version.cuda` is None). So most Python code does not change. The real gaps are the Rust core and the numerics
and speed of Triton.

## 1. Findings table

The table lists `pcbroute/router/` at the time of the audit.

| Where | What | On ROCm |
|---|---|---|
| route.py:1479, pcbroute/device.py:17 | `torch.cuda.is_available()` default device | Works unchanged (True on ROCm). |
| sweep.py:175 | `D.is_cuda` gate before Triton | Works unchanged (`is_cuda` is True for HIP tensors). |
| sweep.py:24-27, 33-153 | `import triton`, 4 `@triton.jit` kernels | Needs a ROCm Triton (PyTorch ROCm wheels ship `pytorch-triton-rocm`/triton). Likely compiles; see section 2. Unverified. |
| sweep.py:16-19 | sets `CC` to env gcc; Triton builds a C launcher | Same on HIP (the AMD driver also builds a launcher with a C compiler; hipcc is not needed for it). Unverified. |
| sweep.py:20 | `TRITON_DEFAULT_FP_FUSION=0` (no FMA) | Env var is Triton-generic, but whether the AMD backend honours it is unverified. Matters for bit-exact parity (below). |
| sweep.py:182-190 `available()` | trial launch, falls back to plain relaxation on any exception | Good: a Triton failure on AMD degrades to the slow torch path instead of crashing. |
| grid.py:40, 421-433 | `torch.cuda.graph_pool_handle`, `CUDAGraph`, `capture_begin(pool=)`, `capture_end`, side `torch.cuda.Stream` | PyTorch maps these to hipGraph on ROCm. API is the same; works unchanged in principle. Wrapped in `try/except -> graph = None`, so a capture failure falls back to per-round launches. Risk: a failed capture can leave the stream in capture mode (unverified). Safe switch: `GRAPHS = False`. |
| grid.py:398, route.py:517 | `torch.cuda.current_stream().cuda_stream` passed to Rust core | On ROCm this is a `hipStream_t`. Only used on the Rust-core path, which cannot load on AMD (next rows). |
| core.py:22-26 | globs `site-packages/nvidia/cu*/lib/libnvrtc.so.*` and dlopens | Harmless on ROCm: no `nvidia/` dir, glob empty. |
| core.py:27-28 | `import pcbroute_core; pcbroute_core.arch()` | `ImportError` if the wheel is not installed (silent). If the CUDA wheel is installed on a no-NVIDIA box, `cuInit` / dlopen of libcuda fails; core.py catches `BaseException` and warns, returns None. So it degrades to Triton. |
| route.py:430 | `pc = _core.load()` for non-cpu devices | Returns None on AMD; `_costs_core` (route.py:492) not used; Python `_costs` path is used. |
| rust/pcbroute-core/src/lib.rs:9-10, 32-60 | cudarc `driver` + `nvrtc`, `cuInit`, `cuDevicePrimaryCtxRetain`, `sm_XY` arch, PTX via NVRTC, `cuLaunchKernel` | **No equivalent as written.** Needs a HIP port (section 3). |
| rust/.../kernels.cu | CUDA C: `__syncthreads_or`, `atomicMax/And`, 32x33 shared tile, block (32, 8) | Source is nearly HIP-compatible (`hipcc`/HIPRTC accept these; `__syncthreads_or` exists in HIP). Block (32,8)=256 threads is fine on wave64. Needs a check of any warp-size-32 assumption (none seen in grep: no `__shfl`/`__ballot`). |
| tests/test_core.py:8-15, 57 | skipped unless core loads | Skipped on AMD automatically (core is None). |
| tests/test_router.py:11 | `cuda` param when `torch.cuda.is_available()` | Will run on ROCm: this is the best existing test to run on AMD. |
| pcbroute/bench/gpu_kernels.py:18-66 | `torch.cuda.*`, cupy-cuda | torch part fine; `cupy` (cuda12x wheel) path will not work (cupy has a separate ROCm build). Benchmark only. |
| pcbroute/bench/pod_run.sh:27, scripts/setup_env.sh:45-48 | `nvidia-smi`, `pip install torch cupy-cuda12x` | Need `rocm-smi`/`rocminfo` and the ROCm wheel index. Tooling only. |
| docker/pod/Dockerfile | CUDA 13.2 base | Needs a ROCm base (e.g. `rocm/pytorch`). |
| rust/pcbroute-core/Cargo.toml | `cudarc` with `cuda-13000` | CUDA-only dependency. |

No other `torch.cuda`, `cuda_stream`, `.cu` or Triton uses exist in `pcbroute/router/` (we searched route.py, grid.py,
sweep.py, core.py and escape.py).

## 2. Triton on AMD for the sweep.py kernels

Triton has an AMD (ROCm/HIP) backend. It is upstream in triton-lang and ships in the PyTorch ROCm wheels. The release
notes mention gfx90a, gfx942, gfx950 and RDNA3/4 work. Search results gave no page with limits for each feature. So
the following text is our analysis of sweep.py. It is not a verified compatibility claim.

The kernels use only basic features:

- `tl.program_id`, `tl.arange`, masked `tl.load` and `tl.store`, `tl.where`, `tl.minimum` and `tl.maximum`
- `tl.max(axis=0)` reduction, `tl.atomic_max` on int32, `tl.static_range`, constexpr arguments
- a runtime `for` loop and a `while` loop with loop-carried scalars (`_trace`), and `int64` offsets

The kernels use no `tl.dot`, no TMA, no inline PTX and no shared-memory tricks. These features are in the core set of
the AMD backend. We expect the kernels to compile.

Specific points:

- **Wavefront size.** CDNA (MI100, MI200, MI300) is wave64. RDNA (Radeon RX 7000 and 9000) is wave32. Triton picks the
  size of the target.
  - The kernels use `BLOCK=128` lanes with the default `num_warps=4`. Triton on AMD counts "warps" as wavefronts. So
    4 x 64 = 256 threads work on 128 elements on CDNA. The extra lanes are masked. The result is correct, but it
    wastes threads.
  - No kernel depends on the warp width for correctness (no shuffles, no ballot). `tl.max` over `chg` is a block
    reduction.
  - Tuning: try `num_warps=2` on CDNA. Unverified.
- **Bit-exactness.** The code promises the same fixed point as the plain relaxation ("exact float32", FMA off). On AMD,
  LLVM can contract `prev + w*sqrt2` into an FMA unless fusion is off. Whether the AMD backend honors
  `TRITON_DEFAULT_FP_FUSION=0` is unverified. Symptom: GPU and CPU results differ in tie-breaks of the last bit. So
  the routes differ slightly. They are not wrong. The smoke script compares unconnected nets and DRC errors, not bits.
- **`atomic_max` on a global int32 flag** from every program: supported (hardware atomics) on RDNA and CDNA.
- **Compile cache and first launch.** Triton on HIP compiles to AMDGCN through LLVM. The first launch is slower. The
  cache logic is the same.
- **CUDA graphs are hipGraph.** On CUDA, graph capture works for Triton launches. On HIP, the capture of Triton
  launches is unverified. Rounds 0 to 2 run without capture, so the kernels are compiled before the capture starts.
  If the capture raises an error, the existing code falls back. Otherwise set `GRAPHS = False`. This costs only launch
  overhead.
- The `D.dtype != float32` check is fine.

## 3. Native code (Rust core)

What exists: `rust/pcbroute-core/` has `Cargo.toml`, `src/lib.rs` (263 lines) and `src/kernels.cu` (314 lines). It is a
PyO3 abi3 cdylib built with maturin. There is no `setup.py`. `pyproject.toml` has no GPU extras (only
`dev = ["pytest"]`). You build and install the crate separately (see the docstring of core.py).

The core is **CUDA-only**:

- cudarc with the `driver` and `nvrtc` features and `cuda-13000`
- driver API calls: `cuInit`, `cuDevicePrimaryCtxRetain`, `cuModuleLoadData`, `cuLaunchKernel`, `cuStreamSynchronize`
- an NVRTC compile to PTX for `sm_XY` with `fmad=false`

What a HIP build needs (the cheapest option first):

1. **Do nothing** (recommended first step). `core.load()` returns None on AMD, and the router uses the Triton path.
   This costs the speed that the Rust core gives.
2. **A HIP backend of the same crate.** cudarc has no HIP backend. These are the options:
   - (a) Bind the HIP runtime and driver directly: `hipInit`, `hipDeviceGet`, `hipModuleLoadData`,
     `hipModuleGetFunction`, `hipModuleLaunchKernel` and `hipStreamSynchronize`. Load `libamdhip64.so` at run time.
     This is a small hand-written FFI, about 1:1 with the calls above.
   - (b) Compile `kernels.cu` at run time with **HIPRTC** (`hiprtcCreateProgram`, `--offload-arch=gfxNNN`,
     `-ffp-contract=off` to match fmad off) to a code object, in place of NVRTC to PTX.
   - (c) Add a Cargo feature `hip` against `cuda` that selects the backend. Read the device architecture from
     `hipDeviceProp` `gcnArchName` in place of the compute capability.
3. **Source.** `kernels.cu` needs a guard for `#include <hip/hip_runtime.h>`, or hipify. `__syncthreads_or`, atomics
   and shared memory exist in HIP. Check for a hard-coded 32. The transpose tile is 32x33 in shared memory. It is
   fine on wave64, because it is not warp-synchronous.
4. **Python side.** The NVRTC preload in core.py is for NVIDIA only. Skip it when `torch.version.hip` is set. The
   stream handle from `torch.cuda.current_stream().cuda_stream` is already a `hipStream_t` on ROCm.
5. **Primary context.** HIP has `hipDevicePrimaryCtxRetain`. Recent HIP versions deprecate it, and modules can load
   without an explicit context. Verify this.

Effort estimate: 2 to 4 days with hardware. You cannot validate the work without the hardware. Do not start before the
Triton path works on AMD.

## 4. What a user installs

This section comes from AMD documents fetched on 2026-12-09. Check the current pages, because the versions change fast.

- The AMD system-requirements page lists these GPUs as officially supported:
  - Instinct MI355X and MI350X (gfx950), MI325X, MI300X and MI300A (gfx942), MI250X, MI250 and MI210 (gfx90a), MI100
    (gfx908)
  - Radeon PRO AI PRO R9700 (gfx1201), W7900 and W7800 (gfx1100), W7700 and V710 (gfx1101), W6800 (gfx1030, limited)
  - Radeon RX 9070 XT, 9070 and GRE (gfx1201), the RX 9060 family (gfx1200), RX 7900 XTX, XT and GRE (gfx1100), RX 7800
    XT, 7700 XT and 7700 (gfx1101)
  - The page named ROCm 7.14.0 as the production release.
- Linux is the primary path. Native Windows has a separate, newer path. We did not evaluate it.
- **PyTorch wheel.** Run `pip install torch --index-url https://download.pytorch.org/whl/rocm7.2`. The stable index
  names follow `rocmX.Y`. The AMD page showed the nightly index `.../whl/nightly/rocm7.2`. Use the newest `rocm` tag
  that pytorch.org "Get Started" lists. The validated combination was Python 3.12 on Ubuntu 24.04. For Docker, use
  `rocm/pytorch:latest`.
- Add your user to the `render` and `video` groups. Containers need `--device=/dev/kfd --device=/dev/dri`.
- **Unsupported consumer cards** (RDNA2, for example RX 6700, and RDNA3 integrated GPUs) sometimes work with
  `HSA_OVERRIDE_GFX_VERSION=10.3.0` (RDNA2, gfx1030) or `11.0.0` (RDNA3, gfx1100). This is unofficial. It can crash or
  give wrong results. Triton can also reject the target architecture. To check your card, run
  `rocminfo | grep gfx`. `HIP_VISIBLE_DEVICES` selects the GPU.
- **WSL2.** The AMD WSL page (ROCm 7.2.1 and Adrenalin 26.2.2) says that Ryzen Strix and Strix Halo are newly supported
  through the ROCDXG layer (`librocdxg`). The page we could read names no discrete Radeon list. Treat ROCm on WSL2 as
  limited or preview. The development machine here is WSL2 with NVIDIA, which is not related. Prefer native Linux.

## 5. Minimal code changes (not applied)

The Intel XPU port also changes `pcbroute/router/*.py` (grid.py, core.py and route.py device handling). Coordinate the
two changes.

1. `pcbroute/router/core.py`, `load()`: after `import torch`, at the top of the `try`, add
   `if getattr(torch.version, "hip", None): return None`. This skips the NVRTC preload and any import of the CUDA
   wheel. The fallback is then explicit and silent, not a warning.
2. `pcbroute/router/grid.py` (about line 40): set `GRAPHS = not getattr(torch.version, "hip", None)`. Keep it so until
   `amd_smoke.py` proves hipGraph capture of Triton launches. Then set it to True. A `PCBROUTE_GRAPHS` environment
   override is a useful knob.
3. `pcbroute/router/sweep.py`: you can pick `num_warps` per backend (`2` if `torch.version.hip` and the device is
   wave64) after a measurement. The code is correct without this change.
4. Tooling: `scripts/setup_env.sh` and `pcbroute/bench/pod_run.sh` need GPU detection with `rocm-smi`. Skip
   `cupy-cuda12x` on HIP.
5. Optional, later: a `hip` feature of the Rust core (section 3).

`pcbroute/device.py` already returns "cuda" on ROCm. It needs no change. Its order is now cuda, then xpu (only when
xpu beats the CPU), then cpu.

## 6. Test plan (10 minutes, for someone with an AMD card)

1. Install the ROCm torch wheel in a venv. Run `pip install -e .` in the project. Triton is bundled, so do not
   install the CUDA Triton. `kicad-cli` must be on the PATH for the DRC comparison.
2. Run `python scripts/amd_smoke.py`. The default board is `tests/fixtures/ecc83/ecc83-pp.kicad_pcb`, with a budget
   of 120 s for each device. The script does these steps:
   - It prints the torch and HIP versions, the device and the gfx architecture.
   - It checks a matmul against the CPU.
   - It launches the Triton scan on a 4x4 grid (expected result: 3*sqrt2 = 4.2426).
   - It reports whether the Rust core loaded (expected: not loaded).
   - It routes the board on cuda and on cpu and compares unconnected nets and DRC errors.

   Exit code 0 means that all checks pass.
3. If the Triton check fails, change nothing else. The router prints a warning and uses the plain relaxation (slow but
   correct). Report the text of the warning.
4. If routing crashes or hangs, run again with `GRAPHS = False` in grid.py. The suspect is the hipGraph capture.
5. Run `pytest tests/test_router.py -k cuda`. The cuda parameter runs on ROCm.
6. Send back the full smoke output, the output of `rocminfo | grep gfx` and the output of
   `pip list | grep -Ei "torch|triton"`.

## 7. Risks

- Nothing is tested on AMD. Any row marked unverified can be wrong.
- The quality of the Triton AMD backend depends on the GPU. It is best on CDNA gfx90a and gfx942. RDNA is newer and
  less tested. Unofficial gfx overrides can compile wrongly without an error.
- FMA contraction can make GPU results differ from CPU and NVIDIA results in tie-breaks of the last bit. This changes
  routes. It does not make them wrong. The equivalence tests between the Rust core and Triton do not apply.
- The hipGraph capture of Triton launches can fail or leave the stream in a bad state. The `try/except` may not
  recover it.
- Without the Rust core, AMD runs the slower Triton path with a Python round loop. We expect it to be much slower than
  CUDA with the Rust core.
- Wave64 and wave32 tuning is untested. `num_warps=4` is probably not optimal on CDNA.
- ROCm support on WSL2 is narrow. We did not evaluate native Windows.
- A second GPU backend in Rust (HIP) doubles the native test matrix. We have no CI hardware for it.
