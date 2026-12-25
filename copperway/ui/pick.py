"""A native file or folder dialog on the machine that runs the UI (stdlib only).
A web page cannot read the full path of a file the user picks, so the server opens the dialog itself.
WSL and Windows: PowerShell with System.Windows.Forms. macOS: osascript. Linux: zenity, kdialog or tkinter."""
from __future__ import annotations

import base64
import shutil
import subprocess
import sys
import threading

from ..platform_env import is_macos, is_windows, is_wsl

PATTERNS = ("*.kicad_pro", "*.kicad_sch", "*.kicad_pcb")
WAIT_S = 600  # the user may leave the dialog open a long time
LOCK = threading.Lock()

_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$dir = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%(start)s'))
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
if ('%(kind)s' -eq 'folder') {
  $d = New-Object System.Windows.Forms.FolderBrowserDialog
  $d.Description = 'Choose your KiCad project folder'
  if ([IO.Directory]::Exists($dir)) { $d.SelectedPath = $dir }
  if ($d.ShowDialog($owner) -eq 'OK') { Write-Output $d.SelectedPath }
} else {
  $d = New-Object System.Windows.Forms.OpenFileDialog
  $d.Title = 'Choose a KiCad file'
  $d.Filter = 'KiCad files (*.kicad_pro;*.kicad_sch;*.kicad_pcb)|*.kicad_pro;*.kicad_sch;*.kicad_pcb|All files (*.*)|*.*'
  if ([IO.Directory]::Exists($dir)) { $d.InitialDirectory = $dir }
  if ($d.ShowDialog($owner) -eq 'OK') { Write-Output $d.FileName }
}
"""

_TK = r"""
import sys
from tkinter import Tk, filedialog
r = Tk(); r.withdraw(); r.attributes("-topmost", True)
kind, start = sys.argv[1:3]
kw = {"initialdir": start} if start else {}
p = filedialog.askdirectory(**kw) if kind == "folder" else filedialog.askopenfilename(
    filetypes=[("KiCad files", " ".join(sys.argv[3:])), ("All files", "*")], **kw)
print(p or "")
"""


def _powershell(kind: str, start: str) -> list[str] | None:
    exe = shutil.which("powershell.exe") or shutil.which("powershell")
    if not exe:
        return None
    script = _PS % {"kind": kind, "start": base64.b64encode(start.encode()).decode()}  # base64: no quoting problems
    return [exe, "-NoProfile", "-STA", "-NonInteractive", "-Command", script]


def _command(kind: str, start: str) -> list[str] | None:
    if is_windows() or is_wsl():
        return _powershell(kind, start)
    if is_macos():
        what = ('choose folder with prompt "Choose your KiCad project folder"' if kind == "folder" else
                'choose file of type {"kicad_pro", "kicad_sch", "kicad_pcb"} with prompt "Choose a KiCad file"')
        return ["osascript", "-e", f"POSIX path of ({what})"]
    if shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", "--title=Choose a KiCad " + ("folder" if kind == "folder" else "file")]
        if kind == "folder":
            cmd.append("--directory")
        else:
            cmd += ["--file-filter=KiCad files | " + " ".join(PATTERNS), "--file-filter=All files | *"]
        return cmd + ([f"--filename={start.rstrip('/')}/"] if start else [])
    if shutil.which("kdialog"):
        if kind == "folder":
            return ["kdialog", "--getexistingdirectory", start or "."]
        return ["kdialog", "--getopenfilename", start or ".", "KiCad files (" + " ".join(PATTERNS) + ")"]
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return None
    return [sys.executable, "-c", _TK, kind, start, *PATTERNS]


def pick(kind: str, start: str = "") -> dict:
    """{"ok": True, "path": str | None} (None: the user cancelled) or {"ok": False, "error": text}."""
    if kind not in ("file", "folder"):
        return {"ok": False, "error": "Bad request."}
    cmd = _command(kind, start[:1000])
    if not cmd:
        return {"ok": False, "error": "This computer has no file dialog that Copperway can open. Paste the path instead."}
    if not LOCK.acquire(blocking=False):
        return {"ok": False, "error": "A file dialog is already open."}
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=WAIT_S)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "error": "The file dialog did not open. Paste the path instead."}
    finally:
        LOCK.release()
    out = r.stdout.decode("utf-8", "replace").lstrip("﻿").strip()
    if out:
        return {"ok": True, "path": out.splitlines()[-1].strip()}
    # an empty answer is a cancel; a crash with an error message is not
    if r.returncode not in (0, 1) and r.stderr.strip():
        return {"ok": False, "error": "The file dialog failed. Paste the path instead."}
    return {"ok": True, "path": None}
