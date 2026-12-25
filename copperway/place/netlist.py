"""Schematic -> netlist (KiCad's own `kicad-cli sch export netlist`, kicadsexpr format) -> parts and nets."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..io import sexpr
from ..verify.drc_kicad import _arg_path, find_kicad_cli
from .kicad import message, run_cli


@dataclass
class Part:
    ref: str
    value: str
    footprint: str                 # "Lib:Name"
    path: str                      # schematic symbol path, links the footprint to its symbol ("/<sheet uuids>/<uuid>")
    sheetname: str = ""
    sheetfile: str = ""
    pins: dict[str, tuple[str, str, str]] = field(default_factory=dict)  # pin -> (net, pintype, pinfunction)
    fields: dict[str, str] = field(default_factory=dict)  # symbol fields (Datasheet, MPN ...), copied to the footprint


@dataclass
class Netlist:
    parts: dict[str, Part]
    nets: dict[str, list[tuple[str, str]]]  # net -> [(ref, pin)]


class NetlistError(RuntimeError):
    """The netlist does not hold all parts of the schematic, or a sheet file is missing."""


def export(sch: Path, out: Path, cli: str | None = None, stop: float | None = None) -> Path:
    """Write the netlist of a schematic to `out`, and replace an older file there only when the export succeeds."""
    cli = cli or find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli (KiCad 10) not found: needed to read the schematic (set COPPERWAY_KICAD_CLI)")
    fresh = Path(tempfile.mkdtemp(prefix="export-", dir=out.parent)) / out.name
    try:
        r = run_cli([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", _arg_path(cli, fresh),
                     _arg_path(cli, sch)], "netlist export", 120, stop=stop)
        if r.returncode or not fresh.is_file() or not fresh.stat().st_size:
            raise RuntimeError(f"The netlist export of {sch} failed (kicad-cli exit code {r.returncode}): {message(r)}")
        fresh.replace(out)
    finally:
        shutil.rmtree(fresh.parent, ignore_errors=True)
    return out


def _is_no(node, head) -> bool:
    c = node.child(head)
    return c is not None and len(c) > 1 and c[1] == "no"


def _property(node, *names) -> str:
    return next((sexpr.unquote(p[2]) for p in node.children("property") if sexpr.unquote(p[1]) in names), "")


def references(sch: Path) -> dict[str, tuple[str, Path, bool]]:
    """Read the schematic files themselves (KiCad 6 and newer): reference -> (sheet name, sheet file, whether the
    file has the definition of the symbol) of each part that the netlist must hold. A sheet that is used more than
    once counts once for each use. The netlist has no power symbols (their references start with "#") and no symbol
    or sheet that is excluded from the board."""
    sch, files, out = Path(os.path.abspath(sch)), {}, {}

    def load(path: Path, name: str):
        if path not in files:
            if not path.is_file():
                raise NetlistError(f"The schematic uses the sheet {name}, but its file {path} does not exist.")
            try:
                files[path] = sexpr.parse(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, IndexError) as exc:
                raise NetlistError(f"Could not read the file {path} of the sheet {name}: {exc}") from exc
        return files[path]

    root = load(sch, "/")
    table = root.child("symbol_instances")  # KiCad 6 keeps the references of all sheets here
    old = {sexpr.unquote(p[1]): _val(p, "reference") for p in (table.children("path") if table is not None else [])}

    def walk(path: Path, name: str, ids: tuple, above: tuple):
        """ids: the uuids of the sheets down to this one (that of the root file first)."""
        page = load(path, name)
        here = "/" + "/".join(ids)
        library = page.child("lib_symbols")
        known = {sexpr.unquote(s[1]) for s in (library.children("symbol") if library is not None else [])}
        for sym in page.children("symbol"):
            if _is_no(sym, "on_board"):
                continue
            uses = sym.child("instances")
            ref = next((_val(p, "reference") for project in (uses.children("project") if uses is not None else [])
                        for p in project.children("path") if sexpr.unquote(p[1]) == here), "")
            ref = ref or old.get("/" + "/".join((*ids[1:], _val(sym, "uuid"))), "") or _property(sym, "Reference")
            if ref and not ref.startswith("#"):
                out.setdefault(ref, (name, path, (_val(sym, "lib_name") or _val(sym, "lib_id")) in known))
        for sheet in page.children("sheet"):
            file = _property(sheet, "Sheetfile", "Sheet file").replace("\\", "/")
            file = re.sub(r"\$\{(\w+)\}", lambda m: {**os.environ, "KIPRJMOD": str(sch.parent)}.get(m[1], m[0]), file)
            child = Path(os.path.normpath(path.parent / file))
            label = f"{name}{_property(sheet, 'Sheetname', 'Sheet name')}/"
            if child in above:
                raise NetlistError(f"The sheet {label} ({child}) contains itself.")
            if not _is_no(sheet, "on_board"):
                walk(child, label, (*ids, _val(sheet, "uuid")), (*above, child))

    walk(sch, "/", (_val(root, "uuid"),), (sch,))
    return out


def _lost(want: dict[str, tuple[str, Path, bool]], nl: "Netlist") -> str:
    """Text that names the parts of the schematic that the netlist does not hold ("" when all are there)."""
    by_sheet: dict[tuple[str, Path], list[str]] = {}
    for ref, (*sheet, _) in want.items():
        if ref not in nl.parts:
            by_sheet.setdefault(tuple(sheet), []).append(ref)
    lines = []
    for (name, path), refs in sorted(by_sheet.items()):
        whole = not any(ref in nl.parts for ref, sheet in want.items() if sheet[:2] == (name, path))
        lines.append(f"{'all parts' if whole else 'parts'} of the sheet {name} ({path.name}): "
                     + ", ".join(sorted(refs)[:20]) + (f" and {len(refs) - 20} more" if len(refs) > 20 else ""))
    orphans = sorted(ref for ref, sheet in want.items() if ref not in nl.parts and not sheet[2])
    if orphans:  # KiCad draws "??" for such a symbol, and leaves it out of the netlist
        lines.append(f"the schematic file has no symbol definition for {', '.join(orphans[:20])}: select a library "
                     "symbol for it in KiCad")
    return "; ".join(lines)


def _val(n, head, default=""):
    c = n.child(head) if n is not None else None
    return sexpr.unquote(c[1]) if c is not None and len(c) > 1 else default


def parse(path: Path) -> Netlist:
    root = sexpr.parse(Path(path).read_text(encoding="utf-8"))
    parts: dict[str, Part] = {}
    for c in root.child("components").children("comp"):
        props = {_val(p, "name"): _val(p, "value") for p in c.children("property")}
        sp = c.child("sheetpath")
        ref = _val(c, "ref")
        fl = c.child("fields")
        fields = {_val(f, "name"): (sexpr.unquote(f[2]) if len(f) > 2 and isinstance(f[2], str) else "")
                  for f in (fl.children("field") if fl is not None else [])}
        parts[ref] = Part(ref, _val(c, "value"), _val(c, "footprint"), _val(sp, "tstamps", "/") + _val(c, "tstamps"),
                          _val(sp, "names", "/"), props.get("Sheetfile", ""),
                          fields={k: v for k, v in fields.items() if k not in ("Footprint", "Reference", "Value")})
    nets: dict[str, list[tuple[str, str]]] = {}
    for n in root.child("nets").children("net"):
        name = _val(n, "name")
        for node in n.children("node"):
            ref, pin = _val(node, "ref"), _val(node, "pin")
            nets.setdefault(name, []).append((ref, pin))
            if ref in parts:
                parts[ref].pins[pin] = (name, _val(node, "pintype"), _val(node, "pinfunction"))
    return Netlist(parts, nets)


def from_schematic(sch: Path, workdir: Path, stop: float | None = None) -> Netlist:
    """The netlist of a schematic, compared with the schematic files. When KiCad cannot read a sheet, it leaves the
    sheet out, gives exit code 0 and prints nothing. A board without those parts must not follow."""
    sch, workdir = Path(sch), Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    want = references(sch) if sch.suffix == ".kicad_sch" else {}  # a KiCad 5 .sch has another format: not compared
    out = workdir / (sch.stem + ".net")
    for _ in range(2):
        nl = parse(export(sch, out, stop=stop))
        lost = _lost(want, nl)
        if not lost:
            return nl
    out.unlink(missing_ok=True)
    raise NetlistError(f"The netlist that kicad-cli made of {sch} is not complete. Missing: {lost}. Two exports gave "
                       "this result. Open the schematic in KiCad, make sure that each sheet opens, and try again.")
