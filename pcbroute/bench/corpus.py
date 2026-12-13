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
from ..place import footprints, function, placer

# shortcut: "mechanical" = connector / hole / switch / panel control / display by reference or footprint, or a
# courtyard reaching past the outline; LEDs, antennas and heatsinks placed for the enclosure are not pinned, add
# them per board if a test needs it
PIN_PREFIX = {"J", "P", "CN", "CON", "USB", "XS", "XP", "SW", "KEY", "H", "MH", "BT", "RV", "POT", "VR", "ENC",
              "LCD", "DISP", "OLED"}
DROP = {"segment", "arc", "via", "group", "generated"}  # copper of the old placement, and groups / tuning patterns over it


def _ref(fp) -> str:  # KiCad 7+ property, or KiCad 6 fp_text reference
    return next((sexpr.unquote(p[2]) for p in fp.children("property") if sexpr.unquote(p[1]) == "Reference"),
                next((sexpr.unquote(t[2]) for t in fp.children("fp_text") if t[1] == "reference"), ""))


# Mechanical areas a designer kept clear of parts without drawing a keep-out (docs/history/M9_REPORT.md, ground rules): a user
# would draw a rule area there. slug -> [(x0, y0, x1, y1)] in board mm.
KEEPOUTS = {"am32-esc-development-board": [(132.5, 40.0, 167.5, 75.0)]}  # motor mount, its slots and the wire cut-out


def pinned(fp, box=None) -> bool:
    ref = _ref(fp)
    fpid = sexpr.unquote(fp[1])
    return (function._prefix(ref) in PIN_PREFIX
            or not fp.children("pad")  # logos and other graphics: placed by the designer, never by us
            or "led" in fpid.split(":")[0].lower() or fpid.split(":")[-1].upper().startswith("LED")  # indicators
            or function.classify(ref, sexpr.unquote(fp[1]), len(fp.children("pad"))) in ("connector", "mount")
            or "mech" in sexpr.unquote(fp[1]).split(":")[-1].lower()  # a card / bracket outline (cm4's M.2 2280)
            or _cuts_board(fp)
            or box is not None and _overhangs(fp, box))


def _cuts_board(fp) -> bool:
    """Draws on Edge.Cuts: its spot is part of the board's shape (mushak's motors, pmw3360's lens aperture, keyboard
    LEDs shining through a slot); moved, it cuts the outline somewhere else."""
    return any(str(g[0]).startswith("fp_") and "Edge.Cuts" in str(g.child("layer")) for g in fp.children()
               if hasattr(g, "child") and g.child("layer") is not None)


def _overhangs(fp, box) -> bool:
    """Courtyard past the outline box: mounted through a panel or over the edge (faderbuddy's 60 mm fader)."""
    m = 0.3  # (box margins let edge test pads and LEDs poke out by up to 0.2 mm; ukmarsbot's motors stick out 0.32)
    return any(px < box[0] - m or py < box[1] - m or px > box[2] + m or py > box[3] + m for px, py in _courtyard(fp))


def _courtyard(fp) -> list[tuple[float, float]]:
    """Corners of the part's keep-clear box on the board, as the placer sees it (courtyard, else fab + pads; a
    board file stores bottom footprints already mirrored)."""
    at = fp.child("at")
    x, y = float(at[1]), float(at[2])
    rot = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
    x0, y0, x1, y1 = footprints.info("", fp).box
    return [(px + x, py + y) for px, py in (placer.local_to_board(lx, ly, rot, False)
                                            for lx, ly in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))]


def _outer_copper_zone(z) -> bool:
    if z.child("keepout") is not None:
        return False
    lay = z.child("layer") or z.child("layers")
    names = [sexpr.unquote(x) for x in lay[1:]] if lay is not None else []
    return any(not re.fullmatch(r"In\d+\.Cu", n) for n in names)  # F.Cu / B.Cu / *.Cu: drawn around the old parts


def is_ic(ref: str) -> bool:
    """U<n> / IC<n>: what a user places themselves along with the connectors (docs/history/M9_REPORT.md, ground rules)."""
    return bool(re.fullmatch(r"(U|IC)\d+\w*", ref))


def make_frame(board: Path, dst: Path, ics: bool = False, replay: bool = False) -> dict:
    """Write the frame; returns pinned refs and whether the designer used the bottom for placed parts. With `ics`,
    the ICs are kept too (standing in for a user who placed them)."""
    text = Path(board).read_text(encoding="utf-8")
    from ..place.run import edge_loops
    pts = [p for lp in edge_loops(sexpr.parse(text)) for p in lp]
    box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None
    spans = list(sexpr.top_level_spans(text))
    pins, bottom, gone, held = [], False, [], set()
    for head, a, b in spans:
        if head == "footprint":
            fp = sexpr.parse(text[a:b])
            if replay or pinned(fp, box) or ics and is_ic(_ref(fp)):
                pins.append(_ref(fp))
                held.add(a)
            else:  # (pad-less graphics are pinned above, so a bottom logo no longer opens the bottom side)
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
    out = "".join(keep)
    parts = Path(board).resolve().parts
    slug = parts[parts.index("corpus") + 1] if "corpus" in parts[:-1] else None
    for x0, y0, x1, y1 in KEEPOUTS.get(slug, []):
        out = out[:out.rstrip().rfind(")")] + (
            f'(zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (name "ground-rules keep-out") (hatch edge 0.5) '
            f'(keepout (tracks allowed) (vias allowed) (pads allowed) (copperpour allowed) (footprints not_allowed)) '
            f'(polygon (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1}))))\n)\n')
    Path(dst).write_text(out, encoding="utf-8")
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
