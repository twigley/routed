"""Folder browsing, project resolution and Windows/WSL path helpers for the UI server (stdlib only)."""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .. import platform_windows
from ..platform_env import is_windows, is_wsl
from . import to_wsl_path

KINDS = {".kicad_sch": "sch", ".kicad_pcb": "pcb", ".kicad_pro": "pro"}
MAX_ENTRIES = 500


def windows_users() -> list[Path]:
    if not is_wsl():
        return []
    root = Path("/mnt/c/Users")
    skip = {"public", "default", "default user", "all users"}
    try:
        return sorted(p for p in root.iterdir() if p.is_dir() and p.name.lower() not in skip)
    except OSError:
        return []


def start_folder() -> Path:
    if is_windows():
        return platform_windows.start_folder()
    for u in windows_users():
        try:
            if (d := u / "Documents" / "KiCad").is_dir():
                return d
        except PermissionError:  # WSL can list a profile without access to its Documents folder.
            continue
    if (d := Path.home() / "Documents" / "KiCad").is_dir():  # native KiCad's default project folder
        return d
    return Path.home()


def win_path(p: str | Path) -> str | None:
    """The path as Windows Explorer would show it (wslpath -w, else \\\\wsl.localhost\\<distro>\\...); None off WSL."""
    p = str(p)
    if is_windows():
        return p  # already a Windows path
    if not is_wsl():
        return None
    if m := re.match(r"^/mnt/([a-z])(/.*)?$", p):
        return f"{m.group(1).upper()}:" + (m.group(2) or "\\").replace("/", "\\")
    try:
        r = subprocess.run(["wslpath", "-w", p], capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    if d := os.environ.get("WSL_DISTRO_NAME"):
        return f"\\\\wsl.localhost\\{d}" + p.replace("/", "\\")
    return None


def _shown(p: Path) -> str:
    return win_path(p) if str(p).startswith("/mnt/") else str(p)


def has_tracks(pcb: Path) -> bool:
    try:
        return bool(re.search(r"^\s*\((?:segment|arc|via)\b", pcb.read_text(encoding="utf-8", errors="replace"), re.M))
    except OSError:
        return False


def resolve(path: str) -> tuple[dict | None, str | None]:
    """A folder, .kicad_sch or .kicad_pcb -> (project, None) or (None, plain-words problem).
    project = {name, dir, sch, pcb, pro, note, tracks}; sch+pcb means 'place on that floorplan'; pcb alone = route only."""
    p = Path(to_wsl_path(path or ""))
    if not p.exists():
        return None, f"I cannot find {path}. If it is on drive C: use a path like C:\\Users\\you\\KiCad\\board."
    if p.is_file():
        if p.suffix not in KINDS:
            return None, "Choose a folder, a .kicad_sch (schematic) or a .kicad_pcb (board)."
        d, stem = p.parent, p.stem
        if p.suffix == ".kicad_pcb":
            sch = None                       # a board picked on its own: route it, do not place anything
            pcb, pro = p, d / f"{stem}.kicad_pro"
        else:
            sch, pcb, pro = (p if p.suffix == ".kicad_sch" else d / f"{stem}.kicad_sch"), d / f"{stem}.kicad_pcb", d / f"{stem}.kicad_pro"
    else:
        d = p
        files = {k: sorted(x for x in d.iterdir() if x.suffix == s and not x.name.startswith(("~", ".", "_autosave")))
                 for s, k in KINDS.items()} if os.access(d, os.R_OK) else {"sch": [], "pcb": [], "pro": []}
        pro = files["pro"][0] if len(files["pro"]) == 1 else None
        stem = pro.stem if pro else (files["sch"][0].stem if len(files["sch"]) == 1 else
                                     files["pcb"][0].stem if len(files["pcb"]) == 1 and not files["sch"] else None)
        if stem is None and (files["sch"] or files["pcb"] or files["pro"]):
            return None, "This folder holds several KiCad projects. Pick one schematic or board file instead."
        if stem is None:
            return None, "No KiCad files in this folder (looking for .kicad_sch and .kicad_pcb)."
        sch = d / f"{stem}.kicad_sch" if (d / f"{stem}.kicad_sch").is_file() else None
        pcb = d / f"{stem}.kicad_pcb" if (d / f"{stem}.kicad_pcb").is_file() else None
    sch = sch if sch and sch.is_file() else None
    pcb = pcb if pcb and pcb.is_file() else None
    pro = pro if pro and pro.is_file() else None
    if sch and pcb:
        note = "schematic and floorplan found: parts will be placed inside your outline, then routed"
        if has_tracks(pcb):
            note += " (tracks already in the floorplan will be removed)"
    elif sch:
        note = ("no board file: Copperway will size the board outline itself (2 copper layers). For a board of your own shape and size, draw the outline in KiCad first (File > New board, save it next to the schematic)")
    elif pcb:
        note = "a routed board: will route only" if has_tracks(pcb) else "a board with parts placed: will route only"
    else:
        return None, "No KiCad files found there."
    return {"name": stem, "dir": str(d), "sch": str(sch) if sch else None, "pcb": str(pcb) if pcb else None,
            "pro": str(pro) if pro else None, "note": note,
            "tracks": bool(pcb and not sch and has_tracks(pcb))}, None


def listing(path: str) -> tuple[dict, int]:
    p = Path(to_wsl_path(path)) if path else start_folder()
    if not p.is_dir():
        return {"error": "That is not a folder."}, 400
    try:
        kids = sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))
    except OSError:
        return {"error": "I cannot open that folder."}, 403
    ents = []
    for c in kids:
        if c.name.startswith((".", "~", "_autosave")) or c.name.endswith((".lck", "-bak")):
            continue
        try:
            kind = "dir" if c.is_dir() else KINDS.get(c.suffix)
        except OSError:
            continue
        if kind:
            ents.append({"name": c.name, "kind": kind, "path": str(c)})
        if len(ents) >= MAX_ENTRIES:
            break
    proj, _ = resolve(str(p)) if any(e["kind"] != "dir" for e in ents) else (None, None)
    return {"path": str(p), "display": _shown(p), "parent": str(p.parent) if p.parent != p else None,
            "entries": ents, "project": proj}, 200
