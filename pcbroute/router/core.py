"""The compiled core (rust/pcbroute-core: the search kernels launched from Rust), when it is installed.

`load()` returns the `pcbroute_core` module, or None when it is not installed or has no GPU to build for; callers
keep the Triton path then. Build: `cd rust/pcbroute-core && maturin build --release`, pip install the wheel.
"""
from __future__ import annotations

import ctypes
import glob
import os
import warnings

_CORE = False  # not tried yet
ABI = 2  # lib.rs abi()


def load():
    global _CORE
    if _CORE is False:
        _CORE = None
        try:
            import torch
            if getattr(torch.version, "hip", None):  # AMD: the core is CUDA only, the Triton path takes over
                return None
            # the core finds NVRTC as libnvrtc.so.13: load torch's copy first so that lookup resolves to it
            for lib in glob.glob(os.path.join(os.path.dirname(torch.__file__), "..", "nvidia", "cu*", "lib", "libnvrtc.so.*")):
                if lib.rsplit(".so.", 1)[1].isdigit():
                    ctypes.CDLL(lib, mode=ctypes.RTLD_GLOBAL)
            import pcbroute_core
            if getattr(pcbroute_core, "abi", lambda: 1)() != ABI:
                raise RuntimeError("an older build: rebuild it from rust/pcbroute-core")
            pcbroute_core.arch()  # builds the kernels for this GPU, or raises
            _CORE = pcbroute_core
        except ImportError:
            pass
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as e:  # noqa: BLE001  (no GPU, no NVRTC: the Triton path; a Rust panic is a BaseException)
            warnings.warn(f"pcbroute_core unavailable: {e}")
    return _CORE
