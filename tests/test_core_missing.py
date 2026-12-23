"""An Nvidia card without the compiled search core: the words for the user (device.core_note), where they appear, and what
scripts/setup_env.sh does about the file. No card is needed: torch and the core are replaced."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import torch

from pcbroute import device, progress
from pcbroute.router import core
from pcbroute.router.route import Router

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def nvidia(monkeypatch):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(device, "is_hip", lambda: False)
    monkeypatch.delenv("PCBROUTE_CORE", raising=False)
    monkeypatch.setattr(core, "WHY", "the package pcbroute_core is not installed")


def test_note_when_the_core_is_missing(nvidia, monkeypatch):
    monkeypatch.setattr(core, "load", lambda: None)
    note = device.core_note("cuda")
    assert "core is missing" in note and "much longer" in note and "wheels" in note and "not installed" in note
    assert ("Start-pcbroute.cmd -Gpu" in note) == (sys.platform == "win32")
    assert device.core_note() == note


def test_no_note_when_it_is_not_needed(nvidia, monkeypatch):
    monkeypatch.setattr(core, "load", lambda: None)
    assert device.core_note("cpu") is None  # (another device)
    monkeypatch.setenv("PCBROUTE_CORE", "0")  # (the user turned it off)
    assert device.core_note("cuda") is None
    monkeypatch.delenv("PCBROUTE_CORE")
    monkeypatch.setattr(device, "is_hip", lambda: True)  # (an AMD card: another back end)
    assert device.core_note("cuda") is None
    monkeypatch.setattr(device, "is_hip", lambda: False)
    monkeypatch.setattr(core, "load", lambda: object())  # (the core runs)
    assert device.core_note("cuda") is None


def test_a_run_says_it_once_and_never_fails(nvidia, monkeypatch, capsys):
    monkeypatch.setattr(core, "load", lambda: None)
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


def _dry_run(tmp_path, wheel: bool, arch="x86_64", gpu=True):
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
    env = {k: v for k, v in os.environ.items() if not k.startswith("PCBROUTE_")}
    env.update(PATH=f"{b}:{os.environ['PATH']}", PCBROUTE_WORK=str(tmp_path / "work"), PCBROUTE_KFD_NODES=str(tmp_path / "none"))
    if wheel:
        (root / "wheels").mkdir()
        (root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-manylinux_2_34_x86_64.whl").write_bytes(b"x")
        (root / "wheels" / "pcbroute_core-0.1.0-cp312-abi3-win_amd64.whl").write_bytes(b"x")
    r = subprocess.run(["bash", str(root / "scripts" / "setup_env.sh"), "--dry-run"], capture_output=True, text=True, env=env)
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
