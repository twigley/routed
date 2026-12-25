"""A pretend AMD machine for tests: put this folder on PYTHONPATH and torch looks like the ROCm build with one MI300X.

The device "cuda" is the CPU in disguise, and the Triton kernels are their numba twins. This finds typing errors in
the code that runs only on AMD. It proves nothing about a real AMD GPU.

COPPERWAY_FAKE_HIP_LIBS names a folder with the pretend libamdhip64 and libhiprtc (mock_hip.cpp). They are loaded as PyTorch
would load the real ones, so the real Rust core runs on them with COPPERWAY_HIP_CORE=1.

COPPERWAY_FAKE_CARD=gfx1031 makes the card a Radeon RX 6700 XT.

COPPERWAY_FAKE_CUDA names a pretend Nvidia driver (nvcuda.dll or libcuda.so.1 from mock_hip.cpp). Then torch looks like a CUDA
build with one RTX 3070 Ti, and the core compiles with torch's real NVRTC. With COPPERWAY_FAKE_DEVICE=1 each tensor says
that it is on "cuda", so the router takes its GPU code: for whole boards, not for comparisons with the CPU. "routes" does
that only in the board runs of amd_session.py and gpu_test.py."""
import ctypes
import os
import sys
import types

DRIVER = os.environ.get("COPPERWAY_FAKE_CUDA")
if (DRIVER or os.environ.get("COPPERWAY_FAKE_HIP") == "1") and "pip" not in sys.argv[0]:
    if sys.platform == "win32":  # as tests/conftest.py: before numpy and torch load (OMP: Error #15)
        os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")
    import torch
    from torch.overrides import TorchFunctionMode

    torch.version.hip, torch.version.cuda = (None, "13.2") if DRIVER else ("10.2.0-fake", None)

    def _cpu(x):
        if isinstance(x, str) and x.startswith("cuda"):
            return "cpu"
        if isinstance(x, torch.device) and x.type == "cuda":
            return torch.device("cpu")
        return x

    LIBS = os.environ.get("COPPERWAY_FAKE_HIP_LIBS")
    IS_CUDA, DEVICE = torch.Tensor.is_cuda.__get__, torch.Tensor.device.__get__
    SPOOF = os.environ.get("COPPERWAY_FAKE_DEVICE") == "1" or \
        os.environ.get("COPPERWAY_FAKE_DEVICE") == "routes" and "route" in sys.orig_argv and "cpu" not in sys.orig_argv
    ON_GPU = torch.device("cuda", 0)

    class _CudaIsCpu(TorchFunctionMode):
        def __torch_function__(self, func, types_, args=(), kwargs=None):
            if (LIBS or DRIVER) and func == IS_CUDA:
                return True
            if SPOOF and func == DEVICE:
                return ON_GPU
            return func(*map(_cpu, args), **{k: _cpu(v) for k, v in (kwargs or {}).items()})

    _CudaIsCpu().__enter__()

    class _Graph:  # records nothing: a replay does one round's work only if the caller gave it one
        def capture_begin(self, pool=None):
            raise RuntimeError("the pretend GPU has no graphs")

        def capture_end(self):
            pass

        def replay(self):
            pass

    c = torch.cuda
    c.is_available, c.device_count, c.current_device = (lambda: True), (lambda: 1), (lambda: 0)
    NAME, ARCH, GB = ("NVIDIA GeForce RTX 3070 Ti Laptop GPU (pretend)", None, 8) if DRIVER else \
        ("AMD Instinct MI300X (pretend)", "gfx942:sramecc+:xnack-", 192)
    if os.environ.get("COPPERWAY_FAKE_CARD") == "gfx1031":
        NAME, ARCH, GB = "AMD Radeon RX 6700 XT (pretend)", "gfx1031", 12
    c.get_device_name = lambda *_: NAME
    c.get_device_properties = lambda *_: types.SimpleNamespace(gcnArchName=ARCH, total_memory=GB << 30, name=NAME)
    c.mem_get_info = lambda *_: (190 << 30, 192 << 30)
    c.set_per_process_memory_fraction = lambda *_: None  # (route.leave_gpu_room)
    c.synchronize = lambda *_: None
    c.max_memory_allocated = c.max_memory_reserved = lambda *_: 0
    c.CUDAGraph = _Graph
    os.environ.setdefault("COPPERWAY_GRAPHS", "0")
    c.graph_pool_handle = lambda: 0

    c.init = lambda: None
    c.current_stream = lambda *_: types.SimpleNamespace(cuda_stream=0x57)
    if LIBS:
        ctypes.CDLL(os.path.join(LIBS, "amdhip64_7.dll" if sys.platform == "win32" else "libamdhip64.so.7"))
    if DRIVER:  # (found by its name after this, as the real one is)
        ctypes.CDLL(DRIVER, mode=ctypes.RTLD_GLOBAL)

    from copperway.router import cpu_scan, sweep
    if os.environ.get("COPPERWAY_FAKE_NO_TRITON") == "1":  # as on Windows
        sweep.triton = None
    elif not DRIVER and cpu_scan.available(torch.zeros(1)):
        class _Kernel:
            def __init__(self, fn):
                self.fn = fn

            def __getitem__(self, grid):
                return self.fn

        def _vertical(D, W, flag, h, w, nl, dy, dx, BLOCK, num_warps):
            assert BLOCK == 128 and num_warps in (2, 4)  # (4: only the count of lost flags in amd_session.py)
            if cpu_scan._K.scan(D.numpy().reshape(-1, 1, h, w), W.numpy().reshape(-1, 1, h, w), dy, dx):
                flag[0] = 1

        sweep.triton = sweep.triton or types.SimpleNamespace(cdiv=lambda a, b: -(-a // b))
        sweep._scan_vertical = _Kernel(_vertical)
        sweep._OPTS = {"num_warps": 4 if ARCH == "gfx1031" else 2}
        sweep.available = lambda D: D.dtype == torch.float32
        sweep.via, sweep.trace = cpu_scan.via, cpu_scan.trace
