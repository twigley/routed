"""Independent DRC via the user's own kicad-cli (KiCad 10 on the Windows host, or a native one)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..platform_env import is_wsl, kicad_cli_candidates

def find_kicad_cli() -> str | None:
    """First of platform_env.kicad_cli_candidates(): $PCBROUTE_KICAD_CLI, PATH, then the platform's usual installs.
    shortcut: a Flatpak KiCad (a command prefix, not one executable) is not supported; see docs/platforms/NATIVE_LINUX.md."""
    c = kicad_cli_candidates()
    return c[0] if c else None


def _is_windows_exe(cli: str) -> bool:
    return cli.lower().endswith(".exe")


def _arg_path(cli: str, p: Path) -> str:
    """Windows kicad-cli.exe needs Windows paths (\\\\wsl.localhost\\... for WSL files)."""
    if not _is_windows_exe(cli) or not is_wsl():  # a native kicad-cli takes plain paths
        return str(p)
    return subprocess.run(["wslpath", "-w", str(p.resolve())], capture_output=True, text=True, check=True).stdout.strip()


def kicad_cli_version(cli: str | None = None) -> str | None:
    cli = cli or find_kicad_cli()
    if not cli:
        return None
    r = subprocess.run([cli, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return r.stdout.strip() or None


# KiCad stops after this many "unconnected items" in one DRC run (its limit for this check is 499; other checks stop
# at 199). A count at the limit is "at least this many", not an exact count.
UNCONNECTED_LIMIT = 499


@dataclass
class DrcResult:
    kicad_version: str
    violations: list[dict]
    unconnected: list[dict]
    raw: dict = field(repr=False)

    @property
    def errors(self) -> list[dict]:
        return [v for v in self.violations if v.get("severity") == "error"]

    @property
    def unconnected_capped(self) -> bool:
        """True when KiCad stopped listing: the real number of open connections is not smaller than the count."""
        return len(self.unconnected) >= UNCONNECTED_LIMIT

    @property
    def clean(self) -> bool:
        """Clean = no error-severity violations and nothing unconnected."""
        return not self.errors and not self.unconnected

    def by_type(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for v in self.violations:
            out[v["type"]] = out.get(v["type"], 0) + 1
        return out


def parse_drc_json(data: dict) -> DrcResult:
    return DrcResult(
        kicad_version=data.get("kicad_version", ""),
        violations=list(data.get("violations", [])),
        unconnected=list(data.get("unconnected_items", [])),
        raw=data,
    )


def stage_project(board: Path, directory: Path, schematic: Path | None = None) -> Path:
    """Make a writable snapshot. KiCad pairs files by basename and resolves sheets relative to their parent."""
    from ..io import sexpr
    from ..io.outputs import COMPANIONS
    dst = directory / (schematic.with_suffix(".kicad_pcb").name if schematic else board.name)
    shutil.copyfile(board, dst)
    for ext in COMPANIONS:
        src = board.with_suffix(ext)
        if src.is_file():
            shutil.copyfile(src, dst.with_suffix(ext))
    if schematic:
        if schematic.suffix != ".kicad_sch":
            raise ValueError("Expected a KiCad schematic (.kicad_sch)")
        root = schematic.resolve().parent
        pending, seen = [schematic.resolve()], set()
        while pending:
            src = pending.pop()
            if src in seen:
                continue
            if not src.is_relative_to(root) or src.suffix != ".kicad_sch":
                raise ValueError(f"Cannot stage sheet outside the schematic project: {src}")
            seen.add(src)
            target = directory / src.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            tree = sexpr.parse(target.read_text(encoding="utf-8-sig"))
            for sheet in tree.children("sheet"):
                name = next((sexpr.unquote(p[2]) for p in sheet.children("property")
                             if sexpr.unquote(p[1]).lower().replace(" ", "") == "sheetfile"), None)
                if not name or Path(name).is_absolute():
                    raise ValueError(f"Unresolved sheet file in {src}")
                pending.append((src.parent / name).resolve())
    return dst


def run_drc(board: Path, cli: str | None = None, timeout: float = 600, save: bool = False,
            *, parity: bool = False, refill: bool | None = None) -> DrcResult:
    """kicad-cli DRC. With PCBROUTE_REFILL_POURS=1 the pours are refilled first; only with `save` (a board pcbroute
    wrote) is the refilled board written back. Never save a user's input or a fixture."""
    cli = cli or find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli not found (set PCBROUTE_KICAD_CLI)")
    board = Path(board)
    with tempfile.TemporaryDirectory(prefix=".drc-", ignore_cleanup_errors=True) as td:  # input may be read-only
        out = Path(td) / "drc.json"
        if refill is None:
            refill = os.environ.get("PCBROUTE_REFILL_POURS") == "1"
        flags = (["--refill-zones"] + (["--save-board"] if save else [])) if refill else []
        if parity:
            flags.append("--schematic-parity")
        cmd = [cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", *flags,
               "-o", _arg_path(cli, out), _arg_path(cli, board)]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if r.returncode or not out.exists():
            raise RuntimeError(f"kicad-cli drc failed ({r.returncode}): {r.stdout}{r.stderr}")
        return parse_drc_json(json.loads(out.read_text(encoding="utf-8")))
