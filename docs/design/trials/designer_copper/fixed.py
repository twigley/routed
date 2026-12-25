"""Which `no_way` connections open if the model reads one rule or shape in another way?

    python docs/design/trials/designer_copper/fixed.py WORK BOARD CHANGE [CHANGE ...]      one JSON line for each change

The router is not changed: each function below changes the loaded board, or the maps after they are made. "A+B" makes both changes.
"""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from matplotlib.path import Path as MplPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "escape"))
from static import load  # noqa: E402

from copperway.constraints import rules_file  # noqa: E402
from copperway.router import board as bmod, escape, grid as gridmod, route, small_via, why  # noqa: E402
from copperway.router.grid import pad_dist  # noqa: E402


# --- the model reads something wrongly
def plated(b):
    """hw-pdnode-600-pro: `A.isPlated()` 0.28 mm holds for plated pads only, and the later `!A.isPlated()` rule gives 0.20 mm to the
    others (KiCad proves it: exits.py with one of the two values raised)."""
    b.rules.pair_clr["pad/track"] = 0.20
    for p in b.pads:
        if p.drill and not p.npth and not p.clearance:
            p.clearance = 0.28


def courtyard(b):
    """luxdmx: the pads of a barrier part ask for no isolation. Too generous: KiCad excepts only copper inside the courtyard."""
    for p in b.pads:
        if p.ref in ("PS1", "PS2", "U5", "U6", "U7", "J3") and not p.clearance:
            p.clearance = b.rules.clearance


def ring(b):
    """ottercast-audio-v2: the circle of pad MK1.1 has no fill, so it is a ring."""
    for p in b.pads:
        if p.ref == "MK1" and p.num == "1":
            p.prims = tuple(("path", [(q[0] + q[2] * math.cos(a), q[1] + q[2] * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 65)], w)
                            if kind == "disk" and q[2] > 1 else (kind, q, w) for kind, q, w in p.prims)


def opening(b):
    """pocketmage-v36-keyboard: a mask opening belongs to a pad if any point of the pad's copper lies in it, not only the centre."""
    out = []
    for side, poly, sw, nets in b.mask_openings:
        if not nets and len(poly) > 2:
            lay, shape, hit = b.copper[0 if side == "F" else -1], MplPath(poly), set()
            for p in b.pads:
                if p.net and p.prims and lay in p.layers and math.dist((p.x, p.y), poly[0]) < p.w + p.h + 1:
                    X, Y = (v.ravel() for v in np.meshgrid(p.x + np.linspace(-1, 1, 81) * (p.w + p.h) / 2, p.y + np.linspace(-1, 1, 81) * (p.w + p.h) / 2))
                    on = pad_dist(p, X, Y) <= 0
                    if shape.contains_points(np.stack([X[on], Y[on]], 1)).any():
                        hit.add(p.net)
            nets = tuple(sorted(hit)) or nets
        out.append((side, poly, sw, nets))
    b.mask_openings = out


def tie(b):
    """cynthion: in a net tie (net_tie_pad_groups) one pad is no obstacle for the other. Too generous: the large pads are away."""
    b.pads = [p for p in b.pads if not (p.ref in ("R42", "R1", "R2", "R59") and p.num in ("1", "4"))]


def via_way(r):
    """A via of the design that stays in a pad joins the layers for the pad's net, like a plated hole."""
    g, b = r.g, r.b
    for x, y, size, _, net, in_pad in b.kept_vias:
        if in_pad and net in g.net_id:
            k = g.net_id[net]
            sl, px, py = g._window(x - size, y - size, x + size, y + size)
            on = torch.as_tensor(np.hypot(px - x, py - y) <= size / 2)
            g.tht[sl][on & (g.owner_n[g.net_cls[k]][(slice(None), *sl)] == k).all(0)] = k


# --- a choice of ours
def net_name(b):
    """luxdmx: no rule with `A.Net == 'name'`, as KiCad 10 behaves."""
    b.rules.apart = []


def no_fab(b):
    """The board is loaded without the fab's minimums."""


def small(b):
    """Every via as small as the project's own minimum allows."""
    d, h, ring_ = b.rules.via_min
    b.rules.via_d, b.rules.via_drill, b.rules.net_via = max(d, h + 2 * ring_), h, {}


def cheap(b):
    """Every via as small as the router's own last step allows (small_via.size: no extra price at the fab)."""
    now = {n: small_via.size(b.rules, n) or b.rules.via(n) for n in b.nets}
    b.rules.net_via = now


def margin1(b):
    """The fixed margin of the grid is 1 um, not 10 um."""
    gridmod.margin = why.margin = escape.margin = lambda pitch, R: 0.001 + pitch * pitch / (4 * max(R, pitch))


NORMAL = gridmod.margin
BOARD = {f.__name__: f for f in (plated, courtyard, ring, opening, tie, net_name, no_fab, small, cheap, margin1)}
MAPS = {"via_way": via_way}


def shut(b, after=()) -> dict:
    r = route.Router(b, b.rules.pitch(), "cpu")
    for f in after:
        f(r)
    x = why._Explain(r, time.monotonic() + 1e9)
    at = lambda q: f"{b.pads[q].ref}.{b.pads[q].num}@{b.pads[q].x:.3f},{b.pads[q].y:.3f}" if q < len(b.pads) else f"copper@{r.where[q][0]:.3f},{r.where[q][1]:.3f}"  # noqa: E731
    return {(b.nets[j["net"]], *sorted(map(at, j["pads"]))): n for n, j in enumerate(r.jobs) if not x.way(j, 2, False)[0]}


if __name__ == "__main__":
    torch.set_num_threads(4)
    path = next((Path(sys.argv[1]) / sys.argv[2]).glob("*.kicad_pcb"))
    base = shut(load(path))
    for name in sys.argv[3:]:
        parts = name.split("+")
        gridmod.margin = why.margin = escape.margin = NORMAL
        b = load(path) if "no_fab" not in parts else bmod.load(
            path, None, keep="locked", rules_file=rules_file.inferred(path), rules_name=rules_file.INFERRED, copper_rules="auto")
        for p in parts:
            if p in BOARD:
                BOARD[p](b)
        now = shut(b, [MAPS[p] for p in parts if p in MAPS])
        print(json.dumps(dict(board=sys.argv[2], change=name, before=len(base), after=len(now), opened=sorted(n for k, n in base.items() if k not in now),
                              still=sorted(n for k, n in base.items() if k in now), new=[" ".join(k) for k in now if k not in base])), flush=True)
