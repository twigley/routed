"""Generator for the example boards: one Python description in, a complete KiCad 10 project out.

Run each `make_board.py` with the Python of KiCad 10 (it needs the `pcbnew` module):

    "C:/Program Files/KiCad/10.0/bin/python.exe" examples/boards/<name>/make_board.py

The generator reads symbols and footprints from the standard libraries of the KiCad installation and embeds
them in the files. The schematic connects pins with net labels and power symbols, in titled blocks.
Set KICAD_SHARE if KiCad is not in the default folder.
"""
import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path

import pcbnew

SHARE = Path(os.environ.get("KICAD_SHARE", "C:/Program Files/KiCad/10.0/share/kicad"))
NS = uuid.UUID("6f1d2c1e-58a7-4a39-9f0e-70636272746f")
OX, OY = 100.0, 60.0          # board origin on the PCB page, mm
STUB = 2.54
PAPERS = [("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)]
STACKS = {
    # (kind, name, thickness mm, material, epsilon_r, loss tangent). Typical values of common pooled fab stacks.
    2: [("cu", "F.Cu", 0.035), ("core", "dielectric 1", 1.51, "FR4", 4.5, 0.02), ("cu", "B.Cu", 0.035)],
    4: [("cu", "F.Cu", 0.035), ("prepreg", "dielectric 1", 0.21, "FR4 7628", 4.4, 0.02),
        ("cu", "In1.Cu", 0.0175), ("core", "dielectric 2", 1.065, "FR4", 4.6, 0.02),
        ("cu", "In2.Cu", 0.0175), ("prepreg", "dielectric 3", 0.21, "FR4 7628", 4.4, 0.02),
        ("cu", "B.Cu", 0.035)],
    6: [("cu", "F.Cu", 0.035), ("prepreg", "dielectric 1", 0.1, "FR4 3313", 4.1, 0.02),
        ("cu", "In1.Cu", 0.0175), ("core", "dielectric 2", 0.55, "FR4", 4.6, 0.02),
        ("cu", "In2.Cu", 0.0175), ("prepreg", "dielectric 3", 0.11, "FR4 2116", 4.2, 0.02),
        ("cu", "In3.Cu", 0.0175), ("core", "dielectric 4", 0.55, "FR4", 4.6, 0.02),
        ("cu", "In4.Cu", 0.0175), ("prepreg", "dielectric 5", 0.1, "FR4 3313", 4.1, 0.02),
        ("cu", "B.Cu", 0.035)],
}


# ---------------------------------------------------------------- s-expressions
def parse(text):
    stack = [[]]
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c == "(":
            stack.append([])
            i += 1
        elif c == ")":
            done = stack.pop()
            stack[-1].append(done)
            i += 1
        elif c == '"':
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            stack[-1].append(text[i:j + 1])
            i = j + 1
        else:
            j = i
            while text[j] not in " \t\r\n()":
                j += 1
            stack[-1].append(text[i:j])
            i = j
    return stack[0]


def dump(node, depth=0):
    if not isinstance(node, list):
        return node
    pad = "\t" * depth
    if all(not isinstance(c, list) for c in node):
        return "(" + " ".join(node) + ")"
    out = "(" + " ".join(c for c in node if not isinstance(c, list))
    for c in node:
        if isinstance(c, list):
            out += "\n" + pad + "\t" + dump(c, depth + 1)
    return out + "\n" + pad + ")"


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def unq(s):
    return s[1:-1].replace('\\"', '"').replace("\\\\", "\\") if s.startswith('"') else s


def child(node, key):
    for c in node:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


_libtext = {}


def _chunk(lib, name):
    if lib not in _libtext:
        _libtext[lib] = (SHARE / "symbols" / f"{lib}.kicad_sym").read_text(encoding="utf-8")
    text = _libtext[lib]
    i = text.find(f'\n\t(symbol "{name}"\n')
    if i < 0:
        raise KeyError(f"symbol {lib}:{name} is not in the KiCad library")
    i += 2
    depth, j, instr = 0, i, False
    while True:
        c = text[j]
        if instr:
            if c == "\\":
                j += 1
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                break
        j += 1
    return parse(text[i:j + 1])[0]


_symcache = {}


def load_symbol(libid):
    """The symbol as a flat s-expression (a derived symbol takes the drawing of its parent)."""
    if libid in _symcache:
        return _symcache[libid]
    lib, name = libid.split(":")
    node = _chunk(lib, name)
    ext = child(node, "extends")
    if ext:
        parent = load_symbol(f"{lib}:{unq(ext[1])}")
        pname = unq(ext[1])
        props = {unq(c[1]): c for c in node if isinstance(c, list) and c[0] == "property"}
        flat = ["symbol", q(name)]
        for c in parent[2:]:
            if isinstance(c, list) and c[0] == "property":
                flat.append(props.pop(unq(c[1]), c))
            elif isinstance(c, list) and c[0] == "symbol":
                flat.append(["symbol", q(name + unq(c[1])[len(pname):])] + c[2:])
            else:
                flat.append(c)
        flat[2:2] = list(props.values())
        node = flat
    _symcache[libid] = node
    return node


def symbol_pins(libid):
    """List of pins: dict(unit, type, x, y, angle, name, number)."""
    node = load_symbol(libid)
    pins = []
    for sub in node:
        if isinstance(sub, list) and sub[0] == "symbol":
            unit, style = (int(v) for v in unq(sub[1]).rsplit("_", 2)[1:])
            if style > 1:
                continue
            for p in sub:
                if isinstance(p, list) and p[0] == "pin":
                    at = child(p, "at")
                    pins.append(dict(unit=unit, type=p[1], x=float(at[1]), y=float(at[2]),
                                     angle=int(float(at[3])) if len(at) > 3 else 0,
                                     name=unq(child(p, "name")[1]), number=unq(child(p, "number")[1])))
    return pins


def sym_prop(libid, key):
    for c in load_symbol(libid):
        if isinstance(c, list) and c[0] == "property" and unq(c[1]) == key:
            return unq(c[2])
    return ""


_power_names = None


def is_power_net(net):
    global _power_names
    if _power_names is None:
        text = (SHARE / "symbols" / "power.kicad_sym").read_text(encoding="utf-8")
        _power_names = {ln.split('"')[1] for ln in text.splitlines() if ln.startswith('\t(symbol "')}
    return net in _power_names and net != "PWR_FLAG"


def board_net(net):
    """The net name that KiCad gives: a power symbol is global, a label on the root sheet gets a slash."""
    return net if is_power_net(net) else "/" + net


# ---------------------------------------------------------------- design
class Part:
    pass


class Design:
    def __init__(self, name, title, layers=2, thickness=1.6, rev="A"):
        self.name, self.title, self.layers, self.thickness, self.rev = name, title, layers, thickness, rev
        self.parts, self.zones, self.classes, self.assign = [], [], [], []
        self.outline, self.cutouts, self.dru, self.keepouts = None, [], "", []
        self.rules = dict(min_clearance=0.15, min_track_width=0.15, min_via_diameter=0.5,
                          min_through_hole_diameter=0.3, min_copper_edge_clearance=0.3, min_hole_clearance=0.25,
                          min_hole_to_hole=0.25, min_via_annular_width=0.1, min_connection=0.0,
                          min_microvia_diameter=0.2, min_microvia_drill=0.1, min_silk_clearance=0.0,
                          min_text_height=0.8, min_text_thickness=0.08, solder_mask_to_copper_clearance=0.0,
                          use_height_for_length_calcs=True)
        self.default_class = dict(clearance=0.2, track_width=0.25, via_diameter=0.6, via_drill=0.3,
                                  diff_pair_width=0.2, diff_pair_gap=0.2)
        self.notes = []

    # -- description
    def part(self, ref, sym, fp, value, pins=None, at=(0, 0, 0), side="F", block="Main", nc=(), padnets=None):
        """pins: pin number or pin name -> net. nc: pin numbers or names with a no-connect flag ('*' = all others).
        padnets: pad number -> net for pads that the symbol does not have (a shield, a tab)."""
        p = Part()
        p.ref, p.sym, p.fp, p.value, p.at, p.side, p.block = ref, sym, fp, value, at, side, block
        p.pins = symbol_pins(sym)
        pins = {str(k): v for k, v in (pins or {}).items()}
        used = set()
        p.net = {}
        for pin in p.pins:
            for key in (pin["number"], pin["name"]):
                if key in pins:
                    p.net[pin["number"]] = pins[key]
                    used.add(key)
                    break
            else:
                if pin["type"] == "no_connect" or pin["number"] in nc or pin["name"] in nc or "*" in nc:
                    p.net[pin["number"]] = None
                else:
                    raise ValueError(f"{ref}: pin {pin['number']} ({pin['name']}) has no net and no nc")
        if set(pins) - used:
            raise ValueError(f"{ref}: no such pins: {sorted(set(pins) - used)}")
        p.padnets = {str(k): v for k, v in (padnets or {}).items()}
        self.parts.append(p)
        return p

    def hole(self, ref, x, y, fp="MountingHole:MountingHole_3.2mm_M3"):
        return self.part(ref, "Mechanical:MountingHole", fp, fp.rsplit("_", 1)[-1], at=(x, y, 0), block="Mechanical")

    def rect(self, w, h, r=0.0):
        self.outline = ("rect", w, h, r)
        self.size = (w, h)

    def poly(self, pts):
        self.outline = ("poly", pts)
        self.size = (max(p[0] for p in pts), max(p[1] for p in pts))

    def cut_circle(self, x, y, d):
        self.cutouts.append(("circle", x, y, d))

    def cut_slot(self, x1, y1, x2, y2, width):
        self.cutouts.append(("slot", x1, y1, x2, y2, width))

    def zone(self, net, layers, pts=None, priority=0, clearance=None, solid=False):
        self.zones.append((net, layers if isinstance(layers, (list, tuple)) else [layers], pts, priority,
                           clearance, solid))

    def keepout(self, layers, pts):
        """A rule area with no copper pour, no tracks and no vias."""
        self.keepouts.append((layers, pts))

    def netclass(self, name, nets, **values):
        self.classes.append(dict(self.default_class, name=name, **values))
        self.assign += [(board_net(n) if not any(c in n for c in "*?") else n, name) for n in nets]

    # -- nets
    def netlist(self):
        """pad key (ref, number) -> board net name; None means not connected."""
        out = {}
        for p in self.parts:
            for num, net in p.net.items():
                out[(p.ref, num)] = board_net(net) if net else None
        return out

    # -- schematic
    def _uid(self, *key):
        return str(uuid.uuid5(NS, "/".join([self.name] + [str(k) for k in key])))

    def schematic(self):
        root = self._uid("root")
        items, libs, pwr_n = [], {}, [0]

        def font(size=1.27, just=None, hide=False, bold=False):
            f = ["font", ["size", str(size), str(size)]] + ([["bold", "yes"]] if bold else [])
            e = ["effects", f] + ([["justify"] + just.split()] if just else [])
            return ([["hide", "yes"]] if hide else []) + [e]

        def use(libid):
            if libid not in libs:
                node = load_symbol(libid)
                libs[libid] = ["symbol", q(libid)] + node[2:]

        def inst(libid, ref, value, x, y, rot, unit, uid, props, fp="", on_board=True):
            use(libid)
            bom = on_board and not libid.startswith(("Mechanical:", "Jumper:SolderJumper"))
            node = ["symbol", ["lib_id", q(libid)], ["at", f"{x:.2f}", f"{y:.2f}", str(rot)], ["unit", str(unit)],
                    ["exclude_from_sim", "no"], ["in_bom", "yes" if bom else "no"],
                    ["on_board", "yes" if on_board else "no"], ["dnp", "no"], ["uuid", q(uid)]]
            for key, val, px, py, just, hide in props:
                node.append(["property", q(key), q(val), ["at", f"{px:.2f}", f"{py:.2f}", "0"]] +
                            font(just=just, hide=hide))
            node.append(["property", q("Footprint"), q(fp), ["at", f"{x:.2f}", f"{y:.2f}", "0"]] + font(hide=True))
            for key in ("Datasheet", "Description"):
                node.append(["property", q(key), q(sym_prop(libid, key)), ["at", f"{x:.2f}", f"{y:.2f}", "0"]] +
                            font(hide=True))
            node.append(["instances", ["project", q(self.name), ["path", q("/" + root), ["reference", q(ref)],
                                                                 ["unit", str(unit)]]]])
            items.append(node)

        def wire(x1, y1, x2, y2):
            items.append(["wire", ["pts", ["xy", f"{x1:.2f}", f"{y1:.2f}"], ["xy", f"{x2:.2f}", f"{y2:.2f}"]],
                          ["stroke", ["width", "0"], ["type", "solid"]], ["uuid", q(self._uid("w", len(items)))]])

        def power(net, x, y, d):
            libid = "power:" + net
            body = symbol_pins(libid)[0]["angle"]
            up = body == 90                      # the drawing of a rail points up, that of a ground down
            rot = 180 if (d == "D" and up) or (d == "U" and not up) else 0
            dx, dy = (0, -1) if up != (rot == 180) else (0, 1)
            just = None
            pwr_n[0] += 1
            ref = f"#PWR{pwr_n[0]:03d}"
            off = 4.6 if dy > 0 else 3.9
            inst(libid, ref, net, x, y, rot, 1, self._uid("pwr", pwr_n[0]),
                 [("Reference", ref, x, y, None, True), ("Value", net, x + dx * off, y + dy * off, just, False)],
                 on_board=False)

        def label(net, x, y, d, flat=False):
            ang, just = {"L": (180, "right bottom"), "R": (0, "left bottom"), "U": (90, "left bottom"),
                         "D": (270, "right bottom")}[d]
            if flat:
                ang, just = 0, "left bottom"
            items.append(["label", q(net), ["at", f"{x:.2f}", f"{y:.2f}", str(ang)]] + font(just=just) +
                         [["uuid", q(self._uid("l", len(items)))]])

        def attach(net, x, y, d, flat=False):
            dx, dy = {"R": (1, 0), "L": (-1, 0), "U": (0, -1), "D": (0, 1)}[d]
            ex, ey = x + dx * STUB, y + dy * STUB
            wire(x, y, ex, ey)
            if is_power_net(net):
                power(net, ex, ey, d)
            else:
                label(net, ex, ey, d, flat)

        def tlen(net):
            return 7.0 if is_power_net(net) else len(net) * 1.15 + 1.5

        # cells: one per unit of each part
        cells = {}
        for p in self.parts:
            units = sorted({pin["unit"] for pin in p.pins if pin["unit"] > 0}) or [1]
            for u in units:
                pins = [pin for pin in p.pins if pin["unit"] in (u, 0)]
                seen, spots = set(), []
                for pin in pins:
                    key = (pin["x"], pin["y"])
                    if key in seen:
                        continue
                    seen.add(key)
                    spots.append(pin)
                dirs = {pin["number"]: {0: "L", 180: "R", 90: "D", 270: "U"}[pin["angle"]] for pin in spots}
                flat = bool(spots) and all(d in "UD" for d in dirs.values()) and len(spots) <= 3
                if spots:
                    x0, x1 = min(s["x"] for s in spots), max(s["x"] for s in spots)
                    y0, y1 = min(-s["y"] for s in spots), max(-s["y"] for s in spots)
                else:
                    x0, x1, y0, y1 = -3.0, 3.0, -3.0, 3.0
                bx0, bx1, by0 = x0, x1, y0
                for s in spots:
                    net = p.net[s["number"]]
                    reach = STUB + (tlen(net) if net else 0)
                    d, sx, sy = dirs[s["number"]], s["x"], -s["y"]
                    if d == "L":
                        x0 = min(x0, sx - reach)
                    elif d == "R":
                        x1 = max(x1, sx + reach)
                    elif flat:
                        x1 = max(x1, sx + (tlen(net) if net else 0))
                        y0, y1 = min(y0, sy - STUB - 3 if d == "U" else y0), max(y1, sy + STUB + 3 if d == "D" else y1)
                        if net and is_power_net(net):
                            y0, y1 = min(y0, sy - 9 if d == "U" else y0), max(y1, sy + 9 if d == "D" else y1)
                    elif d == "U":
                        y0 = min(y0, sy - reach)
                    else:
                        y1 = max(y1, sy + reach)
                text = max(len(p.ref), len(p.value)) * 1.2 + 1
                if flat:
                    x1 = max(x1, 3.0 + text)
                    x0 = min(x0, -3.0)
                else:
                    y0 -= 6.5
                    x1 = max(x1, bx0 + text)
                cells[(p.ref, u)] = dict(part=p, unit=u, spots=spots, dirs=dirs, flat=flat,
                                         ext=(x0 - 2.0, y0 - 1.5, x1 + 2.0, y1 + 1.5), body=(bx0, bx1, by0),
                                         first=u == units[0])
        # power flags
        flags = []
        types = {}
        for p in self.parts:
            for pin in p.pins:
                net = p.net[pin["number"]]
                if net:
                    types.setdefault(net, set()).add(pin["type"])
        for net, ts in types.items():
            if ("power_in" in ts or is_power_net(net)) and "power_out" not in ts:
                flags.append(net)

        # blocks
        order = []
        for p in self.parts:
            if p.block not in order:
                order.append(p.block)
        blocks = []
        for b in order:
            cs = [c for c in cells.values() if c["part"].block == b]
            width = max(150.0, max(c["ext"][2] - c["ext"][0] for c in cs))
            x = y = rowh = wmax = 0.0
            place = []
            for c in cs:
                w, h = c["ext"][2] - c["ext"][0], c["ext"][3] - c["ext"][1]
                if x > 0 and x + w > width:
                    x, y, rowh = 0.0, y + rowh, 0.0
                place.append((c, x, y))
                x += w
                rowh, wmax = max(rowh, h), max(wmax, x)
            blocks.append(dict(name=b, place=place, w=wmax + 4, h=y + rowh + 12))
        if flags:
            blocks.append(dict(name="Power flags", place=[], w=max(40.0, len(flags) * 20.0 + 4), h=30.0,
                               flags=flags))
        for paper, pw, ph in PAPERS:
            x, y, rowh, ok = 15.0, 15.0, 0.0, True
            for b in blocks:
                if x > 15 and x + b["w"] > pw - 15:
                    x, y, rowh = 15.0, y + rowh + 5, 0.0
                b["x"], b["y"] = x, y
                x += b["w"] + 5
                rowh = max(rowh, b["h"])
                ok = ok and b["x"] + b["w"] <= pw - 12
            if ok and y + rowh < ph - 45:
                break

        def snap(v):
            return round(v / 2.54) * 2.54

        for b in blocks:
            bx, by = snap(b["x"]), snap(b["y"])
            items.append(["rectangle", ["start", f"{bx:.2f}", f"{by:.2f}"],
                          ["end", f"{bx + b['w']:.2f}", f"{by + b['h']:.2f}"],
                          ["stroke", ["width", "0"], ["type", "dash"]], ["fill", ["type", "none"]],
                          ["uuid", q(self._uid("box", b["name"]))]])
            items.append(["text", q(b["name"]), ["exclude_from_sim", "no"],
                          ["at", f"{bx + 2:.2f}", f"{by + 6:.2f}", "0"]] + font(2.54, "left bottom", bold=True) +
                         [["uuid", q(self._uid("title", b["name"]))]])
            for c, cx, cy in b["place"]:
                p, u = c["part"], c["unit"]
                ox = snap(bx + 2 + cx - c["ext"][0] + 1.27)
                oy = snap(by + 9 + cy - c["ext"][1] + 1.27)
                bx0, bx1, by0 = c["body"]
                if c["flat"]:
                    props = [("Reference", p.ref, ox + 3.0, oy - 1.0, "left", False),
                             ("Value", p.value, ox + 3.0, oy + 1.5, "left", False)]
                else:
                    ty = oy + c["ext"][1] + 2.5
                    props = [("Reference", p.ref, ox + bx0, ty, "left", False),
                             ("Value", p.value, ox + bx0, ty + 2.3, "left", False)]
                inst(p.sym, p.ref, p.value, ox, oy, 0, u, self._uid("sym", p.ref, u), props, p.fp)
                for s in c["spots"]:
                    net = p.net[s["number"]]
                    px, py = ox + s["x"], oy - s["y"]
                    if net is None:
                        if s["type"] != "no_connect":
                            items.append(["no_connect", ["at", f"{px:.2f}", f"{py:.2f}"],
                                          ["uuid", q(self._uid("nc", p.ref, s["number"]))]])
                    else:
                        attach(net, px, py, c["dirs"][s["number"]], c["flat"])
            for i, net in enumerate(b.get("flags", [])):
                fx, fy = snap(bx + 8 + i * 20.0), snap(by + 18)
                inst("power:PWR_FLAG", f"#FLG{i + 1:02d}", "PWR_FLAG", fx, fy, 0, 1, self._uid("flg", net),
                     [("Reference", f"#FLG{i + 1:02d}", fx, fy, None, True),
                      ("Value", "PWR_FLAG", fx, fy - 5.0, None, False)], on_board=False)
                wire(fx, fy, fx + 5.08, fy)
                if is_power_net(net):
                    power(net, fx + 5.08, fy, "D" if symbol_pins("power:" + net)[0]["angle"] == 270 else "U")
                else:
                    label(net, fx + 5.08, fy, "R")
        if self.notes:
            items.append(["text", q("\n".join(self.notes)), ["exclude_from_sim", "no"],
                          ["at", "15.00", f"{ph - 42:.2f}", "0"]] + font(1.8, "left bottom") +
                         [["uuid", q(self._uid("notes"))]])
        doc = ["kicad_sch", ["version", "20250610"], ["generator", q("eeschema")], ["generator_version", q("10.0")],
               ["uuid", q(root)], ["paper", q(paper)],
               ["title_block", ["title", q(self.title)], ["rev", q(self.rev)],
                ["comment", "1", q("copperway example board. An example, not a proven design.")]],
               ["lib_symbols"] + list(libs.values())] + items + \
              [["sheet_instances", ["path", q("/"), ["page", q("1")]]], ["embedded_fonts", "no"]]
        return dump(doc) + "\n", root

    # -- board
    def board(self, path):
        mm = pcbnew.FromMM
        P = lambda x, y: pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))
        b = pcbnew.NewBoard(str(path))
        b.SetCopperLayerCount(self.layers)
        nets = {}
        for name in sorted({n for n in self.netlist().values() if n} |
                           {board_net(n) for p in self.parts for n in p.padnets.values() if n}):
            nets[name] = pcbnew.NETINFO_ITEM(b, name)
            b.Add(nets[name])
        for p in self.parts:
            lib, name = p.fp.split(":")
            # KiCad reads a whole library folder for one footprint: give it a folder with only this file
            stage = Path(tempfile.gettempdir()) / "kgen_fp" / f"{lib}.pretty"
            stage.mkdir(parents=True, exist_ok=True)
            if not (stage / f"{name}.kicad_mod").exists():
                src = SHARE / "footprints" / f"{lib}.pretty" / f"{name}.kicad_mod"
                if not src.exists():
                    raise KeyError(f"{p.ref}: footprint {p.fp} is not in the KiCad library")
                shutil.copy(src, stage)
            fp = pcbnew.FootprintLoad(str(stage), name)
            if fp is None:
                raise KeyError(f"{p.ref}: footprint {p.fp} is not in the KiCad library")
            fp.SetFPID(pcbnew.LIB_ID(lib, name))
            ncnets = {}
            fp.SetReference(p.ref)
            fp.SetValue(p.value)
            fp.Models().clear()
            fp.SetField("Description", sym_prop(p.sym, "Description"))
            fp.SetField("Datasheet", sym_prop(p.sym, "Datasheet"))
            b.Add(fp)
            fp.SetPosition(P(p.at[0], p.at[1]))
            if p.side == "B":
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
            fp.SetOrientationDegrees(p.at[2] if len(p.at) > 2 else 0)
            fp.SetPath(pcbnew.KIID_PATH("/" + self._uid("sym", p.ref, min([x["unit"] for x in p.pins
                                                                           if x["unit"] > 0] or [1]))))
            fp.SetSheetname("/")
            fp.SetSheetfile(f"{self.name}.kicad_sch")
            known = dict(p.net)
            known.update(p.padnets)
            for pin in p.pins:          # KiCad names the net of a pin with a no-connect flag like this
                if known.get(pin["number"]) is None:
                    nm = f"{pin['name']}-" if pin["name"] not in ("", "~") else ""
                    unit = chr(64 + max(pin["unit"], 1)) if max(x["unit"] for x in p.pins) > 1 else ""
                    nc = f"unconnected-({p.ref}{unit}-{nm}Pad{pin['number']})"
                    if nc not in nets:
                        nets[nc] = pcbnew.NETINFO_ITEM(b, nc)
                        b.Add(nets[nc])
                    ncnets[pin["number"]] = nc
            for pad in fp.Pads():
                num = pad.GetNumber()
                net = known.get(num)
                if num in ncnets:
                    pad.SetNet(nets[ncnets[num]])
                elif net:
                    pad.SetNet(nets[board_net(net)])
                elif num and num not in known and pad.IsOnCopperLayer() and \
                        pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                    raise ValueError(f"{p.ref}: pad {num} of {p.fp} has no pin in {p.sym}; give padnets")

        def seg(x1, y1, x2, y2):
            s = pcbnew.PCB_SHAPE(b)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(P(x1, y1))
            s.SetEnd(P(x2, y2))
            s.SetLayer(pcbnew.Edge_Cuts)
            s.SetWidth(mm(0.1))
            b.Add(s)

        def arc(x1, y1, xm, ym, x2, y2):
            s = pcbnew.PCB_SHAPE(b)
            s.SetShape(pcbnew.SHAPE_T_ARC)
            s.SetArcGeometry(P(x1, y1), P(xm, ym), P(x2, y2))
            s.SetLayer(pcbnew.Edge_Cuts)
            s.SetWidth(mm(0.1))
            b.Add(s)

        k = 1 - 0.7071067811865476
        if self.outline[0] == "rect":
            _, w, h, r = self.outline
            seg(r, 0, w - r, 0), seg(w, r, w, h - r), seg(w - r, h, r, h), seg(0, h - r, 0, r)
            if r:
                arc(w - r, 0, w - r * k, r * k, w, r), arc(w, h - r, w - r * k, h - r * k, w - r, h)
                arc(r, h, r * k, h - r * k, 0, h - r), arc(0, r, r * k, r * k, r, 0)
        else:
            pts = self.outline[1]
            for a, c in zip(pts, pts[1:] + pts[:1]):
                seg(a[0], a[1], c[0], c[1])
        for cut in self.cutouts:
            if cut[0] == "circle":
                _, x, y, d = cut
                s = pcbnew.PCB_SHAPE(b)
                s.SetShape(pcbnew.SHAPE_T_CIRCLE)
                s.SetCenter(P(x, y))
                s.SetEnd(P(x + d / 2, y))
                s.SetLayer(pcbnew.Edge_Cuts)
                s.SetWidth(mm(0.1))
                b.Add(s)
            else:  # a slot along x or along y
                _, x1, y1, x2, y2, wd = cut
                r = wd / 2
                if y1 == y2:
                    seg(x1, y1 - r, x2, y1 - r), seg(x2, y1 + r, x1, y1 + r)
                    arc(x2, y1 - r, x2 + r, y1, x2, y1 + r), arc(x1, y1 + r, x1 - r, y1, x1, y1 - r)
                else:
                    seg(x1 + r, y1, x1 + r, y2), seg(x1 - r, y2, x1 - r, y1)
                    arc(x1 + r, y2, x1, y2 + r, x1 - r, y2), arc(x1 - r, y1, x1, y1 - r, x1 + r, y1)
        w, h = self.size
        for i, (net, layers, pts, prio, clr, solid) in enumerate(self.zones):
            z = pcbnew.ZONE(b)
            ls = pcbnew.LSET()
            for name in layers:
                ls.AddLayer(b.GetLayerID(name))
            z.SetLayerSet(ls)
            z.SetNetCode(nets[board_net(net)].GetNetCode())
            z.SetAssignedPriority(prio)
            z.SetMinThickness(mm(0.2))
            z.SetLocalClearance(mm(clr if clr else 0.25))
            z.SetThermalReliefGap(mm(0.3))
            z.SetThermalReliefSpokeWidth(mm(0.5))
            if solid:
                z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            ol = z.Outline()
            ol.NewOutline()
            for x, y in (pts or [(0, 0), (w, 0), (w, h), (0, h)]):
                ol.Append(mm(OX + x), mm(OY + y))
            z.SetZoneName(f"{net} {'+'.join(layers)}")
            b.Add(z)
        for layers, pts in self.keepouts:
            z = pcbnew.ZONE(b)
            ls = pcbnew.LSET()
            for name in layers:
                ls.AddLayer(b.GetLayerID(name))
            z.SetLayerSet(ls)
            z.SetIsRuleArea(True)
            z.SetDoNotAllowZoneFills(True)
            z.SetDoNotAllowTracks(True)
            z.SetDoNotAllowVias(True)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowFootprints(False)
            ol = z.Outline()
            ol.NewOutline()
            for x, y in pts:
                ol.Append(mm(OX + x), mm(OY + y))
            b.Add(z)
        t = pcbnew.PCB_TEXT(b)
        t.SetText(f"{self.name} rev {self.rev}")
        t.SetLayer(pcbnew.F_SilkS)
        t.SetPosition(P(*getattr(self, "label_at", (w / 2, h - 1.6))))
        t.SetTextSize(pcbnew.VECTOR2I(mm(0.9), mm(0.9)))
        t.SetTextThickness(mm(0.13))
        b.Add(t)
        tb = b.GetTitleBlock()
        tb.SetTitle(self.title)
        tb.SetRevision(self.rev)
        tb.SetComment(0, "copperway example board. An example, not a proven design.")
        pcbnew.SaveBoard(str(path), b)
        # the board reads its net classes from the project file: load again, then fill the pours
        text = Path(path).read_text(encoding="utf-8")
        text = text.replace("\t(setup\n", "\t(setup\n" + self._stackup(), 1)
        text = text.replace("(thickness 1.6)", f"(thickness {self._total():.4g})", 1)
        Path(path).write_text(text, encoding="utf-8", newline="\n")
        b = pcbnew.LoadBoard(str(path))
        pcbnew.ZONE_FILLER(b).Fill(b.Zones())
        pcbnew.SaveBoard(str(path), b)

    def _total(self):
        return sum(l[2] for l in STACKS[self.layers]) + 0.02

    def _stackup(self):
        t = "\t\t(stackup\n"
        t += '\t\t\t(layer "F.SilkS"\n\t\t\t\t(type "Top Silk Screen")\n\t\t\t)\n'
        t += '\t\t\t(layer "F.Paste"\n\t\t\t\t(type "Top Solder Paste")\n\t\t\t)\n'
        t += '\t\t\t(layer "F.Mask"\n\t\t\t\t(type "Top Solder Mask")\n\t\t\t\t(thickness 0.01)\n\t\t\t)\n'
        for l in STACKS[self.layers]:
            if l[0] == "cu":
                t += f'\t\t\t(layer "{l[1]}"\n\t\t\t\t(type "copper")\n\t\t\t\t(thickness {l[2]})\n\t\t\t)\n'
            else:
                t += (f'\t\t\t(layer "{l[1]}"\n\t\t\t\t(type "{l[0]}")\n\t\t\t\t(thickness {l[2]})\n'
                      f'\t\t\t\t(material "{l[3]}")\n\t\t\t\t(epsilon_r {l[4]})\n\t\t\t\t(loss_tangent {l[5]})\n\t\t\t)\n')
        t += '\t\t\t(layer "B.Mask"\n\t\t\t\t(type "Bottom Solder Mask")\n\t\t\t\t(thickness 0.01)\n\t\t\t)\n'
        t += '\t\t\t(layer "B.Paste"\n\t\t\t\t(type "Bottom Solder Paste")\n\t\t\t)\n'
        t += '\t\t\t(layer "B.SilkS"\n\t\t\t\t(type "Bottom Silk Screen")\n\t\t\t)\n'
        t += '\t\t\t(copper_finish "None")\n\t\t\t(dielectric_constraints no)\n\t\t)\n'
        return t

    def project(self, root):
        base = dict(bus_width=12, line_style=0, microvia_diameter=0.3, microvia_drill=0.1,
                    pcb_color="rgba(0, 0, 0, 0.000)", schematic_color="rgba(0, 0, 0, 0.000)", wire_width=6,
                    tuning_profile="")
        classes = [dict(base, name="Default", priority=2147483647, **self.default_class)]
        for i, c in enumerate(self.classes):
            classes.append(dict(base, priority=i, **c))
        return json.dumps({
            "board": {"design_settings": {"rules": self.rules, "rule_severities": {"lib_footprint_issues": "ignore",
                                                                                 "lib_footprint_mismatch": "ignore"},
                                          "track_widths": sorted({0.0} | {c["track_width"] for c in classes}),
                                          "via_dimensions": [{"diameter": 0.0, "drill": 0.0}]}},
            "erc": {"rule_severities": {"lib_symbol_issues": "ignore", "lib_symbol_mismatch": "ignore",
                                        "footprint_link_issues": "ignore"}},
            "meta": {"filename": f"{self.name}.kicad_pro", "version": 3},
            "net_settings": {"classes": classes, "meta": {"version": 4},
                             "netclass_patterns": [{"netclass": c, "pattern": n} for n, c in self.assign]},
            "schematic": {"legacy_lib_dir": "", "legacy_lib_list": []},
            "sheets": [[root, "Root"]],
        }, indent=2) + "\n"

    def build(self, folder):
        folder = Path(folder)
        sch, root = self.schematic()
        (folder / f"{self.name}.kicad_sch").write_text(sch, encoding="utf-8", newline="\n")
        (folder / f"{self.name}.kicad_pro").write_text(self.project(root), encoding="utf-8", newline="\n")
        if self.dru:
            (folder / f"{self.name}.kicad_dru").write_text("(version 1)\n" + self.dru.strip() + "\n",
                                                           encoding="utf-8", newline="\n")
        self.board(folder / f"{self.name}.kicad_pcb")
        (folder / f"{self.name}.kicad_prl").unlink(missing_ok=True)
        nets = self.netlist()
        named = sorted({n for n in nets.values() if n})
        conns = sum(sum(1 for v in nets.values() if v == n) - 1 for n in named)
        print(f"{self.name}: {len(self.parts)} parts, {len(named)} nets, {conns} pin-to-pin connections "
              f"(before pours), {self.layers} layers, {self.size[0]} x {self.size[1]} mm")


# ---------------------------------------------------------------- short forms
def _two(self, sym, fp, ref, value, a, b, at, block, side="F"):
    return self.part(ref, sym, fp, value, {"1": a, "2": b}, at=at, block=block, side=side)


def R(self, ref, value, a, b, at, block, size="0603_1608", side="F"):
    return _two(self, "Device:R", f"Resistor_SMD:R_{size}Metric", ref, value, a, b, at, block, side)


def C(self, ref, value, a, b, at, block, size="0603_1608", side="F"):
    return _two(self, "Device:C", f"Capacitor_SMD:C_{size}Metric", ref, value, a, b, at, block, side)


def LED(self, ref, value, k, a, at, block):
    return _two(self, "Device:LED", "LED_SMD:LED_0603_1608Metric", ref, value, k, a, at, block)


Design.R, Design.C, Design.LED = R, C, LED
