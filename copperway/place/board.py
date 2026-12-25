"""Write a placed KiCad 10 board: outline + footprints from the libraries, pads on the schematic's nets, each
footprint linked to its schematic symbol (path / sheetname / sheetfile), so KiCad's "Update PCB from Schematic"
keeps working on the result."""
from __future__ import annotations

import copy
import uuid
from pathlib import Path

from ..io import sexpr, teardrop
from ..io.sexpr import Node
from .netlist import Part
from .placer import Item

K10_VERSION = "20260206"
USER_LAYERS = """(9 "F.Adhes" user "F.Adhesive") (11 "B.Adhes" user "B.Adhesive") (13 "F.Paste" user)
(15 "B.Paste" user) (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen") (1 "F.Mask" user)
(3 "B.Mask" user) (17 "Dwgs.User" user "User.Drawings") (19 "Cmts.User" user "User.Comments")
(21 "Eco1.User" user "User.Eco1") (23 "Eco2.User" user "User.Eco2") (25 "Edge.Cuts" user) (27 "Margin" user)
(31 "F.CrtYd" user "F.Courtyard") (29 "B.CrtYd" user "B.Courtyard") (35 "F.Fab" user) (33 "B.Fab" user)"""
XY_HEADS = {"at", "start", "end", "mid", "center", "xy"}


def _q(s: str) -> str:
    return sexpr.quote(s)


def _uuid() -> Node:
    return Node(["uuid", _q(str(uuid.uuid4()))])


def blank_board(copper: int) -> Node:
    if copper < 2 or copper % 2:
        raise ValueError("copper layer count must be even and >= 2")
    cu = ['(0 "F.Cu" signal)'] + [f'({2 + 2 * k} "In{k}.Cu" signal)' for k in range(1, copper - 1)] + ['(2 "B.Cu" signal)']
    text = (f'(kicad_pcb (version {K10_VERSION}) (generator "copperway") (generator_version "10.0") '
            f'(general (thickness 1.6) (legacy_teardrops no)) (paper "A4") (layers {" ".join(cu)} {USER_LAYERS}) '
            f'(setup (pad_to_mask_clearance 0) (allow_soldermask_bridges_in_footprints no)))')
    return sexpr.parse(text)


def outline_rect(x0: float, y0: float, x1: float, y1: float) -> Node:
    return sexpr.parse(f'(gr_rect (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (stroke (width 0.05) (type default)) '
                       f'(fill no) (layer "Edge.Cuts") (uuid "{uuid.uuid4()}"))')


def pour(net: str, layer: str, x0: float, y0: float, x1: float, y1: float) -> Node:
    """Ground pour over the whole outline (thermal reliefs on THT pads, SMD pads solid so routing can't starve them;
    unconnected islands removed). Filled by kicad-cli."""
    return sexpr.parse(f'(zone (net {_q(net)}) (layer {_q(layer)}) (uuid "{uuid.uuid4()}") (hatch edge 0.5) '
                       f'(connect_pads thru_hole_only (clearance 0.25)) (min_thickness 0.25) '
                       f'(fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3) (island_removal_mode 0)) '
                       f'(polygon (pts (xy {x0:g} {y0:g}) (xy {x1:g} {y0:g}) (xy {x1:g} {y1:g}) (xy {x0:g} {y1:g}))))')


def _flip(n: Node) -> None:
    """Mirror a footprint about its x axis (KiCad's top/bottom flip): y -> -y, angles -> -angle, F.* <-> B.*,
    mirrored text. Recurses into pads, graphics and pad primitives."""
    for c in n[1:]:
        if not isinstance(c, Node):
            continue
        if (c.head in XY_HEADS or (n.head == "drill" and c.head == "offset")) and len(c) >= 3:
            c[2] = f"{-float(c[2]):g}"
            if c.head == "at" and len(c) > 3 and c[3] not in ("unlocked", "locked"):
                c[3] = f"{-float(c[3]):g}"
        elif c.head in ("layer", "layers"):
            c[1:] = [_swap(a) if isinstance(a, str) else a for a in c[1:]]  # (a layer can hold a node: knockout)
        elif c.head == "effects" and c.child("justify") is None:
            c.append(Node(["justify", "mirror"]))
        elif c.head == "effects":
            j = c.child("justify")
            if "mirror" not in j:
                j.append("mirror")
        if c.head != "model":  # KiCad keeps 3D model offsets as in the library and mirrors them by board side
            _flip(c)


def _swap(atom: str) -> str:
    s = sexpr.unquote(atom)
    if s.startswith("F."):
        return _q("B." + s[2:])
    if s.startswith("B."):
        return _q("F." + s[2:])
    return atom


def _label(c: Node, it: Item) -> None:
    """Reference placed by placer.place_refs: horizontal on the board, or hidden when nothing fits."""
    if it.ref_hide:
        if c.child("hide") is None:
            c.insert(c.index(c.child("layer")) + 1 if c.child("layer") is not None else len(c), Node(["hide", "yes"]))
        _rotate_at(c, it.rot)
        return
    lx, ly, h = it.ref_at
    at = c.child("at")
    at[1:] = [f"{lx:.3f}", f"{ly:.3f}"]  # absolute angle 0: readable on the board
    font = c.child("effects").child("font") if c.child("effects") is not None else None
    if font is not None and font.child("size") is not None:
        font.child("size")[1:3] = [f"{h:g}", f"{h:g}"]
        if font.child("thickness") is not None:
            font.child("thickness")[1] = f"{max(0.1, h * 0.15):.3f}"


def _rotate_at(n: Node, rot: float) -> None:
    """Pads / texts store an absolute angle: library angle + footprint orientation."""
    at = n.child("at")
    if at is None:
        return
    num = len(at) > 3 and at[3] not in ("unlocked", "locked")  # (at x y [angle] [unlocked]): text may omit the angle
    a = (float(at[3]) if num else 0.0) + rot
    a = (a + 180) % 360 - 180
    rest = at[4 if num else 3:]
    del at[3:]
    if a:
        at.append(f"{a:g}")
    at[len(at):] = rest


def footprint_node(it: Item, part: Part) -> Node:
    n = copy.deepcopy(it.fp.node)
    n[1] = _q(it.fp.fpid)
    n[:] = [c for c in n if not (isinstance(c, Node) and c.head in ("version", "generator", "generator_version"))]
    if it.bottom:
        _flip(n)
    lay = n.child("layer")
    lay[1] = _q("B.Cu" if it.bottom else "F.Cu")
    i = n.index(lay) + 1
    at = Node(["at", f"{it.x:g}", f"{it.y:g}"] + ([f"{it.rot:g}"] if it.rot % 360 else []))
    n[i:i] = [_uuid(), at]
    for c in n.children():
        if c.head == "property":
            name = sexpr.unquote(c[1])
            if name == "Reference":
                c[2] = _q(part.ref)
                if it.ref_at or it.ref_hide:
                    _label(c, it)
                    continue
            elif name == "Value":
                c[2] = _q(part.value)
                lay = c.child("layer")
                if lay is not None and "SilkS" in lay[1] and c.child("hide") is None:  # values belong on Fab
                    c.insert(c.index(lay) + 1, Node(["hide", "yes"]))
            elif name in part.fields:
                c[2] = _q(part.fields[name])
            _rotate_at(c, it.rot)
        elif c.head == "fp_text":  # a KiCad 6 footprint keeps reference / value as text (mushak: 113 parts, 38 refs)
            if c[1] in ("reference", "value"):
                c[2] = _q(part.ref if c[1] == "reference" else part.value)
            _rotate_at(c, it.rot)
        elif c.head == "pad":
            _rotate_at(c, it.rot)
            _link_pad(c, part)
            if c.child("uuid") is None:
                c.append(_uuid())
    have = {sexpr.unquote(c[1]) for c in n.children("property")}
    last_prop = max((k for k, c in enumerate(n) if isinstance(c, Node) and c.head == "property"), default=i + 1)
    fab = "B.Fab" if it.bottom else "F.Fab"
    new = [sexpr.parse(f'(property {_q(k)} {_q(v)} (at 0 0 {it.rot:g}) (layer "{fab}") (hide yes) (uuid "{uuid.uuid4()}") '
                       f'(effects (font (size 1.27 1.27) (thickness 0.15))' + (" (justify mirror)" if it.bottom else "") + "))")
           for k, v in part.fields.items() if k not in have]  # the schematic's other fields, like Update PCB does
    n[last_prop + 1:last_prop + 1] = new
    last_prop += len(new)
    n[last_prop + 1:last_prop + 1] = [Node(["path", _q(part.path)]), Node(["sheetname", _q(part.sheetname or "/")]),
                                      Node(["sheetfile", _q(part.sheetfile)])]
    return n


def reference(footprint: Node) -> str:
    """The reference of a footprint on a board, or "". A KiCad 6 footprint has it as fp_text, not as a property. So
    has a footprint that the placer wrote from an old library, also in a KiCad 10 board."""
    return next((sexpr.unquote(p[2]) for p in footprint.children("property")
                 if len(p) > 2 and sexpr.unquote(p[1]) == "Reference"), "") \
        or next((sexpr.unquote(t[2]) for t in footprint.children("fp_text") if len(t) > 2 and t[1] == "reference"), "")


def text_of(node: Node) -> str:
    """The text of a gr_text, fp_text or property. `locked` / `unlocked` can stand before it as a bare word."""
    words = [c for c in node[1:] if isinstance(c, str) and c not in ("locked", "unlocked")]
    at = 0 if node.head == "gr_text" else 1
    return sexpr.unquote(words[at]) if len(words) > at else ""


def library_copy(f: Node) -> Node:
    """A footprint of a board as its library has it: at angle 0, and on the top side."""
    n = copy.deepcopy(f)
    at = n.child("at")
    rot = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
    n[:] = [c for c in n if not (isinstance(c, Node) and c.head in ("at", "uuid", "path", "sheetname", "sheetfile"))]
    for c in n.children():
        if c.head in ("property", "fp_text", "pad"):
            _rotate_at(c, -rot)
            if c.head == "pad":
                c[:] = [x for x in c if not (isinstance(x, Node) and x.head == "uuid")]
    if sexpr.unquote(f.child("layer")[1]) == "B.Cu":
        _flip(n)
    return n


def library_footprints(path: Path) -> dict[str, Node]:
    """fpid -> the footprint as its library has it, recovered from a board (undoes footprint_node: the angles back
    by the footprint's rotation, a bottom copy flipped back); a top-side copy where there is one. For a project
    whose footprint libraries are not at hand (corpus repos: local and missing fp-lib-tables). Each copy is also
    keyed "ref=<reference>" (a KiCad 6 board keeps it as fp_text) and "name=<name without library>", for a schematic
    whose footprint field names one the board does not have (no library nickname, or another library's)."""
    out: dict[str, Node] = {}
    for f in sexpr.parse(Path(path).read_text(encoding="utf-8")).children("footprint"):
        fpid, bottom = sexpr.unquote(f[1]), sexpr.unquote(f.child("layer")[1]) == "B.Cu"
        ref = reference(f)
        keys = [k for k in (fpid, "name=" + fpid.rpartition(":")[2], "ref=" + ref)
                if not (k in out and (bottom or not out[k][1]))]
        if not keys:
            continue
        n = library_copy(f)
        for k in keys:
            out[k] = (n, bottom)
    return {k: v[0] for k, v in out.items()}


def _link_pad(pad: Node, part: Part) -> None:
    """Never retain donor-board connections, even for an unassigned pad."""
    pad[:] = [x for x in pad if not (isinstance(x, Node) and x.head in ("net", "pinfunction", "pintype"))]
    pin = part.pins.get(sexpr.unquote(pad[1]))
    if pin:
        net, ptype, pfunc = pin
        pad.append(Node(["net", _q(net)]))
        if pfunc:
            pad.append(Node(["pinfunction", _q(pfunc)]))
        if ptype:
            pad.append(Node(["pintype", _q(ptype)]))


def _link(fpn: Node, part: Part) -> None:
    """A frame footprint kept as drawn: pads take the schematic's nets, and it is linked to its symbol."""
    for pad in fpn.children("pad"):
        _link_pad(pad, part)
    for head, val in (("path", part.path), ("sheetname", part.sheetname or "/"), ("sheetfile", part.sheetfile)):
        c = fpn.child(head)
        if c is None:
            fpn.append(Node([head, _q(val)]))
        else:
            c[1:] = [_q(val)]


def frame_net_map(root: Node, parts: dict[str, Part]) -> dict[str, str]:
    """Frame net name -> schematic net name, read through the pads of frame footprints that are in the schematic
    (a frame drawn by hand or by script may name nets differently, e.g. "M1_LS" vs "Net-(U103-IN+)")."""
    out: dict[str, str] = {}
    for fpn in root.children("footprint"):
        ref = reference(fpn)
        if ref not in parts:
            continue
        for pad in fpn.children("pad"):
            num, n = sexpr.unquote(pad[1]), pad.child("net")
            if n is not None and num in parts[ref].pins:
                out.setdefault(sexpr.unquote(n[-1]), parts[ref].pins[num][0])
    return {k: v for k, v in out.items() if k != v}


def write(path: Path, items: list[Item], parts: dict[str, Part], outline: tuple[float, float, float, float],
          copper: int = 2, frame: Path | None = None, pour_net: str | None = None) -> Path:
    """frame: a KiCad 10 board holding the outline / pinned parts; its footprints that are in the schematic stay
    where they are (their pads get the schematic's nets), new ones are added."""
    if frame:
        root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
        ver = root.child("version")
        if ver is None or int(ver[1]) < int(K10_VERSION):  # run.upgrade_frame does this for older boards
            raise ValueError(f"{frame}: frame must be in KiCad 10 format")
        keep = {it.ref for it in items if it.fixed}
        rename = frame_net_map(root, parts)
        for fpn in list(root.children("footprint")):
            ref = reference(fpn)
            if ref in keep or ref in parts and not parts[ref].footprint:  # pinned parts stay exactly as drawn
                _link(fpn, parts[ref])  # (custom silk etc.; a symbol with no footprint field: the frame's copy is it)
            elif ref in parts:  # a frame part the placer moved (--move-passives): written below at its new place
                root.remove(fpn)
        for item in root.children():  # frame copper follows the schematic's net names (like Update PCB)
            if item.head in ("zone", "via", "segment", "arc") and item.child("net") is not None:
                n = item.child("net")
                if sexpr.unquote(n[-1]) in rename:
                    n[-1] = _q(rename[sexpr.unquote(n[-1])])
    else:
        root = blank_board(copper)
        root.append(outline_rect(*outline))
        if pour_net:  # 2 layers: bottom pour; 4+: the first inner layer is the ground plane
            root.append(pour(pour_net, "B.Cu" if copper == 2 else "In1.Cu", *outline))
    if frame and pour_net and not [z for z in root.children("zone") if not teardrop.is_teardrop(z)]:  # a frame without pours gets the same ground pour
        copper = sum(1 for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
        root.append(pour(pour_net, "B.Cu" if copper == 2 else "In1.Cu", *outline))
    for it in items:
        if not (frame and it.fixed):
            root.append(footprint_node(it, parts[it.ref]))
    path = Path(path)
    path.write_text(sexpr.dumps(root) + "\n", encoding="utf-8", newline="\n")
    return path
