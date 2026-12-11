# AMD (ROCm / HIP) plan for the GPU router

Status: plan, untested, 2026-12-09. Audit only. Nobody here has an AMD GPU; **nothing below has been run on AMD**; the
patch in section 5 is not applied. Line numbers are those of the audit and may have moved. For users: on AMD the router
would run on the CPU today unless the ROCm torch wheel makes it visible as `cuda`, which is unverified. Statements about ROCm
behaviour come from docs and general knowledge and are marked "unverified" where they matter.

Premise: PyTorch's ROCm build reports itself as `torch.cuda` / device `"cuda"` (`torch.version.hip` is set,
`torch.version.cuda` is None). So most Python-level code is unchanged. The real gaps are the Rust core and Triton
numerics/performance.

## 1. Findings table (pcbroute/router/ at the time of audit)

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

No other `torch.cuda`, `cuda_stream`, `.cu` or triton uses in pcbroute/router/ (route.py, grid.py, sweep.py, core.py,
escape.py were grepped).

## 2. Triton on AMD for the sweep.py kernels

Triton has an AMD (ROCm/HIP) backend, upstream in triton-lang and shipped in PyTorch ROCm wheels. Release notes
mention gfx90a/gfx942/gfx950 and RDNA3/4 work. Search results did not give a per-feature limits page, so the
following is analysis of sweep.py, not a verified compatibility claim.

Kernel features used: `tl.program_id`, `tl.arange`, masked `tl.load`/`tl.store`, `tl.where`, `tl.minimum/maximum`,
`tl.max(axis=0)` reduction, `tl.atomic_max` on int32, `tl.static_range`, constexpr args, a runtime `for` and a
`while` loop with loop-carried scalars (`_trace`), `int64` offsets. All basic; no `tl.dot`, no TMA, no
inline PTX, no shared-memory tricks. These are in the AMD backend's supported core set. Expected to compile.

Specific points:
- **Wavefront size.** CDNA (MI100/200/300) is wave64; RDNA (Radeon RX 7000/9000) is wave32 (Triton picks the
  target's size). Kernels use `BLOCK=128` lanes with default `num_warps=4`; Triton on AMD counts "warps" as
  wavefronts, so 4 x 64 = 256 threads for 128 elements on CDNA (replicated/masked lanes, correct but wasteful). Nothing in
  the kernels depends on warp width for correctness (no shuffles, no ballot); `tl.max` over `chg` is a block
  reduction. Tuning: try `num_warps=2` on CDNA. Unverified.
- **Bit-exactness.** The code promises the same fixed point as the plain relaxation ("exact float32", FMA off).
  On AMD, LLVM may contract `prev + w*sqrt2` into an FMA unless fusion is disabled. Whether
  `TRITON_DEFAULT_FP_FUSION=0` is honoured there is unverified. Symptom: GPU vs CPU results differ in last-bit
  ties, so routes differ slightly (not wrong). The smoke script compares unconnected/DRC, not bits.
- **atomic_max on a global int32 flag** from every program: supported (hardware atomics); on RDNA/CDNA fine.
- **Compile cache/first launch**: Triton on HIP compiles to AMDGCN via LLVM; first launch slower. Same cache logic.
- **CUDA graphs = hipGraph.** Triton kernel launches are capturable on CUDA; on HIP, capture of Triton launches
  is unverified. Rounds 0-2 run uncaptured, so kernels are already compiled before capture (good). If capture raises,
  existing code falls back. Otherwise set `GRAPHS = False` (costs launch overhead only).
- `D.dtype != float32` gate: fine.

## 3. Native code (Rust core)

Found: `rust/pcbroute-core/` (Cargo.toml, src/lib.rs 263 lines, src/kernels.cu 314 lines), PyO3 abi3 cdylib built
with maturin. No setup.py; pyproject.toml has no GPU extras (only `dev = ["pytest"]`); the crate is built and installed separately (core.py docstring).
It is **CUDA-only**: cudarc `driver` + `nvrtc` features with `cuda-13000`, driver API calls (`cuInit`,
`cuDevicePrimaryCtxRetain`, `cuModuleLoadData`, `cuLaunchKernel`, `cuStreamSynchronize`), NVRTC compile to PTX for `sm_XY`
with `fmad=false`.

What a HIP build needs (options, cheapest first):
1. **Do nothing** (recommended first step): `core.load()` returns None on AMD, the Triton path is used. This costs the speed the Rust core gives.
2. **HIP backend of the same crate.** cudarc has no HIP backend. Options: (a) bind HIP runtime/driver directly (`hipInit`,
   `hipDeviceGet`, `hipModuleLoadData`, `hipModuleGetFunction`, `hipModuleLaunchKernel`, `hipStreamSynchronize`) via
   `libamdhip64.so` loaded at runtime (a small hand-written FFI, ~1:1 with the calls above); (b) compile `kernels.cu` at
   runtime with **HIPRTC** (`hiprtcCreateProgram`, `--offload-arch=gfxNNN`, `-ffp-contract=off` to match fmad off) to a
   code object, instead of NVRTC to PTX; (c) a Cargo feature `hip` vs `cuda` selecting the backend, device attribute via
   `hipDeviceProp` `gcnArchName` instead of compute capability.
3. Source: kernels.cu needs `#include <hip/hip_runtime.h>` guard or hipify; `__syncthreads_or`, atomics, shared memory are
   available in HIP. Check any hard-coded 32 (the transpose tile is 32x33 shared, fine on wave64 as it is not warp-synchronous).
4. Python side: core.py's NVRTC preload is NVIDIA-only; skip when `torch.version.hip`. The stream handle from
   `torch.cuda.current_stream().cuda_stream` is already a `hipStream_t` on ROCm.
5. Primary context: HIP has `hipDevicePrimaryCtxRetain` (deprecated in recent HIP; modules can be loaded without
   explicit contexts) - verify.

Effort estimate: 2-4 days with hardware, impossible to validate without it. Do not start before the Triton path is proven on AMD.

## 4. What a user installs

(From AMD docs fetched 2026-12-09; check current pages, versions move fast.)
- AMD's system-requirements page lists as officially supported: Instinct MI355X/MI350X (gfx950), MI325X/MI300X/MI300A (gfx942),
  MI250X/MI250/MI210 (gfx90a), MI100 (gfx908); Radeon PRO AI PRO R9700 (gfx1201), W7900/W7800 (gfx1100), W7700/V710 (gfx1101),
  W6800 (gfx1030, limited); Radeon RX 9070 XT/9070/GRE (gfx1201), RX 9060 family (gfx1200), RX 7900 XTX/XT/GRE (gfx1100),
  RX 7800 XT/7700 XT/7700 (gfx1101). The page named ROCm 7.14.0 as production release.
- Linux only is the primary path. Native Windows has a separate, newer path (not evaluated here).
- **PyTorch wheel**: `pip install torch --index-url https://download.pytorch.org/whl/rocm7.2` (stable index naming `rocmX.Y`; AMD's page showed the nightly
  `.../whl/nightly/rocm7.2`). Pick the newest `rocm` tag listed on pytorch.org "Get Started". Python 3.12 on Ubuntu 24.04 was the validated image combo.
  Docker: `rocm/pytorch:latest`.
- User must be in the `render` and `video` groups; `--device=/dev/kfd --device=/dev/dri` for containers.
- **Unsupported consumer cards** (RDNA2 e.g. RX 6700, RDNA3 iGPUs): sometimes work with `HSA_OVERRIDE_GFX_VERSION=10.3.0` (RDNA2,
  gfx1030) or `11.0.0` (RDNA3, gfx1100). Unofficial, may crash or give wrong results. Triton may additionally reject the target arch. Check yours with `rocminfo | grep gfx`.
  `HIP_VISIBLE_DEVICES` selects the GPU.
- **WSL2**: AMD's WSL page (ROCm 7.2.1 + Adrenalin 26.2.2) says Ryzen Strix/Strix Halo SKUs are newly supported through the ROCDXG
  (`librocdxg`) layer; it names no discrete Radeon list on the page we could read. Treat WSL2 ROCm as limited/preview; the dev
  box here is WSL2 (NVIDIA), unrelated. Prefer native Linux.

## 5. Minimal code changes (patch description, NOT applied)

Coordinate with the Intel XPU port that owns pcbroute/router/*.py: both touch grid.py/core.py/route.py device handling.

1. `pcbroute/router/core.py` `load()`: add at top of the try, after `import torch`:
   `if getattr(torch.version, "hip", None): return None` (skip NVRTC preload and any CUDA-wheel import attempt; makes the
   fallback explicit and silent instead of a warning).
2. `pcbroute/router/grid.py` (~line 40): `GRAPHS = not getattr(torch.version, "hip", None)` until hipGraph capture of
   Triton launches is proven with `amd_smoke.py`; then flip to True. (A `PCBROUTE_GRAPHS` env override is a handy knob.)
3. `pcbroute/router/sweep.py`: optionally pick `num_warps` per backend (`2` if `torch.version.hip` and device wave64) after measurement. No change needed for correctness.
4. Tooling: `scripts/setup_env.sh` and `pcbroute/bench/pod_run.sh` GPU detection (`rocm-smi`), skip `cupy-cuda12x` on HIP.
5. Optional later: Rust core `hip` feature (section 3).

Note `pcbroute/device.py` ("xpu -> cuda -> mps -> cpu") already returns "cuda" on ROCm, no change.

## 6. Test plan (10 minutes, someone with an AMD card)

1. Install the ROCm torch wheel in a venv, `pip install -e .` the project (+ `triton` is bundled; do not install the CUDA Triton).
   KiCad `kicad-cli` on PATH is needed for the DRC comparison.
2. `python scripts/amd_smoke.py` (default board tests/fixtures/ecc83/ecc83-pp.kicad_pcb, 120 s budget per device). It prints
   torch/HIP versions, device and gfx arch, checks a matmul against the CPU, launches the Triton scan on a 4x4 grid (expects 3*sqrt2 =
   4.2426), reports whether the Rust core loaded (expected: not), routes the board on cuda and cpu and compares
   unconnected and DRC errors. Exit 0 = all pass.
3. If the Triton check fails: set nothing else; the router will warn and use the plain relaxation (slow but correct) - report the warning text.
4. If routing crashes or hangs: rerun with `GRAPHS = False` in grid.py (suspect hipGraph capture).
5. Then `pytest tests/test_router.py -k cuda` (the cuda param runs on ROCm).
6. Send back: the full smoke output, `rocminfo | grep gfx`, `pip list | grep -Ei "torch|triton"`.

## 7. Risks

- Everything is untested on AMD; this plan can be wrong in any row marked unverified.
- Triton AMD backend quality varies by GPU (best on CDNA gfx90a/gfx942; RDNA newer/less tested); unofficial gfx overrides may mis-compile silently.
- FMA contraction could make GPU results differ from CPU/NVIDIA in last-bit ties (route differences, not correctness). Also the Rust core vs Triton equivalence tests do not apply.
- hipGraph capture of Triton launches may fail or leave the stream in a bad state; the try/except may not recover it.
- Performance: without the Rust core, AMD runs the slower Triton path (with a Python round loop); expected to be much slower than the CUDA+Rust path.
- Wave64 vs wave32 tuning is untested; `num_warps=4` is probably suboptimal on CDNA.
- WSL2 ROCm support is narrow; Windows native not evaluated.
- Maintenance: a second GPU backend in Rust (HIP) doubles the native test matrix with no CI hardware.
