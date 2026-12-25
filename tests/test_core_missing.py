"""An Nvidia card without the compiled search core: the words for the user (device.core_note), where they appear, and what
scripts/setup_env.sh does about the file. No card is needed: torch and the core are replaced."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import torch

from copperway import device, progress
from copperway.router import core
from copperway.router.route import Router

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def nvidia(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(device, "is_hip", lambda: False)
    monkeypatch.delenv("COPPERWAY_CORE", raising=False)
    monkeypatch.setattr(core, "WHY", "the package pcbroute_core is not installed")


def _path(monkeypatch, path):
    monkeypatch.setattr(core, "load", lambda: None)
    monkeypatch.setattr(device, "gpu_info", lambda: {"path": path})


def test_note_names_the_path_that_runs(nvidia, monkeypatch):
    _path(monkeypatch, "plain relaxation (slow)")  # no core, and no Triton: strong words
    note = device.core_note("cuda")
    assert "core is missing" in note and "plain path" in note and "longer than on the CPU" in note and "wheels" in note
    assert "not installed" in note and ("C compiler" in note) == (sys.platform != "win32")
    assert ("Start-copperway.cmd -Gpu" in note) == (sys.platform == "win32")
    assert device.core_note() == note
    _path(monkeypatch, "Triton scans")  # no core, Triton runs: a mild note, with the measured ratio
    note = device.core_note("cuda")
    assert "core is missing" in note and "Triton scans run instead" in note and "1.4 times" in note and "much longer" not in note


def test_cuda_loses_to_the_cpu_without_core_and_triton_on_every_system(monkeypatch):
    """Linux and WSL2 too, not only Windows: no C compiler means no Triton. --device cuda is not touched."""
    from copperway.router import cpu_scan, sweep
    monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)
    monkeypatch.delenv("COPPERWAY_CORE", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.Tensor, "to", lambda self, *_a, **_k: self)
    monkeypatch.setattr(torch, "zeros", lambda *a, device=None, **k: torch.empty(0))
    monkeypatch.setattr(device, "is_hip", lambda: False)
    monkeypatch.setattr(cpu_scan, "available", lambda D: True)
    for platform in ("linux", "win32"):
        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(core, "load", lambda: None)
        monkeypatch.setattr(sweep, "available", lambda D: False)  # (no Triton, or no compiler)
        assert device.pick_device() == "cpu"
        assert device.pick_device("cuda") == "cuda"  # (asked for)
        monkeypatch.setenv("COPPERWAY_DEVICE", "cuda")
        assert device.pick_device() == "cuda"
        monkeypatch.delenv("COPPERWAY_DEVICE")
        monkeypatch.setattr(sweep, "available", lambda D: True)  # (Triton starts: the card wins, as before)
        assert device.pick_device() == "cuda"
        monkeypatch.setattr(sweep, "available", lambda D: (_ for _ in ()).throw(AssertionError("Triton asked although the core runs")))
        monkeypatch.setattr(core, "load", lambda: object())  # (the core runs: no trial launch of Triton)
        assert device.pick_device() == "cuda"
    monkeypatch.setattr(core, "load", lambda: None)
    monkeypatch.setattr(sweep, "available", lambda D: False)
    monkeypatch.setattr(cpu_scan, "available", lambda D: False)  # (no numba: the card, slow as it is, is the better choice)
    assert device.pick_device() == "cuda"


def test_amd_on_linux_keeps_the_card_when_triton_starts(monkeypatch):
    from copperway.router import cpu_scan, sweep
    monkeypatch.delenv("COPPERWAY_DEVICE", raising=False)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch, "zeros", lambda *a, device=None, **k: torch.empty(0))
    monkeypatch.setattr(device, "is_hip", lambda: True)
    monkeypatch.setattr(core, "load", lambda: None)  # (the HIP core is off by default)
    monkeypatch.setattr(cpu_scan, "available", lambda D: True)
    monkeypatch.setattr(sweep, "available", lambda D: True)
    assert device.pick_device() == "cuda"


def test_no_note_when_it_is_not_needed(nvidia, monkeypatch):
    monkeypatch.setattr(core, "load", lambda: None)
    assert device.core_note("cpu") is None  # (another device)
    monkeypatch.setenv("COPPERWAY_CORE", "0")  # (the user turned it off)
    assert device.core_note("cuda") is None
    monkeypatch.delenv("COPPERWAY_CORE")
    monkeypatch.setattr(device, "is_hip", lambda: True)  # (an AMD card: another back end)
    assert device.core_note("cuda") is None
    monkeypatch.setattr(device, "is_hip", lambda: False)
    monkeypatch.setattr(core, "load", lambda: object())  # (the core runs)
    assert device.core_note("cuda") is None


def test_a_run_says_it_once_and_never_fails(nvidia, monkeypatch, capsys):
    _path(monkeypatch, "plain relaxation (slow)")
    Router._say_core_missing("cuda")
    err = capsys.readouterr().err
    assert err.startswith("note: The compiled search core is missing")
    said = []
    monkeypatch.setattr(progress, "current", lambda: type("P", (), {"say": lambda self, t: said.append(t)})())
    Router._say_core_missing("cuda")
    assert len(said) == 1 and not said[0].endswith(".")
    monkeypatch.setattr(device, "core_note", lambda d: 1 / 0)
    Router._say_core_missing("cuda")  # (a note must never stop a run)


# ---------------------------------------------------------------------------------------------- scripts/setup_env.sh
needs_posix_shell = pytest.mark.skipif(sys.platform == "win32", reason="runs setup_env.sh with fake programs on a POSIX PATH")


def _dry_run(tmp_path, wheel: bool, arch="x86_64", gpu=True, path_only=""):
    """setup_env.sh --dry-run, in a copy of the repository layout, with a fake Linux and a fake nvidia-smi."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "setup_env.sh", root / "scripts" / "setup_env.sh")
    b = tmp_path / "bin"
    b.mkdir()
    (b / "uname").write_text(f'#!/bin/sh\ncase "$1" in -s) echo Linux;; -m) echo {arch};; *) echo Linux;; esac\n')
    (b / "nvidia-smi").write_text("#!/bin/sh\nexit " + ("0" if gpu else "1") + "\n")
    for f in (b / "uname", b / "nvidia-smi"):
        f.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("COPPERWAY_")}
    env.update(PATH=f"{b}:{path_only}" if path_only else f"{b}:{os.environ['PATH']}", COPPERWAY_WORK=str(tmp_path / "work"), COPPERWAY_KFD_NODES=str(tmp_path / "none"))
    if wheel:
        (root / "wheels").mkdir()
        (root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-manylinux_2_34_x86_64.whl").write_bytes(b"x")
        (root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl").write_bytes(b"x")
    bash = shutil.which("bash", path=path_only) if path_only else "bash"
    r = subprocess.run([bash, str(root / "scripts" / "setup_env.sh"), "--dry-run"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r


@needs_posix_shell
def test_setup_installs_the_linux_core_for_an_nvidia_card(tmp_path):
    r = _dry_run(tmp_path, wheel=True)
    assert "GPU search core" in r.stdout
    assert "--check-wheel" in r.stdout and "manylinux_2_34_x86_64.whl" in r.stdout and "--no-deps --force-reinstall" in r.stdout
    assert "win_amd64" not in r.stdout


@needs_posix_shell
def test_setup_says_what_is_lost_without_the_wheel(tmp_path):
    r = _dry_run(tmp_path, wheel=False)
    assert "GPU search core" in r.stdout
    assert "no file wheels/pcbroute_core" in r.stderr and "Triton scans" in r.stderr and "much slower" in r.stderr and "release" in r.stderr


@needs_posix_shell
@pytest.mark.parametrize("arch,gpu", [("x86_64", False), ("aarch64", True)])
def test_setup_skips_the_core_without_an_nvidia_card_or_on_arm(tmp_path, arch, gpu):
    assert "GPU search core" not in _dry_run(tmp_path, wheel=True, arch=arch, gpu=gpu).stdout


@needs_posix_shell
def test_setup_adds_a_compiler_for_nvidia_only_without_the_core(tmp_path):
    """No wheel and no compiler on the PC: Triton needs one, so the environment gets one. With the wheel it is not needed."""
    tools = tmp_path / "tools"
    tools.mkdir()
    for t in ("bash", "dirname", "ls", "head", "awk", "sed", "basename", "cat", "mkdir", "tr", "cut"):
        w = shutil.which(t)
        if w:
            (tools / t).symlink_to(w)
    for wheel, want in ((False, True), (True, False)):
        base = tmp_path / str(wheel)
        base.mkdir()
        r = _dry_run(base, wheel=wheel, path_only=str(tools))
        assert ("a C compiler inside the environment" in r.stdout) == want, r.stdout
