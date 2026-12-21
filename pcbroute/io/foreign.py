"""Import a board from another tool with `kicad-cli pcb import` (input only), then check the result.

KiCad writes a .kicad_pcb and, for most formats, no design rules. This module copies the source to a temporary
folder (KiCad writes files next to it), runs the import, keeps any rule files that KiCad wrote, and returns
plain-words warnings about what is missing. It never invents rules.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import sexpr

# `--format auto` reads more than the help text lists (Allegro, EasyEDA, gEDA); see docs/design/INTEGRATION_OPTIONS.md
FOREIGN_SUFFIXES = (".brd", ".pcbdoc", ".asc", ".pcb", ".json", ".zip")
_RULE_SUFFIXES = (".kicad_pro", ".kicad_dru")


class BoardImportError(RuntimeError):
    """The import cannot run or failed. The message says what to do."""


@dataclass
class ImportResult:
    board: Path
    warnings: list[str] = field(default_factory=list)
    rules_from: list[str] = field(default_factory=list)  # rule files that came from the import
    stats: dict = field(default_factory=dict)
    report: dict = field(default_factory=dict)


def is_foreign_board(path: str | Path) -> bool:
    return Path(path).suffix.lower() in FOREIGN_SUFFIXES


def _arg(cli: str, p: Path) -> str:
    from ..verify.drc_kicad import _arg_path
    return _arg_path(cli, p)


def require_import(cli: str) -> None:
    """Raise with a plain message when this kicad-cli has no `pcb import` (KiCad 9 and older)."""
    from ..verify.drc_kicad import kicad_cli_version
    r = subprocess.run([cli, "pcb", "import", "--help"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60)
    if r.returncode != 0 or "import" not in (r.stdout or "").lower():
        ver = kicad_cli_version(cli) or "unknown version"
        raise BoardImportError(f"This kicad-cli ({ver}) cannot import boards: it has no `pcb import` command. "
                           "Install KiCad 10 or newer, or set PCBROUTE_KICAD_CLI to its kicad-cli.")


def import_board(src: str | Path, out_dir: str | Path, cli: str | None = None) -> ImportResult:
    from ..verify.drc_kicad import find_kicad_cli
    src, out_dir = Path(src), Path(out_dir)
    if not src.is_file():
        raise BoardImportError(f"Board file not found: {src}")
    cli = cli or find_kicad_cli()
    if not cli:
        raise BoardImportError(f"Cannot import {src.name}: kicad-cli was not found. Install KiCad 10 or newer, or set "
                           "PCBROUTE_KICAD_CLI to its kicad-cli.")
    require_import(cli)
    with tempfile.TemporaryDirectory(prefix="pcbroute-import-") as td:
        tmp = Path(td)
        local = tmp / src.name
        shutil.copy2(src, local)
        dest = tmp / (src.stem + ".kicad_pcb")
        rep_file = tmp / "import_report.json"
        r = subprocess.run([cli, "pcb", "import", _arg(cli, local), "-o", _arg(cli, dest), "--report-format", "json",
                            "--report-file", _arg(cli, rep_file)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        report = {}
        if rep_file.exists():
            try:
                report = json.loads(rep_file.read_text(encoding="utf-8"))
            except ValueError:
                report = {}
        if r.returncode != 0 or not dest.exists():
            detail = "; ".join(str(e) for e in report.get("errors", [])) or (r.stderr or r.stdout).strip()[-300:]
            hint = " A zip archive with several boards cannot be imported: split it and import one board." \
                if src.suffix.lower() == ".zip" else ""
            raise BoardImportError(f"kicad-cli could not import {src.name}: {detail or 'no message'}.{hint}")
        out_dir.mkdir(parents=True, exist_ok=True)
        board = out_dir / dest.name
        shutil.copy2(dest, board)
        carried = []
        for sfx in _RULE_SUFFIXES:  # the PADS import writes a .kicad_dru next to the source file
            for cand in (dest.with_suffix(sfx), local.with_suffix(sfx)):
                if cand.exists():
                    shutil.copy2(cand, board.with_suffix(sfx))
                    carried.append(board.with_suffix(sfx).name)
                    break
    res = ImportResult(board=board, rules_from=carried, report=report)
    res.warnings = check_import(board, report, carried)
    res.stats = {**report.get("statistics", {}), "source_format": report.get("source_format")}
    (out_dir / "import_report.json").write_text(json.dumps(
        {"source": str(src), "board": str(board), "kicad_report": report, "rules_from_import": carried,
         "warnings": res.warnings}, indent=2), encoding="utf-8")
    return res


def _net_names(node) -> set[str]:
    """Every non-empty net name in the board. KiCad 10 writes `(net "name")`, older files `(net 3 "name")`."""
    names = set()
    for c in node:
        if isinstance(c, sexpr.Node):
            if c.head == "net" and len(c) >= 2 and isinstance(c[-1], str) and c[-1].startswith('"') and sexpr.unquote(c[-1]):
                names.add(sexpr.unquote(c[-1]))
            else:
                names |= _net_names(c)
    return names


def check_import(board: Path, report: dict, carried: list[str]) -> list[str]:
    """Plain-words warnings about what the import lacks. Reads the board and the carried rule files."""
    from ..router.board import Rules
    w: list[str] = [f"KiCad: {m}" for m in report.get("warnings", [])]
    root = sexpr.parse(board.read_text(encoding="utf-8"))
    if not _net_names(root):
        w.append("The board has no nets. The router has nothing to connect. Check that the source file holds connections.")
    on_edge = any(c.child("layer") is not None and sexpr.unquote(c.child("layer")[1]) == "Edge.Cuts"
                  for c in root[1:] if isinstance(c, sexpr.Node) and c.head and c.head.startswith("gr_"))
    if not on_edge:
        w.append("The board has no outline on Edge.Cuts. Draw a closed outline before you route.")
    if '"UNDEFINED"' in board.read_text(encoding="utf-8"):
        w.append("Some items are on an undefined layer. KiCad cannot run DRC on them until you move them to a real layer.")
    widths = [float(c.child("width")[1]) for c in root.children("segment") if c.child("width") is not None]
    d = Rules()
    if ".kicad_pro" not in " ".join(carried):
        w.append(f"The import gave no design rules (no net classes, no board minimums). pcbroute uses its own defaults: "
                 f"clearance {d.clearance:g} mm, track {d.track:g} mm, via {d.via_d:g} mm with a {d.via_drill:g} mm hole. "
                 "These are not the rules of the designer. Add a .kicad_pro file next to the imported board, or set the rules in KiCad.")
        if widths and min(widths) < d.clearance:
            w.append(f"The board has tracks as thin as {min(widths):g} mm, below the default clearance of {d.clearance:g} mm. "
                     "The original rules were probably tighter than the defaults.")
    else:
        pro = board.with_suffix(".kicad_pro")
        if pro.exists():
            try:
                data = json.loads(pro.read_text(encoding="utf-8"))
            except ValueError:
                data = {}
            classes = data.get("net_settings", {}).get("classes", [])
            if len([c for c in classes if c.get("name") != "Default"]) == 0:
                w.append("The imported rules have only the Default net class. Wider power tracks and pair rules are not set.")
            if not (data.get("board", {}).get("design_settings", {}).get("rules") or {}):
                w.append("The imported project has no board minimums. pcbroute takes the missing ones from its defaults.")
    if board.with_suffix(".kicad_dru").exists():
        w.append("A custom rules file (.kicad_dru) came with the import. Check that its rules match the original design.")
    return w
