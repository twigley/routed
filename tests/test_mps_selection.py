"""Apple-GPU (MPS) selection and guards, with torch's availability monkeypatched (no Mac needed)."""
import pytest
import torch

from copperway.router import mps_env, sweep


def _avail(monkeypatch, cuda=False, xpu=False, mps=False):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: cuda)
    monkeypatch.setattr(torch, "xpu", type("X", (), {"is_available": staticmethod(lambda: xpu)}), raising=False)
    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: mps)


@pytest.mark.parametrize("flags,want", [(dict(cuda=1, xpu=1, mps=1), "cuda"), (dict(xpu=1, mps=1), "xpu"),
                                        (dict(mps=1), "cpu"), (dict(), "cpu")])
def test_default_device_order(monkeypatch, flags, want):
    _avail(monkeypatch, **flags)
    monkeypatch.setattr("copperway.device._cuda_beats_cpu", lambda: True)
    monkeypatch.setattr("copperway.device._xpu_beats_cpu", lambda: True)  # the faked XPU cannot run the Triton probe
    assert mps_env.default_device() == want


def test_fallback_env_only_for_mps(monkeypatch):
    monkeypatch.setenv(mps_env.VAR, "x")  # (so the variable is removed again after the test)
    for argv, env, darwin, want in [(["--device", "mps"], None, False, True), (["--device=mps"], None, False, True),
                                    ([], "mps", False, True), (["--device", "cuda"], None, True, False),
                                    (["--device", "cpu"], None, True, False), (["--device", "xpu"], None, False, False),
                                    ([], None, False, False), ([], None, True, False)]:
        monkeypatch.delenv(mps_env.VAR, raising=False)
        monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)
        if env:
            monkeypatch.setenv("COPPERWAY_DEVICE", env)
        monkeypatch.setattr(mps_env.sys, "platform", "darwin" if darwin else "linux")
        monkeypatch.setattr(mps_env.platform, "machine", lambda: "arm64")
        assert mps_env.prime(argv) is want
        assert (mps_env.VAR in mps_env.os.environ) is want, argv


def test_user_value_wins(monkeypatch):
    monkeypatch.setattr(mps_env.sys, "platform", "linux")
    monkeypatch.setenv(mps_env.VAR, "0")
    mps_env.prime(["--device", "mps"])
    assert mps_env.os.environ[mps_env.VAR] == "0"


def test_mps_takes_the_plain_path():
    # no Triton scans (so no CUDA graphs: they sit inside the scan branch) and no Rust core (needs D.is_cuda)
    t = type("T", (), {"device": type("D", (), {"type": "mps"})(), "dtype": torch.float32})()
    assert sweep.available(t) is False
