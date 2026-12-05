"""Independent DRC via the user's own kicad-cli (KiCad 10 on the Windows host, or a native one)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

WIN_KICAD_GLOB = "/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe"


def find_kicad_cli() -> str | None:
    """$PCBROUTE_KICAD_CLI, then a native kicad-cli on PATH, then the newest Windows install."""
    if p := os.environ.get("PCBROUTE_KICAD_CLI"):
        return p
    if p := shutil.which("kicad-cli"):
        return p
    wins = sorted(Path("/").glob(WIN_KICAD_GLOB.lstrip("/")), key=lambda p: _vkey(p.parts[-3]))
    return str(wins[-1]) if wins else None


def _vkey(s: str):
    return [int(x) for x in re.findall(r"\d+", s)]


def _is_windows_exe(cli: str) -> bool:
    return cli.lower().endswith(".exe")


def _arg_path(cli: str, p: Path) -> str:
    """Windows kicad-cli.exe needs Windows paths (\\\\wsl.localhost\\... for WSL files)."""
    if not _is_windows_exe(cli):
        return str(p)
    return subprocess.run(["wslpath", "-w", str(p.resolve())], capture_output=True, text=True, check=True).stdout.strip()


def kicad_cli_version(cli: str | None = None) -> str | None:
    cli = cli or find_kicad_cli()
    if not cli:
        return None
    r = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=60)
    return r.stdout.strip() or None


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


def run_drc(board: Path, cli: str | None = None, timeout: float = 600, save: bool = False) -> DrcResult:
    """kicad-cli DRC. With PCBROUTE_REFILL_POURS=1 the pours are refilled first; only with `save` (a board pcbroute
    wrote) is the refilled board written back. Never save a user's input or a fixture."""
    cli = cli or find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli not found (set PCBROUTE_KICAD_CLI)")
    board = Path(board)
    with tempfile.TemporaryDirectory(dir=board.parent, prefix=".drc-") as td:
        out = Path(td) / "drc.json"
        refill = (["--refill-zones"] + (["--save-board"] if save else [])
                  if os.environ.get("PCBROUTE_REFILL_POURS") == "1" else [])  # see worker.copper_zones
        cmd = [cli, "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", *refill,
               "-o", _arg_path(cli, out), _arg_path(cli, board)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if not out.exists():
            raise RuntimeError(f"kicad-cli drc failed ({r.returncode}): {r.stdout}{r.stderr}")
        return parse_drc_json(json.loads(out.read_text(encoding="utf-8")))
