"""Windows desktop launcher for `pcbroute ui` (a double-clickable .cmd that starts it inside WSL)."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

NAME = "pcbroute.cmd"


def cmd_text(distro: str, repo: str, python: str) -> str:
    """The .cmd file text (CRLF). Pure: no I/O."""
    for v in (distro, repo, python):
        if not v or any(c in v for c in '"\r\n'):
            raise ValueError(f"cannot put {v!r} in a launcher (empty, or has a double quote or newline)")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", distro):  # wsl.exe -d takes the name unquoted (quotes are taken literally)
        raise ValueError(f"unsupported distro name {distro!r}")
    bash = f"cd {shlex.quote(repo)} && {shlex.quote(python)} -m pcbroute.cli ui"

    def esc(s: str) -> str:  # cmd.exe expands %VAR% even inside quotes
        return s.replace("%", "%%")

    lines = [
        "@echo off",
        "echo pcbroute is starting, your browser will open; close this window to stop.",
        f'wsl.exe -d {esc(distro)} -e bash -lc "{esc(bash)}"',
        "if errorlevel 1 pause",
        "",
    ]
    return "\r\n".join(lines)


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
        raise SystemExit("pcbroute: cannot find the Windows Desktop; pass --dest DIR (e.g. /mnt/c/Users/<you>/Desktop)")
    return d


def make_shortcut(dest: str | None = None) -> Path:
    d = _dest(dest)
    repo = Path(__file__).resolve().parent.parent
    p = d / NAME
    p.write_bytes(cmd_text(os.environ.get("WSL_DISTRO_NAME", "Ubuntu"), str(repo), sys.executable).encode("utf-8"))
    return p


def remove_shortcut(dest: str | None = None) -> Path | None:
    p = _dest(dest) / NAME
    if not p.exists():
        return None
    p.unlink()
    return p
