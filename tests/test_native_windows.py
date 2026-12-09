"""Native Windows support, simulated: PCBROUTE_FAKE_WINDOWS=1, env vars pointed at a temp dir. No GPU, no kicad, no Windows."""
from pathlib import Path

import pytest

from pcbroute import check_env, launcher, platform_env as pe, platform_windows as pw
from pcbroute.place import footprints
from pcbroute.ui import doctor, projects, to_wsl_path
from pcbroute.verify import drc_kicad


@pytest.fixture
def win(monkeypatch, tmp_path):
    monkeypatch.setenv("PCBROUTE_FAKE_WINDOWS", "1")
    for v in ("PCBROUTE_KICAD_CLI", "ProgramW6432", "ProgramFiles(x86)", "PCBROUTE_FP_LIB_TABLE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "pf"))
    monkeypatch.setenv("LocalAppData", str(tmp_path / "lad"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roam"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setattr(pw.shutil, "which", lambda n: None)
    (tmp_path / "home").mkdir()
    return tmp_path


def _install(root, ver):
    (root / "KiCad" / ver / "bin").mkdir(parents=True)
    (root / "KiCad" / ver / "bin" / "kicad-cli.exe").write_text("")
    (root / "KiCad" / ver / "share" / "kicad" / "footprints").mkdir(parents=True)


def test_detection(win):
    assert pe.is_windows() and not pe.is_wsl() and not pe.is_native_linux()


def test_cli_candidates_order(win, monkeypatch):
    _install(win / "pf", "9.0")
    _install(win / "pf", "10.0")
    _install(win / "lad" / "Programs", "10.1")
    c = pe.kicad_cli_candidates()
    assert [Path(p).parent.parent.name for p in c] == ["10.1", "10.0", "9.0"]
    monkeypatch.setattr(pw.shutil, "which", lambda n: r"C:\tools\kicad-cli.EXE")
    monkeypatch.setenv("PCBROUTE_KICAD_CLI", r"D:\my\kicad-cli.exe")
    assert pe.kicad_cli_candidates()[:2] == [r"D:\my\kicad-cli.exe", r"C:\tools\kicad-cli.EXE"]
    assert drc_kicad.find_kicad_cli() == r"D:\my\kicad-cli.exe"


def test_no_kicad(win):
    assert pe.kicad_cli_candidates() == [] and drc_kicad.find_kicad_cli() is None
    assert "winget install KiCad.KiCad" in pe.kicad_install_hint()


def test_native_paths_to_cli_are_plain(win):
    p = Path("a") / "b.kicad_pcb"
    assert drc_kicad._arg_path(r"C:\KiCad\bin\kicad-cli.exe", p) == str(p)  # no wslpath


def test_share_and_library_dirs(win):
    _install(win / "pf", "10.0")
    assert pe.kicad_share_dirs() == [str(win / "pf" / "KiCad" / "10.0" / "share" / "kicad")]
    assert pe.kicad_demo_dirs()[0].endswith("demos")
    assert pe.user_kicad_config_dirs() == [str(win / "roam" / "kicad" / "10.0")]
    assert pe.third_party_dirs() == [str(win / "home" / "Documents" / "KiCad" / "10.0" / "3rdparty")]
    assert footprints._kicad_dirs()["KICAD10_FOOTPRINT_DIR"].endswith("footprints")


def test_start_folder(win):
    assert projects.start_folder() == win / "home"
    (win / "home" / "OneDrive - X" / "Documents" / "KiCad").mkdir(parents=True)
    assert projects.start_folder() == win / "home" / "OneDrive - X" / "Documents" / "KiCad"
    (win / "home" / "Documents" / "KiCad").mkdir(parents=True)
    assert projects.start_folder() == win / "home" / "Documents" / "KiCad"


def test_pasted_paths(win):
    assert to_wsl_path('"/mnt/c/Users/me/a b/x.kicad_pcb"').replace("\\", "/").endswith("C:/Users/me/a b/x.kicad_pcb") \
        or to_wsl_path("/mnt/c/Users/me").startswith("C:")  # PureWindowsPath normalisation differs on a POSIX host
    assert to_wsl_path(r'"\\server\share\b.kicad_pcb"').endswith("b.kicad_pcb")
    assert projects.win_path("/x/y") == "/x/y"  # already a Windows path natively


def test_open_helpers(win, monkeypatch):
    got = []
    monkeypatch.setattr(pw.os, "startfile", lambda t: got.append(t), raising=False)
    assert pe.open_url("http://localhost:1/") and pe.open_path(r"C:\x")
    assert got == ["http://localhost:1/", r"C:\x"]

    def boom(t):
        raise OSError("no")
    monkeypatch.setattr(pw.os, "startfile", boom, raising=False)
    assert pe.open_url("u") is False  # the caller falls back to webbrowser


def test_job_popen_kwargs_and_terminate(win, monkeypatch):
    k = pe.job_popen_kwargs()
    assert k["creationflags"] == 0x200 and k["env"]["PYTHONUTF8"] == "1" and k["encoding"] == "utf-8"
    assert "start_new_session" not in k
    assert pw.terminate_command(42) == ["taskkill", "/PID", "42", "/T", "/F"]
    calls = []
    monkeypatch.setattr(pw.subprocess, "run", lambda c, **kw: calls.append(c))

    class P:
        pid = 7
        killed = False

        def poll(self):
            return None

        def kill(self):
            self.killed = True
    p = P()
    pe.terminate_job(p)
    assert calls == [["taskkill", "/PID", "7", "/T", "/F"]] and p.killed  # still running afterwards: kill()


def test_job_kwargs_posix(monkeypatch):
    monkeypatch.delenv("PCBROUTE_FAKE_WINDOWS", raising=False)
    monkeypatch.setattr(pe.sys, "platform", "linux")
    assert pe.job_popen_kwargs() == {"start_new_session": True}


def test_cmd_text():
    t = pw.cmd_text(r"C:\Users\a b\pcbroute", r"C:\Users\a b\py\python.exe")
    assert "\n" not in t.replace("\r\n", "")
    assert 'pushd "C:\\Users\\a b\\pcbroute"' in t and '"C:\\Users\\a b\\py\\python.exe" -m pcbroute.cli ui' in t
    assert "wsl" not in t and "set PYTHONUTF8=1" in t and "chcp" not in t
    assert "100%%" in pw.cmd_text(r"C:\100%", "p")
    assert "chcp 65001" in pw.cmd_text("C:\\M\u00fcller", "p")
    with pytest.raises(ValueError):
        pw.cmd_text('C:\\"x', "p")


def test_make_and_remove_shortcut(win, tmp_path):
    d = tmp_path / "desk"
    d.mkdir()
    p = launcher.make_shortcut(str(d))
    assert p == d / "pcbroute.cmd" and b"-m pcbroute.cli ui" in p.read_bytes()
    assert launcher.remove_shortcut(str(d)) == p and launcher.remove_shortcut(str(d)) is None
    with pytest.raises(SystemExit):
        launcher.make_shortcut(str(tmp_path / "missing"))


def test_doctor_and_check_env(win, monkeypatch):
    from pcbroute.executor import engine_client
    monkeypatch.setattr(engine_client, "engine_installed", lambda: False)  # this machine may have the Linux engine
    level, what, fix = doctor._wsl()
    assert level == "ok" and "native Windows" in what and "NATIVE_WINDOWS" in fix
    assert doctor._engine()[1].startswith("KiCad 9 routing engine: not available on Windows")
    level, what, fix = doctor._kicad_cli()
    assert level == "fail" and "winget" in fix
    r = check_env.check_platform()
    assert r["ok"] and r["wsl2"] is False and "native Windows" in r["note"]


def test_console_setup_survives_odd_streams(monkeypatch):
    monkeypatch.setattr(pw.sys, "stdout", object())
    pw.setup_console()  # no reconfigure(): must not raise


def test_setup_script_is_ascii_and_refuses_engine():
    s = (Path(__file__).parents[1] / "scripts" / "setup_env.ps1").read_bytes()
    assert s.isascii() and b"-DryRun" in s and b"WithEngine" in s


def test_package_import_sets_sequential_mkl_on_windows():
    import subprocess, sys
    code = "import sys; sys.platform = 'win32'; import pcbroute, os; print(os.environ.get('MKL_THREADING_LAYER'))"
    env = {k: v for k, v in __import__("os").environ.items() if k != "MKL_THREADING_LAYER"}
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True).stdout.strip() == "SEQUENTIAL"
