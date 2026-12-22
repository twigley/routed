"""The hard parts of a board: ball grid arrays (BGA) and parts with a pad pitch of 0.5 mm or less.

Shared by static.py, variants.py and score.py of this experiment (README.md)."""
from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

FINE_MM = 0.5   # a pitch up to this is fine
MIN_PADS = 8    # a part with fewer surface pads is not hard, whatever its pitch
BALL = re.compile(r"([A-Z]{1,2})(\d{1,2})")


def hard_parts(b) -> dict[int, dict]:
    """footprint index -> {ref, kind ("BGA" or "fine"), pads, pitch} of a loaded board (router/board.py)."""
    by = defaultdict(list)
    for q, p in enumerate(b.pads):
        if p.fp >= 0 and p.layers and not p.drill:
            by[p.fp].append(q)
    out = {}
    for fp, qs in by.items():
        at = {(round(b.pads[q].x, 3), round(b.pads[q].y, 3), b.pads[q].layers[0]): q for q in qs}
        if len(at) < MIN_PADS:
            continue
        xy = np.array([k[:2] for k in at])
        side = np.array([k[2] for k in at])
        d = np.hypot(*np.moveaxis(xy[:, None] - xy[None], -1, 0)) + np.eye(len(xy)) * 1e9
        d[side[:, None] != side[None]] = 1e9  # (an edge connector has pads on both sides at one place)
        pitch = float(np.median(d.min(1)))
        balls = [m for m in (BALL.fullmatch(b.pads[q].num) for q in at.values()) if m]
        bga = len(balls) >= 16 and len({m[1] for m in balls}) >= 4 and len({m[2] for m in balls}) >= 4
        if bga or pitch <= FINE_MM + 1e-3:
            out[fp] = {"ref": b.pads[qs[0]].ref, "kind": "BGA" if bga else "fine", "pads": len(at), "pitch": round(pitch, 3)}
    return out
