"""Intel GPU (XPU) on native Windows, simulated: adapter lists as Win32_VideoController gives them, the pip index choice,
the setup script (ASCII, and a real -DryRun when a Windows PowerShell is reachable), the doctor row, device order."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from copperway import platform_windows as pw
from copperway.ui import doctor

SCRIPT = Path(__file__).parents[1] / "scripts" / "setup_env.ps1"
ARC = {"Name": "Intel(R) Arc(TM) 140V GPU (16GB)", "DriverVersion": "32.0.101.9175"}
IRIS = {"Name": "Intel(R) Iris(R) Xe Graphics", "DriverVersion": "31.0.101.5186"}
RTX = {"Name": "NVIDIA GeForce RTX 4060 Laptop GPU", "DriverVersion": "32.0.15.6094"}
AMD = {"Name": "AMD Radeon(TM) 780M Graphics", "DriverVersion": "31.0.24033.1003"}
BASIC = {"Name": "Microsoft Basic Display Adapter", "DriverVersion": "10.0.26100.1"}


@pytest.mark.parametrize("adapters,smi,kind,name", [
    ([ARC], False, "xpu", ARC["Name"]),
    ([IRIS], False, "xpu", IRIS["Name"]),
    ([AMD], False, "cpu", ""),
    ([BASIC], False, "cpu", ""),
    ([], False, "cpu", ""),
    ([IRIS, RTX], True, "cuda", RTX["Name"]),          # NVIDIA wins when nvidia-smi works
    ([IRIS, RTX], False, "xpu", IRIS["Name"]),         # NVIDIA adapter but no working driver: Intel next
    ([AMD, IRIS, ARC], False, "xpu", ARC["Name"]),     # Arc preferred over other Intel adapters
])
def test_pick_gpu(adapters, smi, kind, name):
    g = pw.pick_gpu(adapters, smi)
    assert g["kind"] == kind and g["name"] == name


def test_torch_index():
    assert pw.torch_index("xpu") == ("xpu", "https://download.pytorch.org/whl/xpu")
    assert pw.torch_index("cuda", "cu126") == ("cuda", "https://download.pytorch.org/whl/cu126")
    assert pw.torch_index("cpu") == ("cpu", "https://download.pytorch.org/whl/cpu")
    assert pw.torch_index("cpu", override="xpu")[0] == "xpu"
    assert pw.torch_index("cpu", override="https://mirror.example/whl/cu130/") == ("cuda", "https://mirror.example/whl/cu130/")


def test_driver_older():
    assert pw.driver_older("32.0.101.8000") and not pw.driver_older("32.0.101.9175") and not pw.driver_older("32.0.101.10000")
    assert not pw.driver_older("")


def test_script_is_ascii_and_has_switches():
    s = SCRIPT.read_bytes()
    assert s.isascii()
    for w in (b"-Xpu", b"-NoXpu", b"-TorchIndex", b"whl/", b"xpu_compat", b"Win32_VideoController", b"torch.xpu.is_available"):
        assert w in s


def _ps(*args):
    exe = shutil.which("powershell.exe")
    if not exe or (sys.platform != "win32" and not shutil.which("wslpath")):
        pytest.skip("no Windows PowerShell reachable (not Windows and not WSL)")
    path = str(SCRIPT) if sys.platform == "win32" else subprocess.run(
        ["wslpath", "-w", str(SCRIPT)], capture_output=True, text=True).stdout.strip()
    r = subprocess.run([exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path, "-DryRun", *args],
                       capture_output=True, text=True, timeout=120)
    return r.stdout.replace("\r", "")


@pytest.mark.parametrize("adapters,extra,needle", [
    ([ARC], [], "Intel XPU wheels (https://download.pytorch.org/whl/xpu)"),
    ([AMD], [], "CPU wheels (https://download.pytorch.org/whl/cpu"),
    ([IRIS, RTX], [], "CUDA wheels (https://download.pytorch.org/whl/cu132)"),
    ([ARC], ["-NoXpu"], "-NoXpu given"),
    ([AMD], ["-Xpu"], "forced by -Xpu"),
    ([ARC], ["-TorchIndex", "cpu"], "CPU wheels (https://download.pytorch.org/whl/cpu"),
])
def test_script_dry_run_decisions(adapters, extra, needle):
    out = _ps("-AdaptersJson", json.dumps(adapters), *extra)
    assert needle in out, out


def test_script_flags_old_driver():
    out = _ps("-AdaptersJson", json.dumps([{"Name": "Intel(R) Arc(TM) Graphics", "DriverVersion": "32.0.101.6000"}]))
    assert "older than 32.0.101.9175" in out, out


@pytest.fixture
def win(monkeypatch):
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "1")


def _fake_torch(monkeypatch, dev):
    import sys
    import types
    t = types.ModuleType("torch")
    t.__version__ = "2.15.0+xpu"
    t.cuda = types.SimpleNamespace(is_available=lambda: False, get_device_name=lambda i: "x")
    t.xpu = types.SimpleNamespace(is_available=lambda: dev == "xpu", get_device_name=lambda i: "Intel(R) Arc(TM) 140V GPU (16GB)")
    monkeypatch.setitem(sys.modules, "torch", t)
    monkeypatch.setattr("copperway.device.pick_device", lambda prefer=None: dev)  # fake torch cannot run the Triton probe


def test_doctor_torch_row_windows_xpu_has_no_level_zero_warning(win, monkeypatch):
    _fake_torch(monkeypatch, "xpu")
    level, what, fix = doctor._torch()
    assert level == "ok" and "xpu: Intel(R) Arc" in what and "slow path" not in what
    assert "apt" not in fix and "level_zero" not in fix.lower() and "MSVC" in fix


def test_doctor_torch_row_windows_cpu(win, monkeypatch):
    _fake_torch(monkeypatch, "cpu")
    real = doctor.importlib.util.find_spec
    monkeypatch.setattr(doctor.importlib.util, "find_spec", lambda n: None if n == "numba" else real(n))
    level, what, fix = doctor._torch()
    assert level == "warn" and "numba" in fix and "-Gpu" in fix and "32.0.101.9175" in fix
    monkeypatch.setattr(doctor.importlib.util, "find_spec", lambda n: object() if n == "numba" else real(n))
    level, what, fix = doctor._torch()
    assert level == "ok" and "normal choice on Windows" in what


def test_pick_device_order_cuda_before_xpu(monkeypatch):
    import sys
    import types
    from copperway import device
    monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)
    t = types.ModuleType("torch")
    t.cuda = types.SimpleNamespace(is_available=lambda: True)
    t.xpu = types.SimpleNamespace(is_available=lambda: True)
    monkeypatch.setitem(sys.modules, "torch", t)
    monkeypatch.setattr(device, "_xpu_beats_cpu", lambda: True)  # fake torch: no real XPU to probe
    monkeypatch.setattr(device, "_cuda_beats_cpu", lambda: True)
    assert device.pick_device() == "cuda"
    t.cuda = types.SimpleNamespace(is_available=lambda: False)
    assert device.pick_device() == "xpu"
    t.xpu = types.SimpleNamespace(is_available=lambda: False)
    assert device.pick_device() == "cpu"


def test_xpu_compat_import_and_needed_independent_of_platform(win, monkeypatch):
    pytest.importorskip("torch")
    from copperway.router import xpu_compat
    monkeypatch.setenv("COPPERWAY_XPU_SHIM", "0")
    xpu_compat._NEEDED.clear()
    assert xpu_compat.needed() is False  # a forced answer: no probe, nothing OS specific
    xpu_compat.install()  # no-op when not needed


def test_doctor_xpu_present_but_cpu_numba_chosen_is_ok(win, monkeypatch):
    _fake_torch(monkeypatch, "xpu")
    monkeypatch.setattr("copperway.device.pick_device", lambda prefer=None: "cpu")
    level, what, fix = doctor._torch()
    assert level == "ok" and "CPU with numba" in what and "Triton" in fix
