"""Native Windows (no WSL): KiCad lookup, folders, opening things, job control, console encoding, the Desktop launcher.

Standard library only; imported by platform_env, which holds the `is_windows()` switch. Everything reads the
environment at call time so tests can point it at a temp dir. See docs/platforms/NATIVE_WINDOWS.md (untested on a real machine).
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

KICAD_HINT = ("Install KiCad 10 for Windows (https://www.kicad.org/download/windows/, default folder, or "
              "`winget install KiCad.KiCad`), or set PCBROUTE_KICAD_CLI to the full path of kicad-cli.exe.")
CREATE_NEW_PROCESS_GROUP = 0x00000200  # subprocess's own constant exists on Windows only
NAME = "pcbroute.cmd"


def _env(name: str) -> str:
    return os.environ.get(name) or ""


def _vkey(s: str):
    return [int(x) for x in re.findall(r"\d+", s)]


def _install_dirs() -> list[Path]:
    """KiCad install folders (...\\KiCad\\10.0), newest first: per-machine (Program Files) and per-user installs."""
    bases = [Path(b) / "KiCad" for b in (_env("ProgramFiles"), _env("ProgramW6432"), _env("ProgramFiles(x86)")) if b]
    if la := _env("LocalAppData"):
        bases.append(Path(la) / "Programs" / "KiCad")
    found = {d for b in bases if b.is_dir() for d in b.iterdir() if d.is_dir() and re.match(r"\d", d.name)}
    return sorted(found, key=lambda d: _vkey(d.name), reverse=True)


def kicad_cli_candidates() -> list[str]:
    out = []
    if p := _env("PCBROUTE_KICAD_CLI"):
        out.append(p)
    if p := shutil.which("kicad-cli"):
        out.append(p)
    out += [str(d / "bin" / "kicad-cli.exe") for d in _install_dirs() if (d / "bin" / "kicad-cli.exe").is_file()]
    return list(dict.fromkeys(out))


def share_dirs() -> list[str]:
    return [str(d / "share" / "kicad") for d in _install_dirs()]


def user_kicad_home() -> Path:
    return Path(_env("USERPROFILE") or Path.home())


def documents_dirs() -> list[Path]:
    """Documents, plus OneDrive-redirected ones (KiCad's default project folder lives here)."""
    h = user_kicad_home()
    return [h / "Documents", *sorted(h.glob("OneDrive*/Documents"))]


def user_config_dirs() -> list[str]:
    return [str(Path(a) / "kicad" / "10.0") for a in [_env("APPDATA")] if a]


def third_party_dirs() -> list[str]:
    return [str(d / "KiCad" / "10.0" / "3rdparty") for d in documents_dirs()]


def start_folder() -> Path:
    for d in documents_dirs():
        if (d / "KiCad").is_dir():
            return d / "KiCad"
    return user_kicad_home()


def to_native_path(p: str) -> str:
    """What a user pastes: quotes, ~, %VAR%, a WSL-style /mnt/c/... path. UNC paths pass through."""
    p = p.strip().strip('"').strip("'")
    if m := re.match(r"^/mnt/([A-Za-z])(?:/(.*))?$", p):
        p = f"{m.group(1).upper()}:\\" + (m.group(2) or "").replace("/", "\\")
    return str(Path(os.path.expandvars(p)).expanduser())


def startfile(target: str) -> bool:
    """Open a URL, folder or file with its Windows default app (a .kicad_pcb opens in KiCad)."""
    try:
        os.startfile(target)  # type: ignore[attr-defined]  # Windows only
        return True
    except (OSError, AttributeError):
        return False


def job_popen_kwargs() -> dict:
    """A UI job gets its own process group (Ctrl+C in the server window does not hit it) and UTF-8 pipes."""
    return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", CREATE_NEW_PROCESS_GROUP),
            "env": {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            "encoding": "utf-8", "errors": "replace"}


def terminate_command(pid: int) -> list[str]:
    """taskkill /T kills the job and its children (engine, kicad-cli); /F because console programs ignore WM_CLOSE."""
    return ["taskkill", "/PID", str(pid), "/T", "/F"]


def terminate(proc) -> None:
    try:
        subprocess.run(terminate_command(proc.pid), capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


def setup_console() -> None:
    """Pipes and redirects default to the ANSI code page (cp1252): a non-ASCII net name would crash print()."""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def platform_row() -> tuple[str, str, str]:
    return ("ok", f"native Windows {platform.version()} (no WSL)",
            "Untested on a real native Windows machine so far: see docs/platforms/NATIVE_WINDOWS.md.")


# --- Desktop launcher (a .cmd, no wsl.exe) ---

def cmd_text(repo: str, python: str) -> str:
    """The launcher text (CRLF). Pure: no I/O. pushd (not cd /d) so a UNC checkout works."""
    for v in (repo, python):
        if not v or any(c in v for c in '"\r\n'):
            raise ValueError(f"cannot put {v!r} in a launcher (empty, or has a double quote or newline)")

    def esc(s: str) -> str:  # cmd.exe expands %VAR% even inside quotes
        return s.replace("%", "%%")

    lines = ["@echo off"]
    if not (repo + python).isascii():  # cmd reads the file in the OEM code page: switch before the paths
        lines.append("chcp 65001 >nul")
    lines += ["set PYTHONUTF8=1", f'pushd "{esc(repo)}"',
              "echo pcbroute is starting, your browser will open; close this window to stop.",
              f'"{esc(python)}" -m pcbroute.cli ui', "if errorlevel 1 pause", ""]
    return "\r\n".join(lines)


def desktop_dirs() -> list[Path]:
    out = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            out.append(Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])))  # follows a OneDrive-redirected Desktop
    except (ImportError, OSError):
        pass
    h = user_kicad_home()
    return out + [h / "Desktop", *sorted(h.glob("OneDrive*/Desktop"))]


def _dest(dest: str | None) -> Path:
    d = Path(dest) if dest else next((d for d in desktop_dirs() if d.is_dir()), None)
    if d is None or not d.is_dir():
        raise SystemExit("pcbroute: cannot find the Desktop folder; pass --dest DIR")
    return d


def make_shortcut(dest: str | None, repo: str, python: str) -> Path:
    p = _dest(dest) / NAME
    text = cmd_text(repo, python)
    p.write_bytes(text.encode("utf-8" if not text.isascii() else "ascii"))
    return p


def remove_shortcut(dest: str | None) -> Path | None:
    p = _dest(dest) / NAME
    if not p.exists():
        return None
    p.unlink()
    return p


# --- GPU choice for the PyTorch build (mirrors Select-Gpu / the index choice in scripts/setup_env.ps1) --------------
TORCH_INDEX = "https://download.pytorch.org/whl/"
INTEL_DRIVER_MIN = "32.0.101.9175"  # the Windows graphics driver PyTorch's Intel page names as validated (newer is fine)
_INTEL_RE = re.compile(r"^Intel\(R\)", re.I)
_INTEL_GPU_RE = re.compile(r"Arc|Graphics|Iris|UHD|Xe", re.I)


def pick_gpu(adapters: list[dict], nvidia_smi_ok: bool) -> dict:
    """adapters: [{"Name":..., "DriverVersion":...}] as Win32_VideoController lists them. NVIDIA (nvidia-smi works)
    wins, then Intel, else cpu. Returns {kind: cuda|xpu|cpu, name, driver}."""
    names = [a for a in adapters if a.get("Name")]
    if nvidia_smi_ok:
        nv = next((a for a in names if "nvidia" in a["Name"].lower()), None)
        return {"kind": "cuda", "name": nv["Name"] if nv else "NVIDIA GPU", "driver": (nv or {}).get("DriverVersion", "")}
    intel = [a for a in names if _INTEL_RE.match(a["Name"]) and _INTEL_GPU_RE.search(a["Name"])]
    if intel:
        a = next((x for x in intel if "arc" in x["Name"].lower()), intel[0])
        return {"kind": "xpu", "name": a["Name"], "driver": a.get("DriverVersion", "")}
    return {"kind": "cpu", "name": "", "driver": ""}


def torch_index(kind: str, cuda_index: str = "cu128", override: str | None = None) -> tuple[str, str]:
    """(kind, index url). An override is a full URL or a suffix (xpu, cpu, cu126); its kind follows its name."""
    if override:
        url = override if override.startswith("http") else TORCH_INDEX + override
        tail = url.rstrip("/").rsplit("/", 1)[-1]
        return ("xpu" if tail == "xpu" else "cpu" if tail == "cpu" else "cuda"), url
    return kind, TORCH_INDEX + {"cuda": cuda_index, "xpu": "xpu", "cpu": "cpu"}[kind]


def driver_older(version: str, minimum: str = INTEL_DRIVER_MIN) -> bool:
    return bool(version) and _vkey(version) < _vkey(minimum)
