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
from ..place import function, placer

# shortcut: "mechanical" = connector / hole / switch / panel control by reference or footprint, or a courtyard
# reaching past the outline; LEDs, displays, antennas and heatsinks the designer placed for the enclosure are not
# pinned, add them per board if a test needs it
PIN_PREFIX = {"J", "P", "CN", "CON", "USB", "XS", "XP", "SW", "KEY", "H", "MH", "BT", "RV", "POT", "VR", "ENC"}
DROP = {"segment", "arc", "via", "group", "generated"}  # copper of the old placement, and groups / tuning patterns over it


def _ref(fp) -> str:  # KiCad 7+ property, or KiCad 6 fp_text reference
    return next((sexpr.unquote(p[2]) for p in fp.children("property") if sexpr.unquote(p[1]) == "Reference"),
                next((sexpr.unquote(t[2]) for t in fp.children("fp_text") if t[1] == "reference"), ""))


def pinned(fp, box=None) -> bool:
    ref = _ref(fp)
    return (function._prefix(ref) in PIN_PREFIX
            or function.classify(ref, sexpr.unquote(fp[1]), len(fp.children("pad"))) in ("connector", "mount")
            or box is not None and _overhangs(fp, box))


def _overhangs(fp, box) -> bool:
    """Courtyard past the outline box: mounted through a panel or over the edge (faderbuddy's 60 mm fader)."""
    return any(px < box[0] - 0.01 or py < box[1] - 0.01 or px > box[2] + 0.01 or py > box[3] + 0.01
               for px, py in _courtyard(fp))


def _courtyard(fp) -> list[tuple[float, float]]:
    """Courtyard drawing points on the board (a board file stores bottom footprints already mirrored)."""
    at = fp.child("at")
    x, y = float(at[1]), float(at[2])
    rot = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
    out = []
    for g in fp.children():
        lay = g.child("layer") if g.head in ("fp_line", "fp_rect", "fp_poly") else None
        if lay is None or not sexpr.unquote(lay[1]).endswith("CrtYd"):
            continue
        pts = [(float(c[1]), float(c[2])) for c in g.children() if c.head in ("start", "end")]
        pts += [(float(p[1]), float(p[2])) for c in g.children("pts") for p in c.children("xy")]
        out += [(px + x, py + y) for px, py in (placer.local_to_board(lx, ly, rot, False) for lx, ly in pts)]
    return out


def _outer_copper_zone(z) -> bool:
    if z.child("keepout") is not None:
        return False
    lay = z.child("layer") or z.child("layers")
    names = [sexpr.unquote(x) for x in lay[1:]] if lay is not None else []
    return any(not re.fullmatch(r"In\d+\.Cu", n) for n in names)  # F.Cu / B.Cu / *.Cu: drawn around the old parts


def make_frame(board: Path, dst: Path) -> dict:
    """Write the frame; returns pinned refs and whether the designer used the bottom for placed parts."""
    text = Path(board).read_text(encoding="utf-8")
    from ..place.run import edge_loops
    pts = [p for lp in edge_loops(sexpr.parse(text)) for p in lp]
    box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None
    spans = list(sexpr.top_level_spans(text))
    pins, bottom, gone, held = [], False, [], set()
    for head, a, b in spans:
        if head == "footprint":
            fp = sexpr.parse(text[a:b])
            if pinned(fp, box):
                pins.append(_ref(fp))
                held.add(a)
            else:
                bottom |= sexpr.unquote(fp.child("layer")[1]) == "B.Cu"
                if c := _courtyard(fp):
                    gone.append((min(p[0] for p in c), min(p[1] for p in c), max(p[0] for p in c), max(p[1] for p in c)))
    keep, last = [], 0
    for head, a, b in spans:
        drop = head in DROP
        if head == "footprint":
            drop = a not in held
        elif head == "zone":
            drop = _outer_copper_zone(sexpr.parse(text[a:b]))
        elif head == "gr_text":  # the designer's label for a part we re-place (tanen's XIAO pin names)
            at = sexpr.parse(text[a:b]).child("at")
            drop = at is not None and any(g[0] <= float(at[1]) <= g[2] and g[1] <= float(at[2]) <= g[3] for g in gone)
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
