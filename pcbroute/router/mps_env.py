"""Apple-GPU (MPS) start-up helpers; torch-free so they can run before the first `import torch` (docs/APPLE_MPS.md).

PYTORCH_ENABLE_MPS_FALLBACK=1 lets an op MPS lacks run on the CPU instead of raising. Inferred (not verified: no Mac here):
PyTorch reads it once when its MPS library loads, so it must be in the environment before `import torch`.
"""
from __future__ import annotations

import os
import platform
import sys

VAR = "PYTORCH_ENABLE_MPS_FALLBACK"


def prime(argv=None) -> bool:
    """Set the fallback variable when this run uses MPS: `--device mps` / PCBROUTE_DEVICE=mps (MPS is opt-in: unverified
    on a real Mac). Never on cuda / xpu / cpu runs. A value the user set wins."""
    argv = sys.argv if argv is None else argv
    dev = os.environ.get("PCBROUTE_DEVICE")
    for i, a in enumerate(argv):
        if a == "--device" and i + 1 < len(argv):
            dev = argv[i + 1]
        elif a.startswith("--device="):
            dev = a.split("=", 1)[1]
    want = str(dev).startswith("mps")
    if want:
        os.environ.setdefault(VAR, "1")
    return want


def default_device() -> str:
    """cuda > xpu > cpu (the router's --device default). mps is opt-in (--device mps) until a Mac run shows it is
    correct and faster than the CPU (scripts/mps_smoke.py)."""
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    return "cpu"
