"""copperway.router.core.load falls back to the torch / Triton path when the Rust core cannot start."""
import pytest

from copperway.router import core


def test_core_load_falls_back_on_a_rust_panic(monkeypatch):
    # a Rust panic (NVRTC missing, say) reaches Python as a BaseException, not an Exception: still the Triton path
    import sys
    import types

    class Panic(BaseException):
        pass

    fake = types.ModuleType("pcbroute_core")
    fake.arch = lambda: (_ for _ in ()).throw(Panic("Unable to dynamically load the nvrtc shared library"))
    monkeypatch.setitem(sys.modules, "pcbroute_core", fake)
    monkeypatch.setattr("torch.version.hip", None)  # (the ROCm build never tries the core: tests/test_amd.py)
    monkeypatch.setattr(core, "_CORE", False)
    with pytest.warns(UserWarning, match="unavailable"):
        assert core.load() is None
    monkeypatch.setattr(core, "_CORE", False)  # (the real core again for later tests)
