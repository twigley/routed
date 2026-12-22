"""Where the capacitors sit, and which spots of the designer the placer accepts.

    python docs/design/trials/routability/spots.py STAGE SLUG [PLACED.kicad_pcb ...]

STAGE is a folder from `python -m pcbroute.bench.paired`. For the designer's board and each PLACED board, the script
prints the distance from each decoupling capacitor to the nearest IC pin of its supply net, and from each such pin to
its nearest capacitor. Then it counts the free parts whose spot on the designer's board is too near the board edge or
a cut-out, for several margins round the courtyard.

This is a research script of docs/design/PLACEMENT_ROUTABILITY.md.
"""
from __future__ import annotations

import math
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import yaml


class _Stop(Exception):
    pass


def placer_input(stage: Path, slug: str) -> dict:
    """The arguments that place_schematic gives to placer.place() for the `fixed` arm of a staged board."""
    from pcbroute.place import placer, run
    case = next(c for c in yaml.safe_load((stage / "paired.yaml").read_text())["cases"] if c["name"] == slug)
    args, got, real = case["args"], {}, placer.place

    def catch(items, nl, roles, outline, both_sides, **kw):
        got.update(items=items, nl=nl, roles=roles, outline=outline, both=both_sides, kw=kw)
        raise _Stop

    placer.place = catch
    try:
        with tempfile.TemporaryDirectory() as tmp:
            run.place_schematic(Path(case["input"]), Path(tmp), frame=stage / f"{slug}_fixed.kicad_pcb",
                                both_sides="--both-sides" in args,
                                fp_board=Path(args[args.index("--fp-board") + 1]), fab="jlcpcb")
    except _Stop:
        pass
    finally:
        placer.place = real
    return got


def set_poses(items, path: Path) -> list:
    """Move the items to their poses on a board, and return those that the board has. The reference is a property
    in new files and an fp_text in older ones."""
    from pcbroute.io import sexpr
    poses = {}
    for f in sexpr.parse(path.read_text(encoding="utf-8")).children("footprint"):
        ref = next((sexpr.unquote(p[2]) for p in f.children("property") if sexpr.unquote(p[1]) == "Reference"), None) \
            or next((sexpr.unquote(t[2]) for t in f.children("fp_text") if t[1] == "reference"), "")
        at = f.child("at")
        rot = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
        poses[ref] = (float(at[1]), float(at[2]), rot, sexpr.unquote(f.child("layer")[1]) == "B.Cu")
    found = [it for it in items if it.ref in poses]
    for it in found:
        it.x, it.y, it.rot, it.bottom = poses[it.ref]
    return found


def capacitor_distances(pr) -> tuple[list[float], list[float]]:
    to_pin, to_cap = [], {}
    for ref, (pin, net, _) in pr.roles.caps.items():
        if ref not in pr.idx:
            continue
        here = pr.pin_xy(pr.idx[ref], pin)
        d = {(net, r, p): math.dist(here, pr.pin_xy(pr.idx[r], p)) for r, p in pr.nl.nets[net]
             if r in pr.idx and pr.roles.kind[r] == "ic"}
        if d:
            to_pin.append(min(d.values()))
            for key, v in d.items():
                to_cap[key] = min(v, to_cap.get(key, math.inf))
    return to_pin, list(to_cap.values())


def main(stage: Path, slug: str, placed: list[Path]) -> None:
    warnings.filterwarnings("ignore")
    from pcbroute.place import placer
    got = placer_input(stage, slug)
    items, shape = got["items"], got["kw"].get("shape")
    pr = placer.Problem(items, got["nl"], got["roles"], got["outline"], got["both"], shape)
    replay = stage / f"{slug}_replay.kicad_pcb"
    for path in [*placed, replay]:  # the designer's board last: its poses stay for the second part
        found = set_poses(items, path)
        a, b = capacitor_distances(pr)
        if a:
            print(f"{slug} {'designer' if path == replay else path}: {len(a)} capacitors, to the nearest pin: median "
                  f"{np.median(a):.2f} mean {np.mean(a):.2f} mm. {len(b)} pins, to the nearest capacitor: median "
                  f"{np.median(b):.2f} mean {np.mean(b):.2f} mm")
    if shape:
        free = [it for it in found if not it.fixed]
        for margin in (0.5, 0.25, 0.1, 0.0):
            near = [it.ref for it in free if not pr._in_shape(placer._box(it, it.x, it.y), margin)]
            print(f"{slug} courtyard margin {margin} mm: "
                  f"{len(near)} of {len(free)} spots of the designer refused {near}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], [Path(p) for p in sys.argv[3:]])
