"""Footprint libraries (project + global fp-lib-table, KiCad 10 nested tables) -> footprint geometry for placement."""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..io import sexpr
from ..platform_env import is_wsl, kicad_share_dirs, third_party_dirs, user_kicad_config_dirs

COURTYARD_MARGIN = 0.25  # used when a footprint has no courtyard (pads + fab outline + this)
SILK_REACH = 1.0  # mm: visible silk text may widen a footprint's keep-clear box by this much at most


def _host_path(p: str) -> str:
    """Windows paths in tables (C:/...) -> /mnt/c/... under WSL; untouched on native Linux."""
    m = re.match(r"^([A-Za-z]):[/\\](.*)$", p)
    return f"/mnt/{m.group(1).lower()}/{m.group(2).replace(chr(92), '/')}" if m and is_wsl() else p


def _kicad_dirs() -> dict[str, str]:
    """Defaults for the KiCad path variables (native Linux, then a Windows install seen from WSL)."""
    share = next((d for d in kicad_share_dirs() if Path(d, "footprints").exists()), "/usr/share/kicad")
    third = next((d for d in third_party_dirs() if Path(d).exists()), "")
    out = {}
    for v in ("9", "10"):
        out[f"KICAD{v}_FOOTPRINT_DIR"] = f"{share}/footprints"
        out[f"KICAD{v}_3DMODEL_DIR"] = f"{share}/3dmodels"
        out[f"KICAD{v}_TEMPLATE_DIR"] = f"{share}/template"
        out[f"KICAD{v}_3RD_PARTY"] = third
    return out


def global_tables() -> list[Path]:
    env = os.environ.get("COPPERWAY_FP_LIB_TABLE")
    cands = [env] if env else [f"{d}/fp-lib-table" for d in user_kicad_config_dirs()]
    return [Path(c) for c in cands if c and Path(c).exists()]


def lib_dirs(project_dir: Path) -> dict[str, Path]:
    """Library nickname -> .pretty directory. Project table first (it wins in KiCad), then the global table(s)."""
    var = {**_kicad_dirs(), **os.environ, "KIPRJMOD": str(Path(project_dir).resolve())}
    out: dict[str, Path] = {}

    def subst(u: str) -> str:
        return _host_path(re.sub(r"\$[{(](\w+)[})]", lambda m: var.get(m.group(1), m.group(0)), u))  # ${V} or old $(V)

    def read(table: Path, depth: int = 0):
        if depth > 4 or not table.exists():
            return
        try:
            libs_in = sexpr.parse(table.read_text(encoding="utf-8")).children("lib")
        except (ValueError, IndexError, OSError):  # a broken table (corpus: a symlink to another machine's) adds none
            return
        for lib in libs_in:
            name, kind = sexpr.unquote(lib.child("name")[1]), sexpr.unquote(lib.child("type")[1])
            uri = subst(sexpr.unquote(lib.child("uri")[1]))
            if kind == "Table":
                read(Path(uri), depth + 1)
            elif kind == "KiCad" and "$" not in uri:
                out.setdefault(name, Path(uri))

    read(Path(project_dir) / "fp-lib-table")
    for t in global_tables():
        read(t)
    if not out.get("Resistor_SMD"):  # no global table: the stock libraries by directory name
        fp = Path(_kicad_dirs()["KICAD10_FOOTPRINT_DIR"])
        for d in fp.glob("*.pretty"):
            out.setdefault(d.stem, d)
    return out


@dataclass
class Footprint:
    fpid: str
    node: sexpr.Node                   # the library footprint (untouched)
    box: tuple[float, float, float, float]  # courtyard bbox, footprint-local (x0, y0, x1, y1)
    pads: dict[str, list[tuple[float, float]]] = field(default_factory=dict)  # pad number -> local centres
    pad_boxes: list[tuple[float, float, float, float]] = field(default_factory=list)  # local pad extents
    tht: bool = False
    centres: dict = field(default_factory=dict, repr=False, compare=False)  # pin -> mean local pad centre (cache)
    placement_geometry: dict = field(default_factory=dict, repr=False, compare=False)
    has_courtyard: bool = False
    back_courtyard: bool = False  # library-local opposite face, before mirroring

    @property
    def w(self) -> float:
        return self.box[2] - self.box[0]

    @property
    def h(self) -> float:
        return self.box[3] - self.box[1]


def _num(n, i=1):
    return float(n[i])


def _points(item) -> list[tuple[float, float]]:
    """Points whose bbox covers the item (circles and arcs included)."""
    pt = {h: (_num(c), _num(c, 2)) for h in ("start", "end", "mid", "center") if (c := item.child(h)) is not None}
    if item.head == "fp_circle" and "center" in pt and "end" in pt:
        (cx, cy), (ex, ey) = pt["center"], pt["end"]
        r = math.hypot(ex - cx, ey - cy)
        return [(cx - r, cy - r), (cx + r, cy + r)]
    if item.head == "fp_arc" and {"start", "mid", "end"} <= set(pt):
        return _arc(pt["start"], pt["mid"], pt["end"])
    pts = list(pt.values())
    pl = item.child("pts")
    if pl is not None:
        pts += [(_num(p), _num(p, 2)) for p in pl.children("xy")]
    return pts


def _steps(r: float, span: float, n: int) -> int:
    """Enough chords for a span (rad) of radius r that none falls more than 1 um inside the arc (pocketmage: 24
    chords on a 3.3 mm ring sat 0.028 mm inside it, and a track 0.004 mm too close passed our check)."""
    return max(n, math.ceil(abs(span) / (2 * math.acos(max(-1.0, 1 - 0.001 / max(r, 1e-6)))))) if r > 0.001 else n


def _arc(a, m, b, n: int = 24) -> list[tuple[float, float]]:
    """Sample the circular arc a -> m -> b. a == b is a full circle (a and m opposite ends of a diameter: KiCad
    writes round outlines that way)."""
    (ax, ay), (mx, my), (bx, by) = a, m, b
    if math.hypot(ax - bx, ay - by) < 1e-9 and math.hypot(ax - mx, ay - my) > 1e-9:
        ux, uy, r = (ax + mx) / 2, (ay + my) / 2, math.hypot(ax - mx, ay - my) / 2
        t0, n = math.atan2(ay - uy, ax - ux), _steps(r, 2 * math.pi, n)
        return [(ux + r * math.cos(t0 + 2 * math.pi * k / n), uy + r * math.sin(t0 + 2 * math.pi * k / n)) for k in range(n + 1)]
    d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
    if abs(d) < 1e-12:
        return [a, m, b]
    ux = ((ax * ax + ay * ay) * (my - by) + (mx * mx + my * my) * (by - ay) + (bx * bx + by * by) * (ay - my)) / d
    uy = ((ax * ax + ay * ay) * (bx - mx) + (mx * mx + my * my) * (ax - bx) + (bx * bx + by * by) * (mx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    t0, tm, t1 = (math.atan2(p[1] - uy, p[0] - ux) for p in (a, m, b))
    span = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > span:  # the arc runs the other way round
        span -= 2 * math.pi
    n = _steps(r, span, n)
    return [(ux + r * math.cos(t0 + span * k / n), uy + r * math.sin(t0 + span * k / n)) for k in range(n + 1)]


def _bezier(p0, p1, p2, p3) -> list[tuple[float, float]]:
    """Sample a cubic Bezier curve with enough chords that none is more than 1 um from it."""
    bend = 6 * max(math.hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1]) for a, b, c in ((p0, p1, p2), (p1, p2, p3)))
    n = min(1000, max(8, math.ceil(math.sqrt(bend / 0.008))))  # (a chord over 1 / n is at most bend / 8 / n^2 away)
    out = []
    for t in (k / n for k in range(1, n)):
        w = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        out.append(tuple(sum(c * p[k] for c, p in zip(w, (p0, p1, p2, p3))) for k in (0, 1)))
    return [p0, *out, p3]


def edge_points(g: sexpr.Node, circle: int = 64) -> list[tuple[float, float]]:
    """The points of one drawn shape (gr_... or fp_...) as a line: the one reader of the board edge, for the placer
    (run.edge_loops) and the router (router/board.py). Closed shapes end at their first point. [] for what draws no
    line, for example text. circle: the chords of a full circle."""
    pt = {h: (_num(c), _num(c, 2)) for h in ("start", "end", "mid", "center") if (c := g.child(h)) is not None}
    kind = g.head[3:]
    if kind == "line":
        return [pt["start"], pt["end"]]
    if kind == "arc" and "mid" in pt:
        return _arc(pt["start"], pt["mid"], pt["end"])
    if kind == "arc" and g.child("angle") is not None:  # KiCad 5: start = centre, end = first point
        (cx, cy), (px, py), a = pt["start"], pt["end"], math.radians(_num(g.child("angle")))
        rot = lambda t: (cx + (px - cx) * math.cos(t) - (py - cy) * math.sin(t),  # noqa: E731
                         cy + (px - cx) * math.sin(t) + (py - cy) * math.cos(t))
        return _arc((px, py), rot(a / 2), rot(a))
    if kind == "rect":
        (x0, y0), (x1, y1) = pt["start"], pt["end"]
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    if kind == "circle":
        (cx, cy), (ex, ey) = pt["center"], pt["end"]
        r = math.hypot(ex - cx, ey - cy)
        return [(cx + r * math.cos(2 * math.pi * k / circle), cy + r * math.sin(2 * math.pi * k / circle))
                for k in range(circle + 1)]
    if kind not in ("curve", "poly") or g.child("pts") is None:
        return []
    out = []
    for c in g.child("pts").children():
        if c.head == "xy":
            out.append((_num(c), _num(c, 2)))
        elif c.head == "arc":  # an outline of KiCad 7 and newer
            out += _arc(*((_num(c.child(h)), _num(c.child(h), 2)) for h in ("start", "mid", "end")))
    if kind == "curve":
        return _bezier(*out) if len(out) == 4 else []
    return out + out[:1]


def info(fpid: str, node: sexpr.Node) -> Footprint:
    crt, fab, padpts, silk = [], [], [], []
    back_courtyard = False
    pads: dict[str, list[tuple[float, float]]] = {}
    tht, sides = False, set()
    for it in node.children():
        layer = it.child("layer")
        lname = sexpr.unquote(layer[1]) if layer is not None else ""
        if it.head in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
            if lname.endswith("CrtYd"):
                crt += _points(it)
                back_courtyard |= lname == "B.CrtYd"
            elif lname.endswith("Fab"):
                fab += _points(it)
        elif it.head == "fp_text" and it[1] == "user" and lname.endswith("SilkS") and it.child("hide") is None \
                and it.child("at") is not None:
            # library silk text can sit outside the courtyard (diode "K" marks): keep it clear of neighbours too
            # (a KiCad 6 "reference" / "value" fp_text is the movable label: placed or hidden later)
            at, txt = it.child("at"), sexpr.unquote(it[2]) if len(it) > 2 else ""
            font = it.child("effects").child("font") if it.child("effects") is not None else None
            h = float(font.child("size")[2]) if font is not None and font.child("size") is not None else 1.0
            hw = 0.4 * h * len(txt)
            silk += [(_num(at) - hw, _num(at, 2) - h / 2), (_num(at) + hw, _num(at, 2) + h / 2)]
        elif it.head == "pad":
            at, size = it.child("at"), it.child("size")
            x, y = _num(at), _num(at, 2)
            w, h = (_num(size), _num(size, 2)) if size is not None else (0.0, 0.0)
            ang = math.radians(_num(at, 3)) if len(at) > 3 else 0.0
            hw = abs(w / 2 * math.cos(ang)) + abs(h / 2 * math.sin(ang))
            hh = abs(w / 2 * math.sin(ang)) + abs(h / 2 * math.cos(ang))
            padpts += [(x - hw, y - hh), (x + hw, y + hh)]
            num = sexpr.unquote(it[1]) if len(it) > 1 and isinstance(it[1], str) else ""
            if num:
                pads.setdefault(num, []).append((x, y))
            tht |= len(it) > 2 and it[2] in ("thru_hole", "np_thru_hole")
            lays = it.child("layers")
            sides |= {sexpr.unquote(x)[0] for x in (lays[1:] if lays is not None else []) if sexpr.unquote(x).endswith(".Cu")}
    tht |= {"F", "B"} <= sides or "*" in sides  # pads on both sides (m2-pcie's card-edge fingers) hold both, like THT
    pts = (crt or fab + padpts) or silk or [(-0.5, -0.5), (0.5, 0.5)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if silk:  # silk text reaches past the body at most SILK_REACH (a module's pin labels: 21 -> 31 mm, Pico)
        b = (min(xs), min(ys), max(xs), max(ys))
        xs += [min(max(p[0], b[0] - SILK_REACH), b[2] + SILK_REACH) for p in silk]
        ys += [min(max(p[1], b[1] - SILK_REACH), b[3] + SILK_REACH) for p in silk]
    m = 0.0 if crt else COURTYARD_MARGIN
    boxes = [(a[0], a[1], b[0], b[1]) for a, b in zip(padpts[::2], padpts[1::2])]
    return Footprint(fpid, node, (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m), pads=pads, tht=tht,
                     pad_boxes=boxes, has_courtyard=bool(crt), back_courtyard=back_courtyard)


def load(fpid: str, libs: dict[str, Path]) -> Footprint:
    lib, _, name = fpid.partition(":")
    if lib not in libs:
        raise FileNotFoundError(f"footprint library {lib!r} (for {fpid}) is not in any fp-lib-table")
    f = libs[lib] / f"{name}.kicad_mod"
    if not f.exists():
        raise FileNotFoundError(f"footprint {fpid} not found: {f}")
    return info(fpid, sexpr.parse(f.read_text(encoding="utf-8")))


def missing_message(missing: list[tuple[str, str, str]], have_board: bool) -> str:
    """One message for every footprint that was found nowhere. missing: (reference, footprint id, reason)."""
    libs: dict[str, dict[str, list[str]]] = {}  # library -> footprint name -> references
    for ref, fpid, _ in missing:
        lib, _, name = fpid.partition(":")
        libs.setdefault(lib if name else "", {}).setdefault(name or lib, []).append(ref)
    lines = [f"{len(missing)} part(s) have a footprint that is in no library and not on the designer's board:"]
    for lib, names in sorted(libs.items()):
        lines.append(f"  library {lib!r}:" if lib else "  no library name in the footprint field:")
        lines += [f"    {name}: {', '.join(refs)}" for name, refs in sorted(names.items())]
    lines.append("Add each library to the project fp-lib-table or the global fp-lib-table, or name the designer's "
                 "board with --fp-board" + (" (it was given, but does not hold these footprints)." if have_board else "."))
    return "\n".join(lines)
