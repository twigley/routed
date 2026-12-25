"""Native Linux support, simulated: COPPERWAY_NO_WSL=1 / monkeypatched detection. No GPU, no kicad."""
import re
import shlex
import sys

import pytest

from copperway import check_env, launcher, platform_env as pe
from copperway.place import footprints
from copperway.ui import doctor, projects, to_wsl_path
from copperway.verify import drc_kicad


needs_posix = pytest.mark.skipif(
    sys.platform == "win32", reason="simulates POSIX paths or sys.platform == 'linux', which a Windows host cannot fake")


@pytest.fixture
def native(monkeypatch, tmp_path):
    monkeypatch.setenv("COPPERWAY_NO_WSL", "1")
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")  # a Windows host must act as Linux
    monkeypatch.delenv("COPPERWAY_KICAD_CLI", raising=False)
    monkeypatch.setattr(pe.Path, "home", classmethod(lambda c: tmp_path))
    return tmp_path


def test_detection(native):
    assert not pe.is_wsl()
    assert pe.is_native_linux() == (pe.sys.platform == "linux")


def test_wsl_detected(monkeypatch):
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")  # a Windows host must act as WSL2
    monkeypatch.delenv("COPPERWAY_NO_WSL", raising=False)
    monkeypatch.setattr(pe.platform, "release", lambda: "6.1.0-microsoft-standard-WSL2")
    assert pe.is_wsl()


def test_cli_candidates_order_and_override(native, monkeypatch):
    monkeypatch.setattr(pe.shutil, "which", lambda n: "/opt/x/kicad-cli")
    assert pe.kicad_cli_candidates()[0] == "/opt/x/kicad-cli"
    assert not any("/mnt/c" in c for c in pe.kicad_cli_candidates())
    monkeypatch.setenv("COPPERWAY_KICAD_CLI", "/my/kicad-cli")
    assert pe.kicad_cli_candidates()[:2] == ["/my/kicad-cli", "/opt/x/kicad-cli"]
    assert drc_kicad.find_kicad_cli() == "/my/kicad-cli"


def test_cli_missing(native, monkeypatch):
    monkeypatch.setattr(pe.shutil, "which", lambda n: None)
    monkeypatch.setattr(pe.Path, "exists", lambda self: False)
    monkeypatch.setattr(pe.glob, "glob", lambda p: [])
    assert drc_kicad.find_kicad_cli() is None


def test_wsl_windows_install_sorted(monkeypatch):
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")  # a Windows host must act as WSL2
    monkeypatch.delenv("COPPERWAY_NO_WSL", raising=False)
    monkeypatch.delenv("COPPERWAY_KICAD_CLI", raising=False)
    monkeypatch.setattr(pe, "is_wsl", lambda: True)
    monkeypatch.setattr(pe.shutil, "which", lambda n: None)
    monkeypatch.setattr(pe.glob, "glob", lambda p: ["/mnt/c/Program Files/KiCad/9.0/bin/kicad-cli.exe",
                                                    "/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe"])
    assert pe.kicad_cli_candidates()[0].endswith("10.0/bin/kicad-cli.exe")


@needs_posix
def test_paths_passthrough(native):
    assert to_wsl_path(' "C:\\Users\\a\\b" ') == "C:\\Users\\a\\b"  # meaningless natively: untouched
    assert to_wsl_path("/home/u/x y/b.kicad_pcb") == "/home/u/x y/b.kicad_pcb"
    assert projects.win_path("/mnt/c/Users/x") is None
    assert projects.windows_users() == []
    assert footprints._host_path("C:/lib/x.pretty") == "C:/lib/x.pretty"


@needs_posix
def test_arg_path_plain_for_native_cli(native):
    from pathlib import Path
    assert drc_kicad._arg_path("/usr/bin/kicad-cli", Path("/a b/c.kicad_pcb")) == "/a b/c.kicad_pcb"


def test_start_folder(native):
    assert projects.start_folder() == native
    (native / "Documents" / "KiCad").mkdir(parents=True)
    assert projects.start_folder() == native / "Documents" / "KiCad"


def test_kicad_dirs_native(native):
    assert "/usr/share/kicad" in pe.kicad_share_dirs()
    assert not any(d.startswith("/mnt/") for d in pe.kicad_share_dirs() + pe.user_kicad_config_dirs() + pe.third_party_dirs())
    assert str(native / ".config/kicad/10.0") in pe.user_kicad_config_dirs()
    assert str(native / ".local/share/kicad/10.0/3rdparty") in pe.third_party_dirs()


def test_user_fp_lib_table_found(native, monkeypatch):
    monkeypatch.delenv("COPPERWAY_FP_LIB_TABLE", raising=False)
    t = native / ".config/kicad/10.0/fp-lib-table"
    t.parent.mkdir(parents=True)
    t.write_text("(fp_lib_table)")
    assert footprints.global_tables() == [t]


class _Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **k):
        self.calls.append(cmd)


def _has(*names):
    return lambda n: f"/bin/{n}" if n in names else None


def test_open_url_native(native, monkeypatch):
    rec = _Rec()
    monkeypatch.setattr(pe.subprocess, "Popen", rec)
    monkeypatch.setattr(pe.shutil, "which", _has("gio", "xdg-open"))
    assert pe.open_url("http://127.0.0.1:1/")
    assert rec.calls == [["xdg-open", "http://127.0.0.1:1/"]]
    rec.calls.clear()
    monkeypatch.setattr(pe.shutil, "which", _has("gio"))
    assert pe.open_url("u") and rec.calls == [["gio", "open", "u"]]
    monkeypatch.setattr(pe.shutil, "which", _has("wslview", "explorer.exe"))  # never on native
    assert not pe.open_url("u")


def test_open_path_native_ignores_windows_path(native, monkeypatch):
    rec = _Rec()
    monkeypatch.setattr(pe.subprocess, "Popen", rec)
    monkeypatch.setattr(pe.shutil, "which", _has("xdg-open", "explorer.exe"))
    assert pe.open_path("/home/u/out", "C:\\x")
    assert rec.calls == [["xdg-open", "/home/u/out"]]
    monkeypatch.setattr(pe.shutil, "which", lambda n: None)
    assert not pe.open_path("/home/u/out")


def test_open_wsl_uses_windows_tools(monkeypatch):
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")  # a Windows host must act as WSL2
    rec = _Rec()
    monkeypatch.setattr(pe, "is_wsl", lambda: True)
    monkeypatch.setattr(pe.subprocess, "Popen", rec)
    monkeypatch.setattr(pe.shutil, "which", _has("wslview", "explorer.exe", "xdg-open"))
    assert pe.open_url("u") and rec.calls[-1] == ["wslview", "u"]
    assert pe.open_path("/mnt/c/x", "C:\\x") and rec.calls[-1] == ["explorer.exe", "C:\\x"]


@pytest.mark.parametrize("py", ["/home/u/env/bin/python", "/home/u/my env/bin/python", '/h/a"b$c`d\\e%f/python'])
def test_desktop_text_quoting(py):
    t = launcher.desktop_text("/home/u/copperway", py)
    kv = dict(l.split("=", 1) for l in t.splitlines() if "=" in l)
    assert kv["Name"] == "copperway" and kv["Terminal"] == "true" and t.startswith("[Desktop Entry]")
    # undo the string escaping, then the quoting: the first word must be the python path (with %% -> %)
    exec_line = kv["Exec"].replace("\\\\", "\\")
    words = shlex.split(exec_line.replace("%%", "%"))
    words[0] = re.sub(r'\\([$`"\\])', r"\1", words[0].replace("\\\\", "\x00")).replace("\x00", "\\")  # spec: \$ \` too
    assert words == [py, "-m", "copperway.cli", "ui"]


def test_desktop_rejects_newline():
    with pytest.raises(ValueError):
        launcher.desktop_text("/r", "/a\nb")


@pytest.mark.skipif(sys.platform == "win32", reason="on real Windows this would write to the real Desktop")
def test_shortcut_write_remove(native):
    p = launcher.make_shortcut()
    assert p == native / ".local/share/applications/copperway.desktop" and "Exec=" in p.read_text()
    assert launcher.remove_shortcut() == p and not p.exists()
    assert launcher.remove_shortcut() is None


@needs_posix
def test_check_env_platform_native(native):
    r = check_env.check_platform()
    assert r["wsl2"] is False and "native Linux" in r.get("note", "")


def test_kicad_hint_native(native):
    h = pe.kicad_install_hint()
    assert "ppa:kicad/kicad-10.0-releases" in h and "COPPERWAY_KICAD_CLI" in h


@needs_posix
def test_doctor_rows_native(native, monkeypatch):
    lvl, what, _ = doctor._wsl()
    assert lvl == doctor.OK and "native Linux" in what
    monkeypatch.setattr(pe.shutil, "which", lambda n: None)
    monkeypatch.setattr(pe.Path, "exists", lambda self: False)
    monkeypatch.setattr(pe.glob, "glob", lambda p: [])
    lvl, what, fix = doctor._kicad_cli()
    assert lvl == doctor.FAIL and "ppa:kicad/kicad-10.0-releases" in fix
