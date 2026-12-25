"""Test-run settings (project review finding 4): one CPU thread for torch / BLAS, so small-op router tests do not
slow down 1000x on a many-thread host and results do not depend on the machine's core count; and a per-test
wall-clock limit (pytest-timeout is not installed; SIGALRM, Unix only), 600 s unless @pytest.mark.timeout(s)."""
import os
import signal
import sys
from pathlib import Path
import subprocess
import webbrowser

import pytest

for v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(v, "1")
if sys.platform == "win32":  # as copperway/__init__.py does, but before pytest_configure imports torch: else numpy's
    os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")  # MKL loads a second libiomp5md.dll (OMP: Error #15)

DEFAULT_TIMEOUT_S = 600


def pytest_configure(config):
    config.addinivalue_line("markers", "timeout(seconds): wall-clock limit for one test (default 600)")
    try:
        import torch
        torch.set_num_threads(1)
    except ImportError:
        pass


@pytest.fixture(autouse=True)
def _restore_environ():
    """A command run in-process (cli.main) sets variables such as COPPERWAY_REFILL_POURS; they must not leak into
    later tests (one leaked into a DRC run that then rewrote a fixture board in place)."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    m = item.get_closest_marker("timeout")
    limit = int(m.args[0]) if m else DEFAULT_TIMEOUT_S
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def fire(*_):
        raise TimeoutError(f"{item.nodeid} exceeded {limit} s")
    old = signal.signal(signal.SIGALRM, fire)
    signal.alarm(limit)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


@pytest.fixture
def wsl(monkeypatch):
    """Behave as under WSL2 whatever the host is (CI runs on plain Linux): for tests of Windows-path handling."""
    for v in ("COPPERWAY_NO_WSL", "COPPERWAY_FAKE_MACOS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("COPPERWAY_FAKE_WINDOWS", "0")  # a Windows host must act as WSL2
    monkeypatch.setattr("platform.release", lambda: "5.15.0-microsoft-standard-WSL2")


_LAUNCHERS = {"xdg-open", "gio", "gnome-open", "kde-open", "wslview", "explorer", "explorer.exe", "open", "start",
              "rundll32", "rundll32.exe", "firefox", "chrome", "msedge", "cmd", "cmd.exe"}


def _launch_name(args) -> str:
    """Base name of the program that a subprocess call would start, or "" if it is not a launcher."""
    first = args[0] if isinstance(args, (list, tuple)) and args else args
    if not isinstance(first, (str, os.PathLike)):
        return ""
    name = os.path.basename(str(first).split(" ")[0] if isinstance(args, str) else str(first)).lower()
    if name in ("cmd", "cmd.exe"):
        # only "cmd /c start ..." opens something
        return name if isinstance(args, (list, tuple)) and any(str(a).lower() == "start" for a in args[1:3]) else ""
    if name == "gio":
        return name if isinstance(args, (list, tuple)) and len(args) > 1 and args[1] == "open" else ""
    return name if name in _LAUNCHERS else ""


@pytest.fixture(autouse=True)
def _no_real_launch(monkeypatch):
    """A test must never open a real browser, file manager or KiCad window. A launch that reaches os.startfile,
    webbrowser or a launcher program started through subprocess raises and also fails the test at teardown, so
    code that swallows the error cannot hide it. A test that needs a fake installs its own with monkeypatch: that
    replaces this guard for the length of the test."""
    launched: list[str] = []

    def refuse(what):
        def inner(*a, **k):
            launched.append(f"{what}{a!r}")
            raise RuntimeError(f"test tried a real launch: {what}{a!r}. Fake it with monkeypatch.")
        return inner

    if hasattr(os, "startfile"):
        monkeypatch.setattr(os, "startfile", refuse("os.startfile"))
    for fn in ("open", "open_new", "open_new_tab"):
        monkeypatch.setattr(webbrowser, fn, refuse(f"webbrowser.{fn}"))
    real_popen = subprocess.Popen

    class GuardedPopen(real_popen):
        def __init__(self, args, *a, **k):
            if name := _launch_name(args):
                launched.append(f"subprocess {name}: {args!r}")
                raise RuntimeError(f"test tried a real launch: subprocess {args!r}. Fake it with monkeypatch.")
            super().__init__(args, *a, **k)

    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    yield launched
    assert not launched, "real launches during the test: " + "; ".join(launched)


def _real_user_dirs() -> list[Path]:
    """The real Desktop and Start menu folders, found before any test changes the environment."""
    homes = {Path(h) for h in (os.environ.get("USERPROFILE"), os.environ.get("HOME"), str(Path.home())) if h}
    out = []
    for h in homes:
        out += [h / "Desktop", *h.glob("OneDrive*/Desktop")]
    for v in ("APPDATA", "ProgramData"):
        if os.environ.get(v):
            out.append(Path(os.environ[v]) / "Microsoft" / "Windows" / "Start Menu")
    out.append(Path(os.environ["APPDATA"]).parent / "Local" / "Microsoft" / "Windows" / "Start Menu"
               if os.environ.get("APPDATA") else Path("."))
    return [d.resolve() for d in out if d != Path(".")]


_REAL_DIRS = _real_user_dirs()


def _under_real_dir(p) -> bool:
    try:
        rp = Path(os.path.abspath(p))
        rp = rp.resolve() if rp.exists() or rp.parent.exists() else rp
    except (OSError, ValueError, TypeError):
        return False
    return any(rp == d or d in rp.parents for d in _REAL_DIRS)


@pytest.fixture(autouse=True)
def _no_real_profile(monkeypatch, tmp_path_factory):
    """Point the user profile at a temp folder, hide the registry Desktop, and refuse writes to the real Desktop and
    Start menu. A test that needs its own home sets it with monkeypatch after this fixture."""
    home = tmp_path_factory.mktemp("home")
    for v in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(v, str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData" / "Local"))
    try:  # the registry names the real Desktop: make every lookup fail like a missing key
        import winreg
        monkeypatch.setattr(winreg, "OpenKey", lambda *a, **k: (_ for _ in ()).throw(OSError("registry hidden in tests")))
    except ImportError:
        pass

    def guarded(orig, name):
        def inner(self, *a, **k):
            if _under_real_dir(self):
                raise RuntimeError(f"test tried to write to the real user folder: Path.{name}({self})")
            return orig(self, *a, **k)
        return inner
    for name in ("write_bytes", "write_text", "open", "touch", "mkdir", "unlink"):
        monkeypatch.setattr(Path, name, guarded(getattr(Path, name), name))
    yield
    stray = [str(f) for d in _REAL_DIRS if d.is_dir() for pat in ("copperway.cmd", "copperway.command", "copperway.desktop")
             for f in [d / pat] if f.exists()]
    assert not stray, "a test left files on the real Desktop: " + "; ".join(stray)
