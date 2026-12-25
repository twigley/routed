"""Torch device selection: cuda -> xpu -> cpu (override with COPPERWAY_DEVICE, e.g. mps: opt-in). An Intel GPU without
working Triton scans loses to the CPU with numba scans (docs/platforms/CPU_SCAN.md), so then the CPU is chosen. So does an
Nvidia GPU without the Rust core and without working Triton scans (native Windows has no Triton; Linux and WSL2 lack it
when no C compiler is there): the GPU would run the plain path."""
from __future__ import annotations

import os
import sys
import warnings
from pathlib import Path


def is_hip() -> bool:
    """True on the ROCm build of PyTorch. It calls an AMD GPU "cuda" too, so code that means Nvidia must ask this."""
    import torch
    return bool(getattr(getattr(torch, "version", None), "hip", None))


def graphs_default() -> bool:
    """Whether a search replays its rounds as a CUDA graph. Off on AMD: the capture is untested there. COPPERWAY_GRAPHS=1
    or 0 sets it by hand (docs/platforms/AMD_ROCM_PLAN.md)."""
    want = os.environ.get("COPPERWAY_GRAPHS", "")
    return want != "0" if want else not is_hip()


def gpu_info() -> dict:
    """The GPU behind the device "cuda": {vendor, name, arch, runtime, memory_gb, path}. path: the search code in use."""
    import torch
    from .router import core, sweep
    p = torch.cuda.get_device_properties(0)
    hip = is_hip()
    path = ("Rust core" if os.environ.get("COPPERWAY_CORE", "1") != "0" and core.load() is not None else
            "Triton scans" if sweep.available(torch.zeros(1, device="cuda")) else "plain relaxation (slow)")
    return {"vendor": "AMD" if hip else "NVIDIA", "name": torch.cuda.get_device_name(0),
            "arch": getattr(p, "gcnArchName", None) if hip else None,
            "runtime": f"ROCm {torch.version.hip}" if hip else f"CUDA {torch.version.cuda}",
            "memory_gb": round(p.total_memory / 2**30, 1), "path": path}


def core_note(dev: str | None = None) -> str | None:
    """Plain words for the user when an Nvidia card runs without the compiled search core, else None. The words say which path runs
    instead (gpu_info()["path"]). Triton scans: about 1.4 times slower than the core on an RTX 3070 (docs/history/M10_REPORT.md:
    hackrf 94.8 s against 66.7 s). The plain path is slow beyond use: 60 to 140 times slower than the core on one RTX 3070 Ti
    (docs/platforms/NATIVE_WINDOWS.md), and slower than the CPU with numba.
    COPPERWAY_CORE=0 asks for that on purpose: no note then."""
    import torch
    if (dev is not None and not str(dev).startswith("cuda")) or not torch.cuda.is_available() or is_hip():
        return None
    if os.environ.get("COPPERWAY_CORE", "1") == "0":
        return None
    from .router import core
    if core.load() is not None:
        return None
    zip_ = "Use the ZIP file of a copperway release (it has the folder wheels), then " + (
        "run Start-copperway.cmd -Gpu." if sys.platform == "win32" else "run scripts/setup_env.sh again.")
    why = core.WHY or "not installed"
    if gpu_info()["path"] == "Triton scans":
        return f"The compiled search core is missing ({why}). The Triton scans run instead, about 1.4 times slower on an RTX 3070. {zip_}"
    cc = "" if sys.platform == "win32" else " Or install a C compiler (Ubuntu: sudo apt install gcc), so that Triton starts."
    return (f"The compiled search core is missing ({why}) and Triton does not start, so the Nvidia card runs the plain path. "
            f"The run takes much longer, longer than on the CPU. {zip_}{cc}")


def amd_cards(root: str = "/sys/class/kfd/kfd/topology/nodes") -> list[str]:
    """The AMD GPUs that the Linux kernel driver reports ("gfx942" ...), also when PyTorch cannot use them."""
    out = []
    for f in sorted(Path(root).glob("*/properties")):
        try:
            v = next((int(x.split()[1]) for x in f.read_text().splitlines() if x.startswith("gfx_target_version ")), 0)
        except (OSError, ValueError, IndexError):
            continue
        if v:  # (0: a CPU node)
            out.append(f"gfx{v // 10000}{v // 100 % 100}{v % 100:x}")
    return out


def pick_device(prefer: str | None = None) -> str:
    import torch
    want = prefer or os.environ.get("COPPERWAY_DEVICE")
    if want:
        return want
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "Can't initialize Level Zero Sysman" is harmless on WSL2
        if torch.cuda.is_available() and _cuda_beats_cpu():
            return "cuda"
        if hasattr(torch, "xpu") and torch.xpu.is_available() and _xpu_beats_cpu():
            return "xpu"
    return "cpu"


def _cuda_beats_cpu() -> bool:
    """False when the GPU (Nvidia or AMD) would run the plain path, one cell in each round: no Rust core, and no Triton scans (no
    Triton on Windows, no C compiler on Linux or WSL2), while the CPU has the numba scans. The core is asked first: it costs
    nothing more, because the router loads it anyway, and it saves the trial launch of Triton."""
    import torch
    from .router import core, cpu_scan, sweep
    if not is_hip() and os.environ.get("COPPERWAY_CORE", "1") != "0" and core.load() is not None:
        return True
    return bool(sweep.available(torch.zeros(1, device="cuda")) or not cpu_scan.available(torch.zeros(1)))


def _xpu_beats_cpu() -> bool:
    """False when the XPU would run the slow plain path (no Triton scans) while the CPU has the numba scans."""
    import torch
    from .router import cpu_scan, sweep
    return bool(sweep.available(torch.zeros(1, device="xpu")) or not cpu_scan.available(torch.zeros(1)))
