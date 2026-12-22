"""Copper and drill shapes used by placement legality checks."""
from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from matplotlib.path import Path

from ..io import sexpr

COPPER = ("F.Cu", *(f"In{i}.Cu" for i in range(1, 31)), "B.Cu")
LAYER_BITS = {name: 1 << i for i, name in enumerate(COPPER)}
TOL = 1e-6  # mm, equal to KiCad's coordinate resolution


def moved(b, x, y, gap=0.0):
    return b[0] + x - gap, b[1] + y - gap, b[2] + x + gap, b[3] + y + gap


def hits(a, b, x=0.0, y=0.0, gap=0.0):
    return (a[0] <= b[2] + x + gap and b[0] + x <= a[2] + gap and
            a[1] <= b[3] + y + gap and b[1] + y <= a[3] + gap)


def bounds(boxes):
    boxes = tuple(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


@dataclass(frozen=True, slots=True)
class Shape:
    """A filled polygon, segment, or point expanded by a round radius."""
    points: tuple
    radius: float
    box: tuple


def _shape(points, radius, keep=False):
    """keep: also the repeated points, for an outline that a line there and back joins to its holes."""
    points = tuple(points if keep else dict.fromkeys(points))
    xs, ys = zip(*points)
    return Shape(points, radius, (min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius))


def _rect(w, h, r, tf):
    hw, hh = max(0.0, w / 2 - r), max(0.0, h / 2 - r)
    return _shape((tf(x, y) for x, y in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))), r)


@dataclass(frozen=True, slots=True)
class PadGeometry:
    number: str
    copper: tuple[Shape, ...]
    hole: Shape | None
    layers: int
    clearance: float
    box: tuple
    npth: bool


@dataclass(frozen=True, slots=True)
class Aperture:
    """A pad as the solder mask check of KiCad sees it, without its margin. A hole without copper counts when it is on
    a copper layer, and a pad without an opening counts beside one that has it."""
    number: str
    copper: int  # sides of the board. 1: front, 2: back
    sides: int  # those of them with an opening
    shapes: tuple[Shape, ...]
    margin: float | None  # of the pad or its footprint. None: that of the board
    npth: bool


@dataclass(frozen=True, slots=True)
class Geometry:
    pads: tuple[PadGeometry, ...]
    box: tuple
    layers: int
    hole: bool
    clearance: float
    back: tuple  # physical geometry reaching the face opposite the footprint's body
    apertures: tuple[Aperture, ...] = ()
    # the farthest that an opening with a margin of its own, and one with the margin of the board (counted as 0),
    # reaches beyond `box`: an upper bound for the search
    own_reach: float = float("-inf")
    board_reach: float = float("-inf")


def _margin(node) -> float | None:
    c = node.child("solder_mask_margin")
    return float(c[1]) if c is not None else None


def _sides(pad, kind, bottom) -> int:
    names = [sexpr.unquote(x) for x in (pad.child("layers") or [])[1:]]
    front, back = (any(f"{s}.{kind}" in names for s in ("*", "F&B", side)) for side in "FB")
    return (2 * front + back) if bottom else (front + 2 * back)


def at_pose(fp, rot, bottom) -> Geometry:
    key = (rot % 360, bottom)
    cached = fp.placement_geometry.get(key)
    if cached is not None:
        return cached
    from .placer import local_to_board

    base = fp.placement_geometry.get(None)
    if base is None:
        # Use the router's parser, with a zero footprint pose so that only pad-local coordinates matter here.
        from ..router.board import _pad

        origin = sexpr.Node(["footprint", *(c for c in fp.node.children() if c.head in ("clearance", "local_clearance"))])
        base = fp.placement_geometry[None] = tuple((_pad(origin, pad, {}, COPPER, ""), pad)
                                                   for pad in fp.node.children("pad"))

    layers, pads, back, apertures = 0, [], [], []
    own = _margin(fp.node)
    for p, node in base:
        names = ("B.Cu" if name == "F.Cu" else "F.Cu" if name == "B.Cu" else name
                 for name in p.layers) if bottom else p.layers
        mask = sum(LAYER_BITS[name] for name in names)
        layers |= mask
        cx, cy = local_to_board(p.x, p.y, rot, bottom)
        hx, hy = local_to_board(p.x + p.hole_off[0], p.y + p.hole_off[1], rot, bottom)

        def transform(x, y, ox=cx, oy=cy):
            px, py = local_to_board(x, y, rot + (-p.angle if bottom else p.angle), bottom)
            return ox + px, oy + py

        copper = []
        if mask and p.w > 0 and p.h > 0:
            if p.prims:
                for kind, points, width in p.prims:
                    radius = width / 2
                    if kind == "disk":
                        x, y, r = points
                        copper.append(_shape((transform(x, y),), radius + r))
                    elif kind == "path":
                        pts = tuple(transform(*pt) for pt in points)
                        copper.extend(_shape((a, b), radius + 0.001) for a, b in zip(pts, pts[1:]))
                    elif points:
                        copper.append(_shape((transform(*pt) for pt in points), radius))
            else:
                # Keep the full rectangular envelope for trapezoid/chamfer variants.
                delta = node.child("rect_delta")
                w, h = p.w, p.h
                if delta is not None:
                    w += abs(float(delta[2]))
                    h += abs(float(delta[1]))
                copper.append(_rect(w, h, min(p.rr, w / 2, h / 2), transform))
        hole = _rect(*p.hole, min(p.hole) / 2,
                     lambda x, y: transform(x, y, hx, hy)) if p.drill else None
        face = _sides(node, "Cu", bottom)
        drawn = tuple(copper) or ((_rect(p.w, p.h, min(p.w, p.h) / 2, transform),) if p.npth and p.w > 0 and p.h > 0
                                  else (hole,) if hole else ())
        if face and drawn:
            local = _margin(node)
            apertures.append(Aperture(p.num, face, face & _sides(node, "Mask", bottom), drawn,
                                      own if local is None else local, p.npth))
        boxes = [s.box for s in copper] + ([hole.box] if hole else [])
        if not boxes:
            continue
        pads.append(PadGeometry(p.num, tuple(copper), hole, mask, p.clearance, bounds(boxes), p.npth))
        other = "F.Cu" if bottom else "B.Cu"
        if mask & LAYER_BITS[other]:
            back.append(bounds(boxes))
        elif hole:
            back.append(hole.box)

    box = bounds(p.box for p in pads) if pads else (0., 0., 0., 0.)
    beyond = [(a.margin, max(0.0, *(d for s in a.shapes for d in (box[0] - s.box[0], box[1] - s.box[1],
                                                                 s.box[2] - box[2], s.box[3] - box[3]))))
              for a in apertures]
    geom = Geometry(tuple(pads), box, layers, any(p.hole for p in pads), max((p.clearance for p in pads), default=0.0),
                    tuple(back), tuple(apertures),
                    max((m + d for m, d in beyond if m is not None), default=float("-inf")),
                    max((d for m, d in beyond if m is None), default=float("-inf")))
    fp.placement_geometry[key] = geom
    return geom


def _point_segment2(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    h = dx * dx + dy * dy
    x, y = p[0] - a[0], p[1] - a[1]
    if h:
        t = min(1.0, max(0.0, (x * dx + y * dy) / h))
        x, y = x - t * dx, y - t * dy
    return x * x + y * y


def _close(a, b, x, y, gap):
    if not hits(a.box, b.box, x, y, gap):
        return False
    ap, bp = a.points, tuple((px + x, py + y) for px, py in b.points)
    distance = a.radius + b.radius + gap
    if len(ap) == len(bp) == 1:
        return hypot(ap[0][0] - bp[0][0], ap[0][1] - bp[0][1]) <= distance
    pa = Path((*ap, ap[0])) if len(ap) > 2 else Path(ap)
    pb = Path((*bp, bp[0])) if len(bp) > 2 else Path(bp)
    if (len(ap) > 1 and len(bp) > 1 and pa.intersects_path(pb, filled=False) or
            len(ap) > 2 and pa.contains_point(bp[0]) or len(bp) > 2 and pb.contains_point(ap[0])):
        return True
    limit = distance * distance
    return (any(_point_segment2(p, a, b) <= limit for p in ap for a, b in zip(bp, (*bp[1:], bp[0]))) or
            any(_point_segment2(p, a, b) <= limit for p in bp for a, b in zip(ap, (*ap[1:], ap[0]))))


def pair_reach(a, b, clearance, hole_clearance, hole_to_hole):
    """Upper bound for the geometric interaction, including broad-phase tolerance."""
    return max(clearance, a.clearance, b.clearance,
               hole_clearance if a.hole or b.hole else 0.0,
               hole_to_hole if a.hole and b.hole else 0.0) + TOL


def clash(a, b, x, y, an, bn, net_clearances, clearance, reach, hole_clearance, hole_to_hole):
    """Whether two footprints' copper or drills violate their applicable distance.

    Geometry is relative to each footprint origin; (x, y) offsets b from a.
    """
    if not hits(a.box, b.box, x, y, reach):
        return False
    for p in a.pads:
        if not hits(p.box, b.box, x, y, reach):
            continue
        p_net = an.get(p.number)
        p_clearance = max(clearance, p.clearance, net_clearances.get(p_net, 0.0))
        for q in b.pads:
            if not hits(p.box, q.box, x, y, reach):
                continue
            if p.hole and q.hole and _close(p.hole, q.hole, x, y, max(TOL, hole_to_hole - TOL)):
                return True
            q_net = bn.get(q.number)
            same_net = p_net and p_net == q_net
            if not same_net and p.layers & q.layers:
                gap = max(TOL, max(p_clearance, q.clearance, net_clearances.get(q_net, 0.0)) - TOL)
                if any(_close(s, t, x, y, gap) for s in p.copper for t in q.copper):
                    return True
            # An NPTH mounting hole can carry its own screw-head clearance
            # even though there is no annular copper to test above.
            gap = max(TOL, max(hole_clearance, p.clearance if p.npth else 0.0,
                               q.clearance if q.npth else 0.0) - TOL)
            if (p.hole and (p.npth or not same_net) and any(_close(p.hole, t, x, y, gap) for t in q.copper) or
                    q.hole and (q.npth or not same_net) and any(_close(s, q.hole, x, y, gap) for s in p.copper)):
                return True
    return False


def mask_reach(a, expansion) -> float:
    """How far the openings of a footprint can reach beyond its pad box, margins included."""
    return max(a.own_reach, a.board_reach + expansion)


def mask_bridge(a, b, x, y, an, bn, expansion, web) -> bool:
    """Whether KiCad reports a solder mask bridge between the pads of two footprints: on one side of the board, two
    openings with their margins and the minimum web between them meet. Pads of one net can, and so can two holes
    without copper. A pad without a net counts as a net of its own. (x, y) offsets b from a, as in `clash`."""
    if not hits(a.box, b.box, x, y, max(0.0, mask_reach(a, expansion) + mask_reach(b, expansion) + web)):
        return False
    for p in a.apertures:
        p_net, p_margin = an.get(p.number), expansion if p.margin is None else p.margin
        for q in b.apertures:
            if not (p.sides & q.copper or q.sides & p.copper) or p.npth and q.npth or p_net and p_net == bn.get(q.number):
                continue
            gap = p_margin + (expansion if q.margin is None else q.margin) + web - TOL
            if gap > TOL and any(_close(s, t, x, y, gap) for s in p.shapes for t in q.shapes):
                return True
    return False
