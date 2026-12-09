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
    """Set the fallback variable when this run may use MPS: `--device mps` / PCBROUTE_DEVICE=mps, or no device named on an
    Apple-silicon Mac (the default may then be mps). Never on cuda / xpu / cpu runs. A value the user set wins."""
    argv = sys.argv if argv is None else argv
    dev = os.environ.get("PCBROUTE_DEVICE")
    for i, a in enumerate(argv):
        if a == "--device" and i + 1 < len(argv):
            dev = argv[i + 1]
        elif a.startswith("--device="):
            dev = a.split("=", 1)[1]
    if dev is None:
        want = sys.platform == "darwin" and platform.machine() == "arm64"
    else:
        want = str(dev).startswith("mps")
    if want:
        os.environ.setdefault(VAR, "1")
    return want


def default_device() -> str:
    """cuda > xpu > mps > cpu (the router's --device default)."""
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    mps = getattr(torch.backends, "mps", None)
    return "mps" if mps is not None and mps.is_available() else "cpu"
