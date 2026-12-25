"""Prototype friendly front end: `python -m copperway.ui.doctor` and `python -m copperway.ui`. Standard library only."""
import re
from pathlib import Path

from ..platform_env import is_windows, is_wsl, to_native_path


def to_wsl_path(p: str) -> str:
    """Accept what a Windows user pastes: quotes, C:\\Users\\..., \\\\wsl.localhost\\Distro\\home\\... -> a WSL path."""
    p = p.strip().strip('"').strip("'")
    if is_windows():
        return to_native_path(p)
    if not is_wsl():  # native Linux: C:\ and \\wsl.localhost paths mean nothing, pass through
        return to_native_path(str(Path(p).expanduser()))
    if m := re.match(r"^\\\\(?:wsl\.localhost|wsl\$)\\[^\\]+(.*)$", p, re.I):
        return m.group(1).replace("\\", "/") or "/"
    if m := re.match(r"^([A-Za-z]):[\\/](.*)$", p):
        return f"/mnt/{m.group(1).lower()}/" + m.group(2).replace("\\", "/")
    return str(Path(p).expanduser())


def check_input(p: str) -> str | None:
    """None if p is a board or schematic Copperway can take, else a plain-words problem."""
    f = Path(p)
    if not f.exists():
        return f"I cannot find {p}. If it is on drive C: paste it as C:\\Users\\you\\...\\board.kicad_pcb."
    if f.suffix not in (".kicad_pcb", ".kicad_sch"):
        return "Choose a .kicad_pcb (board) or .kicad_sch (schematic) file."
    return None
