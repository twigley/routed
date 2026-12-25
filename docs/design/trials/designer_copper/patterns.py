"""How many boards have the pattern of each bug? One JSON line for each board. Boards of the held-out list are not opened.

    python docs/design/trials/designer_copper/patterns.py CORPUS
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "escape"))
from static import load  # noqa: E402

from copperway.io import sexpr  # noqa: E402
from copperway.router import board as bmod  # noqa: E402
from copperway.router.grid import exposed_pads, pad_dist  # noqa: E402

HELD = set((Path(__file__).resolve().parents[2] / "corpus_sets/new_heldout.txt").read_text(encoding="utf-8").split())

for folder in sorted(p for p in Path(sys.argv[1]).iterdir() if p.is_dir()
                     and not any(p.name == h or p.name.startswith(h + "-") for h in HELD)):  # (a folder can have a longer name)
    for path in sorted(folder.glob("*.kicad_pcb"))[:1]:
        try:
            dru = path.with_suffix(".kicad_dru")
            conditions = re.findall(r'\(condition\s+"([^"]*)"', dru.read_text(encoding="utf-8-sig")) if dru.exists() else []
            b = load(path)
            root = sexpr.parse(path.read_text(encoding="utf-8"))
            planes = bmod.planes(b)
            hot = exposed_pads(b.pads)
            alone = {id(p): p for v in b.kept_vias if v[5] and v[4] not in planes for p in b.pads
                     if p.net == v[4] and not p.drill and id(p) not in hot and pad_dist(p, np.array([v[0]]), np.array([v[1]]))[0] <= 0 and p.net in b.nets}
            rings = ties = 0
            for fp in root.children("footprint"):
                ties += fp.child("net_tie_pad_groups") is not None and bool(fp.children("pad"))
                for p in fp.children("pad"):
                    for g in (p.child("primitives").children() if p.child("primitives") is not None else []):
                        fill = g.child("fill")
                        rings += g.head == "gr_circle" and fill is not None and sexpr.unquote(fill[1]) in ("no", "none")
            lost = 0
            for side, poly, sw, nets in b.mask_openings:
                if nets or len(poly) < 3:
                    continue
                lay, shape = b.copper[0 if side == "F" else -1], bmod.MplPath(poly)
                for p in b.pads:
                    if p.prims and p.net and lay in p.layers and abs(p.x - poly[0][0]) + abs(p.y - poly[0][1]) < p.w + p.h + 1:
                        X, Y = (v.ravel() for v in np.meshgrid(p.x + np.linspace(-.5, .5, 41) * (p.w + p.h), p.y + np.linspace(-.5, .5, 41) * (p.w + p.h)))
                        on = pad_dist(p, X, Y) <= 0
                        if shape.contains_points(np.stack([X[on], Y[on]], 1)).any():
                            lost += 1
                            break
            print(json.dumps(dict(board=folder.name, clearance_isPlated=sum("isPlated" in c for c in conditions), courtyard=sum("ourtyard" in c for c in conditions),
                                  net_equal=sum(bool(re.search(r"\b[AB]\.Net\s*[!=]=\s*'", c)) for c in conditions),
                                  pads_with_a_kept_via=len(alone), rings=rings, net_ties=ties, openings_without_pad=lost)), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps(dict(board=folder.name, error=f"{type(e).__name__}: {e}"[:120])), flush=True)
