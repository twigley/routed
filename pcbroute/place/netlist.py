"""Schematic -> netlist (KiCad's own `kicad-cli sch export netlist`, kicadsexpr format) -> parts and nets."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..io import sexpr
from ..verify.drc_kicad import _arg_path, find_kicad_cli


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


def export(sch: Path, out: Path, cli: str | None = None) -> Path:
    cli = cli or find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli (KiCad 10) not found: needed to read the schematic (set PCBROUTE_KICAD_CLI)")
    r = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", _arg_path(cli, out),
                        _arg_path(cli, sch)], capture_output=True, text=True, timeout=600)
    if not out.exists():
        raise RuntimeError(f"netlist export failed ({r.returncode}): {r.stdout}{r.stderr}")
    return out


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


def from_schematic(sch: Path, workdir: Path) -> Netlist:
    workdir.mkdir(parents=True, exist_ok=True)
    return parse(export(Path(sch), workdir / (Path(sch).stem + ".net")))
