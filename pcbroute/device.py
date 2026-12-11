"""Torch device selection: cuda -> xpu -> cpu (override with PCBROUTE_DEVICE, e.g. mps: opt-in). An Intel GPU without
working Triton scans loses to the CPU with numba scans (docs/platforms/CPU_SCAN.md), so then the CPU is chosen."""
from __future__ import annotations

import os
import warnings


def pick_device(prefer: str | None = None) -> str:
    import torch
    want = prefer or os.environ.get("PCBROUTE_DEVICE")
    if want:
        return want
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "Can't initialize Level Zero Sysman" is harmless on WSL2
        if torch.cuda.is_available():
            return "cuda"
        if hasattr(torch, "xpu") and torch.xpu.is_available() and _xpu_beats_cpu():
            return "xpu"
    return "cpu"


def _xpu_beats_cpu() -> bool:
    """False when the XPU would run the slow plain path (no Triton scans) while the CPU has the numba scans."""
    import torch
    from .router import cpu_scan, sweep
    return bool(sweep.available(torch.zeros(1, device="xpu")) or not cpu_scan.available(torch.zeros(1)))
