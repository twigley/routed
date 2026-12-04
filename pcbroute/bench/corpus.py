"""Public KiCad designs (a corpus folder with manifest.json, see GAPS "Broad corpus") as benchmark cases.

    python -m pcbroute.bench.corpus <corpus dir> <out dir> slug [slug ...] [--budget 10m] [--workers 7]
    python -m pcbroute.bench.suite <out dir>/corpus.yaml <results dir>

Per board, two cases (router tests first in the yaml):
  <slug>_route  the designer's board, tracks and vias ripped, re-routed on the designer's placement
  <slug>_place  the schematic placed into a frame, then routed. The frame keeps the outline, keep-out areas,
                inner-layer planes and the mechanical parts (connectors, mounting holes, switches), pinned where
                the designer put them; everything else is placed by pcbroute.
Both use the designer's own rules (-c none: no inferred constraints, no fab floors). The corpus is only read.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import yaml

from ..io import sexpr
from ..place import function

# shortcut: "mechanical" = connector / hole / switch by reference or footprint; LEDs, displays, antennas and
# heatsinks the designer placed for the enclosure are not pinned, add them per board if a test needs it
PIN_PREFIX = {"J", "P", "CN", "CON", "USB", "XS", "XP", "SW", "H", "MH", "BT"}
DROP = {"segment", "arc", "via", "group", "generated"}  # copper of the old placement, and groups / tuning patterns over it


def _ref(fp) -> str:  # KiCad 7+ property, or KiCad 6 fp_text reference
    return next((sexpr.unquote(p[2]) for p in fp.children("property") if sexpr.unquote(p[1]) == "Reference"),
                next((sexpr.unquote(t[2]) for t in fp.children("fp_text") if t[1] == "reference"), ""))


def pinned(fp) -> bool:
    ref = _ref(fp)
    return (function._prefix(ref) in PIN_PREFIX
            or function.classify(ref, sexpr.unquote(fp[1]), len(fp.children("pad"))) in ("connector", "mount"))


def _outer_copper_zone(z) -> bool:
    if z.child("keepout") is not None:
        return False
    lay = z.child("layer") or z.child("layers")
    names = [sexpr.unquote(x) for x in lay[1:]] if lay is not None else []
    return any(not re.fullmatch(r"In\d+\.Cu", n) for n in names)  # F.Cu / B.Cu / *.Cu: drawn around the old parts


def make_frame(board: Path, dst: Path) -> dict:
    """Write the frame; returns pinned refs and whether the designer used the bottom for placed parts."""
    text = Path(board).read_text(encoding="utf-8")
    keep, pins, bottom = [], [], False
    last = 0
    for head, a, b in sexpr.top_level_spans(text):
        drop = head in DROP
        if head == "footprint":
            fp = sexpr.parse(text[a:b])
            if pinned(fp):
                pins.append(_ref(fp))
            else:
                drop = True
                bottom |= sexpr.unquote(fp.child("layer")[1]) == "B.Cu"
        elif head == "zone":
            drop = _outer_copper_zone(sexpr.parse(text[a:b]))
        keep.append(text[last:a])
        if not drop:
            keep.append(text[a:b])
        last = b
    keep.append(text[last:])
    Path(dst).write_text("".join(keep), encoding="utf-8")
    return {"pinned": pins, "both_sides": bottom}


def build(corpus: Path, out: Path, slugs: list[str], budget: str = "10m", workers: int = 7) -> Path:
    man = {e["slug"]: e for e in json.loads((corpus / "manifest.json").read_text())}
    out.mkdir(parents=True, exist_ok=True)
    route, place, info = [], [], {}
    common = ["-c", "none", "--workers", str(workers)]
    for s in slugs:
        board = (corpus / s / man[s]["local_pcb"]).resolve()
        sch = board.with_suffix(".kicad_sch")
        frame = out / f"{s}_frame.kicad_pcb"
        info[s] = make_frame(board, frame)
        route.append({"name": f"{s}_route", "input": str(board), "args": ["--rip-existing", *common], "budget": budget})
        if sch.exists():
            place.append({"name": f"{s}_place", "input": str(sch), "budget": budget,
                          "args": ["--frame", str(frame.resolve()), *(["--both-sides"] if info[s]["both_sides"] else []),
                                   *common]})
    cfg = out / "corpus.yaml"
    cfg.write_text(yaml.safe_dump({"seeds": [0], "cases": route + place}, sort_keys=False))
    (out / "frames.json").write_text(json.dumps(info, indent=1))
    return cfg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("corpus", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("slugs", nargs="+")
    ap.add_argument("--budget", default="10m")
    ap.add_argument("--workers", type=int, default=7)
    a = ap.parse_args(argv)
    print(build(a.corpus, a.out, a.slugs, a.budget, a.workers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
