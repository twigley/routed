"""Desktop launcher for `copperway ui`: WSL2 -> a double-clickable .cmd on the Windows Desktop (native Windows: the same,
calling the env python directly); native Linux -> a freedesktop .desktop file in ~/.local/share/applications;
macOS -> copperway.command on the Desktop."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from . import platform_macos, platform_windows
from .platform_env import is_macos, is_windows, is_wsl

NAME = "copperway.cmd"


def cmd_text(distro: str, repo: str, python: str) -> str:
    """The .cmd file text (CRLF). Pure: no I/O."""
    for v in (distro, repo, python):
        if not v or any(c in v for c in '"\r\n'):
            raise ValueError(f"cannot put {v!r} in a launcher (empty, or has a double quote or newline)")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", distro):  # wsl.exe -d takes the name unquoted (quotes are taken literally)
        raise ValueError(f"unsupported distro name {distro!r}")
    bash = f"cd {shlex.quote(repo)} && {shlex.quote(python)} -m copperway.cli ui"

    def esc(s: str) -> str:  # cmd.exe expands %VAR% even inside quotes
        return s.replace("%", "%%")

    lines = [
        "@echo off",
        "echo Copperway is starting, your browser will open; close this window to stop.",
        f'wsl.exe -d {esc(distro)} -e bash -lc "{esc(bash)}"',
        "if errorlevel 1 pause",
        "",
    ]
    return "\r\n".join(lines)


DESKTOP_NAME = "copperway.desktop"
_RESERVED = set(" \t\n\"'\\><~|&;$*?#()`")


def desktop_exec_arg(s: str) -> str:
    """One Exec argument per the Desktop Entry spec: a literal % is %%; with reserved chars it is double-quoted,
    with " ` $ \\ backslash-escaped for the command parser, then every \\ doubled for the string parser."""
    s = s.replace("%", "%%")
    if not _RESERVED & set(s):
        return s
    s = "".join("\\" + c if c in '"`$\\' else c for c in s)
    return '"' + s.replace("\\", "\\\\") + '"'


def desktop_text(repo: str, python: str) -> str:
    """The .desktop file text. Pure: no I/O."""
    for v in (repo, python):
        if not v or "\n" in v or "\r" in v:
            raise ValueError(f"cannot put {v!r} in a launcher (empty, or has a newline)")
    return "\n".join([
        "[Desktop Entry]", "Type=Application", "Name=copperway",
        "Comment=Place and route a KiCad board in your browser",
        f"Exec={desktop_exec_arg(python)} -m copperway.cli ui",
        "Path=" + repo.replace("\\", "\\\\"), "Terminal=true", "Categories=Development;Electronics;", ""])


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()


def windows_desktop() -> Path | None:
    """The Windows Desktop as a WSL path; checks OneDrive-redirected Desktops too."""
    try:
        prof = _run(["cmd.exe", "/c", "echo %USERPROFILE%"]).replace("\r", "")
        home = Path(_run(["wslpath", prof])) if prof else None
    except (OSError, subprocess.SubprocessError):
        return None
    if not home:
        return None
    for d in (home / "Desktop", home / "OneDrive" / "Desktop", *sorted(home.glob("OneDrive*/Desktop"))):
        if d.is_dir():
            return d
    return None


def _dest(dest: str | None) -> Path:
    d = Path(dest) if dest else windows_desktop()
    if d is None or not d.is_dir():
        raise SystemExit("copperway: cannot find the Windows Desktop; pass --dest DIR (e.g. /mnt/c/Users/<you>/Desktop)")
    return d


def _desktop_file(dest: str | None) -> Path:
    return (Path(dest) if dest else Path.home() / ".local/share/applications") / DESKTOP_NAME


def make_shortcut(dest: str | None = None) -> Path:
    repo = Path(__file__).resolve().parent.parent
    if is_macos():
        return platform_macos.write_command(dest, str(repo), sys.executable)
    if is_windows():
        return platform_windows.make_shortcut(dest, str(repo), sys.executable)
    if not is_wsl():
        p = _desktop_file(dest)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(desktop_text(str(repo), sys.executable), encoding="utf-8")
        return p
    d = _dest(dest)
    p = d / NAME
    p.write_bytes(cmd_text(os.environ.get("WSL_DISTRO_NAME", "Ubuntu"), str(repo), sys.executable).encode("utf-8"))
    return p


def remove_shortcut(dest: str | None = None) -> Path | None:
    if is_windows():
        return platform_windows.remove_shortcut(dest)
    p = platform_macos.command_file(dest) if is_macos() else _desktop_file(dest) if not is_wsl() else _dest(dest) / NAME
    if not p.exists():
        return None
    p.unlink()
    return p
