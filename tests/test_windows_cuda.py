"""The Rust core with CUDA on native Windows, without an Nvidia card.

The first tests need nothing. The others run the real wheel on a pretend Nvidia driver (tests/fake_hip/mock_hip.cpp, built by
Microsoft's cl), with the real NVRTC of a CUDA build of PyTorch. They need COPPERWAY_TEST_CUDA_PY, the python.exe of an
environment that scripts/setup_env.ps1 -TorchIndex cu132 made, and a wheel of these sources in wheels/ or the root folder.
What only a card can prove: the speed, and that the real driver takes the kernels (docs/platforms/NATIVE_WINDOWS.md)."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session  # noqa: E402
from copperway.router import core, sweep  # noqa: E402

PY = os.environ.get("COPPERWAY_TEST_CUDA_PY")
CL = "C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Auxiliary/Build/vcvars64.bat"
CL = os.environ.get("COPPERWAY_VCVARS", CL)
card = pytest.mark.skipif(sys.platform != "win32" or not PY or not Path(CL).exists(), reason="needs COPPERWAY_TEST_CUDA_PY and cl")


# ------------------------------------------------------------ finding the libraries
class Dlls:
    """Stands in for ctypes.WinDLL."""

    def __init__(self, *missing):
        self.missing, self.loaded = missing, []

    def __call__(self, name):
        if name in self.missing:
            raise OSError(name)
        self.loaded.append(Path(name).name)


def _torch_lib(tmp_path, *names):
    (tmp_path / "lib").mkdir()
    for n in names:
        (tmp_path / "lib" / n).write_bytes(b"")
    return str(tmp_path)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(core.sys, "platform", "win32")

    def use(dlls):
        monkeypatch.setattr(core.ctypes, "WinDLL", dlls, raising=False)
        return dlls
    return use


def test_nvrtc_comes_from_torch_with_its_builtins_first(windows, tmp_path):
    d = windows(Dlls())
    core._load_nvrtc(_torch_lib(tmp_path, "nvrtc64_130_0.dll", "nvrtc-builtins64_132.dll", "caffe2_nvrtc.dll", "nvJitLink_130_0.dll"))
    assert d.loaded == ["nvcuda.dll", "nvrtc-builtins64_132.dll", "nvrtc64_130_0.dll"]


def test_plain_words_without_a_driver_or_a_cuda_build(windows, tmp_path):
    windows(Dlls("nvcuda.dll"))
    with pytest.raises(RuntimeError, match="no working Nvidia driver"):
        core._load_nvrtc(str(tmp_path))
    windows(Dlls())
    with pytest.raises(RuntimeError, match="not a CUDA build"):
        core._load_nvrtc(_torch_lib(tmp_path, "torch_cpu.dll"))


def test_an_old_driver_is_named():
    assert "595 or newer" in core._hint("cuModuleLoadData: CUDA_ERROR_UNSUPPORTED_PTX_VERSION") and core._hint("cuInit: X") == ""


def test_the_core_gives_the_scans_where_triton_is_missing(monkeypatch):
    import types

    import torch
    gpu, cpu = types.SimpleNamespace(device=torch.device("cuda"), dtype=torch.float32), torch.zeros(1)
    monkeypatch.setattr(sweep, "triton", None)
    monkeypatch.setattr(core, "_CORE", None)
    assert not sweep.available(gpu) and not sweep.available(cpu)
    monkeypatch.setattr(core, "_CORE", object())
    assert sweep.available(gpu) and not sweep.available(cpu)
    monkeypatch.setenv("COPPERWAY_CORE", "0")
    assert not sweep.available(gpu)


@pytest.mark.parametrize("why,words", [("cuModuleLoadData: CUDA_ERROR_UNSUPPORTED_PTX_VERSION", ("595 or newer", "start copperway again")),
                                       (None, ("not installed", "folder wheels", "Start-copperway.cmd -Gpu"))])
def test_the_doctor_says_why_the_fast_path_is_off(monkeypatch, why, words):
    import types

    import torch

    from copperway import device
    from copperway.ui import doctor
    monkeypatch.setattr(doctor, "is_windows", lambda: True)
    monkeypatch.setattr(torch.version, "hip", None)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "get_device_name", lambda *_: "RTX 3070 Ti")
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda *_: types.SimpleNamespace(total_memory=8 << 30))
    monkeypatch.setattr(torch, "zeros", lambda *_, **k: types.SimpleNamespace(device=torch.device("cuda"), dtype=torch.float32))
    monkeypatch.setattr(device, "pick_device", lambda *_: "cpu")
    monkeypatch.setattr(sweep, "triton", None)
    monkeypatch.setattr(core, "_CORE", False)
    monkeypatch.setattr(core, "_load_nvrtc", lambda d: None)
    m = types.ModuleType("pcbroute_core")
    m.abi, m.arch = (lambda: core.ABI), (lambda: (_ for _ in ()).throw(RuntimeError(why)))
    monkeypatch.setitem(sys.modules, "pcbroute_core", m if why else None)
    level, what, fix = doctor._torch()
    assert level == doctor.WARN and "RTX 3070 Ti found" in what and "routing on the CPU" in what
    assert all(x in fix for x in words), fix


# ------------------------------------------------------------ the real wheel and the real NVRTC on a pretend driver
@pytest.fixture(scope="module")
def driver(tmp_path_factory):
    d = tmp_path_factory.mktemp("driver")
    src = (ROOT / "rust/pcbroute-core/src/kernels.cu").as_posix()
    # /MT: the environment has an older msvcp140.dll than this compiler expects
    (d / "make.bat").write_text(f'@call "{CL}" >nul\n@cd /d "{d}"\n@cl /nologo /LD /MT /O2 /EHsc /std:c++20 /fp:precise /openmp /D MOCK_CUDA '
                                f'/D KERNELS="\\"{src}\\"" /Fe:nvcuda.dll "{ROOT / "tests/fake_hip/mock_hip.cpp"}"\n')
    r = subprocess.run(["cmd.exe", "/c", str(d / "make.bat")], capture_output=True, text=True)
    assert (d / "nvcuda.dll").exists(), r.stdout + r.stderr
    return d / "nvcuda.dll"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    for w in [*(ROOT / "wheels").glob("pcbroute_core-*win_amd64.whl"), *ROOT.glob("pcbroute_core-*win_amd64.whl")]:
        d = tmp_path_factory.mktemp("site")
        zipfile.ZipFile(w).extractall(d)
        r = _py(d, None, "import pcbroute_core as p; print(p.source_hash())")
        if r.stdout.strip() == str(amd_session.source_hash()):
            return d
    pytest.skip("no Windows wheel of these sources")


def _py(site, driver, *code, **more):
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(site), str(ROOT / "tests" / "fake_hip"), str(ROOT)]),
           "COPPERWAY_CORE_SITE": str(site), **more}
    if driver:
        env["COPPERWAY_FAKE_CUDA"] = str(driver)
    env.pop("OMP_NUM_THREADS", None)
    return subprocess.run([PY, "-W", "ignore", *(["-c", *code] if len(code) == 1 else code)], env=env, capture_output=True, text=True, cwd=ROOT)


LOAD = """
import json, warnings
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    from copperway.router import core
    pc = core.load()
print(json.dumps([pc is not None, [str(x.message) for x in w if "pcbroute_core" in str(x.message)]]))
"""


def _load(site, driver, **more):
    r = _py(site, driver, LOAD, **more)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


@card
def test_it_starts_or_says_why_not(site, driver):
    assert _load(site, driver) == [True, []]
    ok, msgs = _load(site, None)
    if not Path(os.environ["SystemRoot"], "System32", "nvcuda.dll").exists():
        assert not ok and "no working Nvidia driver" in msgs[0]
    for call, words in (("cuInit", "NO_DEVICE"), ("cuDevicePrimaryCtxRetain", "OUT_OF_MEMORY"), ("cuModuleLoadData", "595 or newer"),
                        ("cuModuleGetFunction:9", "NOT_FOUND")):
        ok, msgs = _load(site, driver, MOCK_HIP_FAIL=call)
        assert not ok and len(msgs) == 1 and words in msgs[0], (call, msgs)


@card
def test_ptx_of_the_real_nvrtc(site):
    r = _py(site, None, """
import os, torch
from copperway.router import core
import ctypes, glob
for n in ("nvrtc-builtins64_*.dll", "nvrtc64_*_0.dll"):
    for f in glob.glob(os.path.join(os.path.dirname(torch.__file__), "lib", n)): ctypes.WinDLL(f)
import pcbroute_core, re
p = pcbroute_core.compile_cuda("sm_86")
print(p.count(".entry"), len(re.findall(r"\\bfma\\.|\\bmad\\.\\w+\\.f32", p)), ".target sm_86" in p)""")
    assert r.stdout.split() == ["16", "0", "True"], r.stdout + r.stderr


@card
@pytest.mark.timeout(900)
def test_every_kernel_equals_the_cpu_path(site, driver, tmp_path):
    f = tmp_path / "k.json"
    r = _py(site, driver, "scripts/amd_session.py", "--child", "core-kernels", str(f))
    k = json.loads(f.read_text())
    assert k["ok"] and len(k["kernels"]) == 14, r.stdout + r.stderr


@card
@pytest.mark.timeout(900)
def test_a_board_gets_the_same_tracks_as_on_the_cpu(site, driver, tmp_path):
    out = {}
    for dev, drv in (("cuda", driver), ("cpu", None)):
        f = tmp_path / f"{dev}.json"
        r = _py(site, drv, "scripts/amd_session.py", "--child", "route", str(f), "--device", dev, "--board", str(ROOT / "tests/fixtures/si/si.kicad_pcb"),
                "--out", str(tmp_path / dev), "--iters", "3", "--budget", "900", COPPERWAY_FAKE_DEVICE="1" if drv else "")
        out[dev] = json.loads(f.read_text())
        assert out[dev]["ok"], r.stdout + r.stderr
    assert out["cuda"]["path"] == "Rust core" and out["cuda"]["tracks"] == out["cpu"]["tracks"]
