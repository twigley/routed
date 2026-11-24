"""Torch device selection: xpu -> cuda -> mps -> cpu (override with PCBROUTE_DEVICE)."""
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
        if hasattr(torch, "xpu") and torch.xpu.is_available():
            return "xpu"
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"
