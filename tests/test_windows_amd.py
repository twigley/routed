"""The AMD test for native Windows, without an AMD card: the checks of Test-AMD.cmd before any download, the privacy of the
results, and the HIP core of the real Windows wheel on a pretend amdhip64_7.dll (tests/fake_hip/mock_hip.cpp, built by cl).

With COPPERWAY_TEST_AMD_PY (the python.exe of an environment with AMD's torch 2.15.0+rocm10.2.0) AMD's real hipRTC compiles
the kernels, and AMD's real runtime must say that there is no device."""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import amd_session as A  # noqa: E402

PS = shutil.which("powershell.exe") if sys.platform == "win32" else None
CL = os.environ.get("COPPERWAY_VCVARS", "C:/Program Files (x86)/Microsoft Visual Studio/2022/BuildTools/VC/Auxiliary/Build/vcvars64.bat")
AMD_PY = os.environ.get("COPPERWAY_TEST_AMD_PY")
needs_ps = pytest.mark.skipif(not PS, reason="needs native Windows PowerShell")
needs_cl = pytest.mark.skipif(sys.platform != "win32" or not Path(CL).exists(), reason="needs Windows and Microsoft's cl")


# ------------------------------------------------------------ the checks before the download
def _check(tmp_path, name, driver="26.11.2", build=26200, free=100, args=("-CheckOnly",), wheel=True, cards=None):
    root = tmp_path / "t"
    if not root.exists():
        (root / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "Test-AMD.cmd", root)
        shutil.copy(ROOT / "scripts" / "windows_amd_test.ps1", root / "scripts")
        (root / "scripts" / "setup_env.ps1").write_text("throw 'the set-up was started'")
        (root / "wheels").mkdir()
    w = root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl"
    w.write_bytes(b"") if wheel else w.unlink(missing_ok=True)
    facts = root / "facts.json"
    facts.write_text(json.dumps({"Cards": cards if cards is not None else [{"Name": name, "Driver": driver}], "Build": build, "FreeGB": free}))
    env = {k: v for k, v in os.environ.items() if k.upper() != "ONEDRIVE"}
    r = subprocess.run(["cmd.exe", "/c", str(root / "Test-AMD.cmd"), "-FactsFile", str(facts), *args], capture_output=True, text=True, input="\n\n\n",
                       env=env, timeout=120)
    if "set-up was started" not in r.stdout:  # (the stand-in throws)
        assert "CategoryInfo" not in r.stdout + r.stderr, r.stdout + r.stderr  # no PowerShell stack trace
    return r.returncode, r.stdout


@needs_ps
@pytest.mark.parametrize("name,gfx", [("AMD Radeon RX 9070 XT", "gfx1201"), ("AMD Radeon RX 9060 XT", "gfx1200"), ("AMD Radeon RX 7900 XTX", "gfx1100"),
                                      ("AMD Radeon RX 7800 XT", "gfx1101"), ("AMD Radeon RX 7700S", "gfx1102"), ("AMD Radeon RX 7600", "gfx1102"),
                                      ("AMD Radeon(TM) 780M Graphics", "gfx1103"), ("AMD Radeon(TM) 890M Graphics", "gfx1150"),
                                      ("AMD Radeon(TM) 8060S Graphics", "gfx1151")])
def test_cards_on_the_list_pass(tmp_path, name, gfx):
    code, out = _check(tmp_path, name)
    assert code == 0 and f"({gfx}): AMD lists it" in out and "Nothing was downloaded" in out and "NOT on AMD's list" not in out, out


@needs_ps
@pytest.mark.parametrize("name,gfx", [("AMD Radeon RX 6900 XT", "gfx1030"), ("AMD Radeon RX 6700 XT", "gfx1031"), ("AMD Radeon RX 6800M", "gfx1031"),
                                      ("AMD Radeon RX 6600", "gfx1032")])
def test_rx_6000_is_not_on_the_list_and_stops_unless_asked(tmp_path, name, gfx):
    code, out = _check(tmp_path, name)
    assert code == 1 and f"({gfx}) is NOT on AMD's list" in out and "at your own risk" in out
    assert _check(tmp_path, name, args=("-CheckOnly", "-Risk"))[0] == 0
    code, out = _check(tmp_path, name, args=())  # Enter alone stops it
    assert code == 1 and "You stopped the test" in out and "set-up was started" not in out


@needs_ps
@pytest.mark.parametrize("kw,words", [
    (dict(driver="25.9.1"), "driver 25.9.1 is too old"), (dict(build=19045), "This is Windows 10"), (dict(free=5), "Only 5.0 GB is free"),
    (dict(cards=[]), "No AMD graphics card"), (dict(cards=[{"Name": "AMD Radeon RX 580", "Driver": "26.11.2"}]), "too old, or this test does not know it"),
    (dict(wheel=False), "is missing")])
def test_it_stops_before_the_download(tmp_path, kw, words):
    code, out = _check(tmp_path, "AMD Radeon RX 7800 XT", args=(), **kw)
    assert code == 1 and words in out and "Installing" not in out and not (tmp_path / "t" / ".work").exists(), out


@needs_ps
def test_a_card_comes_before_processor_graphics_and_the_warning_before_the_start(tmp_path):
    two = [{"Name": "AMD Radeon(TM) 780M Graphics", "Driver": "26.11.2"}, {"Name": "AMD Radeon RX 7800 XT", "Driver": ""}]
    code, out = _check(tmp_path, "", cards=two, build=22631, args=())
    assert "RX 7800 XT (gfx1101)" in out and "could not be read" in out and "older Windows 11 may work" in out
    warn, size, go = (out.index(x) for x in ("save your work", "Download: 2.0 GB", "Installing"))
    assert warn < size < go and code == 1 and "The set-up did not finish" in out  # (the stand-in set-up fails)
    log = (tmp_path / "t" / "amd-results" / "setup.txt").read_text(encoding="utf-16")
    assert "the set-up was started" in log


@needs_ps
def test_the_real_setup_names_amds_index(tmp_path):
    r = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "setup_env.ps1"), "-DryRun", "-Amd", "gfx1101"],
                       capture_output=True, text=True, env={**os.environ, "COPPERWAY_WORK": str(tmp_path / "w")}, timeout=120)
    assert r.returncode == 0 and "torch[device-gfx1101]==2.15.0+rocm10.2.0 --index-url https://stable.repo.amd.com/rocm/whl-next/" in r.stdout
    assert "GPU search core" in r.stdout and "cu132" not in r.stdout, r.stdout + r.stderr


def test_the_files_are_ascii_and_change_no_policy():
    for f in ("Test-AMD.cmd", "scripts/windows_amd_test.ps1"):
        s = (ROOT / f).read_bytes()
        assert s.isascii() and b"Set-ExecutionPolicy" not in s and b"RunAs" not in s


# ------------------------------------------------------------ privacy
@pytest.mark.parametrize("text", [r"C:\Users\Jane Doe\x\log", r"c:\users\jane doe\x\log", "C:/Users/Jane Doe/x/log", r'"C:\\Users\\Jane Doe\\x\\log"',
                                  r"C:\Users\JANEDO~1\AppData\Local\Temp", r'"C:\\Users\\JANEDO~1\\AppData"', "hello from Jane Doe", "PC: JANES-PC",
                                  "Serial Number: 123456"])
def test_windows_names_are_removed(text):
    out = A.private(text, r"C:\Users\Jane Doe", "Jane Doe", "JANES-PC")
    assert "jane" not in out.lower() and "123456" not in out, out
    assert A.private(r"C:\Users\Public\x C:\Users\Other\y", r"C:\Users\Jane Doe", "Jane Doe", "PC") == r"C:\Users\Public\x C:\Users\USER\y"


def test_a_copy_without_git_has_the_same_name_as_the_checkout(tmp_path, monkeypatch):
    here = A.files_id()
    for f in [*(ROOT / "copperway").rglob("*.py"), *(ROOT / "scripts").glob("*.py"), *(ROOT / "scripts").glob("*.ps1")]:
        dst = tmp_path / f.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes().replace(b"\r", b""))  # (GitHub gives LF line ends)
    monkeypatch.setattr(A, "ROOT", tmp_path)
    A.files_id.cache_clear()
    assert A.commit() == here and here.startswith("files-")
    (tmp_path / "scripts" / "amd_session.py").write_text("changed")
    A.files_id.cache_clear()
    assert A.commit() != here
    A.files_id.cache_clear()


def test_the_results_are_a_zip_without_the_core(tmp_path):
    res = tmp_path / "abc-cuda"
    (res / "gpu").mkdir(parents=True)
    (res / "core-site").mkdir()
    (res / "gpu" / "log.txt").write_text(f"in {Path.home()}")
    (res / "core-site" / "x.pyd").write_bytes(b"x")
    A.pack_results(res, tmp_path / "r.zip")
    z = zipfile.ZipFile(tmp_path / "r.zip")
    assert z.namelist() == ["abc-cuda/gpu/log.txt"] and z.read("abc-cuda/gpu/log.txt") == b"in ~"


def test_amd_without_triton_needs_no_triton(monkeypatch):
    import torch

    from copperway.router import sweep
    monkeypatch.setattr(torch.version, "hip", "10.2.0")
    monkeypatch.setattr(sweep, "triton", None)
    monkeypatch.setattr(sweep, "_OPTS", None)
    monkeypatch.setitem(sys.modules, "triton.runtime", None)
    assert sweep.scan_opts() == {}


# ------------------------------------------------------------ the HIP core of the Windows wheel
@pytest.fixture(scope="module")
def site(tmp_path_factory):
    for w in [*(ROOT / "wheels").glob("pcbroute_core-*win_amd64.whl"), *ROOT.glob("pcbroute_core-*win_amd64.whl")]:
        d = tmp_path_factory.mktemp("site")
        zipfile.ZipFile(w).extractall(d)
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(d)!r}); import pcbroute_core as p; print(p.source_hash())"],
                           capture_output=True, text=True)
        if r.stdout.strip() == str(A.source_hash()):
            return d
    pytest.skip("no Windows wheel of these sources")


@pytest.fixture(scope="module")
def mock(tmp_path_factory):
    d = tmp_path_factory.mktemp("mock")
    src = (ROOT / "rust/pcbroute-core/src/kernels.cu").as_posix()
    opts = f'/nologo /LD /MT /O2 /EHsc /std:c++20 /fp:precise /openmp /D KERNELS="\\"{src}\\"" "{ROOT / "tests/fake_hip/mock_hip.cpp"}"'
    (d / "make.bat").write_text(f'@call "{CL}" >nul\n@cd /d "{d}"\n@cl {opts} /Fe:amdhip64_7.dll\n@cl {opts} /D RTC_ONLY /Fe:hiprtc0717.dll\n')
    r = subprocess.run(["cmd.exe", "/c", str(d / "make.bat")], capture_output=True, text=True)
    assert (d / "amdhip64_7.dll").exists() and (d / "hiprtc0717.dll").exists(), r.stdout + r.stderr
    (d / "hiprtc-builtins0717.dll").write_bytes(b"not a library")  # (beside the real one too: it must not be taken for hipRTC)
    return d


def _env(mock, site, **more):
    env = {**os.environ, "COPPERWAY_FAKE_HIP": "1", "COPPERWAY_CORE_SITE": str(site), "COPPERWAY_HIP_CORE": "1",
           "PYTHONPATH": os.pathsep.join([str(ROOT / "tests" / "fake_hip"), str(site), str(ROOT)]), **more}
    if mock:
        env["COPPERWAY_FAKE_HIP_LIBS"] = str(mock)
    env.pop("OMP_NUM_THREADS", None)
    return env


LOAD = """
import json, warnings
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    from copperway.router import core
    pc = core.load()
print(json.dumps([pc is not None, [str(x.message) for x in w if "HIP core" in str(x.message)]]))
"""


def _load(mock, site, code=LOAD, **more):
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], env=_env(mock, site, **more), capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


@needs_cl
def test_it_takes_the_loaded_runtime_and_hiprtc_beside_it(mock, site, tmp_path):
    log = tmp_path / "log"
    assert _load(mock, site, MOCK_HIP_LOG=str(log)) == [True, []]
    text = log.read_text()
    assert "--offload-arch=gfx942" in text and "freed" not in text and "stack" not in text
    assert "loaded no amdhip64" in _load(None, site)[1][0]
    other = tmp_path / "driver"
    other.mkdir()
    shutil.copy(mock / "amdhip64_7.dll", other / "amdhip64_6.dll")  # as if the copy of the driver was loaded too
    two = f"import ctypes; ctypes.WinDLL({str(other / 'amdhip64_6.dll')!r})\n" + LOAD
    assert "2 HIP runtimes" in _load(mock, site, two)[1][0]
    shutil.copy(mock / "amdhip64_7.dll", other)
    (tmp_path / "x").mkdir()
    shutil.copy(mock / "amdhip64_7.dll", tmp_path / "x")
    assert "no usable hipRTC" in _load(tmp_path / "x", site)[1][0]


@needs_cl
@pytest.mark.parametrize("call", ["hipInit", "hipRuntimeGetVersion", "hipSetDevice", "hiprtcCreateProgram", "hiprtcCompileProgram", "hiprtcGetCode",
                                  "hipModuleLoadData", "hipModuleGetFunction:16", "hipModuleLaunchKernel:9", "hipMemcpyDtoHAsync", "hipStreamSynchronize"])
def test_each_failing_call_gives_one_warning(mock, site, call):
    ok, msgs = _load(mock, site, MOCK_HIP_FAIL=call)
    assert not ok and len(msgs) == 1 and call.split(":")[0] in msgs[0], msgs


@needs_cl
@pytest.mark.timeout(1800)
def test_every_kernel_equals_the_cpu_path(mock, site, tmp_path):
    pytest.importorskip("numba")
    f = tmp_path / "k.json"
    r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "scripts" / "amd_session.py"), "--child", "core-kernels", str(f)],
                       env=_env(mock, site), capture_output=True, text=True, cwd=ROOT)
    k = json.loads(f.read_text())
    assert k["ok"] and len(k["kernels"]) == 14, r.stdout + r.stderr


@needs_cl
@pytest.mark.timeout(1800)
def test_the_whole_session_on_a_pretend_card(mock, site, tmp_path):
    """The steps of a friend's PC, without the slow ones. The real session unpacks the wheel from the folder wheels itself."""
    pytest.importorskip("numba")
    steps = ["gpu", "versions", "ops", "route-si-3rounds-cpu-1", "core-install", "core-compile", "route-si-3rounds-hip-1", "route-si-3rounds-hip-2"]
    env = _env(mock, site, COPPERWAY_FAKE_DEVICE="routes", COPPERWAY_FAKE_NO_TRITON="1")
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "tests" / "fake_hip"), str(ROOT)])
    del env["COPPERWAY_CORE_SITE"], env["COPPERWAY_HIP_CORE"]
    r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "scripts" / "amd_session.py"), "short", "--results", str(tmp_path), "--steps", *steps],
                       env=env, capture_output=True, text=True, cwd=ROOT)
    row = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*/*/result.json")}
    assert {k: v["status"] for k, v in row.items()} == dict.fromkeys(steps, "ok"), r.stdout + r.stderr
    assert row["gpu"]["path"] == "plain relaxation (slow)" and row["route-si-3rounds-hip-1"]["path"] == "Rust core"
    text = next(tmp_path.glob("*/summary.md")).read_text(encoding="utf-8")
    assert "HIP core against the CPU, 3 rounds each: 1 of 1 boards have the same tracks" in text and "PROBLEM" not in text
    z = zipfile.ZipFile(next(tmp_path.glob("amd-*.zip")))
    home, user = str(Path.home()).lower(), Path.home().name.lower()
    for n in z.namelist():
        if not n.endswith((".kicad_pcb", ".pyd")):
            t = z.read(n).decode("utf-8", "replace").lower()
            assert home not in t and home.replace("\\", "\\\\") not in t and f"users\\{user}" not in t, n


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_without_a_card_it_stops_after_the_facts(tmp_path):
    r = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / "scripts" / "amd_session.py"), "short", "--results", str(tmp_path)],
                       env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, cwd=ROOT, timeout=400)
    assert r.returncode in (1, 3) and "no card to test" in r.stdout and "versions" in r.stdout and "route-" not in r.stdout, r.stdout + r.stderr  # (3: no card)
    assert next(tmp_path.glob("amd-*.zip"))


@pytest.mark.skipif(sys.platform != "win32" or not AMD_PY, reason="needs COPPERWAY_TEST_AMD_PY")
def test_amds_real_libraries_on_windows(site):
    code = f"""
import sys; sys.path.insert(0, {str(site)!r})
import torch, pcbroute_core as p
print(torch.version.hip)
for a in ("gfx1100", "gfx1101", "gfx1102", "gfx1103", "gfx1150", "gfx1151", "gfx1152", "gfx1200", "gfx1201", "gfx1030", "gfx1031", "gfx1032"):
    c = p.compile_hip(a); print(a, c[:4] == b"\\x7fELF" and len(c) > 40000)
if not torch.cuda.is_available():
    try: p.init_hip("gfx1100", 0)
    except RuntimeError as e: print("init", e)
"""
    r = subprocess.run([AMD_PY, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert r.stdout.count("True") == 12 and "hipErrorNoDevice" in r.stdout, r.stdout + r.stderr
