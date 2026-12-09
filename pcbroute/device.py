"""Torch device selection: cuda -> xpu -> cpu (override with PCBROUTE_DEVICE, e.g. mps: opt-in, untested)."""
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
        if hasattr(torch, "xpu") and torch.xpu.is_available():
            return "xpu"
    return "cpu"
