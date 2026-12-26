"""Board model for copperway's own router, read from the KiCad file alone (our s-expression parser, no KiCad).

Pads with their real shape, absolute rotation and copper layers; holes; the Edge.Cuts outline as segments;
keep-out areas; the clearance / track / via rules. KiCad 6-10 files (net references by code or by name).
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
import re
from dataclasses import dataclass, field
from typing import NamedTuple
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MplPath

from ..constraints.derive_rules import class_value, matches, ranked_classes, wildcard
from ..constraints import standards
from ..constraints.derive_rules import _stackup
from ..io import sexpr, teardrop
from ..place.footprints import _arc, edge_points
from ..place.placer import local_to_board
from .chosen import Chosen, choose


@dataclass
class Pad:
    ref: str
    num: str
    net: str
    x: float
    y: float
    w: float
    h: float
    angle: float            # absolute orientation, degrees (KiCad stores pad angles in board coordinates)
    rr: float               # corner radius, mm (circle / oval: half the short side)
    layers: tuple[str, ...]  # copper layers
    drill: float = 0.0      # hole diameter (0 = SMD)
    npth: bool = False
    clearance: float = 0.0  # local override (pad, else footprint), 0 = the rules'
    hole: tuple[float, float] = (0.0, 0.0)  # drill w, h in the pad's frame (an oval drill is a slot)
    hole_off: tuple[float, float] = (0.0, 0.0)  # hole centre - copper centre, board frame (shape offsets)
    # custom pads: the shapes whose union is the copper, in the pad's frame around (x, y): ("poly", points, width)
    # filled polygon, ("path", points, width) a line / arc of that width, ("disk", (cx, cy, r), width)
    prims: tuple = ()
    fp: int = -1            # index of its footprint (references can repeat: blank, REF**)
    ringless: tuple[str, ...] = ()  # copper layers with no ring until a track reaches the hole ("remove unused layers")


@dataclass
class Kept:
    """An existing track, arc, via or tuning pattern that the router keeps as it is: fixed copper of its net."""
    kind: str                # "track", "via" or "generated" (a tuning pattern: no copper of its own here)
    net: str
    layers: tuple[str, ...]  # a track: its layer; a via: each copper layer it spans
    pts: list                # a track: its centre line [(x, y), ...], an arc sampled; a via: [(x, y)]
    width: float             # a track: its width; a via: its diameter
    drill: float = 0.0
    uid: str = ""            # its uuid (KiCad 6: tstamp)
    locked: bool = False
    text: str = ""           # the item exactly as the file has it: written back unchanged


KEEP_MODES = ("all", "locked")
EDGE_FLOOR = 0.3  # mm, copper to a routed board edge where the project sets 0


class Apart(NamedTuple):
    """A clearance between two groups of nets only (an isolation gap, a keep-away): each net of `a` and each net of `b`."""
    a: frozenset
    b: frozenset
    mm: float
    pads: bool = True  # False: the rule excepts pads (tracks and vias only)
    smd: bool = True   # False: a rule for inner layers only, which says nothing about SMD pads


@dataclass
class Rules:
    clearance: float = 0.2
    track: float = 0.25
    neck: float = 0.25      # narrower track allowed where the full width does not fit (fine-pitch pads)
    via_d: float = 0.6
    via_drill: float = 0.3
    net_via: dict = field(default_factory=dict)  # net -> (diameter, drill) where its class differs from Default's
    via_min: tuple = (0.0, 0.0, 0.0)  # board / fab minimum (diameter, drill, annular ring)
    via_least: tuple | None = None  # the same with the custom rules, and KiCad's minimum where the project has none (small_via.py)
    fab: str | None = None  # the fab profile that these rules follow
    via_at: dict = field(default_factory=dict, repr=False, compare=False)  # (net, x, y) -> size of a via smaller than its class's
    pair_gap: dict = field(default_factory=dict)  # pair net -> the gap its class asks for (edge to edge)
    edge: float = 0.5       # copper to board edge; KiCad's default when the project sets none
    hole_clearance: float = 0.25
    hole_to_hole: float = 0.25
    via_hole_pad: float = 0.0  # a custom rule (physical_hole_clearance): a via's hole to any SMD pad, 0: no rule
    pth_clearance: float = 0.0  # fab: plated pad hole to our copper, where above hole_clearance
    mask_web: float = 0.0   # board setup solder_mask_min_width: copper this close to a mask opening bridges it
    mask_exp: float = 0.0   # board setup pad_to_mask_clearance: openings grow by this (KiCad does it for drawn ones too)
    zone_min: float = 0.0   # the pours' largest min_thickness: necks thinner than this do not fill
    min_clr: float = 0.05   # the smallest clearance that a net class or a pad can ask for: the board or fab minimum
    net_clr: dict = field(default_factory=dict)  # net -> its netclass clearance, where not `clearance` (more, or less)
    pair_clr: dict = field(default_factory=dict)  # "pad/track", "track/via", ... -> a custom rule's minimum
    net_pad_clr: dict = field(default_factory=dict)  # net -> its clearance to pads, where a rule raised net_clr but not for pads
    net_smd_clr: dict = field(default_factory=dict)  # net -> its clearance to SMD pads, where a rule for inner layers only raised the rest
    apart: list = field(default_factory=list)  # Apart: clearances between two groups of nets, beyond clr()
    file_clr: dict = field(default_factory=dict)  # net -> its clearance from a rules file: firm()
    file_apart: list = field(default_factory=list)  # Apart: the keep-aways of a rules file: firm()
    net_width: dict = field(default_factory=dict)  # net -> its netclass track width, where wider than `track`
    track_wanted: float = 0.0  # the Default class width, where wider than `track` (0 / equal: none)
    net_layer_max: dict = field(default_factory=dict)  # net -> {layer: width} from its class's tuning profile (KiCad 10)
    extra_pairs: list = field(default_factory=list)  # (P, N) pairs that a rules file names, beyond the name-based ones
    rules_file: dict | None = field(default=None, repr=False, compare=False)  # rules_file.apply's result, if a file is given
    skipped: list = field(default_factory=list, repr=False)  # design rules we do not (fully) honour, one sentence each
    audit: dict = field(default_factory=dict, repr=False, compare=False)
    copper: dict | None = field(default=None, repr=False, compare=False)  # rules taken from the board's copper (copper_rules.py)

    def pitch(self) -> float:
        """Grid cell size: a track, its clearance and the margin take just under 6 whole cells (more where a cell would be over
        0.1 mm), so tracks pack with no lost room. It follows `track`, the width that the footprints of the search have, also
        where a narrower net class lowered it (docs/design/trials/grid_cells/)."""
        for n in range(6, 60):
            p = 0.05
            for _ in range(20):  # the margin depends on the cell
                p = self.packed(p) / (n - 0.02)
            if p <= 0.1:
                return max(0.025, int(p * 1e5) / 1e5)
        return 0.1

    def packed(self, pitch: float) -> float:
        """Centre to centre of two tracks side by side on a grid of this pitch: width, clearance and the margin (grid.margin)."""
        d = self.track + self.clearance
        return d + 0.01 + pitch * pitch / (4 * d)

    def clr(self, net: str) -> float:
        """The net's clearance: its net class's, else Default's. Between two nets, the larger one counts."""
        return self.net_clr.get(net, self.clearance)

    def least(self) -> float:
        """The smallest clearance of any net: below `clearance` where a net class asks for less than Default."""
        return min([self.clearance, *self.net_clr.values()])

    def firm(self, net: str) -> tuple:
        """What a rules file (or a voltage in a net name) asks for around `net`, which no pad can make smaller: (mm to all
        nets, ((other nets, mm), ...)). KiCad has no such rule: there the pad wins, also over a voltage clearance."""
        return self.file_clr.get(net, 0.0), tuple(sorted(
            (tuple(sorted(other)), g.mm) for g in self.file_apart for me, other in ((g.a, g.b), (g.b, g.a)) if net in me))

    def own(self, p, firm: tuple = (0.0, ())) -> float:
        """The clearance that a pad (or its footprint) sets for itself, 0 if none. As in KiCad, it REPLACES the net classes
        and the custom rules, also where it is smaller, down to the board minimum. Hole clearances still hold.
        firm: firm(net) of the net that comes near."""
        if not p.clearance:
            return 0.0
        return max(p.clearance, self.min_clr, firm[0], self.file_clr.get(p.net, 0.0), *(mm for nets, mm in firm[1] if p.net in nets))

    def via(self, net: str, x: float | None = None, y: float | None = None) -> tuple[float, float]:
        """(diameter, drill) of the net's vias, or of the one at (x, y)."""
        return self.via_at.get((net, x, y)) or self.net_via.get(net, (self.via_d, self.via_drill))

    def clr_pad(self, net: str) -> float:
        """The net's clearance where the other item (or itself) is a pad."""
        return self.net_pad_clr.get(net, self.clr(net))

    def clr_smd(self, net: str) -> float:
        """The net's clearance where the other item (or itself) is a pad on an outer layer only."""
        return self.net_smd_clr.get(net, self.clr_pad(net))

    def far(self, net: str) -> tuple:
        """The nets that `net` keeps a larger clearance from: ((names, mm, pads, smd), ...), the same for nets with the
        same rules. () for most nets."""
        out = set()
        for g in self.apart:
            for me, other in ((g.a, g.b), (g.b, g.a)):
                if net in me and (names := tuple(sorted(other - {net}))):
                    out.add((names, g.mm, g.pads, g.smd))
        return tuple(sorted(out))

    def between(self, a: str, b: str, pad: bool = False, smd: bool = False) -> float:
        """The clearance that a rule sets between the nets a and b, 0 if none. pad: one of the two items is a pad;
        smd: a pad on an outer layer only."""
        return max((g.mm for g in self.apart if (a in g.a and b in g.b or a in g.b and b in g.a) and a != b
                    and (g.pads or not pad) and (g.smd or not smd)), default=0.0)

    def pair(self, a: str, b: str) -> float:
        """A custom rule's clearance between item types (track, via, pad), 0 if none."""
        return self.pair_clr.get("/".join(sorted((a, b))), 0.0)

    def pad_pair(self, p, other: str) -> float:
        """The same for pad p: also the rules that ask for a plated pad, or for one that is not (A.isPlated())."""
        return max(self.pair("pad", other), self.pair("plated pad" if p.drill and not p.npth else "unplated pad", other))


@dataclass
class Board:
    path: Path
    copper: list[str]
    pads: list[Pad]
    edges: list[tuple[float, float, float, float]]                 # outline segments x1, y1, x2, y2
    keepouts: list[tuple[tuple[str, ...], bool, bool, list]]       # (layers, no tracks, no vias, polygon)
    rules: Rules
    nets: list[str] = field(default_factory=list)                  # routable nets (>= 2 pads), sorted
    zones: list[tuple[str, tuple[str, ...], list, float]] = field(default_factory=list)  # pours: (net, layers, outline, priority)
    # ("F" / "B", polygon, stroke width, nets whose pads it exposes: None = none, a drawn opening or bare test point)
    mask_openings: list[tuple[str, list, float, tuple | None]] = field(default_factory=list)
    # copper drawn as graphics (net ties, logos, antennas): (layer, polygon, stroke width, nets that may touch it)
    copper_shapes: list[tuple[str, list, float, tuple[str, ...]]] = field(default_factory=list)
    chosen: Chosen | None = None  # --only-nets / --skip-nets: `nets` holds only the nets to route then
    closed_shapes: set[int] = field(default_factory=set)  # those (by index) of a footprint without net_tie_pad_groups: KiCad gives them no net
    no_pour: list[tuple[tuple[str, ...], list]] = field(default_factory=list)  # keep-outs without copper pour: (layers, outline)
    # the input's stitching / thermal vias: (x, y, size, drill, net, in a pad of its net). Those in a pad are fixed
    # obstacles; the free-standing ones stay where our routes leave room, else move (route.stitching_that_fits)
    kept_vias: list[tuple[float, float, float, float, str, bool]] = field(default_factory=list)
    # existing copper kept as it is (load(keep=...)): fixed obstacles, and joins between the pads it touches
    kept: list[Kept] = field(default_factory=list)
    # a copper layer's user name (the optional 4th item of the board's (layers) entry, "PWR.Cu") -> its canonical name
    # ("In2.Cu"). KiCad's reports use the user name; the router uses the canonical one.
    layer_alias: dict[str, str] = field(default_factory=dict)

    def copper_layer(self, name: str) -> str:
        """The canonical copper layer name for `name`, a canonical or a user name. Raises ValueError if neither."""
        name = name.strip()
        if name in self.copper:
            return name
        if name in self.layer_alias:
            return self.layer_alias[name]
        raise ValueError(f"{name!r} is not a copper layer of the board")


def _f(n, i=1, default=0.0):
    return float(n[i]) if n is not None and len(n) > i else default


def _pts(pts) -> list[tuple[float, float]]:
    """A (pts ...) outline in order: xy points, and (arc (start) (mid) (end)) entries sampled (KiCad 7+ outlines)."""
    out = []
    for c in (pts.children() if pts is not None else []):
        if c.head == "xy":
            out.append((_f(c, 1), _f(c, 2)))
        elif c.head == "arc":
            pt = lambda k: (_f(c.child(k), 1), _f(c.child(k), 2))  # noqa: E731
            out += _arc(pt("start"), pt("mid"), pt("end"))
    return out


def _zone_outline(z) -> list[tuple[float, float]] | None:
    """A zone's outline. KiCad writes the holes of a zone as more (polygon ...) items after the outline: each one is
    joined to it by a line there and back, so that the point-in-polygon tests and the area leave the hole out
    (glasgow-revc3: a keep-out ring along the board edge, read as a keep-out of the whole board)."""
    polys = [_pts(q.child("pts")) for q in z.children("polygon") if q.child("pts") is not None]
    if not polys:
        return None
    turn = lambda q: sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]))  # noqa: E731
    out = polys[0]
    for hole in (q for q in polys[1:] if len(q) >= 3 and len(out) >= 3):
        if turn(hole) * turn(polys[0]) > 0:  # against the outline's direction: its area counts as negative
            hole = hole[::-1]
        _, i, j = min((math.dist(a, c), i, j) for i, a in enumerate(out) for j, c in enumerate(hole))
        out = out[:i + 1] + hole[j:] + hole[:j + 1] + out[i:]
    return out


def _layers(node, copper: list[str]) -> tuple[str, ...]:
    if node is None:
        return ()
    out = []
    for name in (sexpr.unquote(x) for x in node[1:]):
        if name in ("*.Cu", "F&B.Cu"):
            out += copper if name == "*.Cu" else [copper[0], copper[-1]]
        elif name in copper:
            out.append(name)
    return tuple(dict.fromkeys(out))


def _net(node, codes: dict[str, str]) -> str:
    n = node.child("net")
    if n is None or len(n) < 2:
        return ""
    if len(n) > 2:                       # K9 pad: (net 5 "NAME")
        return sexpr.unquote(n[2])
    v = sexpr.unquote(n[1])
    return codes.get(v, v) if n[1].isdigit() else v   # K9 copper: (net 5); K10: (net "NAME")


ZERO_IS_SET = 20240202  # board format from which KiCad reads a pad's (clearance 0) as a value: it hides the footprint's


def _pad(fp, p, codes, copper, ref, version: int = 0) -> Pad | None:
    kind, shape = p[2], p[3]
    at, size = p.child("at"), p.child("size")
    fx, fy = _f(fp.child("at"), 1), _f(fp.child("at"), 2)
    frot = _f(fp.child("at"), 3)
    dx, dy = local_to_board(_f(at, 1), _f(at, 2), frot, False)  # bottom footprints are stored mirrored already
    w, h = _f(size, 1), _f(size, 2, _f(size, 1))
    drill = p.child("drill")
    off = drill.child("offset") if drill is not None else None
    sx, sy = (_f(off, 1), _f(off, 2)) if off is not None else (0.0, 0.0)  # copper shape off the hole, pad frame
    prims = []
    if shape == "custom":  # the union of the anchor and the primitives; w x h = their bounding box
        opt = p.child("options")
        anchor = sexpr.unquote(opt.child("anchor")[1]) if opt is not None and opt.child("anchor") is not None else "rect"
        prims.append(("disk", (0.0, 0.0, w / 2), 0.0) if anchor == "circle" else
                     ("poly", [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], 0.0))
        prim = p.child("primitives")
        for g in (prim.children() if prim is not None else []):
            pt = lambda k: (_f(g.child(k), 1), _f(g.child(k), 2))  # noqa: E731
            st = g.child("stroke")
            gw = _f((st if st is not None else g).child("width"))
            if g.head in ("gr_poly", "gr_curve") and g.child("pts") is not None:
                q = _pts(g.child("pts"))
                if g.head == "gr_poly" and len(q) >= 3:
                    prims.append(("path", [*q, q[0]], gw) if _hollow(g, gw) else ("poly", q, gw))
                else:
                    prims.append(("path", q, gw))
            elif g.head == "gr_line":
                prims.append(("path", [pt("start"), pt("end")], gw))
            elif g.head == "gr_arc":
                prims.append(("path", _arc(pt("start"), pt("mid"), pt("end")), gw))
            elif g.head == "gr_rect":
                (x0, y0), (x1, y1) = pt("start"), pt("end")
                q = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                prims.append(("path", [*q, q[0]], gw) if _hollow(g, gw) else ("poly", q, gw))
            elif g.head == "gr_circle":
                (cx, cy), (ex, ey) = pt("center"), pt("end")
                rad = math.hypot(ex - cx, ey - cy)
                if _hollow(g, gw):  # a ring (128 corners: at most 0.0003 of the radius inside the circle)
                    prims.append(("path", [(cx + rad * math.cos(a * math.pi / 64), cy + rad * math.sin(a * math.pi / 64)) for a in range(129)], gw))
                else:
                    prims.append(("disk", (cx, cy, rad), gw))
        xs, ys = [], []
        for k, q, gw in prims:
            pts = [(q[0] - q[2], q[1] - q[2]), (q[0] + q[2], q[1] + q[2])] if k == "disk" else q
            xs += [x + s * gw / 2 for x, _ in pts for s in (-1, 1)]
            ys += [y + s * gw / 2 for _, y in pts for s in (-1, 1)]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2  # primitives can reach further one way
        sx, sy = sx + cx, sy + cy
        prims = [(k, (q[0] - cx, q[1] - cy, q[2]) if k == "disk" else [(x - cx, y - cy) for x, y in q], gw)
                 for k, q, gw in prims]
    ox, oy = local_to_board(sx, sy, _f(at, 3), False)
    rr = 0.0
    if shape in ("circle", "oval"):
        rr = min(w, h) / 2
    elif shape == "roundrect":
        rr = _f(p.child("roundrect_rratio"), 1, 0.25) * min(w, h)
    dd = 0.0
    if drill is not None:
        vals = [x for x in drill[1:] if not isinstance(x, sexpr.Node) and x != "oval"]
        dd = min(float(v) for v in vals) if vals else 0.0
        hole = (float(vals[0]), float(vals[1])) if len(vals) > 1 else (dd, dd)
    mine, parts = ([_f(c) for h in ("clearance", "local_clearance") if (c := n.child(h)) is not None] for n in (p, fp))
    # the pad's own value goes before the footprint's
    local = max(mine) if mine and (max(mine) > 0 or version >= ZERO_IS_SET) else max(parts, default=0.0)
    on = lambda h: (c := p.child(h)) is not None and c[1:] != ["no"]  # noqa: E731
    ringless = () if kind != "thru_hole" or not on("remove_unused_layers") else \
        tuple(copper[1:-1]) if on("keep_end_layers") else tuple(copper)
    return Pad(ref, sexpr.unquote(p[1]), _net(p, codes), fx + dx + ox, fy + dy + oy, w, h, _f(at, 3), rr,
               # a plated through-hole pad is copper on every layer whatever its list says (KiCad's DRC: scalenode-cm4's
               # spacer pads list B.Cu only, and a track on F.Cu across one is a short)
               tuple(copper) if kind == "thru_hole" else _layers(p.child("layers"), copper) if kind != "np_thru_hole" else (),
               dd, kind == "np_thru_hole", local,
               hole if dd else (0.0, 0.0), (-ox, -oy), tuple(prims), ringless=ringless)


def _outline_segments(items, tf=lambda x, y: (x, y)) -> list[tuple[float, float, float, float]]:
    segs = []
    for g in items:
        lay = g.child("layer")
        if lay is None or sexpr.unquote(lay[1]) != "Edge.Cuts" or not g.head.startswith(("gr_", "fp_")):
            continue
        poly = [tf(x, y) for x, y in edge_points(g)]
        segs += [(a[0], a[1], b[0], b[1]) for a, b in zip(poly, poly[1:])]
    return segs


def _shapes(items, layers, tf=lambda x, y: (x, y), codes=None) -> list[tuple]:
    """Rectangles / polygons / circles / lines / arcs drawn on one of `layers`, as (layer, polygon, stroke width);
    the stroke widens them by half its width. A line, an arc or a shape without a fill is a zero-area outline traced
    there and back: its stroke is all there is (sf-motion draws mask openings as lines, a microphone has a copper ring)."""
    out = []
    for g in items:
        lay = g.child("layer") or g.child("layers")  # (KiCad 9: one shape on several layers, pocketmage's key rings)
        names = [n for n in (sexpr.unquote(x) for x in lay[1:]) if n in layers] if lay is not None else []
        if not names or g.head[3:] not in ("rect", "poly", "circle", "line", "arc"):
            continue
        for name in names:
            out += _shape(g, name, tf, codes)
    return out


def _shape(g, name, tf, codes) -> list[tuple]:
    """One drawn shape on one layer (see _shapes)."""
    out = []
    pt = lambda k: (_f(g.child(k), 1), _f(g.child(k), 2))  # noqa: E731
    if g.head[3:] in ("line", "arc"):
        run = [pt("start"), pt("end")] if g.head[3:] == "line" else _arc(pt("start"), pt("mid"), pt("end"))
        poly = run + run[::-1]
    elif g.head[3:] == "rect":
        (x0, y0), (x1, y1) = pt("start"), pt("end")
        poly = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif g.head[3:] == "circle":
        (cx, cy), (ex, ey) = pt("center"), pt("end")
        r = math.hypot(ex - cx, ey - cy)
        poly = [(cx + r * math.cos(a * math.pi / 16), cy + r * math.sin(a * math.pi / 16)) for a in range(32)]
    else:
        pts = g.child("pts")
        poly = _pts(pts)
    if (fill := g.child("fill")) is not None and fill[1:] and sexpr.unquote(fill[1]) in ("no", "none") \
            and g.head[3:] not in ("line", "arc") and poly:
        poly = [*poly, poly[0]]
        poly = poly + poly[::-1]
    if len(poly) >= 3:
        st = g.child("stroke")
        out.append((name, [tf(x, y) for x, y in poly], _f((st if st is not None else g).child("width"))))
        if codes is not None:  # (and the shape's own net, if it has one: KiCad 9 lets board shapes carry a net)
            out[-1] += ((_net(g, codes) or None) if g.child("net") is not None else None,)
    return out


def _hollow(g, width: float) -> bool:
    """Whether a shape of a custom pad says that it has no fill: only its line is copper."""
    fill = g.child("fill")
    return width > 0 and fill is not None and len(fill) > 1 and sexpr.unquote(fill[1]) in ("no", "none")


def _on_copper(p: Pad) -> np.ndarray:
    """Points on the copper of a custom pad, on the board: the corners of its shapes. Its centre can lie beside them (an L)."""
    q = np.array([xy for kind, pts, _ in p.prims for xy in ([pts[:2]] if kind == "disk" else pts)], float)
    c, s = math.cos(math.radians(p.angle)), math.sin(math.radians(p.angle))  # (the inverse of the turn in grid.pad_dist)
    return np.stack([p.x + c * q[:, 0] + s * q[:, 1], p.y - s * q[:, 0] + c * q[:, 1]], 1)


def pads_touching(poly, stroke: float, pads: list[Pad]) -> list[Pad]:
    """The pads whose copper overlaps a drawn shape: its inside, or its outline with its stroke. The centre of a pad is
    not enough: a line has no inside, and an opening can cover half a pad. A pad inside a ring counts too: its tracks
    must cross the ring (i3cblaster)."""
    from .grid import pad_dist  # (it imports this module)
    P = np.asarray(poly, float)
    if len(P) < 3 or not pads:
        return []
    (x0, y0), (x1, y1) = (P.min(0) - stroke / 2).tolist(), (P.max(0) + stroke / 2).tolist()
    near = [p for p in pads if x0 <= p.x + (e := (p.w + p.h) / 2) and p.x - e <= x1 and y0 <= p.y + e and p.y - e <= y1]
    if not near:
        return []
    n = len(P) // 2  # (an outline without a fill is there and back: _shape)
    ring = n >= 4 and len(P) == 2 * n and (P[0] == P[n - 1]).all() and (P[:n] == P[n:][::-1]).all()
    inside, out = MplPath(P[:n] if ring else P), []
    edge = np.concatenate([a + np.linspace(0, 1, max(2, int(math.dist(a, c) / 0.05) + 2))[:, None] * (c - a)
                           for a, c in zip(P, np.roll(P, -1, 0))])
    for p in near:
        if inside.contains_point((p.x, p.y)) or pad_dist(p, edge[:, 0], edge[:, 1]).min() < stroke / 2 - 1e-6 \
                or p.prims and inside.contains_points(_on_copper(p)).any():
            out.append(p)
    return out


def _net_classes(ns: dict, nets) -> dict[str, set]:
    """Net -> its netclasses: the class's own net list (KiCad 6), netclass_assignments and netclass_patterns
    (wildcards or regular expressions); a net in none is Default."""
    member: dict[str, set] = {}
    for c in ns.get("classes", []):
        for n in c.get("nets") or []:
            member.setdefault(n, set()).add(c.get("name"))
    for n, v in (ns.get("netclass_assignments") or {}).items():
        member.setdefault(n, set()).update([v] if isinstance(v, str) else v or [])
    pats = [(q.get("pattern", ""), q.get("netclass")) for q in ns.get("netclass_patterns") or []]
    for n in nets:
        member.setdefault(n, set()).update(c for q, c in pats if matches(q, n))
        member[n] = member[n] or {"Default"}
    return member


def _net_clearances(ns: dict, member: dict[str, set], base: float, least: float | None = None) -> dict[str, float]:
    """Net -> its netclass clearance where above base; a net in several classes takes the one with priority, as in
    KiCad. least: the smallest clearance allowed; the nets whose class asks for less than base are then in the result too."""
    ranked = [c for c in ranked_classes(ns) if c.get("name") != "Default"]
    out = {n: v for n, cs in member.items() if (v := class_value(ranked, cs, "clearance")) is not None}
    if least is None:
        return {n: v for n, v in out.items() if v > base}
    return {n: max(v, least) for n, v in out.items() if v > base or max(v, least) < base}


_DRU_USED = {"clearance", "hole_clearance", "hole_to_hole", "edge_clearance"}
_UNIT = {"mm": 1.0, "mil": 0.0254, "um": 0.001, "in": 25.4}


_SIDE = r"([AB])\.(NetClass|NetName|Net)\s*==\s*'([^']*)'"


def _split(cond: str, op: str) -> list[str]:
    """The parts of a condition between `op` (|| or &&) outside all brackets, their own outer brackets removed."""
    def bare(t):
        t = t.strip()
        while t.startswith("(") and t.endswith(")"):
            depth = 0
            for i, ch in enumerate(t):
                depth += (ch == "(") - (ch == ")")
                if not depth:
                    break
            if i < len(t) - 1:
                break
            t = t[1:-1].strip()
        return t
    out, depth, at, t = [], 0, 0, bare(cond)
    for i, ch in enumerate(t):
        depth += (ch == "(") - (ch == ")")
        if not depth and t.startswith(op, i):
            out.append(bare(t[at:i]))
            at = i + len(op)
    return [*out, bare(t[at:])]


_NAME = re.compile(_SIDE.replace("==", "(==|!=)"))


def _holds(cond: str, side: str, nets: frozenset, other: frozenset) -> bool | None:
    """Whether a condition holds for two nets, each given by the name tests ("A.Net == 'X'") that are true for it: one
    as A, the other as B. None: that depends on a test that is not a name (a type, a layer, a courtyard)."""
    parts = _split(cond, "||")
    if len(parts) > 1:
        got = [_holds(x, side, nets, other) for x in parts]
        return True if True in got else None if None in got else False
    parts = _split(cond, "&&")
    if len(parts) > 1:
        got = [_holds(x, side, nets, other) for x in parts]
        return False if False in got else None if None in got else True
    t = parts[0]
    if t.startswith("!"):
        got = _holds(t[1:], side, nets, other)
        return None if got is None else not got
    if (m := _NAME.fullmatch(t)) is None:
        return None
    return ((m[2], m[4]) in (nets if m[1] == side else other)) == (m[3] == "==")


def _net_pairs(cond: str, named, nets) -> tuple[list[tuple[set, set]], bool] | None:
    """A clearance condition as pairs of net groups: ([(nets of A, nets of B)], exact). None: the condition does not name
    nets or classes on both sides, so the rule counts against all nets. The names are evaluated with their &&, ||, !
    and brackets. Another test (a type, a courtyard) can only make the rule apply less often: the pairs are then
    stricter, and not exact. named(what, name): the nets with this class or name. nets: all nets, "" for no net."""
    found = {(m[1], m[2], m[4]) for m in _NAME.finditer(cond)}
    if {ab for ab, _, _ in found} != {"A", "B"}:
        return None
    # nets for which the same tests are true behave alike
    kinds: dict[str, dict[frozenset, set]] = {"A": {}, "B": {}}
    for ab in "AB":
        true_for = {(what, name): named(what, name) for side, what, name in found if side == ab}
        for n in nets:
            kinds[ab].setdefault(frozenset(t for t, ns in true_for.items() if n in ns), set()).add(n)
    pairs, exact = {}, True
    for ka, a in kinds["A"].items():
        for kb, b in kinds["B"].items():
            if (got := _holds(cond, "A", ka, kb)) is not False:
                exact &= got is True
                pairs.setdefault(ka, set()).update(b)
    out: dict[frozenset, set] = {}
    for ka, b in pairs.items():  # (groups with the same other side are one)
        out.setdefault(frozenset(b), set()).update(kinds["A"][ka])
    if any(len(a) == len(b) == len(nets) for b, a in out.items()):
        return None  # it holds for every pair of nets as far as the names tell
    return [(a, set(b)) for b, a in out.items()], exact


def _plated(cond: str) -> dict[str, str]:
    """{"A" or "B": "plated pad" / "unplated pad"} where the condition asks for that with isPlated(). Only a test that must hold
    counts: not one inside an || or other brackets, because the rule can then hold for the other pads too."""
    out = {}
    for t in _split(cond, "&&"):
        if m := re.fullmatch(r"(!?)\s*([AB])\.isPlated\(\)", t, re.I):
            out[m[2].upper()] = "unplated pad" if m[1] else "plated pad"
    return out if len(_split(cond, "||")) == 1 else {}


def _via_and_smd_pad(cond: str) -> bool:
    """Whether a condition says exactly this: one item is a via, the other an SMD pad (or any pad)."""
    tests = [re.fullmatch(r"([AB])\.(Type|Pad_Type)\s*==\s*'([^']*)'", x) for x in _split(cond, "&&")]
    if not all(tests) or {m[1] for m in tests} != {"A", "B"}:
        return False
    side = {ab: {(m[2], m[3].lower()) for m in tests if m[1] == ab} for ab in "AB"}
    pad = {("Type", "pad"), ("Pad_Type", "smd")}
    return any(side[a] == {("Type", "via")} and side[c] <= pad for a, c in ("AB", "BA"))


def _dru(path: Path, member: dict[str, set], r: Rules) -> None:
    """Custom rules (.kicad_dru), the part that makes clearances larger. A clearance rule raises the nets its
    condition names (by NetClass / NetName / Net) to its minimum, against all nets. If it names nets on both sides (A
    and B), it holds between those two groups only (Rules.apart). A hole_clearance, hole_to_hole or edge_clearance
    rule raises the board's.
    shortcut: names on both sides are evaluated (_net_pairs), other conditions are scanned for names; relaxations and rules naming no nets (areas,
    courtyards) are ignored, which is stricter than KiCad or misses a rule; evaluate them if a board needs it."""
    if not path.exists():
        return
    text = "\n".join(x for x in path.read_text(encoding="utf-8-sig").splitlines() if not x.lstrip().startswith("#"))
    rules = sexpr.parse("(dru " + text + ")").children("rule")
    # KiCad resolves each constraint last-match-first, including severity ignore.
    # Only prove shadowing for identical or unrestricted scopes. Partial overlaps
    # still need the conservative search approximation and final KiCad DRC.
    scopes = [(" ".join(sexpr.unquote(c[1]) for c in rule.children("condition") if len(c) > 1),
               sexpr.dumps(rule.child("layer")).strip() if rule.child("layer") else None) for rule in rules]
    last = {(con[1], *scopes[i]): i for i, rule in enumerate(rules) for con in rule.children("constraint")}
    for i, rule in enumerate(rules):
        cond, layer = scopes[i]
        severity = sexpr.unquote(rule.child("severity")[1]) if rule.child("severity") else "error"
        rn = f"rule '{sexpr.unquote(rule[1])}'" if len(rule) > 1 else "an unnamed rule"
        via_pad = _via_and_smd_pad(cond)
        used = _DRU_USED | ({"physical_hole_clearance"} if via_pad else set())
        unused = [con[1] for con in rule.children("constraint") if con[1] not in used]
        if unused:
            r.skipped.append(f"{rn}: constraint type {', '.join(dict.fromkeys(unused))} is not used by the router; ignored")
        for con in rule.children("constraint"):
            mn = con.child("min")
            m = re.fullmatch(r"([-\d.]+)\s*(mm|mil|um|in)?", sexpr.unquote(mn[1])) if mn is not None and len(mn) > 1 else None
            row = dict(rule=rn, constraint=con[1], condition=cond, requested=sexpr.dumps(con).strip(),
                       layer=layer, severity=severity, order=i + 1,
                       status="ignored", scope=None, effective_mm=None)
            r.audit.setdefault("custom_rules", []).append(row)
            if m and con[1] in used:
                row["requested_mm"] = float(m[1]) * _UNIT[m[2] or "mm"]
            if con[1] not in used:
                continue
            winner = max(last.get((con[1], c, l), -1) for c in ("", cond) for l in (None, layer))
            if winner > i:
                row.update(status="overridden", overridden_by=winner + 1)
                continue
            if severity.lower() == "ignore":
                row["reason"] = "severity ignore"
                continue
            if m is None:
                r.skipped.append(f"{rn}: {con[1]} constraint has no min (a max/opt only); ignored")
                continue
            v = row["requested_mm"]
            if con[1] == "clearance" and not cond and not row["layer"] and v >= r.clearance:
                # A global floor also applies to pad exceptions recorded by earlier rules.
                r.clearance = v
                r.net_clr = {n: max(v, c) for n, c in r.net_clr.items()}
                for net in r.net_pad_clr:
                    r.net_pad_clr[net] = max(v, r.net_pad_clr[net])
                for net in r.net_smd_clr:
                    r.net_smd_clr[net] = max(v, r.net_smd_clr[net])
                row.update(scope="board", status="approximated" if severity != "error" else "enforced")
                continue
            if con[1] == "clearance" and not cond:  # below the board's value, but not below that of every net class
                raised = {n: min(v, r.clearance) for n, c in r.net_clr.items() if c < min(v, r.clearance)}
                r.net_clr.update(raised)
                if raised:
                    row.update(scope="nets", nets=sorted(raised), status="approximated")
            if con[1] not in ("clearance", "physical_hole_clearance"):
                row.update(scope="board", status="approximated" if cond or layer or severity != "error" else "enforced")
            if cond and con[1] not in ("clearance", "physical_hole_clearance"):
                r.skipped.append(f"{rn}: {con[1]} has a condition; applied board-wide")
            if con[1] == "clearance":
                def named(what, name):
                    rx = wildcard(name)
                    return {n for n, cs in member.items() if (any(rx.match(c) for c in cs) if what == "NetClass" else rx.match(n))}
                pairs, why = _net_pairs(cond, named, {*member, ""}), []
                if re.search(r"\b[AB]\.Net\s*[!=]=\s*'", cond):
                    r.skipped.append(f"{rn}: KiCad 10 never finds a name equal to A.Net, so its check (DRC) does not "
                                     "test this rule as it reads; the router keeps it. Write A.NetName in the rule")
                if v < r.clearance:
                    why.append("is below the board's clearance (a relaxation)")
                if rule.child("layer") is not None:
                    why.append("has a (layer ...) clause")
                if "||" in cond and pairs is None:
                    why.append("uses ||")
                if pairs is None and "!=" in re.sub(r"[AB]\.Type\s*!=\s*'pad'", "", cond, flags=re.I):
                    why.append("uses !=")
                why += [f"uses {w}" for w in ("insideArea", "intersectsArea", "A.Layer", "B.Layer", "Reference", "courtyard",
                                              "Component_Class", "ComponentClass") if w.lower() in cond.lower()]
                if why:
                    r.skipped.append(f"{rn}: clearance {'; '.join(why)}; " + (
                        "conditions are only scanned for net names and item types, so it is applied to the nets/types it "
                        "names (ignored if none)" if pairs is None else
                        "only the net names in the condition are evaluated, so the router can keep it in more places than KiCad"))
            if con[1] == "physical_hole_clearance":  # (controlpanelv3s: no via in an SMD pad)
                r.via_hole_pad = max(r.via_hole_pad, v)
                row.update(scope="via_smd_pad", effective_mm=v, status="enforced" if severity == "error" and not layer else "approximated")
                continue
            if con[1] == "hole_clearance":
                r.hole_clearance = max(r.hole_clearance, v)
            elif con[1] == "hole_to_hole":
                r.hole_to_hole = max(r.hole_to_hole, v)
            elif con[1] == "edge_clearance":  # (cm4-baseboard: tracks 0.4 mm from the edge; raised for all our copper)
                r.edge = max(r.edge, v)
            elif con[1] == "clearance":
                # "A.Type != 'Pad'": tracks and vias only (clearbell: 0.3 mm for audio nets, which its 0.5 mm QFN
                # pins cannot give; the pads keep the class value)
                no_pad = re.search(r"[AB]\.Type\s*!=\s*'pad'", cond, re.I)
                # a rule for inner layers only says nothing about an SMD pad (rootthecause-dcdc: 0.6 mm there closed
                # the 0.65 mm pins of an op-amp on B.Cu). shortcut: tracks and vias keep the clearance on every layer
                on = [sexpr.unquote(x) for lay in rule.children("layer") for x in lay[1:]]
                inner = bool(on) and all(re.fullmatch(r"inner|In\d+\.Cu", x) for x in on)
                if pairs is not None:  # between two groups of nets (rs485_isolated)
                    groups, exact = pairs
                    r.apart += [Apart(frozenset(a), frozenset(c), v, not no_pad, not inner) for a, c in groups if a and c and v > r.least()]
                    row.update(scope="net_pairs", net_pairs=[[sorted(a), sorted(c)] for a, c in groups], effective_mm=v,
                               status="enforced" if exact and not on and severity == "error" else "approximated")
                    continue
                hit = set().union(*(named(what, name) for _, what, name in re.findall(_SIDE, cond)))
                if hit:
                    row.update(scope="nets", nets=sorted(hit), status="approximated")
                for n in hit:
                    if inner:
                        r.net_smd_clr.setdefault(n, r.clr_smd(n))
                    elif n in r.net_smd_clr and not no_pad:
                        r.net_smd_clr[n] = max(r.net_smd_clr[n], v)
                    if no_pad:
                        r.net_pad_clr.setdefault(n, r.clr(n))
                    elif n in r.net_pad_clr:
                        r.net_pad_clr[n] = max(r.net_pad_clr[n], v)
                    if v > r.clr(n):
                        r.net_clr[n] = v
                if not hit:  # by item type: "A.Type == 'via' && B.Type == 'track'", or one type against all
                    kinds = {"track": "track", "arc": "track", "via": "via", "micro via": "via", "pad": "pad"}
                    ty = {ab: {kinds[x.lower()] for a2, x in re.findall(r"([AB])\.Type\s*==\s*'([^']*)'", cond)
                               if a2 == ab and x.lower() in kinds} for ab in "AB"}
                    for ab in re.findall(r"([AB])\.Pad_Type\s*==", cond):  # (any pad type: SMD rules raise all pads)
                        ty[ab].add("pad")
                    if re.search(r"B\.Type\s*==\s*A\.Type", cond):
                        ty["B"] = set(ty["A"])
                    a_, b_ = ty["A"] or ({"track", "via", "pad"} if ty["B"] else set()), ty["B"] or {"track", "via", "pad"}
                    plated = _plated(cond)  # (a rule for plated pads says nothing about the others, and the other way round)
                    a_, b_ = ({plated.get(ab, "pad") if x == "pad" else x for x in t} for ab, t in (("A", a_), ("B", b_)))
                    for x in sorted(a_):
                        for y in sorted(b_):
                            if not (x.endswith("pad") and y.endswith("pad")):
                                key = "/".join(sorted((x, y)))
                                r.pair_clr[key] = max(r.pair_clr.get(key, 0.0), v)
                                row.update(scope="item_pairs", status="approximated")
                                row.setdefault("pairs", []).append(key)
                    if row["scope"] is None and not why:
                        r.skipped.append(f"{rn}: clearance matches no supported nets or item types; ignored")


def _text_box(g, var: dict | None = None, em: float = 1.0) -> tuple[list, float] | None:
    """Text drawn on a copper layer, as no-net copper: its rotated box. shortcut: the extent is estimated from the
    font size (stroke font ~1 em a character, 1.6 em a line; copper text 1.15 em: '=' and '>' are wider), generous on purpose. ${VARS} are expanded first
    (lpddr4's "Rev. ${REVISION}" is 6 characters shorter on the board); trailing empty lines draw nothing."""
    at, eff = g.child("at"), g.child("effects")
    font = eff.child("font") if eff is not None else None
    size = font.child("size") if font is not None else None
    h, w = (_f(size, 1, 1.0), _f(size, 2, 1.0)) if size is not None else (1.0, 1.0)
    th = _f(font.child("thickness"), 1, 0.15) if font is not None and font.child("thickness") is not None else 0.15
    text = re.sub(r"\$\{(\w+)\}", lambda m: (var or {}).get(m[1], m[0]), g[1][1:-1] if g[1].startswith('"') else g[1])
    lines = text.split("\\n")
    while len(lines) > 1 and not lines[-1].strip():
        lines.pop()
    W, H = max(len(x) for x in lines) * w * em, len(lines) * h * 1.6
    just = {sexpr.unquote(x) for x in (eff.child("justify") or [])[1:]} if eff is not None else set()
    x0 = 0.0 if "left" in just else -W if "right" in just else -W / 2
    if "mirror" in just:
        x0 = -x0 - W
    y0 = 0.0 if "top" in just else -H if "bottom" in just else -H / 2
    ax, ay, a = _f(at, 1), _f(at, 2), _f(at, 3)
    box = [local_to_board(x, y, a, False) for x, y in ((x0, y0), (x0 + W, y0), (x0 + W, y0 + H), (x0, y0 + H))]
    return [(ax + dx, ay + dy) for dx, dy in box], th


def _rules(pro: Path, floors: dict | None = None, holes: dict | None = None) -> Rules:
    """One track width / via for every net; clearance per netclass (Default, raised by the board minimum).
    floors / holes: the fab's minimums (constraints/standards.py); they only ever raise what we make."""
    r = Rules()
    floors, holes = floors or {}, holes or {}
    if not pro.exists():
        r.min_clr = max(r.min_clr, floors.get("min_clearance", 0))
        r.hole_to_hole = max(r.hole_to_hole, floors.get("min_hole_to_hole", 0))
        r.hole_clearance = max(r.hole_clearance, holes.get("via_hole_to_track", 0))
        r.pth_clearance = holes.get("pth_to_track", 0.0)
        return r
    d = json.loads(pro.read_text(encoding="utf-8"))
    mins = dict(d.get("board", {}).get("design_settings", {}).get("rules", {}))
    for k in ("min_track_width", "min_clearance", "min_via_diameter", "min_via_annular_width",
              "min_through_hole_diameter"):
        if k in floors:
            mins[k] = max(mins.get(k) or 0, floors[k])
    classes = d.get("net_settings", {}).get("classes", [])
    default = next((c for c in classes if c.get("name") == "Default"), classes[0] if classes else {})
    # shortcut: Default widths for all nets (power widths: milestone 2)
    r.min_clr = max(mins.get("min_clearance") or 0, 0.05)
    r.clearance = max(default.get("clearance") or 0, r.min_clr)
    # shortcut: netclass widths are KiCad's interactive defaults, DRC only enforces the board minimums; one width
    # for all nets, at most 0.25 mm so tracks leave fine-pitch pads. Power widths + neck-down: milestone 2
    r.track = max(min(default.get("track_width") or 0.25, 0.25), mins.get("min_track_width") or 0)
    r.track_wanted = max(default.get("track_width") or 0, r.track)  # routed at `track`, widened to this where it fits
    # the board's minimum width, never below 0.127 mm (5 mil: every fab's standard process; a minimum of 0 is unset)
    r.neck = min(r.track, max(mins.get("min_track_width") or 0, 0.127))
    vd, vh = default.get("via_diameter") or 0.6, default.get("via_drill") or 0.3
    ring = mins.get("min_via_annular_width") or 0
    if vd > 0.6 and (mins.get("min_via_diameter") or 0) <= 0.6 and (mins.get("min_through_hole_diameter") or 0) <= 0.3 \
            and ring <= 0.15:
        vd, vh = (0.5 if ring <= 0.1 and (mins.get("min_via_diameter") or 0) <= 0.5 else 0.6), 0.3  # smaller than a 1 mm
        # default via, still within every minimum (0.5 where the ring allows: eurorack-pmod's LED pads, a via between them)
    if (default.get("track_width") or 0) > r.track + 0.01:
        r.skipped.append(f"Default track width {default['track_width']:g} mm: used where it fits, {r.track:g} mm where it does not")
    r.via_d = max(vd, mins.get("min_via_diameter") or 0)
    r.via_drill = max(vh, mins.get("min_through_hole_diameter") or 0)
    r.via_d = max(r.via_d, r.via_drill + 2 * ring)  # the annular ring minimum
    if (default.get("via_diameter") or 0) > r.via_d + 1e-6:
        r.skipped.append(f"Default via {default['via_diameter']:g} mm is larger than 0.6 mm; shrunk to {r.via_d:g} mm")
    r.via_min = (mins.get("min_via_diameter") or 0, mins.get("min_through_hole_diameter") or 0, ring)
    # an explicit 0 lets copper reach the edge (eurorack-pmod: an LED pad 0.16 mm from it, its via beside the pad):
    # a fab's usual routed-edge minimum then, not KiCad's 0.5 mm default for an unset rule
    # shortcut: other small values (0.01, 0.025) are taken as set; floor them too if a fab rejects one
    e = mins.get("min_copper_edge_clearance")
    r.edge = r.edge if e is None else e or EDGE_FLOOR
    r.hole_clearance = mins.get("min_hole_clearance") or r.hole_clearance
    r.hole_to_hole = mins.get("min_hole_to_hole") or r.hole_to_hole
    r.edge = max(r.edge, floors.get("min_copper_edge_clearance", 0))
    r.hole_to_hole = max(r.hole_to_hole, floors.get("min_hole_to_hole", 0))
    r.hole_clearance = max(r.hole_clearance, holes.get("via_hole_to_track", 0))
    r.pth_clearance = holes.get("pth_to_track", 0.0)
    return r


def load(path: Path, fab: str | None = None, keep: str | None = None, rules_file: dict | None = None,
         rules_name: str = "rules file", copper_rules: str = "off", only=(), skip=()) -> Board:
    """fab: raise the rules for the copper we make to that fab's minimums (None / "none": the board's own only).
    keep: existing copper to keep as fixed copper: "all" tracks, arcs and vias, or only the "locked" ones (None:
    none; the router then replaces it all). rules_file: a checked rules file (constraints/rules_file.py), applied on
    top of the KiCad rules; raises rules_file.RulesFileError if a rule does not fit the board.
    copper_rules: "auto" takes the track width, via size and clearance from the board's own copper where it has no
    project rules (router/copper_rules.py); "off" (here the default, `copperway auto` and `python -m copperway.router.route` give "auto") does not.
    only, skip: patterns of the nets to route and to leave out (router/chosen.py; raises chosen.NetsError). All copper
    of the other nets is then kept, whatever `keep` says."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    root = sexpr.parse(text)
    copper = [sexpr.unquote(c[1]) for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")]
    copper = [copper[0]] + sorted(copper[1:-1], key=lambda s: int(s[2:-3])) + [copper[-1]] if len(copper) > 2 else copper
    alias = {sexpr.unquote(c[3]): sexpr.unquote(c[1]) for c in root.child("layers").children()
             if len(c) > 3 and sexpr.unquote(c[1]) in copper and sexpr.unquote(c[3]) not in copper}
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    version = int(_f(root.child("version")))
    MASK = ("F.Mask", "B.Mask")
    setup = root.child("setup")
    mask_exp = _f(setup.child("pad_to_mask_clearance") if setup is not None else None)
    pads, edges = [], _outline_segments(root.children())
    bm, bc = _shapes(root.children(), MASK, codes=codes), _shapes(root.children(), copper, codes=codes)
    masks, cu = [(*s[:3], None) for s in bm], [(*s[:3], ()) for s in bc]
    faces = lambda lay, q: {"F.Mask": copper[0], "B.Mask": copper[-1]}.get(lay, lay) in q.layers  # noqa: E731
    closed: set[int] = set()
    n_masks, n_cu = len(masks), len(cu)  # (board-level ones: their nets once the pads are known, below)
    for fi, fp in enumerate(root.children("footprint")):
        ref = next((sexpr.unquote(p[2]) for p in fp.children("property") if sexpr.unquote(p[1]) == "Reference"),
                   next((sexpr.unquote(t[2]) for t in fp.children("fp_text") if t[1] == "reference"), ""))  # KiCad 6/7
        for p in fp.children("pad"):
            pd = _pad(fp, p, codes, copper, ref, version)
            if pd is not None:
                pd.fp = fi
                pads.append(pd)
            lays = [sexpr.unquote(x) for x in (p.child("layers") or [])[1:]]
            if pd is not None and not pd.layers and not pd.npth:  # a mask-only pad (bare test point): a mask opening
                exp = _f(p.child("solder_mask_margin"), 1, mask_exp)
                corners = [local_to_board(sx * pd.w / 2, sy * pd.h / 2, pd.angle, False) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                for side in {"F.Mask": "F", "B.Mask": "B", "*.Mask": "FB"}.get(next((x for x in lays if x.endswith("Mask")), ""), ""):
                    masks.append((f"{side}.Mask", [(pd.x + a, pd.y + b) for a, b in corners], 2 * exp, None))
        fx, fy, frot = _f(fp.child("at"), 1), _f(fp.child("at"), 2), _f(fp.child("at"), 3)
        tf = lambda x, y: tuple(a + b for a, b in zip((fx, fy), local_to_board(x, y, frot, False)))  # noqa: E731
        edges += _outline_segments(fp.children(), tf)
        mine = [q for q in pads if q.fp == fi and q.net]
        tie = fp.child("net_tie_pad_groups") is not None or "nettie" in sexpr.unquote(fp[1]).lower()
        own = tuple({q.net for q in mine}) if tie else ()  # a net tie's copper joins its pads' nets; other copper is no net's
        for s in _shapes(fp.children(), MASK, tf):  # a footprint's opening exposes the pads that it touches
            masks.append((*s, tuple(sorted({q.net for q in pads_touching(s[1], s[2], [q for q in mine if faces(s[0], q)])}))))
        shapes = _shapes(fp.children(), copper, tf)
        if fp.child("net_tie_pad_groups") is None:
            closed.update(range(len(cu), len(cu) + len(shapes)))
        cu += [(*s, own) for s in shapes]
    netted, facing = [q for q in pads if q.net], {}

    def under(lay, poly, sw):  # a board-level shape on pads of one net only: that net's (a pad drawn larger, i3cblaster)
        if lay not in facing:
            facing[lay] = [q for q in netted if faces(lay, q)]
        hit = {q.net for q in pads_touching(poly, sw, facing[lay])}
        return tuple(hit) if len(hit) == 1 else ()
    masks[:n_masks] = [(lay, poly, sw, (net,) if net else under(lay, poly, sw) or None) for lay, poly, sw, net in bm]
    # the opening of a pad without copper, over a pad that has copper and none of its own (mm32's power transistors)
    masks = [(lay, poly, sw, under(lay, poly, sw) or None if nets is None and n >= n_masks else nets)
             for n, (lay, poly, sw, nets) in enumerate(masks)]
    cu[:n_cu] = [(lay, poly, sw, (net,) if net else under(lay, poly, sw)) for lay, poly, sw, net in bc]
    keepouts, zones, no_pour = [], [], []
    ko_skipped: set = set()
    for z in root.children("zone") + [z for fp in root.children("footprint") for z in fp.children("zone")]:  # absolute
        k = z.child("keepout")
        if k is None:
            if teardrop.is_teardrop(z):  # copper of a track, no pour (the router removes it with the track)
                continue
            pts = _zone_outline(z)
            nn = z.child("net_name")
            net = sexpr.unquote(nn[1]) if nn is not None else _net(z, codes)
            if pts is not None and net:
                zones.append((net, _layers(z.child("layer") or z.child("layers"), copper),
                              pts, _f(z.child("priority"))))
            continue
        no = {sexpr.unquote(c[0] if not isinstance(c, str) else c): (c[1] if len(c) > 1 else "") for c in k.children()}
        pts = _zone_outline(z)
        if pts is None:
            continue
        for what in ("pads", "footprints"):
            if no.get(what) == "not_allowed":
                ko_skipped.add(f"a keepout forbids {what}; the router does not enforce that")
        keepouts.append((_layers(z.child("layer") or z.child("layers"), copper), no.get("tracks") == "not_allowed",
                         no.get("vias") == "not_allowed", pts))
        if no.get("copperpour") == "not_allowed":
            no_pour.append((_layers(z.child("layer") or z.child("layers"), copper), pts))
    count: dict[str, int] = {}
    for p in pads:
        if p.net and p.layers:
            count[p.net] = count.get(p.net, 0) + 1
    floors = holes = None
    if fab and fab != "none":
        floors = standards.fab_floors(fab, len(copper), _stackup(root).get("outer_copper_mm"))
        holes = standards.fab_holes(fab, len(copper), _stackup(root).get("outer_copper_mm"))
    rules = _rules(path.with_suffix(".kicad_pro"), floors, holes)
    project = path.with_suffix(".kicad_pro")
    pj = json.loads(project.read_text(encoding="utf-8")) if project.exists() else {}
    mins_track = max(pj.get("board", {}).get("design_settings", {}).get("rules", {}).get("min_track_width") or 0,
                     (floors or {}).get("min_track_width", 0))
    ns = pj.get("net_settings", {})
    member = _net_classes(ns, {p.net for p in pads if p.net})

    def with_copper():  # a rule holds for the kept copper of a net without a pad too
        return _net_classes(ns, {_net(x, codes) for head in ("segment", "arc", "via", "zone") for x in root.children(head)}
                            - {""} | {p.net for p in pads if p.net})
    if copper_rules == "auto":
        from ..constraints import rules_file as rf
        from . import copper_rules as cr
        explicit = rules_file is not None and rules_name != rf.INFERRED  # a rules file given with -c wins
        if not explicit and cr.rules_are_default(pj, path.with_suffix(".kicad_dru").exists()):
            own = pj.get("board", {}).get("design_settings", {}).get("rules", {})
            # a minimum that is KiCad's own default is not a choice of the designer: only the fab floors the copper then
            mins = {k: max((0 if abs((own.get(k) or 0) - cr.KICAD_MINIMUMS[k]) < 1e-6 else own.get(k) or 0),
                           (floors or {}).get(k, 0)) for k in cr.KICAD_MINIMUMS}
            rules.copper = cr.infer(root, codes, copper, lambda n: _net(n, codes), rules, mins)
    rules.net_clr = _net_clearances(ns, member, rules.clearance, rules.min_clr)
    dflt = next((c for c in ns.get("classes", []) if c.get("name") == "Default"), {})
    low_d, low_h, ring = rules.via_min
    ranked = [c for c in ranked_classes(ns) if c.get("name") != "Default"]

    def asked(n, key):  # KiCad copies Default's values into every new class: a class asks only where it differs
        v = class_value(ranked, member.get(n, ()), key)
        return v if v and v != dflt.get(key) else 0.0
    for n, cs in member.items():  # raised to the minimums like Default's
        if asked(n, "via_diameter") or asked(n, "via_drill"):
            h = max(class_value(ranked, cs, "via_drill") or rules.via_drill, low_h)
            size = (max(class_value(ranked, cs, "via_diameter") or rules.via_d, low_d, h + 2 * ring), h)
            if size != (rules.via_d, rules.via_drill):
                rules.net_via[n] = size
    # a deliberately defined class's width (Power, HV, ...); Default's is only KiCad's interactive default
    rules.net_width = {n: w for n in member if (w := asked(n, "track_width"))}
    from .quality import _pairs  # (quality imports this module)
    for n in (n for pair in _pairs({p.net for p in pads if p.net}) for n in pair):
        if w := asked(n, "diff_pair_width"):  # differential pairs: a class's own pair width / gap
            rules.net_width[n] = w
        if gap := asked(n, "diff_pair_gap"):
            rules.pair_gap[n] = gap
    applied = None
    if rules_file:  # on top of the KiCad classes, before the narrowest width sets the base track below
        from ..constraints import rules_file as rf
        applied = rf.apply(rules_file, path, rules, with_copper(), mins_track, rules_name)
        rules.skipped += applied["warnings"]
    if rules.net_width:  # no user class is narrower than the base track; every wider one is then a hard limit
        rules.track = max(min(rules.track, *rules.net_width.values()), mins_track)
        rules.neck = min(rules.neck, rules.track)
    # KiCad 10 tuning profiles: an impedance width per layer, which KiCad's DRC takes as the track's maximum there
    prof = {t.get("profile_name"): {e["signal_layer"]: e["width"] / 1e6 for e in t.get("layer_entries", []) if e.get("width")}
            for t in (pj.get("tuning_profiles") or {}).get("tuning_profiles_impedance_geometric", [])}
    cls_prof = {c.get("name"): prof.get(c.get("tuning_profile")) for c in ns.get("classes", [])}
    for n, cs in member.items():
        for c in cs:
            for lay, w in (cls_prof.get(c) or {}).items():
                rules.net_layer_max.setdefault(n, {})[lay] = min(w, rules.net_layer_max.get(n, {}).get(lay, math.inf))
    if path.with_suffix(".kicad_dru").exists():
        _dru(path.with_suffix(".kicad_dru"), with_copper(), rules)
    for n, gap in rules.pair_gap.items():
        if gap < rules.clr(n) - 1e-9:
            rules.skipped.append(f"{n}: differential pair gap {gap:g} mm is smaller than the clearance "
                                 f"{rules.clr(n):g} mm; the pair keeps the clearance")
    if project.exists() and not rules.copper:  # (rules from copper: the output project gets their via as its minimum)
        from .small_via import least
        rules.fab, rules.via_least = fab, least(pj, floors, _via_minimums(rules.audit.get("custom_rules", [])))
    from .rule_audit import record
    record(rules, pj, project.exists(), member, fab, floors, holes, len(copper), _stackup(root))
    if applied is not None:
        rules.rules_file = applied
        rules.audit["rules_file"] = {"name": rules_name, "rules": applied["applied"], "warnings": applied["warnings"]}
    rules.skipped = list(dict.fromkeys(rules.skipped + sorted(ko_skipped)))
    tb = root.child("title_block")
    var = {k: sexpr.unquote(tb.child(c)[1]) for k, c in (("TITLE", "title"), ("REVISION", "rev"), ("ISSUE_DATE", "date"),
                                                         ("COMPANY", "company")) if tb is not None and tb.child(c) is not None}
    var |= pj.get("text_variables") or {}
    for g in root.children("gr_text"):
        lay = g.child("layer")
        if lay is not None and sexpr.unquote(lay[1]) in copper:
            poly, th = _text_box(g, var, 1.15)
            # the wide estimate reaches a pad that the plain one leaves free: the text ends before the pad
            # (antmicro-poe-usbc-pd: both pads of a resistor closed)
            on = [(p.x, p.y) for p in pads if sexpr.unquote(lay[1]) in p.layers]
            plain, _ = _text_box(g, var)
            if on and (MplPath(poly).contains_points(on) & ~MplPath(plain).contains_points(on)).any():
                poly = plain
            cu.append((sexpr.unquote(lay[1]), poly, th, ()))
        elif lay is not None and sexpr.unquote(lay[1]) in MASK:  # text on a mask layer opens it (eurorack-pmod's URL)
            poly, th = _text_box(g, var)
            masks.append((sexpr.unquote(lay[1]), poly, th, None))
    rules.mask_exp = mask_exp
    rules.zone_min = max([_f(z.child("min_thickness")) for z in root.children("zone")
                          if z.child("keepout") is None and not teardrop.is_teardrop(z)] or [0.0])
    rules.mask_web = _f(setup.child("solder_mask_min_width") if setup is not None else None)
    nets, chosen = sorted(n for n, c in count.items() if c >= 2), None
    if only or skip:
        every = {p.net for p in pads} | {z[0] for z in zones} | set(with_copper())
        chosen = choose(only, skip, nets, every - {""}, member, _pairs(nets) + list(rules.extra_pairs))
        nets, keep = chosen.routed, keep or "locked"
    kept = kept_copper(text, root, codes, copper, keep, chosen) if keep else []
    held = {(round(k.pts[0][0], 4), round(k.pts[0][1], 4), k.net) for k in kept if k.kind == "via"}
    return Board(path, copper, pads, edges, keepouts, rules,
                 nets, zones, [(n[0], p, w, o) for n, p, w, o in masks], cu,
                 no_pour=no_pour, kept_vias=[v for v in _stitching_vias(root, codes, copper, pads, zones, rules)
                                             if (round(v[0], 4), round(v[1], 4), v[4]) not in held], kept=kept,
                 layer_alias=alias, closed_shapes=closed, chosen=chosen)


def _via_minimums(rows: list[dict]) -> list[tuple[str, float]]:
    """(constraint, mm) of the custom rules that set a smallest via, hole or annular ring."""
    out = []
    for row in rows:
        m = re.search(r"\(min\s+\"?([\d.]+)\s*(mm|mil|um|in)?", row["requested"])
        if m and row["constraint"] in ("via_diameter", "hole_size", "annular_width") and row["severity"].lower() != "ignore":
            out.append((row["constraint"], float(m[1]) * _UNIT[m[2] or "mm"]))
    return out


def is_locked(n) -> bool:
    """KiCad 6/7: a bare `locked` atom; 8+: (locked yes)."""
    c = n.child("locked")
    return "locked" in n[1:] or (c is not None and c[1:] != ["no"])


def _uid(n) -> str:
    u = n.child("uuid") or n.child("tstamp")
    return sexpr.unquote(u[1]) if u is not None and len(u) > 1 else ""


def locked_group_members(root) -> set[str]:
    """The uuids of the items in a locked group (KiCad locks them through the group)."""
    return {sexpr.unquote(m) for g in root.children("group") if is_locked(g) and g.child("members") is not None
            for m in g.child("members")[1:]}


def kept_copper(text: str, root, codes: dict, copper: list[str], mode: str, chosen: Chosen | None = None) -> list[Kept]:
    """The tracks, arcs, vias and tuning patterns to keep: all of them, or the locked ones (directly, through a
    locked group, or as a member of a locked tuning pattern; a tuning pattern stays with a kept track).
    chosen: every item of a net that the run does not route stays too."""
    if mode not in KEEP_MODES:
        raise ValueError(f"keep: {mode!r}, not one of {', '.join(KEEP_MODES)}")
    in_group = locked_group_members(root)
    items = [(h, text[a:b], sexpr.parse(text[a:b])) for h, a, b in sexpr.top_level_spans(text)
             if h in ("segment", "arc", "via", "generated")]
    locked = {id(n): is_locked(n) or _uid(n) in in_group for _, _, n in items}
    members = lambda n: {sexpr.unquote(m) for m in (n.child("members") or [None])[1:]}  # noqa: E731
    want = {id(n) for h, _, n in items if mode == "all" or locked[id(n)] or
            chosen is not None and h != "generated" and not chosen.replaces(_net(n, codes))}
    for _, _, n in items:  # a locked tuning pattern keeps its tracks
        if n.head == "generated" and id(n) in want:
            want |= {id(m) for _, _, m in items if _uid(m) in members(n)}
    ids = {_uid(n) for _, _, n in items if id(n) in want}
    for _, _, n in items:  # and a kept track keeps its tuning pattern
        if n.head == "generated" and members(n) & ids:
            want.add(id(n))
    pt = lambda n, k: (_f(n.child(k), 1), _f(n.child(k), 2))  # noqa: E731
    out = []
    for h, t, n in items:
        if id(n) not in want:
            continue
        common = dict(net=_net(n, codes), uid=_uid(n), locked=locked[id(n)], text=t)
        if h == "generated":
            out.append(Kept("generated", layers=(), pts=[], width=0.0, **common))
        elif h == "via":
            named = [copper.index(x) for x in _layers(n.child("layers"), copper)]
            span = tuple(copper[min(named):max(named) + 1]) if named else tuple(copper)
            out.append(Kept("via", layers=span, pts=[pt(n, "at")], width=_f(n.child("size")),
                            drill=_f(n.child("drill")), **common))
        else:
            lay = sexpr.unquote(n.child("layer")[1]) if n.child("layer") is not None else ""
            if lay not in copper:
                continue
            pts = [pt(n, "start"), pt(n, "end")] if h == "segment" else _arc(pt(n, "start"), pt(n, "mid"), pt(n, "end"))
            out.append(Kept("track", layers=(lay,), pts=pts, width=_f(n.child("width")), **common))
    return out


def kept_joins(b: Board) -> tuple[list[int], list[int], list[tuple]]:
    """How kept copper joins the board, as KiCad's connectivity sees it: copper of one net joins where it overlaps on
    a common layer (pours aside). Returns
    - for each pad, its group: pads that kept copper joins share one (the lowest pad index);
    - for each kept item, its group: the pads' group it reaches, else its own island (a number from len(b.pads) up);
    - terminals, where new copper may join kept copper: (x, y, layers, net, group) for each free track end (on no
      other copper of its net) and each via with no track on it. An island with neither gets its first point."""
    from .grid import pad_dist  # (it imports this module)
    P = len(b.pads)
    up = list(range(P + len(b.kept)))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    def join(i, j):
        a, c = root(i), root(j)
        if a != c:
            up[max(a, c)] = min(a, c)

    def touches_pad(p, a, e, h) -> bool:  # the piece a-e of half width h overlaps the pad
        n = max(2, int(math.dist(a, e) / max(min(h, 0.05), 0.005)) + 2)
        t = np.linspace(0, 1, n)
        return float(pad_dist(p, a[0] + t * (e[0] - a[0]), a[1] + t * (e[1] - a[1])).min()) <= h + eps
    # pieces: (a, e, half width, layers, item index): each straight piece of a track, each via as a point
    pieces = defaultdict(list)
    for k, it in enumerate(b.kept):
        if it.kind == "generated" or not it.net:
            continue
        pts = it.pts if it.kind == "track" else it.pts * 2
        for a, e in zip(pts, pts[1:]):
            pieces[it.net].append((a, e, it.width / 2, set(it.layers), k))
    by_net = defaultdict(list)
    for q, p in enumerate(b.pads):
        if p.net and p.layers:
            by_net[p.net].append(q)
    eps = 1e-4
    ends = []  # candidate terminals: (point, layers, net, item, touched)
    for net, ps in pieces.items():
        A = np.array([x[0] for x in ps], float)
        E = np.array([x[1] for x in ps], float)
        hw = np.array([x[2] for x in ps])
        for i, (a, e, h, lays, k) in enumerate(ps):  # piece to piece
            d = _seg_dist(A[i], E[i], A[i + 1:], E[i + 1:])
            for o in np.nonzero(d <= h + hw[i + 1:] + eps)[0]:
                if lays & ps[i + 1 + o][3]:
                    join(P + k, P + ps[i + 1 + o][4])
        for q in by_net.get(net, ()):  # piece to pad (near ones only: a custom pad reaches 2 mm past its box at most)
            p = b.pads[q]
            d = _seg_dist((p.x, p.y), (p.x, p.y), A, E)
            for i in np.nonzero(d <= math.hypot(p.w, p.h) / 2 + hw + 2.0)[0]:
                a, e, h, lays, k = ps[i]
                if lays & set(p.layers) and root(P + k) != root(q) and touches_pad(p, a, e, h):
                    join(P + k, q)
        # a track end, or a via, is free when no other copper of the net covers it
        owner = np.array([x[4] for x in ps])
        track = np.array([b.kept[x[4]].kind == "track" for x in ps])
        bits = lambda lays: sum(1 << b.copper.index(x) for x in lays)  # noqa: E731
        mask = np.array([bits(x[3]) for x in ps], np.int64)
        pq = by_net.get(net, [])
        PX = np.array([b.pads[q].x for q in pq]).reshape(-1)
        PY = np.array([b.pads[q].y for q in pq]).reshape(-1)
        PR = np.array([math.hypot(b.pads[q].w, b.pads[q].h) / 2 + 2.0 for q in pq]).reshape(-1)
        for k in dict.fromkeys(owner.tolist()):
            it = b.kept[k]
            common = ((mask & bits(it.layers)) != 0) & (owner != k)
            for pt in ([it.pts[0], it.pts[-1]] if it.kind == "track" else it.pts[:1]):
                d = _seg_dist(pt, pt, A, E)
                if it.kind == "track":  # another piece covers the end (the end lies on that copper)
                    hit = bool((common & (d <= hw + eps)).any())
                else:  # a track on the via
                    hit = bool((common & track & (d <= hw + it.width / 2 + eps)).any())
                near = np.nonzero(np.hypot(PX - pt[0], PY - pt[1]) <= PR)[0] if not hit else []
                hit = hit or any(set(b.pads[pq[i]].layers) & set(it.layers) and
                                 float(pad_dist(b.pads[pq[i]], np.array([pt[0]]), np.array([pt[1]]))[0]) <= eps
                                 for i in near)
                ends.append((pt, it.layers, net, k, hit))
    group = [root(P + k) for k in range(len(b.kept))]
    terminals = [(pt[0], pt[1], lays, net, group[k]) for pt, lays, net, k, hit in ends if not hit]
    have = {t[4] for t in terminals}
    for k, it in enumerate(b.kept):  # an island with no free end (a loop): its first point
        if it.pts and it.net and group[k] >= P and group[k] not in have:
            have.add(group[k])
            terminals.append((it.pts[0][0], it.pts[0][1], it.layers, it.net, group[k]))
    return [root(q) for q in range(P)], group, terminals


def _seg_dist(a, e, S0, S1) -> np.ndarray:
    """Distance from segment a-e to each segment S0[i]-S1[i] (a point where the ends are equal)."""
    from .escape import _seg_segs  # (it imports grid, which imports this module)
    if not len(S0):
        return np.zeros(0)
    return _seg_segs(np.asarray(a, float), np.asarray(e, float), np.asarray(S0, float), np.asarray(S1, float))


def _stitching_vias(root, codes, copper, pads, zones, rules) -> list:
    """Through vias with no track or arc of their net ending on them, standing in a pour or pad of that net, and all
    vias in an exposed thermal pad of their net (tracks or not): stitching and thermal vias, which are the design's, not
    routing. One that now overlaps another net's pad (a moved part) goes."""
    from .grid import exposed_pads, pad_dist  # (it imports this module)
    thermal = exposed_pads(pads)
    ends = defaultdict(list)
    for s in root.children("segment") + root.children("arc"):
        for k in ("start", "end"):
            ends[_net(s, codes)].append((float(s.child(k)[1]), float(s.child(k)[2])))
    out = []
    for v in root.children("via"):
        x, y, net = float(v.child("at")[1]), float(v.child("at")[2]), _net(v, codes)
        size, drill = _f(v.child("size")), _f(v.child("drill"))
        # a via below the board's own minimums (a design that breaks its own rules: sparkfun-hstx-dvi, 0.45 mm against a
        # 0.5 mm minimum) is written at the minimum, as our own vias are: KiCad reports the old size as 2 errors each
        min_d, min_h, ring = rules.via_min
        drill = max(drill, min_h)
        size = max(size, min_d, drill + 2 * ring)
        lays = [sexpr.unquote(c) for c in (v.child("layers") or [])[1:]]
        # a thermal pad is measured by its shape (its vias sit far from the centre of a long one)
        in_thermal = any(p.net == net and id(p) in thermal and pad_dist(p, np.array([x]), np.array([y]))[0] <= 0 for p in pads)
        if not net or {copper[0], copper[-1]} - set(lays) \
                or not in_thermal and any(math.dist((x, y), e) <= size / 2 for e in ends[net]):
            continue
        def dist(p):  # to the pad's bounding circle / box side, enough to tell inside from clear
            return math.dist((x, y), (p.x, p.y)) - min(p.w, p.h) / 2
        def overlaps(p):  # another net's pad, its real shape: the circle misses the ends of a long one
            need = min(rules.clearance, rules.own(p, rules.firm(net)) or max(rules.clr(net), rules.clr(p.net)))
            return (math.dist((x, y), (p.x, p.y)) <= math.hypot(p.w, p.h) / 2 + size / 2 + need
                    and pad_dist(p, np.array([x]), np.array([y]))[0] < size / 2 + need)
        # other pads: the circle, so a via near the end of a long one counts as free-standing (but is never moved off
        # it, _stitch_spot)
        in_pad = in_thermal or any(p.net == net and dist(p) <= 0 for p in pads)
        in_copper = in_pad or any(n == net and MplPath(poly).contains_point((x, y)) for n, _, poly, _ in zones)
        # (a pad with no copper layer is a paste aperture over the thermal pad: nothing to short)
        # shortcut: only under exposed pads; a smaller thermal pad with paste apertures (aioc U1.9) still loses its via,
        # keeping it cost aioc supply width and pour coverage (docs/history/M11_REVIEW2.md row 18)
        if in_copper and not any(p.net != net and (p.layers or not in_thermal) and overlaps(p) for p in pads):
            out.append((x, y, size, drill, net, in_pad))
    return out


def planes(b: Board, share: float = 0.4) -> dict[str, list[tuple[str, list, list]]]:
    """Inner-layer pours covering at least `share` of the board's bounding box: net -> [(layer, outline, cuts)],
    cuts = outlines of other nets' pours on that layer with a higher priority (they fill there, not the plane)."""
    xs = [e[i] for e in b.edges for i in (0, 2)] or [p.x for p in b.pads]
    ys = [e[i] for e in b.edges for i in (1, 3)] or [p.y for p in b.pads]
    area = max((max(xs) - min(xs)) * (max(ys) - min(ys)), 1e-9)
    out: dict[str, list] = {}
    for net, layers, poly, prio in b.zones:
        a = abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]))) / 2
        for l in layers:
            if l not in (b.copper[0], b.copper[-1]) and a >= share * area:
                cuts = [q for n, ls, q, pr in b.zones if n != net and l in ls and pr > prio]
                out.setdefault(net, []).append((l, poly, cuts))
    return out
