"""Where pcbroute runs: WSL2 (KiCad on the Windows side) or native Linux. The one place that knows the difference.

PCBROUTE_NO_WSL=1 forces the native-Linux behaviour (for tests and for a WSL box with a native KiCad).
"""
from __future__ import annotations

import glob
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import platform_macos as mac
from . import platform_windows as _pw


def is_macos() -> bool:
    return mac.is_macos()


def is_windows() -> bool:
    """Native Windows (no WSL). PCBROUTE_FAKE_WINDOWS=1 pretends, for tests. =0 pretends not (Linux simulations on a
    Windows host)."""
    fake = os.environ.get("PCBROUTE_FAKE_WINDOWS")
    if fake in ("0", "1"):
        return fake == "1"
    return sys.platform == "win32"


def is_wsl() -> bool:
    if is_macos() or is_windows():
        return False
    if os.environ.get("PCBROUTE_NO_WSL") == "1":
        return False
    return "microsoft" in platform.release().lower() or Path("/proc/sys/fs/binfmt_misc/WSLInterop").exists()


def is_native_linux() -> bool:
    return sys.platform == "linux" and not is_wsl() and not is_macos() and not is_windows()


def _vkey(s: str):
    return [int(x) for x in re.findall(r"\d+", s)]


def kicad_cli_candidates() -> list[str]:
    """In lookup order: $PCBROUTE_KICAD_CLI, kicad-cli on PATH, then (WSL) the Windows installs newest first or
    (native) the usual dirs that may not be on PATH. Existence of the non-env entries is checked."""
    if is_windows():
        return _pw.kicad_cli_candidates()
    out = []
    if p := os.environ.get("PCBROUTE_KICAD_CLI"):
        out.append(p)
    if p := shutil.which("kicad-cli"):
        out.append(p)
    if is_macos():
        out += mac.kicad_cli_candidates()
    elif is_wsl():
        wins = glob.glob("/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe")
        out += sorted(wins, key=lambda p: _vkey(p.split("/")[-3]), reverse=True)
    else:
        out += [p for p in ["/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli", *sorted(glob.glob("/opt/kicad*/bin/kicad-cli"))[::-1]]
                if Path(p).exists()]
    return list(dict.fromkeys(out))


def kicad_share_dirs() -> list[str]:
    """KiCad's data dirs (the ones holding footprints/), native first; Windows installs only under WSL."""
    if is_macos():
        return mac.share_dirs()
    if is_windows():
        return _pw.share_dirs()
    c = ["/usr/share/kicad", "/usr/local/share/kicad"]
    if not is_wsl():
        c.append(str(Path.home() / ".var/app/org.kicad.KiCad/data/kicad"))  # shortcut: Flatpak's own share is inside the sandbox
    else:
        c += sorted(glob.glob("/mnt/c/Program Files/KiCad/*/share/kicad"), key=_vkey, reverse=True)
    return c


def kicad_demo_dirs() -> list[str]:
    return mac.demo_dirs() if is_macos() else [f"{d}/demos" for d in kicad_share_dirs()]


def user_kicad_config_dirs() -> list[str]:
    """Per-user KiCad 10 config dirs (fp-lib-table lives here)."""
    if is_macos():
        return mac.user_config_dirs()
    if is_windows():
        return _pw.user_config_dirs()
    c = [str(Path.home() / ".config/kicad/10.0"), str(Path.home() / ".var/app/org.kicad.KiCad/config/kicad/10.0")]
    if is_wsl():
        c += glob.glob("/mnt/c/Users/*/AppData/Roaming/kicad/10.0")
    return c


def third_party_dirs() -> list[str]:
    if is_macos():
        return mac.third_party_dirs()
    if is_windows():
        return _pw.third_party_dirs()
    c = [str(Path.home() / ".local/share/kicad/10.0/3rdparty"),
         str(Path.home() / ".var/app/org.kicad.KiCad/data/kicad/10.0/3rdparty")]
    if is_wsl():
        c += glob.glob("/mnt/c/Users/*/Documents/KiCad/10.0/3rdparty")
    return c


def to_native_path(p: str) -> str:
    """Native Linux: paths are already native (on WSL the UI's to_wsl_path converts C:\\... pasted paths). Windows: see platform_windows."""
    return _pw.to_native_path(p) if is_windows() else p


def _launch(cmds: list[list[str]], arg: str) -> bool:
    for c in cmds:
        if shutil.which(c[0]):
            try:
                subprocess.Popen([*c, arg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except OSError:
                continue
    return False


_NATIVE_OPENERS = [["xdg-open"], ["gio", "open"], ["sensible-browser"]]


def open_url(url: str) -> bool:
    """Default browser. False if nothing could be launched (caller falls back to webbrowser)."""
    if is_macos():
        return _launch([["open"]], url)
    if is_windows():
        return _pw.startfile(url)
    if is_wsl():
        return _launch([["wslview"], ["explorer.exe"]], url) or _launch([["cmd.exe", "/c", "start", ""]], url)
    return _launch(_NATIVE_OPENERS, url)


def open_path(path: str, windows_path: str | None = None) -> bool:
    """Open a folder/file in the desktop's file manager or default app. On WSL explorer.exe gets `windows_path`."""
    if is_macos():
        return _launch([["open"]], path)
    if is_windows():
        return _pw.startfile(path)
    if is_wsl() and windows_path and shutil.which("explorer.exe"):  # explorer.exe exits 1 even on success
        return _launch([["explorer.exe"]], windows_path)
    return _launch(_NATIVE_OPENERS, path)


def job_popen_kwargs() -> dict:
    """Popen kwargs that put a UI job in its own process group (POSIX session / Windows process group)."""
    return _pw.job_popen_kwargs() if is_windows() else {"start_new_session": True}


def terminate_job(proc) -> None:
    """Stop a UI job and its children (the engine, kicad-cli)."""
    if is_windows():
        return _pw.terminate(proc)
    import signal
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        pass


def setup_hint() -> str:
    return "scripts\\setup_env.ps1" if is_windows() else "scripts/setup_env.sh"


def kicad_install_hint() -> str:
    if is_macos():
        return mac.KICAD_HINT
    if is_windows():
        return _pw.KICAD_HINT
    if is_wsl():
        return "Install KiCad 10 on Windows (default folder), or set PCBROUTE_KICAD_CLI to kicad-cli.exe."
    return ("Install KiCad 10: Ubuntu `sudo add-apt-repository ppa:kicad/kicad-10.0-releases`, `sudo apt update`, "
            "`sudo apt install kicad` (other distros, AppImage: https://www.kicad.org/download/linux/), "
            "or set PCBROUTE_KICAD_CLI to the kicad-cli path.")
