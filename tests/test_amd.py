"""AMD (ROCm) support without an AMD GPU: detection with a pretend torch.version.hip, the unchanged Nvidia path, the set-up
scripts, and the Triton kernels compiled (not run) for AMD. What only hardware can prove: docs/platforms/AMD_ROCM_PLAN.md."""
import json
import os
import re
import shutil
import subprocess
import sys
import types
import warnings
from pathlib import Path

import pytest
import torch

from copperway import check_env, device
from copperway.router import core, sweep
from copperway.ui import doctor

ROOT = Path(__file__).resolve().parents[1]
REAL_HIP = bool(torch.version.hip)
no_amd = pytest.mark.skipif(REAL_HIP, reason="pretends another GPU than the real one")
needs_posix_shell = pytest.mark.skipif(sys.platform == "win32", reason="runs a bash script with fake programs on a POSIX PATH")


def _gpu(monkeypatch, hip, cuda, name, arch=None, triton=True):
    monkeypatch.setattr(torch.version, "hip", hip)
    monkeypatch.setattr(torch.version, "cuda", cuda)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "get_device_name", lambda *_: name)
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda *_: types.SimpleNamespace(gcnArchName=arch, total_memory=16 << 30))
    monkeypatch.setattr(torch, "zeros", lambda *_, **k: None)  # (no tensor can live on the pretend GPU)
    monkeypatch.setattr(sweep, "available", lambda D: triton)
    monkeypatch.setattr(core, "_CORE", False)
    monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)


@pytest.fixture
def amd(monkeypatch):
    _gpu(monkeypatch, "10.2.0", None, "AMD Instinct MI300X", "gfx942")


@pytest.fixture
def nvidia(monkeypatch):
    _gpu(monkeypatch, None, "13.2", "NVIDIA GeForce RTX 3070")


def _core(monkeypatch):
    m = types.ModuleType("pcbroute_core")
    m.abi, m.arch = (lambda: core.ABI), (lambda: "sm_86")
    monkeypatch.setitem(sys.modules, "pcbroute_core", m)
    return m


@no_amd
def test_amd_never_loads_the_cuda_core_and_stays_silent(amd, monkeypatch):
    _core(monkeypatch).arch = lambda: pytest.fail("the CUDA core was started on AMD")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert core.load() is None
    assert device.pick_device() == "cuda" and device.is_hip()


@no_amd
def test_the_hip_core_is_opt_in_and_falls_back_with_one_warning(amd, monkeypatch):
    m, seen = _core(monkeypatch), []
    m.init_hip = lambda arch, dev: seen.append((arch, dev))
    monkeypatch.setattr(torch.cuda, "init", lambda: None)
    monkeypatch.setattr(torch.cuda, "current_device", lambda: 0)
    monkeypatch.setattr(core, "_self_test", lambda *_: None)
    monkeypatch.setenv("COPPERWAY_HIP_CORE", "1")
    assert core.load() is m and seen == [("gfx942", 0)]
    monkeypatch.setattr(core, "_CORE", False)
    monkeypatch.setattr(core, "_self_test", lambda *_: (_ for _ in ()).throw(RuntimeError("wrong result")))
    with pytest.warns(UserWarning, match="run.? instead: RuntimeError: wrong result") as w:
        assert core.load() is None and core.load() is None
    assert len(w) == 1


@no_amd
def test_the_hip_switch_does_nothing_on_nvidia(nvidia, monkeypatch):
    m = _core(monkeypatch)
    m.init_hip = lambda *_: pytest.fail("HIP was started on Nvidia")
    monkeypatch.setattr(core, "_load_nvrtc", lambda d: None)
    monkeypatch.setenv("COPPERWAY_HIP_CORE", "1")
    assert core.load() is m


@no_amd
def test_nvidia_still_loads_the_core(nvidia, monkeypatch):
    m = _core(monkeypatch)
    monkeypatch.setattr(core, "_load_nvrtc", lambda d: None)
    assert core.load() is m and not device.is_hip() and device.gpu_info()["path"] == "Rust core"
    assert device.gpu_info()["vendor"] == "NVIDIA" and device.gpu_info()["runtime"] == "CUDA 13.2"


@no_amd
def test_graph_capture_is_off_on_amd_only(monkeypatch):
    monkeypatch.delenv("COPPERWAY_GRAPHS", raising=False)
    monkeypatch.setattr(torch.version, "hip", None)
    assert device.graphs_default()
    monkeypatch.setattr(torch.version, "hip", "10.2.0")
    assert not device.graphs_default()
    monkeypatch.setenv("COPPERWAY_GRAPHS", "1")
    assert device.graphs_default()
    monkeypatch.setattr(torch.version, "hip", None)
    monkeypatch.setenv("COPPERWAY_GRAPHS", "0")
    assert not device.graphs_default()


@no_amd
@pytest.mark.parametrize("wave,warps", [(64, 2), (32, 4)])
def test_one_thread_for_each_lane(monkeypatch, wave, warps):
    pytest.importorskip("triton")
    from triton.runtime import driver
    monkeypatch.setattr(torch.version, "hip", "10.2.0")
    monkeypatch.setattr(sweep, "_OPTS", None)
    monkeypatch.setattr(driver, "_active", types.SimpleNamespace(get_current_target=lambda: types.SimpleNamespace(warp_size=wave)), raising=False)
    monkeypatch.setattr(type(driver), "active", property(lambda s: s._active), raising=False)
    assert sweep.scan_opts() == {"num_warps": warps}


@no_amd
def test_nvidia_and_intel_launches_have_no_options(monkeypatch):
    monkeypatch.setattr(torch.version, "hip", None)
    monkeypatch.setattr(sweep, "_OPTS", None)
    assert sweep.scan_opts() == {}


@no_amd
def test_doctor_names_the_amd_card(amd):
    level, what, fix = doctor._torch()
    assert level == doctor.OK
    for word in ("AMD Instinct MI300X", "gfx942", "ROCm 10.2.0", "Triton scans"):
        assert word in what
    assert "one AMD card" in fix and "nvidia" not in (what + fix).lower() and "intel" not in (what + fix).lower()


@no_amd
def test_doctor_on_amd_without_triton_or_without_a_gpu(monkeypatch):
    _gpu(monkeypatch, "10.2.0", None, "AMD Radeon RX 7900 XTX", "gfx1100", triton=False)
    monkeypatch.setattr(doctor, "is_windows", lambda: False)  # (Linux; tests/test_windows_amd.py has the Windows texts)
    monkeypatch.setattr(device, "_cuda_beats_cpu", lambda: True)
    level, what, fix = doctor._torch()
    assert level == doctor.WARN and "plain relaxation" in what and "gcc" in fix
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    monkeypatch.setattr(torch, "xpu", types.SimpleNamespace(is_available=lambda: False), raising=False)
    monkeypatch.setattr(device, "amd_cards", lambda: ["gfx1100"])
    level, what, fix = doctor._torch()
    assert level == doctor.WARN and "sees no AMD GPU" in what and "gfx1100" in fix and "nvidia" not in (what + fix).lower()


@no_amd
def test_doctor_on_nvidia_names_the_search_path(nvidia, monkeypatch):
    monkeypatch.setattr(device, "_cuda_beats_cpu", lambda: True)
    monkeypatch.setitem(sys.modules, "pcbroute_core", None)  # (not installed: Triton)
    monkeypatch.setattr(doctor, "is_windows", lambda: False)
    level, what, fix = doctor._torch()  # (the core is missing: a mild note, Triton runs)
    assert level == doctor.OK and what == f"PyTorch {torch.__version__} on cuda: NVIDIA GeForce RTX 3070, search path: Triton scans"
    assert "core is missing" in fix and "wheels" in fix and "1.4 times" in fix
    _core(monkeypatch)
    monkeypatch.setattr(core, "_CORE", False)
    monkeypatch.setattr(core, "_load_nvrtc", lambda d: None)
    assert doctor._torch()[1].endswith("search path: Rust core")


@no_amd
def test_check_env_reports_the_amd_path(amd, monkeypatch):
    monkeypatch.setattr(device, "pick_device", lambda: "cuda")
    monkeypatch.setattr(torch.Tensor, "to", lambda self, *_: self)
    r = check_env.check_torch()
    assert r["ok"], r
    assert r["gpu"]["name"] == "AMD Instinct MI300X" and r["gpu"]["path"] == "Triton scans" and "xpu_reason" not in r


def _kfd(tmp_path, *versions):
    for i, v in enumerate((0, *versions)):  # (node 0 is the CPU)
        d = tmp_path / "nodes" / str(i)
        d.mkdir(parents=True)
        (d / "properties").write_text(f"cpu_cores_count 8\ngfx_target_version {v}\nvendor_id 4098\n")
    return tmp_path / "nodes"


def test_card_names_from_the_kernel_driver(tmp_path):
    assert device.amd_cards(str(_kfd(tmp_path, 90402, 90010, 110000, 100300, 120001))) == ["gfx942", "gfx90a", "gfx1100", "gfx1030", "gfx1201"]
    assert device.amd_cards(str(tmp_path / "none")) == []


def _setup_env(tmp_path, *versions, nvidia=False, image=False, session=()):
    b = tmp_path / "bin"
    b.mkdir()
    fakes = {"nvidia-smi": f"exit {0 if nvidia else 9}"}
    for name in ("python3", "python"):  # a Python with a ROCm torch (the check exits 0 and prints a version), or without
        fakes[name] = "echo 2.15.0+rocm10.2.0; exit 0" if image else "exit 1"
    for name, body in fakes.items():
        (b / name).write_text(f"#!/bin/sh\n{body}\n")
        (b / name).chmod(0o755)
    # (without the settings of a test session around it: on the first real AMD card they changed what these tests saw)
    clean = {k: v for k, v in os.environ.items() if not k.startswith("COPPERWAY_") or k in session}
    env = {**clean, "PATH": f"{b}:{os.environ['PATH']}", "COPPERWAY_WORK": str(tmp_path / "work"),
           "COPPERWAY_KFD_NODES": str(_kfd(tmp_path, *versions) if versions else tmp_path / "none")}
    env.pop("COPPERWAY_PYTHON", None)
    r = subprocess.run(["bash", str(ROOT / "scripts/setup_env.sh"), "--dry-run"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout


@needs_posix_shell
def test_setup_installs_the_rocm_build_on_amd(tmp_path):
    out = _setup_env(tmp_path, 90402)
    assert "torch[device-gfx942]==2.15.0+rocm10.2.0 --index-url https://stable.repo.amd.com/rocm/whl-next/" in out
    assert "cupy" not in out and "whl/xpu" not in out


@needs_posix_shell
@pytest.mark.parametrize("version,gfx", [(100301, "gfx1031"), (100302, "gfx1032"), (100304, "gfx1034")])
def test_setup_takes_an_unlisted_card_only_for_the_test(tmp_path, monkeypatch, version, gfx):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    out = _setup_env(tmp_path / "a", version)
    assert "whl/xpu" in out and f"{gfx} is not on AMD's list" in out  # a normal install does not change
    monkeypatch.setenv("COPPERWAY_AMD_TRY", "1")
    out = _setup_env(tmp_path / "b", 100306, version, session=("COPPERWAY_AMD_TRY",))  # with the graphics of a Ryzen before it
    assert f"torch[device-{gfx}]==2.15.0+rocm10.2.0" in out and "gfx1036" not in out
    assert out.index("install -q numba") < out.index("--no-deps triton==3.8.0")  # last: another pip step would bring 3.9 back


@needs_posix_shell
@pytest.mark.parametrize("version,old", [(100300, True), (90402, False), (110000, False), (120001, False)])
def test_only_the_gfx103_family_gets_the_older_triton(tmp_path, version, old):
    assert ("triton==3.8.0" in _setup_env(tmp_path, version)) == old


@needs_posix_shell
def test_setup_keeps_the_torch_of_a_rocm_image(tmp_path):
    out = _setup_env(tmp_path, 90402, image=True)
    assert "keeping the torch of this image" in out and "install -q torch" not in out and "micro.mamba.pm" not in out


@needs_posix_shell
@pytest.mark.parametrize("versions,nvidia,want", [((), True, "torch==2.15.* cupy-cuda12x"), ((90402,), True, "torch==2.15.* cupy-cuda12x"),
                                                  ((), False, "whl/xpu"), ((90012,), False, "whl/xpu")])  # (the last: an integrated GPU)
def test_setup_of_other_machines_is_unchanged(tmp_path, versions, nvidia, want):
    out = _setup_env(tmp_path, *versions, nvidia=nvidia)
    assert want in out and "rocm" not in out.replace("no ROCm", "").lower().split("==> pytorch")[1].split("==>")[0]


@pytest.mark.parametrize("script", ["scripts/setup_env.sh", "scripts/amd_run.sh", "copperway/bench/pod_run.sh"])
def test_shell_scripts_parse(script):
    assert subprocess.run([shutil.which("bash") or "bash", "-n", script], cwd=ROOT).returncode == 0  # a bare "bash" on Windows is the WSL launcher


@no_amd
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has its own steps: tests/test_windows_amd.py")
@pytest.mark.timeout(300)
def test_the_session_script_on_a_pretend_amd_machine(tmp_path):
    """The checks that need no routing, with a mocked HIP torch: a typing error must not cost rented hours."""
    pytest.importorskip("numba")
    env = {**os.environ, "COPPERWAY_FAKE_HIP": "1", "PYTHONPATH": os.pathsep.join([str(ROOT / "tests" / "fake_hip"), str(ROOT)])}
    cmd = [sys.executable, str(ROOT / "scripts" / "amd_session.py"), "short", "--results", str(tmp_path), "--steps", "gpu", "kernels", "graphs"]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    row = {p.parent.name: json.loads(p.read_text()) for p in tmp_path.glob("*/*/result.json")}
    assert row["gpu"]["status"] == "ok", r.stdout + r.stderr
    assert row["gpu"]["vendor"] == "AMD" and row["gpu"]["graphs_default"] is False and row["gpu"]["rust_core_loaded"] is False
    assert row["kernels"]["status"] == "ok" and row["kernels"]["scan_options"] == {"num_warps": 2}
    assert row["graphs"]["status"] == "FAILED" and "no graph was captured" in row["graphs"]["error"]  # and the session went on
    assert len(list(tmp_path.glob("amd-*-short.tar.gz"))) == 1 and "| kernels | ok |" in next(tmp_path.glob("*/summary.md")).read_text()
    again = subprocess.run(cmd, env=env, capture_output=True, text=True).stdout
    assert again.count("passed before, skipped") == 2

def test_the_results_file_names_no_person_and_no_single_card(tmp_path, monkeypatch):
    import tarfile
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import amd_session as A
    monkeypatch.setattr(A.getpass, "getuser", lambda: "alexq")
    monkeypatch.setattr(A.socket, "gethostname", lambda: "alexq-desktop")
    monkeypatch.setattr(A.Path, "home", classmethod(lambda c: A.Path("/home/alexq")))
    res = tmp_path / "abc-cuda"
    (res / "versions").mkdir(parents=True)
    text = f"  Uuid:                    GPU-0123abcd\n    ASIC_SERIAL: 0x99AA\nGPU[0]: Unique ID: 0x77\nName: gfx1100\nfile {A.Path('/home/alexq')}/routed on alexq-desktop\n"
    (res / "versions" / "rocminfo.txt").write_text(text)
    A.pack_results(res, tmp_path / "r.tar.gz")
    with tarfile.open(tmp_path / "r.tar.gz") as t:
        got = t.extractfile("abc-cuda/versions/rocminfo.txt").read().decode()
    assert not any(x in got for x in ("alexq", "0123abcd", "99AA", "0x77")) and "gfx1100" in got and "~" in got
    assert "alexq" in (res / "versions" / "rocminfo.txt").read_text()  # the local copy stays complete


# ------------------------------------------------------------ the kernels, compiled for AMD by Triton's own backend
F, I, L = "*fp32", "i32", "*i64"
KERNELS = {**{f"scan {dy:+d}{dx:+d}": ("_scan_vertical", dict(D=F, Wt=F, Flag="*i32", H=I, W=I, NL=I), dict(dy=dy, dx=dx, BLOCK=128))
              for dy, dx in ((1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))},
           "via": ("_via", dict(D=F, CV=F, HW=I), dict(L=4, BLOCK=1024)),
           "trace": ("_trace", dict(D=F, C=F, CV=F, start=L, out=L, n_out=L, Hb=I, Wb=I, MAXLEN=I, TIE="fp32"), dict(L=4))}


@pytest.mark.skipif(sys.platform == "win32", reason="Triton's AMD linker step opens a temporary file twice, which Windows refuses")
@pytest.mark.parametrize("arch,wave", [("gfx942", 64), ("gfx1030", 32), ("gfx1031", 32), ("gfx1032", 32), ("gfx1034", 32), ("gfx1100", 32), ("gfx1201", 32)])
def test_kernels_compile_for_amd_without_float_contraction(tmp_path, monkeypatch, arch, wave):
    pytest.importorskip("triton.backends.amd.compiler")
    from importlib.metadata import version
    if arch.startswith("gfx103") and tuple(map(int, version("triton").split(".")[:2])) >= (3, 9):
        pytest.skip("Triton 3.9 refuses the gfx103x chips (docs/platforms/AMD_ROCM_PLAN.md)")
    monkeypatch.setenv("TRITON_CACHE_DIR", str(tmp_path))
    from triton.backends.compiler import GPUTarget
    from triton.compiler import compile as build
    from triton.compiler.compiler import ASTSource
    assert os.environ["TRITON_DEFAULT_FP_FUSION"] == "0"
    for name, (fn, types_, consts) in KERNELS.items():
        fn = getattr(sweep, fn)
        names = list(fn.arg_names)
        src = ASTSource(fn=fn, signature={n: "constexpr" if n in consts else types_[n] for n in names},
                        constexprs={(names.index(k),): v for k, v in consts.items()}, attrs={})
        warps = 128 // wave
        asm = build(src, target=GPUTarget("hip", arch, wave), options={"num_warps": warps}).asm
        assert len(asm["hsaco"]) > 1000
        # no fused multiply-add on our values (the two constants belong to the integer division)
        fused = [x for x in asm["amdgcn"].splitlines() if re.search(r"\b[vs]_(dual_)?(fma|fmac|mad)\w*_f32", x) and
                 not re.search(r"0x[4c]f800000", x)]
        assert not fused, (name, fused[:3])
        if name.startswith("scan"):  # one thread per lane
            assert f"threadsPerWarp = [{wave}], warpsPerCTA = [{warps}]" in asm["ttgir"]
