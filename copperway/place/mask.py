"""Solder mask openings that are drawn on a board: where a part's pad would make KiCad report a mask bridge.

KiCad (10, `solder_mask_bridge`) reports an opening when copper of two different nets meets it. One net is no error,
nor is a pad without a net or a courtyard. A pour, a track or a via under the opening counts like a pad. A shape that
is not filled opens only its line. A pad meets the opening when its copper is nearer than twice the mask expansion
(that of the drawing and that of the pad) plus the minimum mask web of the board setup.

The shapes come from the reader of the router (router/board.py), so both see the same drawings.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..io import sexpr, teardrop
from . import board, footprints, geometry

LAYERS = ("F.Mask", "B.Mask")


@dataclass(frozen=True)
class Opening:
    bottom: bool
    shapes: tuple[geometry.Shape, ...]  # with the distance to a pad included in the radius
    box: tuple
    nets: frozenset[str]  # of the copper that is under it whatever the placer does (pours, tracks, frame-only parts)

    def meets(self, shape, x=0.0, y=0.0) -> bool:
        return any(geometry._close(s, shape, x, y, 0.0) for s in self.shapes)


def _pieces(points, radius, filled) -> list:
    if filled or len(points) < 3:
        return [geometry._shape(points, radius)]
    return [geometry._shape((a, b), radius) for a, b in zip(points, (*points[1:], points[0]))]


def _copper(root, foreign, pour, renames) -> list[tuple[bool, geometry.Shape, str]]:
    """(bottom, shape, net) of the outer copper that is no part of the schematic."""
    from ..router.board import _pad, _zone_outline

    names = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    layers = [sexpr.unquote(c[1]) for c in root.child("layers").children() if len(c) > 1]
    copper = [name for name in layers if name.endswith(".Cu")]
    out = []

    def net(node):
        c = node.child("net")
        name = names.get(c[-1], sexpr.unquote(c[-1])) if c is not None else ""
        if not name and node.child("net_name") is not None:
            name = sexpr.unquote(node.child("net_name")[1])
        return renames.get(name, name)

    def add(on, points, radius, name):
        for bottom, layer in ((False, "F.Cu"), (True, "B.Cu")):
            if name and points and (layer in on or "*.Cu" in on or "F&B.Cu" in on):
                out.append((bottom, geometry._shape(points, radius, keep=True), name))

    pt = lambda n: (float(n[1]), float(n[2]))  # noqa: E731
    zones = [z for z in root.children("zone") if z.child("keepout") is None and not teardrop.is_teardrop(z)]
    for z in zones:
        on = [sexpr.unquote(x) for x in (z.child("layers") or z.child("layer") or [""])[1:]]
        add(on, _zone_outline(z), 0.0, net(z))
    if not zones and pour and len(copper) == 2:  # board.write adds this pour
        x0, y0, x1, y1 = pour[1]
        add(["B.Cu"], [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], 0.0, pour[0])
    for g in root.children():
        if g.head in ("segment", "arc"):
            add([sexpr.unquote(g.child("layer")[1])], [pt(g.child(k)) for k in ("start", "mid", "end") if g.child(k)],
                float(g.child("width")[1]) / 2, net(g))
        elif g.head == "via":
            add(["*.Cu"], [pt(g.child("at"))], float(g.child("size")[1]) / 2, net(g))
    for f in foreign:
        for node in f.children("pad"):
            p = _pad(f, node, names, copper, "")
            if p is not None and p.net:
                w, h, a = p.w / 2, p.h / 2, math.radians(p.angle)
                add(p.layers, [(p.x + u * math.cos(a) + v * math.sin(a), p.y - u * math.sin(a) + v * math.cos(a))
                               for u, v in ((-w, -h), (w, -h), (w, h), (-w, h))], 0.0, renames.get(p.net, p.net))
    return out


def settings(root) -> tuple[float, float]:
    """The mask expansion and the minimum mask web of the board setup, in mm."""
    setup = root.child("setup")
    values = (setup.child(n) if setup is not None else None for n in ("pad_to_mask_clearance", "solder_mask_min_width"))
    return tuple(float(v[1]) if v is not None else 0.0 for v in values)


def board_pads(root, parts, fixed=(), renames=None) -> list[tuple]:
    """The pads of the footprints that the schematic does not have (mounting holes, fiducials), for Problem.board_pads.
    fixed: the references of the parts that the placer keeps in place. When the board has one of them twice, all copies
    count as drawn: the placer knows one of them only (imu-array-sensor has two H4, with different margins)."""
    from ..router.board import _net

    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    out, count = [], Counter(board.reference(f) for f in root.children("footprint"))
    for f in root.children("footprint"):
        ref, at = board.reference(f), f.child("at")
        x, y = float(at[1]), float(at[2])
        if ref in parts and not (ref in fixed and count[ref] > 1) or not f.children("pad"):
            continue
        angle = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
        fp = footprints.info(sexpr.unquote(f[1]), board.library_copy(f))
        nets = {sexpr.unquote(p[1]): (renames or {}).get(name, name)
                for p in f.children("pad") if (name := _net(p, codes))}
        out.append((geometry.at_pose(fp, angle, sexpr.unquote(f.child("layer")[1]) == "B.Cu"), x, y, nets))
    return out


def pads_checked(project: Path) -> bool:
    """Whether a mask bridge is an error in the project (KiCad's default). The designer can turn the check off."""
    try:
        levels = json.loads(project.read_text(encoding="utf-8-sig"))["board"]["design_settings"]["rule_severities"]
        return levels.get("solder_mask_bridge", "error") == "error"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return True


def openings(root, placed_refs, parts, text_box, pour=None, renames=None) -> list[Opening]:
    """The openings of a frame: those of the board, and those of its footprints that stay (`placed_refs`, and the
    footprints that the schematic does not have). pour: (net, outline box) of the pour that the writer adds."""
    from ..router.board import _shapes, local_to_board

    expansion, web = settings(root)
    reach = 2 * max(0.0, expansion) + web
    stay = [f for f in root.children("footprint")
            if board.reference(f) in placed_refs or board.reference(f) not in parts]
    found = []  # (bottom, shapes)
    for owner in [root, *stay]:
        tf = lambda x, y: (x, y)  # noqa: E731
        turn = 0.0
        if owner is not root:
            attr = owner.child("attr")
            if attr is not None and "allow_soldermask_bridges" in attr:
                continue
            at = owner.child("at")
            turn = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0

            def tf(x, y, at=at, turn=turn):
                dx, dy = local_to_board(x, y, turn, False)
                return float(at[1]) + dx, float(at[2]) + dy
        for g in owner.children():
            if g.head in ("gr_text", "fp_text", "property"):
                layer, at = g.child("layer"), g.child("at")
                text = board.text_of(g)
                if layer is None or at is None or sexpr.unquote(layer[1]) not in LAYERS or not text.strip():
                    continue
                if owner is root and g.child("hide") is not None:
                    continue
                angle = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
                name = sexpr.unquote(layer[1])
                box = text_box(name, *tf(float(at[1]), float(at[2])), angle, text, g.child("effects"))
                found.append((name == "B.Mask", _pieces(box, 0.0, True)))  # (the box has its own margin)
                continue
            fill = g.child("fill")
            filled = fill is None or fill[1] not in ("no", "none")
            for name, points, width in _shapes([g], LAYERS, tf):
                found.append((name == "B.Mask", _pieces(points, width / 2 + reach, filled)))
    if not found:
        return []
    copper = _copper(root, [f for f in stay if board.reference(f) not in placed_refs], pour, renames or {})
    out = []
    for bottom, shapes in found:
        o = Opening(bottom, tuple(shapes), geometry.bounds(s.box for s in shapes), frozenset())
        nets = frozenset(name for side, shape, name in copper
                         if side == bottom and geometry.hits(o.box, shape.box) and o.meets(shape))
        out.append(Opening(bottom, o.shapes, o.box, nets))
    return out
