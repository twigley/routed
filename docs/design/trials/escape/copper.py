"""The designer's copper of a board file as pieces: read, cut at a border, join, and write back with some pieces locked.

Shared by variants.py and score.py of this experiment (README.md)."""
from __future__ import annotations

import math
import re
import sys
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))

from copperway.constraints import rules_file  # noqa: E402
from copperway.io import sexpr  # noqa: E402
from copperway.router import board as bmod  # noqa: E402

HEADS = ("segment", "arc", "via")
SLIVER = 0.05  # mm: a piece shorter than this is not cut off, it stays with its neighbour
SPACE = uuid.UUID("7c3c6c0e-4f0e-4b5a-9b1e-2f6f0c1d5e00")


@dataclass
class Piece:
    item: int                # index into Copper.spans
    kind: str                # "segment", "arc" or "via"
    net: str
    layers: tuple
    pts: list                # the centre line, sampled for an arc
    width: float
    drill: float = 0.0
    span: tuple = (0.0, 1.0)  # which part of the original item
    mid: tuple | None = None
    length: float = 0.0
    locked: bool = False      # locked by the designer
    tags: set = field(default_factory=set)

    def kept(self) -> bmod.Kept:
        return bmod.Kept("via" if self.kind == "via" else "track", self.net, self.layers, self.pts, self.width, self.drill)


class Copper:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.b = bmod.load(self.path, "jlcpcb", keep="locked", rules_file=rules_file.inferred(self.path),
                           rules_name=rules_file.INFERRED, copper_rules="auto")
        self.text = self.path.read_text(encoding="utf-8")
        root = sexpr.parse(self.text)
        codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
        self.stitch = {(round(v[0], 4), round(v[1], 4), v[4]) for v in self.b.kept_vias}
        group = bmod.locked_group_members(root)
        self.spans, self.pieces = [], []
        for h, a, e in sexpr.top_level_spans(self.text):
            if h not in (*HEADS, "generated"):
                continue
            n = sexpr.parse(self.text[a:e])
            self.spans.append((h, a, e))
            if h == "generated":
                continue
            f = lambda k, i=1: float(n.child(k)[i]) if n.child(k) is not None else 0.0  # noqa: E731, B023
            pt = lambda k: (f(k, 1), f(k, 2))  # noqa: E731, B023
            net, lock = bmod._net(n, codes), bmod.is_locked(n) or bmod._uid(n) in group
            if h == "via":
                at = [self.b.copper.index(x) for x in bmod._layers(n.child("layers"), self.b.copper)]
                lay = tuple(self.b.copper[min(at):max(at) + 1]) if at else tuple(self.b.copper)
                p = Piece(len(self.spans) - 1, h, net, lay, [pt("at")], f("size"), f("drill"), locked=lock)
                if (round(p.pts[0][0], 4), round(p.pts[0][1], 4), net) in self.stitch:
                    p.tags.add("stitch")  # the router keeps these itself in every variant
            else:
                lay = sexpr.unquote(n.child("layer")[1])
                if lay not in self.b.copper:
                    continue
                ends = [pt("start"), pt("end")] if h == "segment" else [pt("start"), pt("mid"), pt("end")]
                p = Piece(len(self.spans) - 1, h, net, (lay,), ends, f("width"), locked=lock)
                p.pts = line(p, ends)(np.linspace(0, 1, 2 if h == "segment" else 25))
                p.tags.add("track")
                p.ends = ends
                p.length = _len(p.pts)
            self.pieces.append(p)

    def cut(self, pieces, inside, more: dict | None = None) -> tuple[list, list]:
        """Split tracks at the border of a region. inside: a Region (variants.py), points (n, 2) -> how far in each lies.
        Returns (pieces in the region, pieces outside). A via goes by its centre. more: net -> mm added to the region."""
        ins, outs, region, more = [], [], inside, more or {}
        middle = region(np.array([p.pts[len(p.pts) // 2] for p in pieces]).reshape(-1, 2), cache=True)
        for p, m in zip(pieces, middle):
            extra = more.get(p.net, 0.0)
            m += extra
            inside = (lambda pts, x=extra: region(pts) + x) if extra else region
            if p.kind == "via" or abs(m) > p.length + 1e-6:  # (the border is farther than the ends)
                (ins if m >= 0 else outs).append(p)
                continue
            at = line(p, p.ends)
            t = np.linspace(*p.span, max(2, int(p.length / 0.05) + 2))
            v = inside(np.array(at(t))) >= 0
            edges = [p.span[0]]
            for n in np.nonzero(v[1:] != v[:-1])[0]:
                lo, hi = t[n], t[n + 1]
                for _ in range(20):
                    m = (lo + hi) / 2
                    if (inside(np.array(at(np.array([m]))))[0] >= 0) == v[n]:
                        lo = m
                    else:
                        hi = m
                edges.append((lo + hi) / 2)
            edges.append(p.span[1])
            whole = p.length / max(p.span[1] - p.span[0], 1e-9)
            keep = [edges[0]] + [e for e in edges[1:-1] if min(e - p.span[0], p.span[1] - e) * whole > SLIVER] + [edges[-1]]
            for a, c in zip(keep, keep[1:]):
                q = p if len(keep) == 2 else replace(p, span=(a, c), pts=at(np.linspace(a, c, 2 if p.kind == "segment" else 13)),
                                                     mid=at(np.array([(a + c) / 2]))[0], tags=set(p.tags))
                q.ends = p.ends
                q.length = _len(q.pts)
                (ins if inside(np.array(at(np.array([(a + c) / 2]))))[0] >= 0 else outs).append(q)
        return ins, outs

    def joined(self, pieces) -> tuple[list, list, list]:
        """bmod.kept_joins for these pieces: (the group of each pad, the group of each piece, the free ends)."""
        return bmod.kept_joins(replace(self.b, kept=[p.kept() for p in pieces]))

    def write(self, dst: Path, lock: list, only: bool = False) -> None:
        """The board with the pieces `lock` locked and all other copper as it was, but unlocked pieces cut where a
        locked one starts. only: leave the other copper out (for a check with KiCad)."""
        want: dict = {}
        for p in lock:
            want.setdefault(p.item, []).append(p)
        whole = {p.item: p for p in self.pieces}
        out, pos = [], 0
        for i, (h, a, e) in enumerate(self.spans):
            out.append(self.text[pos:a])
            pos = e
            src, mine = self.text[a:e], sorted(want.get(i, []), key=lambda p: p.span)
            if h == "generated" or i not in whole:
                continue  # (a tuning pattern: its tracks stay, as plain tracks)
            old = whole[i]
            if old.locked and not mine:
                out.append(src)
            elif not mine:
                out.append("" if only else src)
            else:
                at, bits = 0.0, []
                for p in mine:
                    if p.span[0] > at + 1e-9:
                        bits.append(((at, p.span[0]), False))
                    bits.append((p.span, True))
                    at = p.span[1]
                if at < 1 - 1e-9:
                    bits.append(((at, 1.0), False))
                texts = [_piece(src, old, s, on, n) for n, (s, on) in enumerate(bits) if on or not only]
                out.append("\n  ".join(texts))
        out.append(self.text[pos:])
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text("".join(out), encoding="utf-8", newline="\n")


def _len(pts) -> float:
    return float(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])))


def line(p, ends):
    """t (0 to 1) -> points on the item's centre line."""
    if p.kind == "segment":
        (ax, ay), (bx, by) = ends
        return lambda t: [(ax + x * (bx - ax), ay + x * (by - ay)) for x in np.atleast_1d(t)]
    (ax, ay), (mx, my), (bx, by) = ends
    d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
    if abs(d) < 1e-12 or math.dist(ends[0], ends[2]) < 1e-9:  # straight (a full circle does not occur as a track)
        return lambda t: [(ax + x * (bx - ax), ay + x * (by - ay)) for x in np.atleast_1d(t)]
    sa, sm, sb = ax * ax + ay * ay, mx * mx + my * my, bx * bx + by * by
    ux = (sa * (my - by) + sm * (by - ay) + sb * (ay - my)) / d
    uy = (sa * (bx - mx) + sm * (ax - bx) + sb * (mx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    t0, tm, t1 = (math.atan2(q[1] - uy, q[0] - ux) for q in ends)
    span = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > span:
        span -= 2 * math.pi
    return lambda t: [(ux + r * math.cos(t0 + span * x), uy + r * math.sin(t0 + span * x)) for x in np.atleast_1d(t)]


def _piece(src: str, p: Piece, span, lock: bool, n: int) -> str:
    """The text of a part of an item, locked or not. The first part keeps the uuid."""
    out = re.sub(r"\s*\(locked (?:yes|no)\)", "", src)
    out = re.sub(r"^\((segment|arc|via)\s+locked\b", r"(\1", out)
    if span != (0.0, 1.0):
        at = line(p, p.ends)
        for k, t in (("start", span[0]), ("mid", sum(span) / 2), ("end", span[1])):
            x, y = at(np.array([t]))[0]
            out = re.sub(rf"\({k} [^)]*\)", f"({k} {x:.6f} {y:.6f})", out, count=1)
    if n:
        new = lambda m: f'({m[1]} "{uuid.uuid5(SPACE, m[2] + str(n))}")'  # noqa: E731
        out = re.sub(r'\((uuid|tstamp) "?([0-9a-fA-F-]+)"?\)', new, out, count=1)
    return re.sub(r"^\((segment|arc|via)\b", r"(\1 (locked yes)", out) if lock else out


def hull(points) -> np.ndarray:
    """The convex hull (counter-clockwise) of points (n, 2)."""
    pts = sorted(set(map(tuple, np.round(points, 6).tolist())))
    if len(pts) < 3:
        return np.array(pts)

    def half(ps):
        h = []
        for p in ps:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return np.array(half(pts) + half(pts[::-1]))


def pad_corners(p) -> list:
    a = math.radians(p.angle)
    c, s = math.cos(a), math.sin(a)
    return [(p.x + c * u + s * v, p.y - s * u + c * v) for u in (-p.w / 2, p.w / 2) for v in (-p.h / 2, p.h / 2)]


def to_hull(h: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Distance of points (n, 2) to a convex polygon, 0 inside."""
    from copperway.router.escape import _pt_segs
    d = _pt_segs(pts[:, None], h[None], np.roll(h, -1, 0)[None]).min(1)
    if len(h) > 2:
        e = np.roll(h, -1, 0) - h
        w = pts[:, None] - h[None]
        d[(e[None, :, 0] * w[..., 1] - e[None, :, 1] * w[..., 0] >= 0).all(1)] = 0.0
    return d
