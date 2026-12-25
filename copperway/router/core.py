"""The compiled core (rust/pcbroute-core: the search kernels launched from Rust), when it is installed.

`load()` returns the `pcbroute_core` module, or None when it is not installed or has no GPU to build for; callers
keep the Triton path then. Build: `cd rust/pcbroute-core && maturin build --release`, pip install the wheel. On native
Windows there is no Triton, so the core is the only fast path on an Nvidia GPU (sweep.available).

One wheel holds the CUDA and the HIP (AMD) back end. The HIP one was not faster than Triton on the one card tested, so it is off:
COPPERWAY_HIP_CORE=1 turns it on (docs/platforms/AMD_ROCM_PLAN.md). COPPERWAY_CORE=0 turns the core off on any GPU.
"""
from __future__ import annotations

import ctypes
import glob
import os
import sys
import warnings

_CORE = False  # not tried yet
WHY = ""  # after load() gave None on a CUDA build: the reason in words, for the doctor
ABI = 2  # lib.rs abi()


def load():
    global _CORE, WHY
    if _CORE is False:
        _CORE = None
        try:
            import torch
            if getattr(torch.version, "hip", None):
                _CORE = _load_hip(torch) if os.environ.get("COPPERWAY_HIP_CORE") == "1" else None
                return _CORE
            _load_nvrtc(os.path.dirname(torch.__file__))
            import pcbroute_core
            if getattr(pcbroute_core, "abi", lambda: 1)() != ABI:
                raise RuntimeError("an older build: rebuild it from rust/pcbroute-core")
            pcbroute_core.arch()  # builds the kernels for this GPU, or raises
            _CORE = pcbroute_core
        except ImportError:
            WHY = "the package pcbroute_core is not installed"
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as e:  # noqa: BLE001  (no GPU, no NVRTC: the Triton path; a Rust panic is a BaseException)
            WHY = f"{e}{_hint(str(e))}"
            warnings.warn(f"pcbroute_core unavailable: {WHY}")
    return _CORE


def _load_nvrtc(torch_dir: str) -> None:
    """Load torch's copy of NVRTC (Nvidia's run-time compiler), so that the core's lookup by name finds that one."""
    if sys.platform == "win32":
        try:
            ctypes.WinDLL("nvcuda.dll")  # the Nvidia driver puts it into System32
        except OSError:
            raise RuntimeError("nvcuda.dll was not found, so this PC has no working Nvidia driver") from None
        libs = [sorted(glob.glob(os.path.join(torch_dir, "lib", n))) for n in ("nvrtc-builtins64_*.dll", "nvrtc64_*_0.dll")]
        if not libs[1]:  # (nvrtc64_130_0.dll for every CUDA 13)
            raise RuntimeError("this PyTorch has no nvrtc64_*_0.dll in torch/lib: it is not a CUDA build")
        for lib in libs[0] + libs[1]:  # the built-ins first: NVRTC loads them by name
            ctypes.WinDLL(lib)
        return
    for lib in glob.glob(os.path.join(torch_dir, "..", "nvidia", "cu*", "lib", "libnvrtc.so.*")):  # the core asks for .so.13
        if lib.rsplit(".so.", 1)[1].isdigit():
            ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)


def _hint(error: str) -> str:
    """What a user can do about an error of the driver."""
    if "UNSUPPORTED_PTX" in error:  # the PTX of CUDA 13.2 needs the driver branch of CUDA 13.2
        return ". The Nvidia driver is too old for this PyTorch: install driver 595 or newer"
    if "nvcuda" in error:
        return ". Install the driver from nvidia.com"
    return ""


def _load_hip(torch):
    """The core on AMD, after a small search with a known answer; on any failure one warning, and None (Triton)."""
    try:
        import pcbroute_core as pc
        if getattr(pc, "abi", lambda: 1)() != ABI or not hasattr(pc, "init_hip"):
            raise RuntimeError("an older build: rebuild it from rust/pcbroute-core")
        torch.cuda.init()
        dev = torch.cuda.current_device()
        pc.init_hip(torch.cuda.get_device_properties(dev).gcnArchName, dev)
        _self_test(torch, pc)
        return pc
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:  # noqa: BLE001  (a Rust panic is a BaseException)
        other = "a slower path runs" if sys.platform == "win32" else "the Triton scans run"  # (no Triton on Windows)
        warnings.warn(f"the HIP core does not start, so {other} instead: {type(e).__name__}: {e}")
        return None


def _self_test(torch, pc) -> None:
    """Search an empty 2-layer window from one corner: the far corner of the other layer costs one via and the path."""
    B, L, H, W = 1, 2, 40, 150
    kw = dict(device="cuda")
    D, C = torch.full((B, L, H, W), float("inf"), **kw), torch.ones((B, L, H, W), **kw)
    D[0, 0, 0, 0] = 0.0
    Ct, Dt, cv = torch.empty_like(C), torch.empty_like(D), torch.full((B, H, W), 2.0, **kw)
    tgt, prev = torch.zeros((B, 1), dtype=torch.int64, **kw), torch.full((B,), float("nan"), **kw)
    state = torch.zeros(5, dtype=torch.int32, **kw)
    rounds = pc.relax(D.data_ptr(), C.data_ptr(), Ct.data_ptr(), Dt.data_ptr(), cv.data_ptr(), tgt.data_ptr(), prev.data_ptr(),
                      state.data_ptr(), B, L, H, W, 0, 50, torch.cuda.current_stream().cuda_stream)
    got, want = D[0, 1, H - 1, W - 1].item(), 2 + (H - 1) * 2 ** 0.5 + (W - H)
    if not abs(got - want) < 1e-2 or not 2 <= rounds < 50:
        raise RuntimeError(f"wrong result in the self-test: {got} after {rounds} rounds, expected {want:.3f}")
