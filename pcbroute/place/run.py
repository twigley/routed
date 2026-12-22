"""Schematic -> placed KiCad 10 board (M9 placement pre-pass): netlist, footprints, roles, placement, board file."""
from __future__ import annotations

import dataclasses
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from ..io import sexpr
from . import board, footprints, function, mask, netlist, placer
from .kicad import message, run_cli


def upgrade_frame(frame: Path, out_dir: Path, stop: float | None = None) -> Path:
    """Older frames (KiCad 9 and before) -> a KiCad 10 copy via kicad-cli pcb upgrade; the user's file is not touched."""
    from ..io.kicad_pcb import format_version
    from ..verify.drc_kicad import _arg_path, find_kicad_cli
    ver, _ = format_version(frame)
    if ver is not None and ver >= int(board.K10_VERSION):
        return frame
    cli = find_kicad_cli()
    if not cli:
        raise FileNotFoundError("kicad-cli (KiCad 10) is needed to upgrade an older frame board")
    dst = Path(tempfile.mkdtemp(prefix="frame-", dir=out_dir)) / frame.name
    shutil.copyfile(frame, dst)  # retain write access even when the source is read-only
    result = run_cli([cli, "pcb", "upgrade", "--force", _arg_path(cli, dst)], f"upgrade of {frame.name}", 120,
                     undo=lambda: shutil.copyfile(frame, dst), stop=stop)  # a stopped upgrade can leave half a file
    if result.returncode or not dst.is_file() or (format_version(dst)[0] or 0) < int(board.K10_VERSION):
        raise RuntimeError(f"KiCad 10 upgrade failed for {frame}: {message(result)}")
    return dst


def edge_loops(root) -> list[list[tuple[float, float]]]:
    """Edge.Cuts drawings chained into closed loops (lines, arcs, rects, polygons, circles), largest first."""
    from .footprints import _arc
    segs: list[list[tuple[float, float]]] = []
    for g in root.children():
        lay = g.child("layer")
        if not (g.head and g.head.startswith("gr_") and lay is not None and sexpr.unquote(lay[1]) == "Edge.Cuts"):
            continue
        pt = {h: (float(c[1]), float(c[2])) for h in ("start", "end", "mid", "center") if (c := g.child(h)) is not None}
        if g.head == "gr_line":
            segs.append([pt["start"], pt["end"]])
        elif g.head == "gr_arc" and "mid" in pt:
            segs.append(_arc(pt["start"], pt["mid"], pt["end"]))
        elif g.head == "gr_arc" and g.child("angle") is not None:  # KiCad 5: start = centre, end = first point
            (cx, cy), (px, py), a = pt["start"], pt["end"], math.radians(float(g.child("angle")[1]))
            rot = lambda t: (cx + (px - cx) * math.cos(t) - (py - cy) * math.sin(t),  # noqa: E731
                             cy + (px - cx) * math.sin(t) + (py - cy) * math.cos(t))
            segs.append(_arc((px, py), rot(a / 2), rot(a)))
        elif g.head == "gr_rect":
            (x0, y0), (x1, y1) = pt["start"], pt["end"]
            segs.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
        elif g.head == "gr_circle":
            (cx, cy), (ex, ey) = pt["center"], pt["end"]
            r = ((ex - cx) ** 2 + (ey - cy) ** 2) ** 0.5
            segs.append([(cx + r * math.cos(2 * math.pi * k / 48), cy + r * math.sin(2 * math.pi * k / 48)) for k in range(49)])
        elif g.head == "gr_curve" and g.child("pts") is not None:  # a cubic Bezier: start, two control points, end
            p = [(float(q[1]), float(q[2])) for q in g.child("pts").children("xy")]
            if len(p) == 4:
                segs.append([tuple(sum(c * q[k] for c, q in zip(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t),
                                                                t ** 3), p)) for k in (0, 1))
                             for t in (i / 16 for i in range(17))])
        elif g.head == "gr_poly" and g.child("pts") is not None:
            ps = [(float(q[1]), float(q[2])) for q in g.child("pts").children("xy")]
            if ps:  # (a polygon of arcs only has no xy points)
                segs.append(ps + ps[:1])
    loops = []
    close = lambda a, b: abs(a[0] - b[0]) < 0.05 and abs(a[1] - b[1]) < 0.05  # noqa: E731  (KiCad chains
    # small gaps too: funbox-v3 has a 0.009 mm one between a line and an arc)
    while segs:
        loop = segs.pop(0)
        grown = True
        while grown and not close(loop[0], loop[-1]):
            grown = False
            for k, sg in enumerate(segs):
                if close(loop[-1], sg[0]):
                    loop += sg[1:]
                elif close(loop[-1], sg[-1]):
                    loop += sg[-2::-1]
                else:
                    continue
                segs.pop(k)
                grown = True
                break
        loops.append(loop)
    area = lambda lp: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(lp, lp[1:] + lp[:1]))) / 2  # noqa: E731
    if not loops:
        return []
    loops.sort(key=area, reverse=True)
    # A frame can have routed slots inside a motor or connector footprint.
    # Chain those edges locally so they cannot change the outer board bounds.
    for fp in root.children("footprint"):
        edges = [sexpr.Node(["gr_" + g.head[3:], *g[1:]]) for g in fp.children() if _edge(g)]
        if not edges:
            continue
        at = fp.child("at")
        x, y = float(at[1]), float(at[2])
        angle = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
        # Bottom-side graphics have already been mirrored in the board file.
        for local in edge_loops(sexpr.Node(["graphics", *edges])):
            points = [placer.local_to_board(u, v, angle, False) for u, v in local]
            loops.append([(x + dx, y + dy) for dx, dy in points])
    return loops


CLEAR = 0.2  # mm kept between frame copper and placed parts
FACING = ("J", "P", "CN", "CON", "USB", "SW", "BT")  # reference prefixes of what a case or a cable fixes in place


def _edge(g) -> bool:
    layer = g.child("layer")
    return bool(g.head and g.head.startswith(("gr_", "fp_")) and layer and sexpr.unquote(layer[1]) == "Edge.Cuts")


def _edge_signature(root):
    """Compare edge geometry at KiCad nm precision, including slots and footprint cutouts."""
    def coords(n):
        return tuple(coords(x) if isinstance(x, sexpr.Node) else round(float(x), 6)
                     if re.fullmatch(r"[-+\d.eE]+", x) and any(c.isdigit() for c in x) else x for x in n)

    shapes = []
    for container in [root, *root.children("footprint")]:
        for g in container.children():
            if not _edge(g):
                continue
            pose = () if container is root else (coords(container.child("at")), container.child("layer")[1])
            geom = tuple(coords(c) for c in g.children() if c.head in {"start", "mid", "end", "center", "pts", "angle"})
            if not geom:
                raise ValueError(f"Cannot check Edge.Cuts geometry for {g.head}")
            shapes.append((pose, g.head, geom))
    return sorted(shapes, key=repr)


def _locked_refs(root):
    refs = set()
    for fp in root.children("footprint"):
        locked = fp.child("locked")
        if ("locked" in fp or (locked is not None and "no" not in locked)
                or any(_edge(g) for g in fp.children())):
            refs.add(board.reference(fp))
    return refs - {""}


def check_frame(frame: Path, result: Path, hint: bool) -> None:
    expected = sexpr.parse(frame.read_text(encoding="utf-8"))
    actual = sexpr.parse(result.read_text(encoding="utf-8"))
    if _edge_signature(expected) != _edge_signature(actual):
        raise RuntimeError(f"Edge.Cuts changed unexpectedly in {result}")
    moved = fixed_moved(frame, result, only=_locked_refs(expected) if hint else None)
    if moved:
        raise RuntimeError(f"Moved or missing frame parts in {result}: {moved}")


def grow_frame(frame: Path, out: Path, frac: float) -> dict | None:
    """A copy of a frame with a rectangular outline grown by `frac` of its width and height, on the sides with no
    connector / switch within 5 mm (those stay where the case needs them); copper pours reaching the moved sides
    follow. None if the outline is not a rectangle or every side is held."""
    root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
    loops = edge_loops(root)
    edges = [g for g in root.children() if _edge(g)]
    if (len(loops) != 1 or sorted(g.head for g in edges) not in (["gr_rect"], ["gr_line"] * 4)
            or any(_edge(g) for fp in root.children("footprint") for g in fp.children())):
        return None
    corners = set(loops[0])
    if (loops[0][0] != loops[0][-1] or len(corners) != 4 or len({x for x, _ in corners}) != 2
            or len({y for _, y in corners}) != 2
            or any(x != u and y != v for (x, y), (u, v) in zip(loops[0], loops[0][1:]))):
        return None
    pinned, (X0, Y0, X1, Y1), *_ = frame_parts(Path(frame))
    held = {k for k, lim in (("l", X0), ("r", X1), ("t", Y0), ("b", Y1))
            for ref, (x, y, *_r) in pinned.items() if function._prefix(ref) in FACING
            and abs((x if k in "lr" else y) - lim) < 5.0}
    grow = {}
    for a, b, span in (("l", "r", X1 - X0), ("t", "b", Y1 - Y0)):
        free = [k for k in (a, b) if k not in held]
        for k in free:
            grow[k] = round(frac * span / len(free), 2)
    if not grow:
        return None

    def move(x, y):
        x = x - grow.get("l", 0) if x <= X0 + 1e-3 else x + grow.get("r", 0) if x >= X1 - 1e-3 else x
        y = y - grow.get("t", 0) if y <= Y0 + 1e-3 else y + grow.get("b", 0) if y >= Y1 - 1e-3 else y
        return x, y
    for g in root.children():
        lay = g.child("layer")
        if g.head and g.head.startswith("gr_") and lay is not None and sexpr.unquote(lay[1]) == "Edge.Cuts":
            for h in ("start", "end"):
                if (c := g.child(h)) is not None:
                    c[1], c[2] = (f"{v:.12g}" for v in move(float(c[1]), float(c[2])))
        elif g.head == "zone":
            for poly in g.children("polygon"):
                for q in poly.child("pts").children("xy"):
                    q[1], q[2] = (f"{v:.12g}" for v in move(float(q[1]), float(q[2])))
            for f in list(g.children("filled_polygon")):  # stale fill: KiCad refills
                g.remove(f)
    Path(out).write_text(sexpr.dumps(root) + "\n", encoding="utf-8", newline="\n")
    return grow


def _side(layers: list[str]) -> bool | None:
    """Placement side an item blocks: False = top, True = bottom, None = both; inner-only copper blocks nothing."""
    top = any(s.startswith("F.") or s in ("*.Cu", "F&B.Cu") for s in layers)
    bot = any(s.startswith("B.") or s in ("*.Cu", "F&B.Cu") for s in layers)
    return None if top and bot else (False if top else True if bot else "inner")


def _drawn_copper(root):
    """Outer copper graphics in the board and its retained footprints, in board coordinates."""
    for obj in [root, *root.children("footprint")]:
        at = obj.child("at") if obj is not root else None
        for g in obj.children():
            if g.head not in ("gr_poly", "fp_poly", "gr_rect", "fp_rect",
                              "gr_arc", "fp_arc", "gr_line", "fp_line", "gr_circle", "fp_circle"):
                continue
            layer = g.child("layers") or g.child("layer")
            if not layer:
                continue
            layers = [sexpr.unquote(s) for s in layer[1:] if isinstance(s, str)]
            side = _side([s for s in layers if s.endswith(".Cu")])
            if side == "inner":
                continue
            local = sexpr.Node(["fp_" + g.head[3:], *g[1:]])
            pts = footprints._points(local)
            if len(pts) < 2:
                continue
            if len(pts) == 2:
                (x0, y0), (x1, y1) = pts
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            if at:
                x, y = float(at[1]), float(at[2])
                angle = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
                pts = [(x + dx, y + dy) for dx, dy in
                       (placer.local_to_board(u, v, angle, False) for u, v in pts)]
            width = (g.child("stroke") or g).child("width")
            yield side, pts, ("copper", float(width[1]) / 2 if width else 0.0)


def _text_box(layer: str, x: float, y: float, ang: float, txt: str, effects) -> list[tuple[float, float]]:
    """The area that text on a board layer can cover, as a polygon in board coordinates, with the clearance margin.
    Text on copper or mask is bare metal or an opening: its real extent is larger than the glyph cell (the ink of a
    2 mm text with 0.3 mm strokes reaches 2.5 mm above the baseline), so reserve the full character widths and
    1.25 times the height."""
    font = effects.child("font") if effects is not None else None
    size = font.child("size") if font is not None else None
    thick = font.child("thickness") if font is not None else None
    just = effects.child("justify") if effects is not None else None
    h = float(size[2]) if size is not None else 1.0
    lines = txt.split("\n")
    w = 0.85 * h * max(len(ln) for ln in lines) + CLEAR
    metal = layer.endswith((".Mask", ".Cu"))
    ink = h
    if metal:
        stroke = float(thick[1]) if thick is not None else 0.0
        w = max(w, (float(size[1]) if size is not None else h) * 1.2 * max(map(len, lines)) + stroke + CLEAR)
        ink = 1.25 * h + stroke / 2
    x0 = x if just is not None and "left" in just else x - w if just is not None and "right" in just else x - w / 2
    hh = ink * len(lines) / 2 + CLEAR
    box = [(x0, y - hh), (x0 + w, y - hh), (x0 + w, y + hh), (x0, y + hh)]
    if metal:
        dy = hh if just and "top" in just else -hh if just and "bottom" in just else 0.0
        box = [(px, py + dy) for px, py in box]
        mirror = -1 if just is not None and "mirror" in just else 1
        return [(x + dx, y + dy) for dx, dy in
                (placer.local_to_board(mirror * (px - x), py - y, ang, False) for px, py in box)]
    if round(ang) % 180:
        box = [(x + (py - y), y - (px - x)) for px, py in box]
    return box


def _foreign_texts(f) -> list[tuple]:
    """Text on a mask layer in a frame footprint, hidden or not: KiCad's DRC counts it as an opening (the logo of
    Bitaxe has a hidden "LOGO" value on B.Mask that bridged a pad of C21). As ("keepout", side, None, polygon)."""
    out = []
    fat = f.child("at")
    fx, fy = float(fat[1]), float(fat[2])
    frot = float(fat[3]) if len(fat) > 3 and fat[3] not in ("locked", "unlocked") else 0.0
    for t in f.children():
        if t.head not in ("fp_text", "property") or len(t) < 3 or t.child("layer") is None:
            continue
        layer, at = sexpr.unquote(t.child("layer")[1]), t.child("at")
        if not layer.endswith(".Mask") or at is None:
            continue
        txt = board.text_of(t)
        if not txt:
            continue
        dx, dy = placer.local_to_board(float(at[1]), float(at[2]), frot, False)
        ang = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
        out.append(("keepout", _side([layer]), None, _text_box(layer, fx + dx, fy + dy, ang, txt, t.child("effects"))))
    return out


def frame_obstacles(root, mask_nets: bool = False) -> list[tuple]:
    """Copper and keep-outs already in a frame, as (kind, side, net or None, polygon) for the placer: vias (both
    sides), outer-layer tracks, outer-layer zone fills (caller exempts the ground pour), rule areas that forbid
    footprints. Pinned footprints are handled as fixed parts, not here. mask_nets: mask.openings handles the text and
    the outlines on the solder mask, by their nets."""
    from .footprints import _arc
    out = []
    net_of = lambda n: sexpr.unquote(n.child("net")[-1]) if n.child("net") is not None else None  # noqa: E731
    for g in root.children():
        if g.head == "via":
            at, r = g.child("at"), float(g.child("size")[1]) / 2 + CLEAR
            x, y = float(at[1]), float(at[2])
            out.append(("via", None, net_of(g), [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)]))
        elif g.head in ("segment", "arc"):
            side = _side([sexpr.unquote(g.child("layer")[1])])
            if side == "inner":
                continue
            a, b = (float(g.child("start")[1]), float(g.child("start")[2])), (float(g.child("end")[1]), float(g.child("end")[2]))
            pts = _arc(a, (float(g.child("mid")[1]), float(g.child("mid")[2])), b, 8) if g.head == "arc" else [a, b]
            h = float(g.child("width")[1]) / 2 + CLEAR
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            out.append(("track", side, net_of(g), [(min(xs) - h, min(ys) - h), (max(xs) + h, min(ys) - h),
                                          (max(xs) + h, max(ys) + h), (min(xs) - h, max(ys) + h)]))
        elif g.head == "gr_text" and g.child("layer") is not None and g.child("hide") is None and \
                sexpr.unquote(g.child("layer")[1]) in ("F.SilkS", "B.SilkS", "F.Mask", "B.Mask", "F.Cu", "B.Cu"):
            # Text on a mask layer is an aperture and can bridge exposed pads.
            layer = sexpr.unquote(g.child("layer")[1])
            if mask_nets and layer.endswith(".Mask"):
                continue
            at, txt = g.child("at"), sexpr.unquote(g[1])
            box = _text_box(layer, float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0, txt,
                            g.child("effects"))
            out.append(("text" if layer.endswith(".SilkS") else "keepout", _side([layer]), None, box))
        elif g.head in ("gr_rect", "gr_poly") and g.child("layer") is not None and \
                sexpr.unquote(g.child("layer")[1]) in ("F.Mask", "B.Mask"):
            # a drawn solder-mask opening: bare copper on purpose (am32's power / phase copper, left open for heat
            # and extra solder); a part there would short to it
            if mask_nets and g.child("fill") is not None and g.child("fill")[1] in ("no", "none"):
                continue  # only the line is open
            if g.head == "gr_rect":
                (x0, y0), (x1, y1) = [(float(g.child(k)[1]), float(g.child(k)[2])) for k in ("start", "end")]
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            else:
                pts = [(float(q[1]), float(q[2])) for q in g.child("pts").children("xy")]
            out.append(("keepout", _side([sexpr.unquote(g.child("layer")[1])]), None, pts))
        elif g.head == "zone":
            ko = g.child("keepout")
            if ko is not None:
                fpk, trk = ko.child("footprints"), ko.child("tracks")
                if not any(k is not None and k[1] == "not_allowed" for k in (fpk, trk)):
                    continue  # (a part inside a track keep-out could not be reached on its own layer)
                lay = g.child("layers") or g.child("layer")
                side = _side([sexpr.unquote(x) for x in lay[1:]])
                pts = [(float(p[1]), float(p[2])) for p in g.child("polygon").child("pts").children("xy")]
                if side == "inner" and (fpk is None or fpk[1] != "not_allowed"):
                    continue  # a track keep-out on inner layers only says nothing about parts on the surface
                kind = "keepout" if fpk is not None and fpk[1] == "not_allowed" else "track_keepout"
                out.append((kind, None if side == "inner" else side, None, pts))
                continue
            for fp in g.children("filled_polygon"):
                side = _side([sexpr.unquote(fp.child("layer")[1])])
                if side != "inner":
                    out.append(("zone", side, net_of(g), [(float(p[1]), float(p[2])) for p in fp.child("pts").children("xy")]))
    return out


def _foreign(f, parts) -> tuple | None:
    """A frame footprint the schematic does not have (a mounting hole, a logo; several may share "REF**"): it stays
    and blocks its courtyard, as (side, polygon). None for a schematic part (placed as an item); a schematic part
    with no footprint field is not placed, so the frame's copy stays (eurorack-pmod's mounting holes)."""
    ref = board.reference(f)
    if ref in parts and getattr(parts[ref], "footprint", True):
        return None
    fp = footprints.info("", f)  # (a board's footprint graphics are stored flipped already: no mirror)
    at = f.child("at")
    x, y, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
    x0, y0, x1, y1 = fp.box
    pts = [(x + dx, y + dy) for dx, dy in (placer.local_to_board(px, py, rot, False)
                                          for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))]
    return (None if fp.tht else sexpr.unquote(f.child("layer")[1]) == "B.Cu", pts)


def routing_layers(root, copper: int, outline) -> int:
    """Layers that carry tracks, for the congestion estimate: the outer two, plus each inner layer that zones cover
    less than half of (cm4: 6 layers, all 4 inner ones planes -> 2, not the 5 assumed before)."""
    area = (outline[2] - outline[0]) * (outline[3] - outline[1])
    cover: dict[str, float] = {}
    for z in root.children("zone"):
        lay, poly = z.child("layer") or z.child("layers"), z.child("polygon")
        if z.child("keepout") is not None or lay is None or poly is None or poly.child("pts") is None:
            continue
        pts = [(float(p[1]), float(p[2])) for p in poly.child("pts").children("xy")]
        a = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))) / 2
        for n in (sexpr.unquote(x) for x in lay[1:]):
            if n.startswith("In"):
                cover[n] = cover.get(n, 0.0) + a
    return 2 + sum(1 for k in range(1, copper - 1) if cover.get(f"In{k}.Cu", 0.0) < 0.5 * area) if copper >= 4 else copper


def _unplaced(f, box) -> bool:
    """No pad of the footprint can reach the outline box: KiCad's "Update PCB from Schematic" pile, not placed yet."""
    at, (X0, Y0, X1, Y1) = f.child("at"), box
    x, y = float(at[1]), float(at[2])
    reach = max((math.hypot(float(q.child("at")[1]), float(q.child("at")[2])) + max(map(float, q.child("size")[1:3]))
                 for q in f.children("pad") if q.child("at") and q.child("size")), default=0.0)
    return math.hypot(max(X0 - x, 0.0, x - X1), max(Y0 - y, 0.0, y - Y1)) > reach


def poses(root, box=None) -> dict:
    """ref -> (x, y, rot, bottom) of a board's footprints (with box: only those placed on it)."""
    out = {}
    for f in root.children("footprint"):
        ref = board.reference(f)
        at = f.child("at")
        if box is not None and _unplaced(f, box):
            continue
        out[ref] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked")
                    else 0.0, sexpr.unquote(f.child("layer")[1]) == "B.Cu")
    return out


def fixed_moved(frame: Path, board_path: Path, only: set[str] | None = None) -> list[str]:
    """Parts placed in the frame that are missing from, or not at exactly their frame pose in, the written board
    (docs/design/V5_DECISION.md: a user's placed part is never moved). Empty when the contract holds."""
    root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
    loop = (edge_loops(root) or [None])[0]
    want = poses(root, loop and (min(x for x, _ in loop), min(y for _, y in loop),
                                 max(x for x, _ in loop), max(y for _, y in loop)))
    got = poses(sexpr.parse(Path(board_path).read_text(encoding="utf-8")))
    bad = []
    for ref, (x, y, r, b) in want.items():
        if only is not None and ref not in only:
            continue
        g = got.get(ref)
        if g is None:
            bad.append(f"{ref}: missing")
        elif abs(g[0] - x) > 1e-4 or abs(g[1] - y) > 1e-4 or abs((g[2] - r + 180) % 360 - 180) > 1e-3 or g[3] != b:
            bad.append(f"{ref}: at {g} instead of {(x, y, r, b)}")
    return bad


def frame_parts(frame: Path) -> tuple[dict, tuple[float, float, float, float], int, list]:
    """Pinned parts (ref -> x, y, rot, bottom), outline bbox, copper layer count and outline loops of a frame."""
    root = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
    loops = edge_loops(root)
    obstacles = frame_obstacles(root, mask_nets=_on("MASK"))
    if not loops:
        raise ValueError(f"{frame}: no Edge.Cuts outline")
    xs, ys = [p[0] for p in loops[0]], [p[1] for p in loops[0]]
    box = (min(xs), min(ys), max(xs), max(ys))
    copper = sum(1 for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
    return poses(root, box), box, copper, loops, obstacles


def translate_constraints(path: Path, renames: dict[str, str], out: Path) -> Path:
    """A constraints file written against the frame's net names -> the schematic's names (frame copper was
    renamed the same way). Only exact net-name strings change."""
    import yaml
    from ..constraints.derive_rules import load_intent

    def walk(v):
        if isinstance(v, dict):
            return {walk(k): walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return renames.get(v, v) if isinstance(v, str) else v

    out.write_text(yaml.safe_dump(walk(load_intent(Path(path))), sort_keys=False), encoding="utf-8")
    return out


def _drc_sections(report: dict) -> tuple[list[dict], list[dict], list[dict]]:
    if not isinstance(report, dict):
        raise ValueError("expected a JSON object")
    if "included_severities" in report:
        severities = report["included_severities"]
        if not isinstance(severities, list) or "error" not in severities:
            raise ValueError("report did not include error severity")
    sections = []
    for name in ("violations", "unconnected_items", "schematic_parity"):
        entries = report.get(name, [] if name == "schematic_parity" else None)
        if not isinstance(entries, list) or any(
            not isinstance(entry, dict) or not isinstance(entry.get("type"), str) or not entry["type"]
            or not isinstance(entry.get("severity"), str) or not entry["severity"]
            or not isinstance(entry.get("items", []), list)
            or any(not isinstance(item, dict) for item in entry.get("items", []))
            for entry in entries
        ):
            raise ValueError(f"missing or invalid {name}")
        sections.append(entries)
    return tuple(sections)


def _drc_items(root: sexpr.Node) -> dict[str, str | None]:
    """Map board item UUIDs, including footprint pads and graphics, to their footprint references."""
    items = {}

    def visit(node, ref=None):
        if node.head == "footprint":
            ref = board.reference(node) or None
        uid = node.child("uuid") or node.child("tstamp")
        if uid and len(uid) > 1:
            items[sexpr.unquote(uid[1])] = ref
        for child in node.children():
            visit(child, ref)

    visit(root)
    return items


_POSITION_ERRORS = frozenset({
    "clearance", "shorting_items", "hole_clearance", "hole_to_hole", "holes_co_located",
    "courtyards_overlap", "pth_inside_courtyard", "npth_inside_courtyard", "copper_edge_clearance",
    "solder_mask_bridge", "items_not_allowed", "silk_overlap", "silk_over_copper", "silk_edge_clearance",
    "footprint_inside_courtyard", "footprint_overlaps_outline", "footprint_outside_board",
})


def placement_blocker(error: dict) -> bool:
    """Can a different placement separate the reported objects? Keep all other DRC findings visible."""
    if error["type"] not in _POSITION_ERRORS:
        return False
    items = error.get("items", [])
    if not any(i.get("placement_origin") == "movable" for i in items):
        return False
    # A rigid move cannot change the separation of two features of the same footprint.
    ref = items[0].get("reference")
    if len(items) > 1 and ref and all(i.get("reference") == ref for i in items):
        return False
    return True


def _refill_and_check(board_path: Path, drop_dangling: bool = True, *, frame_root: sexpr.Node | None = None,
                      stop: float | None = None) -> dict:
    """Refill the written board and retain the full error details. Open connections are expected before routing."""
    from ..verify.drc_kicad import _arg_path, find_kicad_cli
    rep = board_path.with_suffix(".drc.json")

    def restore():  # a stopped check can leave half a report or half a board
        rep.unlink(missing_ok=True)
        board_path.write_bytes(before)

    try:
        rep.unlink(missing_ok=True)
        before = board_path.read_bytes()
        cli = find_kicad_cli()
        if not cli:
            return {"status": "unavailable", "skipped": "kicad-cli not found (pour not filled)"}
        result = run_cli([cli, "pcb", "drc", "--refill-zones", "--save-board", "--schematic-parity",
                          "--format", "json", "--severity-all", "--units", "mm",
                          "-o", _arg_path(cli, rep), _arg_path(cli, board_path)], "check of the placed board", 300,
                         undo=restore, stop=stop)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        return {"status": "error", "error": f"Could not run kicad-cli DRC: {exc}"}
    if result.returncode or not rep.is_file():
        detail = result.stderr.strip() or result.stdout.strip() or "no successful report produced"
        failure = {"status": "error", "error": f"kicad-cli DRC failed (exit {result.returncode}): {detail}"}
        if rep.is_file():
            failure["report"] = str(rep)
        return failure
    try:
        report = json.loads(rep.read_text(encoding="utf-8-sig"))
        violations, unconnected, parity = _drc_sections(report)
    except (OSError, ValueError) as exc:
        return {"status": "error", "report": str(rep), "error": f"Could not read KiCad DRC report: {exc}"}
    dangling = {i["uuid"] for v in violations if v["type"] == "via_dangling" for i in v.get("items", [])
                if isinstance(i.get("uuid"), str)}
    if dangling and drop_dangling:  # frame vias whose parts moved away: remove, then check again
        text = board_path.read_text(encoding="utf-8")
        keep, last = [], 0
        for head, a, b in sexpr.top_level_spans(text):
            uid = sexpr.parse(text[a:b]).child("uuid") if head == "via" else None
            if uid and sexpr.unquote(uid[1]) in dangling:
                keep.append(text[last:a])
                last = b
        if keep:
            board_path.write_text("".join(keep) + text[last:], encoding="utf-8", newline="\n")
            out = _refill_and_check(board_path, drop_dangling=False, frame_root=frame_root, stop=stop)
            out["dangling_vias_removed"] = len(keep)
            return out
    errors = [v for v in [*violations, *parity] if v["severity"] == "error"]
    if errors:
        frame_items = _drc_items(frame_root) if frame_root is not None else {}
        actual_items = _drc_items(sexpr.parse(board_path.read_text(encoding="utf-8")))
        for violation in errors:
            for item in violation.get("items", []):
                uid = item.get("uuid")
                ref = actual_items.get(uid) if isinstance(uid, str) else None
                if ref:
                    item["reference"] = ref
                if isinstance(uid, str) and uid in actual_items:
                    item["placement_origin"] = "frame" if uid in frame_items else "movable" if ref else "generated"
                else:
                    item["placement_origin"] = "unknown"
    placement = ("courtyards_overlap", "lib_footprint_mismatch", "pth_inside_courtyard", "npth_inside_courtyard",
                 "copper_edge_clearance", "silk_overlap", "silk_over_copper", "silk_edge_clearance", "text_height",
                 "via_dangling")
    blocking = [i for i, v in enumerate(errors) if placement_blocker(v)]
    counts = Counter(v["type"] for v in errors)
    blocked = Counter(errors[i]["type"] for i in blocking)
    summary = {"status": "failed" if errors else "passed", "report": str(rep),
               "blocking_error_indices": blocking, "blocking_error_counts": dict(blocked),
               "nonblocking_error_counts": dict(counts - blocked),
               "error_counts": dict(counts), "errors": errors,
               "unconnected": len(unconnected), "ignored_checks": report.get("ignored_checks", []),
               "placement_issues": dict(Counter(v["type"] for v in violations if v["type"] in placement)),
               "schematic_parity": dict(Counter(v["type"] for v in parity))}
    if "schematic_parity" not in report:
        summary["schematic_parity_skipped"] = "KiCad report omitted schematic parity"
    elif not parity and not board_path.with_suffix(".kicad_sch").is_file():
        summary["schematic_parity_skipped"] = "No matching schematic was staged"
    return summary


def _on(feature: str) -> bool:
    """A/B switches for benchmarks: PCBROUTE_PLACE_ESCAPE=0 / PCBROUTE_PLACE_CONGESTION=0 turn a step off."""
    return os.environ.get(f"PCBROUTE_PLACE_{feature}", "1") != "0"


def _min_text(pro: Path) -> float:
    """The project's minimum silkscreen text height (labels are never smaller); KiCad's default 0.8 mm."""
    try:
        return float(json.loads(pro.read_text(encoding="utf-8"))["board"]["design_settings"]["rules"]["min_text_height"])
    except (OSError, ValueError, KeyError):
        return 0.8


def _via_ring(pro: Path) -> float:
    """Fan-out room around fine-pitch ICs: one via + its clearance (Default netclass), 0.5 mm by default."""
    try:
        d = json.loads(pro.read_text(encoding="utf-8"))
        nc = next(c for c in d["net_settings"]["classes"] if c.get("name") == "Default")
        return float(nc["via_diameter"]) + float(nc["clearance"])
    except (OSError, ValueError, KeyError, StopIteration):
        return 0.5


def _pitch(pro: Path) -> float:
    """Track pitch (Default netclass width + clearance) for the congestion estimate; KiCad's defaults otherwise."""
    try:
        d = json.loads(pro.read_text(encoding="utf-8"))
        nc = next(c for c in d["net_settings"]["classes"] if c.get("name") == "Default")
        return float(nc["track_width"]) + float(nc["clearance"])
    except (OSError, ValueError, KeyError, StopIteration):
        return 0.45


def _placement_clearances(pro: Path, fab: str, copper: int, frame_root: sexpr.Node | None = None, *,
                          nets: Iterable[str] = ()) -> dict:
    from ..constraints.derive_rules import _stackup
    from ..constraints.standards import fab_floors, fab_holes
    from ..router.board import _net_classes, _net_clearances

    try:
        project = json.loads(pro.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        project = {}
    rules = project.get("board", {}).get("design_settings", {}).get("rules", {})
    net_settings = project.get("net_settings", {})
    default = next((c for c in net_settings.get("classes", []) if c.get("name") == "Default"), {})
    thickness = _stackup(frame_root).get("outer_copper_mm") if frame_root is not None else None
    floors = fab_floors(fab, copper, thickness) if fab != "none" else {}
    holes = fab_holes(fab, copper, thickness) if fab != "none" else {}
    clearances = {
        "clearance": max(rules.get("min_clearance", 0), default.get("clearance", 0.2),
                         floors.get("min_clearance", 0), holes.get("smd_pad_gap", 0)),
        "hole_clearance": max(rules.get("min_hole_clearance", 0.25), holes.get("pth_to_track", 0)),
        "hole_to_hole": max(rules.get("min_hole_to_hole", 0.25), holes.get("pad_hole_to_hole", 0)),
        "edge_clearance": max(rules.get("min_copper_edge_clearance", 0.5), floors.get("min_copper_edge_clearance", 0)),
    }
    by_net = _net_clearances(net_settings, _net_classes(net_settings, nets), clearances["clearance"])
    if by_net:
        clearances["net_clearances"] = by_net
    return clearances


def _copy_project(pro: Path, dst: Path, fab: str, copper: int) -> None:
    """KiCad refills zones using the project rules, independently of the routing grid."""
    if fab != "none":
        from ..constraints.standards import fab_floors
        data = json.loads(pro.read_text(encoding="utf-8-sig"))
        rules = data.get("board", {}).get("design_settings", {}).get("rules", {})
        key = "min_copper_edge_clearance"
        floor = fab_floors(fab, copper)[key]
        if key in rules and rules[key] < floor:
            rules[key] = floor
            dst.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            return
    shutil.copyfile(pro, dst)


def _renamed_rule_nets(dru: Path, renames: dict[str, str]) -> list[str]:
    """Flag direct net selectors that would lose a target when frame nets are renamed."""
    from ..constraints.derive_rules import wildcard
    text = "\n".join(line for line in dru.read_text(encoding="utf-8-sig").splitlines()
                     if not line.lstrip().startswith("#"))
    patterns = [wildcard(name) for name in re.findall(r"\b[AB]\.(?:NetName|Net)\s*[!=]=\s*'([^']*)'", text, re.I)]
    return sorted(old for old, new in renames.items() if any(rx.match(old) and not rx.match(new) for rx in patterns))


def _placement_rules(sch: Path, frame: Path | None, out_dir: Path) -> Path | None:
    """Use the schematic project's custom rules, never an unrelated frame or stale output's rules."""
    from ..io.outputs import check_destination
    board_path = sch.with_suffix(".kicad_pcb")
    check_destination(board_path, out_dir)
    if out_dir.resolve() == sch.parent.resolve() or (frame and (out_dir / board_path.name).resolve() == Path(frame).resolve()):
        raise SystemExit("pcbroute: placement would overwrite the input project. Choose another output folder.")
    dru = sch.with_suffix(".kicad_dru")
    if frame:
        other = Path(frame).with_suffix(".kicad_dru")
        if other.is_file() and (not dru.is_file() or other.read_bytes() != dru.read_bytes()):
            raise SystemExit(f"pcbroute: frame rules in {other} differ from or are missing in {dru}. "
                             "Reconcile the rules and net names in a project copy before placing.")
    if not dru.is_file():
        return None
    dst = out_dir / dru.name
    if dst.exists() and dst.read_bytes() != dru.read_bytes():
        raise SystemExit(f"pcbroute: conflicting custom rules in {dst}. Choose another output folder.")
    return dru


def _regions_note(regions: dict) -> str:
    """What the placer did on a board that cut-outs divide (experiments.Regions), in plain words."""
    n, out = len(regions["in_small"]), regions["outside"]
    text = (f"Cut-outs divide this board into {regions['count']} areas, and the gaps between them are too narrow for "
            "two tracks. The placer kept "
            + (f"each part in the area of its connections ({n} part{'s' * (n != 1)} in the smaller areas)." if n else
               "all connected parts in the area that holds the fixed parts."))
    if out:
        text += (f" No room there for {', '.join(out)}: placed in another area, so some of the connections can stay "
                 "open. Make more room in that area, or move a part to the other side.")
    return text


def open_edges_note(n: int) -> str:
    return (f"pcbroute could not read {n} piece{'s' * (n != 1)} of the board edge (Edge.Cuts) as a closed line, so it can "
            "refuse good spots. If the design rule check of KiCad reports a malformed outline, correct the edge")


def _within_limit(open_edges: int, items, *args, **kw) -> dict:
    """placer.place(), with a clear message when the time budget ends before the parts have a legal layout."""
    try:
        return placer.place(items, *args, **kw)
    except placer.PlacementTimeout as exc:
        raise RuntimeError(
            "Placement stopped at the end of the time budget: not all parts had a legal spot yet. "
            + (open_edges_note(open_edges) if open_edges else "Give more time with --budget, or a larger board")
            + ".") from exc


def place_schematic(sch: Path, out_dir: Path, frame: Path | None = None, copper: int = 2, both_sides: bool = False,
                    seed: int = 0, iters: int = 1500,
                    util: float = 0.5, spread: float = 1.0, hint: bool = False, fp_board: Path | None = None,
                    fab: str = "none", deadline: float | None = None, stop: float | None = None) -> dict:
    """deadline: the optional iterations end (a monotonic time). stop: the hard limit. If not all parts have a legal
    spot then, a RuntimeError says so."""
    t0 = time.monotonic()
    sch, out_dir = Path(sch).resolve(), Path(out_dir)
    dru = _placement_rules(sch, frame, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    nl = netlist.from_schematic(sch, out_dir / "netlist", stop)
    libs = footprints.lib_dirs(sch.parent)
    spare = board.library_footprints(fp_board) if fp_board else {}  # footprints as a board has them
    roles = function.derive(nl)
    if not _on("STACK"):  # A/B switch: no power-stage stacking
        roles.pairs = [p for p in roles.pairs if not (p[0] in roles.stack and p[2] in roles.stack[p[0]])]
        roles.stack = {}
    log: dict = {"schematic": str(sch), "parts": len(nl.parts), "nets": len(nl.nets)}
    pinned, outline, loops, obstacles = {}, None, None, []
    renames: dict = {}
    if frame:
        frame = upgrade_frame(Path(frame), out_dir, stop)
        if hint:  # a previous layout's tracks belong to where its parts were: they would only block the re-place
            text = Path(frame).read_text(encoding="utf-8")
            for _, a, b in sorted((s for s in sexpr.top_level_spans(text) if s[0] in ("segment", "arc", "via")),
                                  key=lambda s: -s[1]):
                text = text[:a] + text[b:]
            frame = Path(tempfile.mkdtemp(prefix="hint-", dir=out_dir)) / Path(frame).name
            frame.write_text(text, encoding="utf-8", newline="\n")
        froot = sexpr.parse(Path(frame).read_text(encoding="utf-8"))
        locked = _locked_refs(froot)
        # the frame's footprints as drawn: a part whose board footprint differs from the schematic's (esp32_canbus:
        # PCM_Espressif WROOM on the board, RF_Module in the schematic) was sized from the library and had C3 on its pins
        frame_copies = board.library_footprints(frame)
        spare = {**frame_copies, **spare}
        renames = board.frame_net_map(froot, nl.parts)
        if dru and renames and (affected := _renamed_rule_nets(dru, renames)):
            raise SystemExit(f"pcbroute: frame net names used by {dru} would change: {affected}. "
                             "Align the frame and schematic net names on a copy before placing.")
        pinned, outline, copper, loops, obstacles = frame_parts(frame)
        # the ground pour refills around parts; every other frame copper / keep-out blocks its side
        obstacles = [(side, pts, True if kind == "via" else "poly" if kind in ("zone", "track_keepout") else False)
                     for kind, side, net, pts in obstacles if not (kind == "zone" and net in roles.ground)]
        obstacles += [o for f in froot.children("footprint") if (o := _foreign(f, nl.parts))]
        if not _on("MASK"):
            obstacles += [(side, pts, False) for f in froot.children("footprint") if _foreign(f, nl.parts)
                          for _, side, _, pts in _foreign_texts(f)]  # (Problem takes (side, polygon, flag))
        obstacles.extend(_drawn_copper(froot))
    if not roles.blocks:  # the schematic's sheets are the designer's functional blocks
        roles.blocks = function.sheet_blocks(nl)
    items, skipped, kept, missing = [], [], [], []
    for ref, p in sorted(nl.parts.items()):
        if not p.footprint:
            # A symbol with an empty Footprint field is not placed. If the frame holds a part with this reference on
            # its outline (a mounting hole drawn only on the board), that copy stays as drawn and blocks its
            # courtyard (see _foreign). Only a symbol that has no such copy is missing a footprint.
            (kept if ref in pinned else skipped).append(ref)
            continue
        # The writer retains the actual fixed footprint, including local pad edits.
        # Another instance of the same library ID can have different copper.
        node = frame_copies.get("ref=" + ref) if ref in pinned and (not hint or ref in locked) else None
        node = node or spare.get(p.footprint) or spare.get("ref=" + ref)
        # (KiCad's ESP32-WROOM courtyard now spans the antenna keep-out, 48 x 41 mm against the designer's 20 x 20)
        try:
            fp = footprints.info(p.footprint, node) if node is not None else footprints.load(p.footprint, libs)
        except FileNotFoundError as exc:
            # Last resort: a footprint of the same name from the board. The user's own library comes first, because
            # another library can have a different footprint with this name.
            node = spare.get("name=" + p.footprint.rpartition(":")[2])
            if node is None:  # collect every missing footprint: the designer fixes them in one pass
                missing.append((ref, p.footprint, str(exc)))
                continue
            fp = footprints.info(p.footprint, node)
        it = placer.Item(ref, fp, roles.kind[ref])
        it.may_flip = both_sides and not it.fp.tht and it.kind not in ("connector", "mount")
        if ref in pinned and hint and ref not in locked:  # locked and mechanical parts stay fixed even with hints
            if it.kind != "passive" and ref not in roles.owner:  # decoupling cap, pull-up, a crystal's load cap) go
                # where they serve; the rest stay where drawn unless they overlap or sit off the board, a connector
                # moved out to the nearest edge, or left as drawn where it already hangs over one (a panel BNC)
                it.x, it.y, it.rot, it.bottom = pinned[ref]
                if ref in roles.edge and placer.overhangs(it, outline):
                    it.fixed = True
                else:
                    it.anchor = placer.edge_spot(it, outline) if ref in roles.edge else (it.x, it.y)
                    it.x, it.y = it.anchor
                    it.hold = ref in roles.edge or function._prefix(ref) == "SW"
        elif ref in pinned:
            it.x, it.y, it.rot, it.bottom = pinned[ref]
            it.fixed = True
        items.append(it)
    if missing:
        raise FileNotFoundError(footprints.missing_message(missing, bool(fp_board or frame)))
    # An overhanging mechanical drawing may be much larger than the pads. Never
    # discard an explicit courtyard, even for a connector mostly outside the board.
    for it in items:
        if it.fixed and outline and not it.fp.has_courtyard and placer.mostly_off(it, outline):
            it.fp = dataclasses.replace(it.fp, box=placer.pads_extent(it.fp))
    fixed_side = {it.ref: it.bottom for it in items if it.fixed}
    for it in items:  # a gate resistor stays on its pinned transistor's side: pulled onto the gate pin, the FET's
        o = roles.owner.get(it.ref, ("",))[0]  # own courtyard had pushed all 12 on dual_smd to the other side
        if o in fixed_side and function._prefix(o) == "Q" and not it.fixed:
            it.bottom, it.may_flip = fixed_side[o], False
    pro = sch.with_suffix(".kicad_pro")
    clearances = _placement_clearances(pro, fab, copper, froot if frame else None, nets=nl.nets)
    gnd = max(roles.ground, key=lambda n: len(nl.nets[n]), default=None)
    openings = mask.openings(froot, {it.ref for it in items if it.fixed}, nl.parts, _text_box, gnd and (gnd, outline),
                             renames) if frame and _on("MASK") else []
    open_edges = sum(math.dist(lp[0], lp[-1]) > 0.05 for lp in loops or [])
    res = _within_limit(open_edges, items, nl, roles, outline, both_sides, seed=seed, iters=iters, util=util,
                       shape=loops, deadline=deadline, stop=stop, openings=openings,
                       layers=routing_layers(froot, copper, outline) if frame else copper - (1 if copper >= 4 else 0),
                       pitch=_pitch(pro) if _on("CONGESTION") else None, obstacles=obstacles, min_text=_min_text(pro),
                       escape=_via_ring(pro) if _on("ESCAPE") else 0.0, spread=spread, **clearances)
    dst = out_dir / (sch.stem + ".kicad_pcb")
    board.write(dst, items, nl.parts, res["outline"], copper, frame, pour_net=gnd)
    if pro.exists():
        _copy_project(pro, dst.with_suffix(".kicad_pro"), fab, copper)
    if dru:
        if not dst.with_suffix(".kicad_dru").exists():
            shutil.copyfile(dru, dst.with_suffix(".kicad_dru"))
        log["custom_rules"] = str(dru)
    log["kicad_check"] = _refill_and_check(dst, frame_root=froot if frame else None, stop=stop)
    if frame:
        check_frame(frame, dst, hint)
        log["frame_checked"] = True
    log["placement_limited"] = res.get("placement_limited", False)
    x0, y0, x1, y1 = res["outline"]
    if os.environ.get("PCBROUTE_PIN_ACCESS") == "1":
        try:
            from .pin_access import diagnose
            log["pin_access"] = diagnose(dst, fab)
        except Exception as e:  # diagnostic only, including on installs without torch
            log["pin_access"] = {"status": "unavailable", "error": f"{type(e).__name__}: {e}"}
    log.update(board=str(dst), outline_mm=[round(x1 - x0, 2), round(y1 - y0, 2)], hpwl_mm=res["hpwl_mm"],
               refs_hidden=res["refs_hidden"], congestion_peak=res["congestion_peak"], net_renames=renames,
               assembly_gap_mm=res["assembly_gap_mm"], escape_room=res["escape_room"], dropped_to_fit=res["dropped_to_fit"],
               power_stage=roles.stack, unplaced=res["failed"], no_footprint=skipped, frame_kept=kept,
               bottom=sorted(it.ref for it in items if it.bottom),
               roles={"edge": sorted(roles.edge), "corner": sorted(roles.corner), "owners": len(roles.owner),
                      "fixed": sorted(it.ref for it in items if it.fixed),
                      "anchors": sorted(it.ref for it in items if it.anchor or it.hold),
                      "blocks": roles.blocks},
               seconds=round(time.monotonic() - t0, 1))
    if open_edges:
        log["open_edges"] = open_edges
    if res.get("regions"):
        log["regions"] = {**res["regions"], "note": _regions_note(res["regions"])}
    if res.get("experiments", {}).get("enabled"):
        log["experiments"] = res["experiments"]
    (out_dir / "placement.json").write_text(json.dumps(log, indent=2))
    return log
