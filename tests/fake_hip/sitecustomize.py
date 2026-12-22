"""A pretend AMD machine for tests: put this folder on PYTHONPATH and torch looks like the ROCm build with one MI300X.

The device "cuda" is the CPU in disguise, and the Triton kernels are their numba twins. This finds typing errors in
the code that runs only on AMD. It proves nothing about a real AMD GPU.

PCBROUTE_FAKE_HIP_LIBS names a folder with the pretend libamdhip64 and libhiprtc (mock_hip.cpp). They are loaded as PyTorch
would load the real ones, so the real Rust core runs on them with PCBROUTE_HIP_CORE=1."""
import ctypes
import os
import sys
import types

if os.environ.get("PCBROUTE_FAKE_HIP") == "1" and "pip" not in sys.argv[0]:
    if sys.platform == "win32":  # as tests/conftest.py: before numpy and torch load (OMP: Error #15)
        os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")
    import torch
    from torch.overrides import TorchFunctionMode

    torch.version.hip, torch.version.cuda = "10.2.0-fake", None

    def _cpu(x):
        if isinstance(x, str) and x.startswith("cuda"):
            return "cpu"
        if isinstance(x, torch.device) and x.type == "cuda":
            return torch.device("cpu")
        return x

    LIBS = os.environ.get("PCBROUTE_FAKE_HIP_LIBS")
    IS_CUDA = torch.Tensor.is_cuda.__get__

    class _CudaIsCpu(TorchFunctionMode):
        def __torch_function__(self, func, types_, args=(), kwargs=None):
            if LIBS and func == IS_CUDA:
                return True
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
    c.get_device_name = lambda *_: "AMD Instinct MI300X (pretend)"
    c.get_device_properties = lambda *_: types.SimpleNamespace(gcnArchName="gfx942:sramecc+:xnack-", total_memory=192 << 30, name="MI300X")
    c.mem_get_info = lambda *_: (190 << 30, 192 << 30)
    c.synchronize = lambda *_: None
    c.max_memory_allocated = c.max_memory_reserved = lambda *_: 0
    c.CUDAGraph = _Graph
    c.graph_pool_handle = lambda: 0

    c.init = lambda: None
    c.current_stream = lambda *_: types.SimpleNamespace(cuda_stream=0x57)
    if LIBS:
        ctypes.CDLL(os.path.join(LIBS, "libamdhip64.so.7"))

    from pcbroute.router import cpu_scan, sweep
    if cpu_scan.available(torch.zeros(1)):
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
        sweep._OPTS = {"num_warps": 2}
        sweep.available = lambda D: D.dtype == torch.float32
        sweep.via, sweep.trace = cpu_scan.via, cpu_scan.trace
