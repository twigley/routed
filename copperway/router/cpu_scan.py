"""CPU twins of the Triton scans in sweep.py, written with numba (optional: `pip install numba`, see docs/platforms/CPU_SCAN.md).
Same signatures as sweep.py's via / trace / relax / available. Off with COPPERWAY_CPU_SCAN=0; numba is imported lazily."""
from __future__ import annotations

import os
import warnings

import torch

_K = None  # the kernels module; False: numba missing / failed


def _kernels():
    global _K
    if _K is None:
        try:
            from . import _cpu_scan_kernels as k
            import numba
            _K = k
            print(f"cpu scans: numba {numba.__version__}, {numba.config.NUMBA_NUM_THREADS} threads")
        except Exception as e:  # noqa: BLE001  (ImportError, or a numba / llvmlite that cannot start)
            if not isinstance(e, ImportError):
                warnings.warn(f"numba CPU scans unavailable, using the plain relaxation: {e}")
            _K = False
    return _K


def available(D: torch.Tensor) -> bool:
    return (D.device.type == "cpu" and D.dtype == torch.float32 and os.environ.get("COPPERWAY_CPU_SCAN") != "0"
            and bool(_kernels()))


def via(D: torch.Tensor, CV: torch.Tensor) -> None:
    _K.via(D.numpy(), CV.numpy())


def trace(D: torch.Tensor, C: torch.Tensor, CV: torch.Tensor, start: torch.Tensor, maxlen: int):
    B, L, H, W = D.shape
    out = torch.empty((B, maxlen), dtype=torch.int64)
    n = torch.empty((B,), dtype=torch.int64)
    from .grid import TIE
    _K.trace(D.view(-1).numpy(), C.contiguous().view(-1).numpy(), CV.contiguous().view(-1).numpy(),
             start.contiguous().numpy(), out.numpy(), n.numpy(), H, W, maxlen, TIE, L)
    return out, n


def relax(D: torch.Tensor, C: torch.Tensor, flag: torch.Tensor, cache: dict) -> None:
    if _K.relax_round(D.numpy(), C.numpy()):
        flag[0] = 1
