"""Measure single cases on the board file, without the router: the designer's copper at a pad and the nearest pads of other nets.

    python docs/design/trials/designer_copper/check.py WORK BOARD PAD X Y [BOARD PAD X Y ...]

The parser is that of ../saved_board_counts/check.py. It takes pads as rectangles (circles and ovals exactly), and it does not read the
shapes of custom pads.
"""
import math
import sys
from pathlib import Path

import numpy as np

import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("board_file", Path(__file__).resolve().parent.parent / "saved_board_counts/check.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
copper, get, to_line, to_pad, tree = base.copper, base.get, base.to_line, base.to_pad, base.tree


def sides(path):
    """For each pad in the order of copper(): the outer copper layers that it is on."""
    out = []
    for x in tree(path.read_text(encoding="utf-8")):
        if x[0] == "footprint":
            for p in (p for p in x if isinstance(p, list) and p[0] == "pad"):
                lay = get(p, "layers")[1:]
                out.append({s for s in ("F.Cu", "B.Cu") if p[2] == "thru_hole" or s in lay or "*.Cu" in lay or "F&B.Cu" in lay})
    return out


args = sys.argv[2:]
for board, name, x, y in zip(*[iter(args)] * 4):
    path = next((Path(sys.argv[1]) / board).glob("*.kicad_pcb"))
    pads, tracks, vias = copper(path)
    on = {id(p): s for p, s in zip(pads, sides(path), strict=True)}
    me = min((p for p in pads if p[8] == name), key=lambda p: math.dist(p[:2], (float(x), float(y))))
    print(f"{board} {name} [{me[7]}] at ({me[0]:.4f}, {me[1]:.4f}), {me[2]:g} x {me[3]:g} {me[5]}")

    def nearest(X, Y, half, layers):
        d = [(float(to_pad(p, X, Y).min()) - half, p[8], p[7] or "no net") for p in pads if p[7] != me[7] and on[id(p)] & layers and math.dist(p[:2], (X[0], Y[0])) < 12]
        return ", ".join(f"{b} [{c}] {a:.4f}" for a, b, c in sorted(d)[:2])
    for t in tracks:
        if t[-1] == me[7] and min(float(to_pad(me, np.array([a]), np.array([b]))[0]) for a, b in (t[:2], t[2:4])) <= t[4] / 2:
            s = np.linspace(0, 1, 400)
            X, Y = t[0] + s * (t[2] - t[0]), t[1] + s * (t[3] - t[1])
            near = to_pad(me, X, Y) <= 1.5
            print(f"   track {t[4]:g} on {t[5]} ({t[0]:.3f}, {t[1]:.3f}) to ({t[2]:.3f}, {t[3]:.3f}); nearest pads: {nearest(X[near], Y[near], t[4] / 2, {t[5]})}")
    for v in vias:
        if v[-1] == me[7] and float(to_pad(me, np.array([v[0]]), np.array([v[1]]))[0]) <= 0.7:
            X, Y = np.array([v[0]]), np.array([v[1]])
            other = sorted((float(to_line(t, X, Y)[0]) - v[2] / 2, t[-1], t[5]) for t in tracks if t[-1] != me[7])[:1]
            print(f"   via {v[2]:g}/{v[3]:g} at ({v[0]:.3f}, {v[1]:.3f}); nearest pads to the ring: {nearest(X, Y, v[2] / 2, {'F.Cu', 'B.Cu'})}; to the hole: {nearest(X, Y, v[3] / 2, {'F.Cu', 'B.Cu'})}; "
                  f"nearest track {other[0][1]} on {other[0][2]} {other[0][0]:.4f}")
