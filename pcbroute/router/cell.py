"""The size and the position of the grid cell.

Tracks: a track, its clearance and the margin of the grid take just under a whole number of cells (Rules.pitch), so tracks pack
with no lost room. Ball arrays: the room for a track between two balls can be a few micrometres. A row of cells must then lie on
the middle of the gap, and by chance it often does not. So the cell divides the ball spacing, and the grid starts where
the rows meet the gaps."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import NamedTuple

import numpy as np

MIN_BALLS = 36  # a smaller array has few inner balls


class Balls(NamedTuple):
    ref: str
    n: int
    step: float   # centre to centre, mm
    x: float      # the middle of a gap between two columns, and between two rows
    y: float
    room: float   # how far the centre line of the narrowest track can move in a gap, both ways, before the grid's margin


def arrays(board) -> list[Balls]:
    """The ball arrays whose rows lie along the axes, the largest first."""
    r, by = board.rules, defaultdict(list)
    for p in board.pads:
        if not p.drill and p.fp >= 0:
            by[p.fp].append(p)
    out = []
    for ps in by.values():
        if len(ps) < MIN_BALLS:
            continue
        X = np.array([(p.x, p.y) for p in ps])
        d = np.abs(X[:, None] - X[None])
        far = np.hypot(d[..., 0], d[..., 1])
        np.fill_diagonal(far, np.inf)
        step = float(np.median(far.min(1)))
        on = (np.abs(far - step) < 0.01) & (d.min(2) < 0.01)  # neighbours along x or y
        inner = on.sum(1) >= 3
        if step <= 0 or inner.sum() < MIN_BALLS / 2:
            continue
        size = float(np.median([max(p.w, p.h) for p in ps]))
        q = X[inner][0]
        room = (step - size) / 2 - r.clearance - r.track / 2
        out.append(Balls(ps[0].ref, len(ps), step, float(q[0]) + step / 2, float(q[1]) + step / 2, room))
    return sorted(out, key=lambda a: -a.n)


def tight(board, pitch: float) -> Balls | None:
    """The largest array in which a track fits between the balls, but a grid of this pitch can miss the gap."""
    from .grid import margin
    for a in arrays(board):
        room = a.room - margin(pitch, a.step / 2 - a.room)
        if 0 <= room and 2 * room < pitch:
            return a
    return None


def size(board) -> float:
    """The cell for this board: that of the rules, or the one near it that divides the ball spacing of a tight array."""
    p = board.rules.pitch()
    a = tight(board, p)
    if a is None:
        return p
    need = board.rules.packed(p)
    best = None
    for n in range(math.floor(a.step / (1.1 * p)), math.ceil(a.step / (0.8 * p)) + 1):
        c = a.step / max(n, 1)
        if 0.025 <= c <= 0.1 and 0.8 * p <= c <= 1.1 * p:
            lost = math.ceil(need / c - 1e-9) * c / need  # the room that two tracks side by side really take
            best = min(best or (9, 9, c), (round(lost, 2), abs(c - p), c))
    return best[2] if best else p


def shift(board, pitch: float, x0: float, y0: float) -> tuple[float, float]:
    """The corner of the grid, moved by less than one cell so that the rows of cells meet the gaps of the tight array."""
    a = tight(board, pitch)
    if a is None or abs(a.step / pitch - round(a.step / pitch)) > 1e-6:
        return x0, y0
    return tuple(v - (v - g) % pitch for v, g in ((x0, a.x), (y0, a.y)))
