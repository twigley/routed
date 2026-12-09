"""KiCad 10 -> KiCad 9 board down-conversion (R1 option b), for feeding the KiCad 9.0.8 engine.

Only the engine's temporary working copy is converted; the user's file is never rewritten. Routed copper
is spliced back into the original KiCad 10 file afterwards (see splice.py), so K10-only data is kept.

Changes undone (measured by diffing the same board saved by KiCad 9.0 and 10.0.6):
  * nets referenced by name `(net "X")`  ->  K9 net table + `(net N "X")` on pads, `(net N)` on copper,
    `(net N) (net_name "X")` on zones;
  * setup: `(tenting (front yes) (back yes))` -> `(tenting front back)`; drop covering/plugging/capping/filling
    (also per via, with via tenting); footprint `(units ...)` and `(point ...)` items dropped;
  * footprint `(duplicate_pad_numbers_are_jumpers ...)`, `(jumper_pad_groups ...)`, setup `(zone_defaults ...)` dropped;
  * zone `(island_removal_mode ...)` inside fill is accepted by K9 and kept; zones regain
    `(filled_areas_thickness no)` (K10 omits it; K9 would otherwise inflate fills by min_thickness/2);
Anything else unknown to KiCad 9 makes the engine's parser fail loudly; extend DROP_HEADS when that happens.
"""
from __future__ import annotations

from pathlib import Path

from . import sexpr
from .sexpr import Node

K9_VERSION = "20241229"
DROP_HEADS = {"duplicate_pad_numbers_are_jumpers", "jumper_pad_groups", "units", "point",
              "zone_defaults"}  # K10-only footprint data; setup defaults for new zones (KiCad 10 20260206+)
VIA_PROTECTION = {"covering", "plugging", "capping", "filling"}  # K10 via-protection settings (setup + per via)
HATCH_FILLS = {"hatch", "reverse_hatch", "cross_hatch"}  # graphic fills newer KiCad writes even into K9-version files
ENGINE_DROP = {"generated", "image"}  # tuning patterns, bitmaps: the engine fails to load them ("Failed to read image data")


def _walk(n: Node, parent: Node | None, fn):
    fn(n, parent)
    for c in list(n[1:]):
        if isinstance(c, Node):
            _walk(c, n, fn)


def _is_named_net(n: Node) -> bool:
    return n.head == "net" and len(n) == 2 and n[1].startswith('"')


def downconvert_tree(root: Node) -> tuple[Node, dict[str, int]]:
    if root.head != "kicad_pcb":
        raise ValueError("not a kicad_pcb")
    ver = root.child("version")
    if ver is not None and int(ver[1]) <= int(K9_VERSION):
        return root, {}  # already K9 or older: the engine reads it natively

    names: dict[str, int] = {"": 0}

    def collect(n: Node, parent):
        if _is_named_net(n):
            names.setdefault(sexpr.unquote(n[1]), len(names))

    _walk(root, None, collect)

    def convert(n: Node, parent: Node | None):
        # drop K10-only children
        for c in [c for c in n[1:] if isinstance(c, Node) and c.head in DROP_HEADS]:
            n.remove(c)
        if n.head in ("via", "pad"):  # K10 per-item tenting / protection: K9 takes the board setting
            for c in [c for c in n[1:] if isinstance(c, Node) and c.head in VIA_PROTECTION | {"tenting"}]:
                n.remove(c)
        if n.head == "zone" and n.child("filled_areas_thickness") is None:
            # K10 drops this token (stroked fills are gone); K9 then assumes stroked fills, which inflates
            # every pour by min_thickness/2 and turns clean boards into clearance violations.
            n.append(Node(["filled_areas_thickness", "no"]))
        if n.head == "setup":
            for c in [c for c in n[1:] if isinstance(c, Node) and c.head in VIA_PROTECTION]:
                n.remove(c)
            t = n.child("tenting")
            if t is not None and any(isinstance(c, Node) for c in t[1:]):
                sides = [c.head for c in t.children() if len(c) > 1 and c[1] == "yes"]
                t[1:] = sides
        for i, c in enumerate(list(n[1:]), start=1):
            if not (isinstance(c, Node) and _is_named_net(c)):
                continue
            name = sexpr.unquote(c[1])
            code = str(names[name])
            if n.head == "pad":
                n[i] = Node(["net", code, c[1]])
            elif n.head == "zone":
                n[i] = Node(["net", code])
                n.insert(i + 1, Node(["net_name", c[1]]))
            else:
                n[i] = Node(["net", code])

    _walk(root, None, convert)

    ver[1] = K9_VERSION
    gv = root.child("generator_version")
    if gv is not None:
        gv[1] = '"9.0"'
    # K9 net table goes right after (setup) (or after (layers) if there is no setup)
    anchor = root.child("setup") or root.child("layers")
    at = root.index(anchor) + 1 if anchor is not None else len(root)
    table = [Node(["net", str(code), sexpr.quote(name)]) for name, code in names.items()]
    root[at:at] = table
    return root, names


def engine_compat(root: Node) -> int:
    """Newer data the 9.0.8 engine cannot read, in any file version: graphic `(fill hatch)` -> `(fill yes)` (it
    parses yes / no / solid / none); length-tuning `(generated ...)` objects and `(image ...)` bitmaps dropped
    (metadata and pictures, nothing the router uses). Returns the number of items changed."""
    fixed = 0

    def fix(n: Node, parent):
        nonlocal fixed
        if n.head == "fill" and len(n) == 2 and n[1] in HATCH_FILLS:
            n[1], fixed = "yes", fixed + 1
        for c in [c for c in n[1:] if isinstance(c, Node) and c.head in ENGINE_DROP]:
            n.remove(c)
            fixed += 1

    _walk(root, None, fix)
    return fixed


def downconvert_file(src: Path, dst: Path) -> dict:
    text = Path(src).read_text(encoding="utf-8")
    root = sexpr.parse(text)
    fixed = engine_compat(root)
    root, names = downconvert_tree(root)
    Path(dst).write_text(sexpr.dumps(root) + "\n", encoding="utf-8", newline="\n")
    return {"converted": bool(names) or fixed > 0, "nets": max(len(names) - 1, 0), "engine_fixes": fixed}
