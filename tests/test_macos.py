"""macOS support, simulated (COPPERWAY_FAKE_MACOS=1, fake paths in tmp, fake `uname`). No GPU, no kicad, no Mac."""
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from copperway import check_env, launcher, platform_env as pe, platform_macos as pm
from copperway.place import footprints
from copperway.ui import doctor
from copperway.verify import drc_kicad

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def mac(monkeypatch, tmp_path):
    monkeypatch.setenv("COPPERWAY_FAKE_MACOS", "1")
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")
    monkeypatch.delenv("COPPERWAY_KICAD_CLI", raising=False)
    monkeypatch.delenv("COPPERWAY_NO_WSL", raising=False)
    monkeypatch.setattr(pe.Path, "home", classmethod(lambda c: tmp_path))
    monkeypatch.setattr(pm.Path, "home", classmethod(lambda c: tmp_path))
    monkeypatch.setattr(pe.shutil, "which", lambda n: None)
    return tmp_path


def test_detection(mac):
    assert pe.is_macos() and not pe.is_wsl() and not pe.is_native_linux()


def test_not_macos_by_default(monkeypatch):
    monkeypatch.delenv("COPPERWAY_FAKE_MACOS", raising=False)
    assert pe.is_macos() == (pe.sys.platform == "darwin")


def test_cli_candidates_bundle_and_override(mac, monkeypatch):
    bundle = mac / "Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
    bundle.parent.mkdir(parents=True)
    bundle.write_text("")
    assert pe.kicad_cli_candidates() == [str(bundle)]  # ~/Applications copy
    monkeypatch.setenv("COPPERWAY_KICAD_CLI", "/my/kicad-cli")
    assert drc_kicad.find_kicad_cli() == "/my/kicad-cli"
    monkeypatch.setattr(pe.shutil, "which", lambda n: "/opt/homebrew/bin/kicad-cli")
    assert pe.kicad_cli_candidates()[:2] == ["/my/kicad-cli", "/opt/homebrew/bin/kicad-cli"]
    assert not any("/mnt/c" in c for c in pe.kicad_cli_candidates())


def test_system_bundle_path_is_first_choice():
    assert pm.kicad_cli_candidates.__doc__ and pm.APP == "/Applications/KiCad/KiCad.app"
    assert f"{pm.APP}/Contents/MacOS/kicad-cli" in pm.KICAD_HINT


def test_share_and_library_dirs(mac):
    assert pe.kicad_share_dirs() == ["/Applications/KiCad/KiCad.app/Contents/SharedSupport"]
    assert "/Library/Application Support/kicad/demos" in pe.kicad_demo_dirs()
    assert pe.user_kicad_config_dirs() == [str(mac / "Library/Preferences/kicad/10.0")]
    assert pe.third_party_dirs() == [str(mac / "Documents/KiCad/10.0/3rdparty")]
    d = footprints._kicad_dirs()
    assert d["KICAD10_FOOTPRINT_DIR"].endswith("SharedSupport/footprints") or d["KICAD10_FOOTPRINT_DIR"].startswith("/usr/share")


def test_open_helpers_use_open(mac, monkeypatch):
    calls = []
    monkeypatch.setattr(pe.shutil, "which", lambda n: "/usr/bin/open" if n == "open" else None)
    monkeypatch.setattr(pe.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    assert pe.open_url("http://127.0.0.1:8765") and pe.open_path("/some/dir", "C:\\x")
    assert calls == [["open", "http://127.0.0.1:8765"], ["open", "/some/dir"]]


def test_install_hint(mac):
    h = pe.kicad_install_hint()
    assert "brew install --cask kicad" in h and "kicad.org/download/macos" in h


def test_command_text_and_shortcut(mac):
    t = pm.command_text("/Users/a b/copperway", "/Users/a b/copperway/.work/mamba/envs/pcbroute/bin/python")
    assert t.startswith("#!/bin/bash\n") and "\r" not in t
    assert "cd '/Users/a b/copperway' && exec '/Users/a b/copperway/.work/mamba/envs/pcbroute/bin/python' -m copperway.cli ui" in t
    with pytest.raises(ValueError):
        pm.command_text("/x\ny", "/py")
    p = launcher.make_shortcut()
    assert p == mac / "Desktop" / "copperway.command"
    if sys.platform != "win32":  # NTFS has no execute bit
        assert p.stat().st_mode & stat.S_IXUSR
    assert launcher.remove_shortcut() == p and not p.exists()
    assert launcher.remove_shortcut() is None
    d = mac / "elsewhere"
    assert launcher.make_shortcut(str(d)) == d / "copperway.command"


def test_doctor_and_check_env_rows(mac):
    level, what, _ = doctor._wsl()
    assert level == doctor.OK and "macOS" in what and "routing runs on the CPU by default" in what
    r = check_env.check_platform()
    assert r["ok"] and "runs on the CPU by default" in r["note"] and "arch" in r


def _fake_uname(tmp_path, s, m):
    d = tmp_path / "bin"
    d.mkdir()
    u = d / "uname"
    u.write_text(f'#!/bin/sh\ncase "$1" in -s) echo {s};; -m) echo {m};; *) echo {s};; esac\n')
    u.chmod(0o755)
    return {**os.environ, "PATH": f"{d}:{os.environ['PATH']}", "COPPERWAY_WORK": str(tmp_path / "work")}


def _setup(env, *args):
    return subprocess.run(["bash", str(ROOT / "scripts/setup_env.sh"), "--dry-run", *args], capture_output=True, text=True, env=env)


needs_posix_shell = pytest.mark.skipif(
    sys.platform == "win32", reason="runs setup_env.sh with a fake `uname` first on a POSIX PATH; bash on Windows is WSL")


@needs_posix_shell
@pytest.mark.parametrize("s,m,plat", [("Darwin", "arm64", "osx-arm64"), ("Darwin", "x86_64", "osx-64"),
                                      ("Linux", "x86_64", "linux-64"), ("Linux", "aarch64", "linux-aarch64")])
def test_setup_dry_run_platform(tmp_path, s, m, plat):
    r = _setup(_fake_uname(tmp_path, s, m))
    assert r.returncode == 0, r.stderr
    assert f"https://micro.mamba.pm/api/micromamba/{plat}/latest" in r.stdout
    if s == "Darwin":
        assert "pip install -q torch" in r.stdout and "xpu" not in r.stdout and "cupy" not in r.stdout
        assert "OpenMP runtimes (macOS)" in r.stdout and "omp_fix.sh symlink" in r.stdout
    else:
        assert "OpenMP runtimes" not in r.stdout


@needs_posix_shell
def test_setup_refuses_an_unknown_platform_and_option(tmp_path):
    r = _setup(_fake_uname(tmp_path, "Darwin", "arm64"), "--with-engine")
    assert r.returncode == 2 and "unknown option" in r.stderr
    (tmp_path / "x").mkdir()
    r = _setup(_fake_uname(tmp_path / "x", "FreeBSD", "amd64"))
    assert r.returncode == 2 and "unsupported platform" in r.stderr


GNU_ONLY = [r"--one-top-level", r"readlink\s+-f", r"\bsed\s+-i", r"\bdate\s+-d", r"\bstat\s+-c", r"\bnproc\b", r"\bmapfile\b",
            r"\breadarray\b", r"\$\{[A-Za-z_]+(,,|\^\^)\}", r"\[\[", r"declare\s+-A", r"grep\s+-[a-zA-Z]*P", r"\bxargs\s+-r"]


@pytest.mark.parametrize("script", ["scripts/setup_env.sh", "scripts/copperway-ui.sh"])
def test_scripts_portable_to_bash32_and_bsd(script):
    text = (ROOT / script).read_text()
    code = "\n".join(re.sub(r"^\s*#.*", "", ln) for ln in text.splitlines())
    for pat in GNU_ONLY:
        assert not re.search(pat, code), f"{script}: GNU/bash4-only construct {pat}"
    assert subprocess.run([shutil.which("bash") or "bash", "-n", script], cwd=ROOT).returncode == 0  # a bare "bash" on Windows is the WSL launcher
