"""Pin the output of the stages after the router search: stitching vias, quality score and fab check.

These stages were slow on big boards. The tests run them on a generated board (a fixed random seed) and compare each
result with the value the code gave before the speed-up, so a faster version must give the same answer.
"""
import hashlib
import json
import random

import numpy as np
import pytest

from copperway.router import board as bmod
from copperway.router import quality
from copperway.router.route import Router, stitching_that_fits
from copperway.verify import fab

W, H = 40.0, 30.0
NETS = ["GND", "A", "B", "C", "USB_P", "USB_N", "VCC"]
LAYERS = ["F.Cu", "B.Cu"]


def _rng_copper(seed=7, n_tracks=420, n_vias=70):
    """Random tracks and vias, rounded to 0.001 mm: [(x1, y1, x2, y2, layer, net, width)], [(x, y, net)]."""
    r = random.Random(seed)
    segs, vias = [], []
    for _ in range(n_tracks):
        x, y = r.uniform(0.3, W - 0.3), r.uniform(0.3, H - 0.3)
        horizontal = r.random() < 0.5
        d = r.uniform(0.5, 6) * r.choice([-1, 1])
        x2, y2 = (x + d, y) if horizontal else (x, y + d)
        if r.random() < 0.2:  # some diagonals
            x2, y2 = x + d, y + d * r.choice([-1, 1])
        x2, y2 = min(max(x2, 0.25), W - 0.25), min(max(y2, 0.25), H - 0.25)
        segs.append((round(x, 3), round(y, 3), round(x2, 3), round(y2, 3), r.choice(LAYERS), r.choice(NETS),
                     r.choice([0.15, 0.2, 0.25, 0.4])))
    for _ in range(n_vias):
        vias.append((round(r.uniform(0.3, W - 0.3), 3), round(r.uniform(0.3, H - 0.3), 3), r.choice(NETS)))
    return segs, vias


def _poly(x0, y0, x1, y1):
    return f"(xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1})"


def _board_text(code, routed=None):
    """A 2-layer board with pads, a GND pour on both layers (filled), and stitching vias in it. routed: (segs, vias)
    to add as copper."""
    pad = lambda ref, x, y, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                  f'(pad "1" smd rect (at 0 0) (size 0.8 0.8) (layers "F.Cu") '
                                  f'(net {NETS.index(net) + 1} "{net}")))')
    pads = "".join(pad(f"R{i}", 3 + 4.5 * (i % 8), 3 + 8 * (i // 8), n) for i, n in enumerate(NETS * 3))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", f"{W} 0"), (f"{W} 0", f"{W} {H}"), (f"{W} {H}", f"0 {H}"), (f"0 {H}", "0 0")])
    zones = ""
    for lay in LAYERS:
        zones += (f'(zone (net 1) (net_name "GND") (layer "{lay}") (polygon (pts {_poly(0, 0, W, H)})) '
                  f'(filled_polygon (layer "{lay}") (pts {_poly(1, 1, 19, 14)})) '
                  f'(filled_polygon (layer "{lay}") (pts {_poly(21, 16, 39, 29)})) '
                  f'(filled_polygon (layer "{lay}") (pts (xy 2 17) (xy 12 15) (xy 18 28) (xy 4 29))))')
    cu = ""
    if routed:
        segs, vias = routed
        cu = "".join(f'(segment (start {a} {b}) (end {c} {d}) (width {w}) (layer "{l}") (net {NETS.index(n) + 1}))'
                     for a, b, c, d, l, n, w in segs)
        cu += "".join(f'(via (at {x} {y}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net {NETS.index(n) + 1}))'
                      for x, y, n in vias)
    stitch = "".join(f'(via (at {x} {y}) (size 0.5) (drill 0.25) (layers "F.Cu" "B.Cu") (net 1))'
                     for x, y, _ in _rng_copper(code, 0, 90)[1])
    nets = "".join(f'(net {i + 1} "{n}")' for i, n in enumerate(NETS))
    return (f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") {nets} '
            f'{pads} {edge} {zones} {stitch} {cu})')


def _write(tmp_path, name, text):
    p = tmp_path / f"{name}.kicad_pcb"
    p.write_text(text)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{
        "name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


@pytest.fixture(scope="module")
def routed(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("pins")
    src = _write(tmp, "src", _board_text(11))
    segs, vias = _rng_copper()
    dst = _write(tmp, "dst", _board_text(11, (segs, vias)))
    return src, dst, segs, vias


def test_stitching_vias_without_a_grid_are_pinned(routed):
    src, _, segs, vias = routed
    b = bmod.load(src)
    out = stitching_that_fits(b.kept_vias, segs, vias, b.rules)
    assert len(b.kept_vias) == 86
    assert (len(out), _digest(out)) == EXPECTED["stitch_nogrid"]


def test_stitching_vias_that_move_are_pinned(routed):
    src, _, segs, vias = routed
    b = bmod.load(src)
    out = stitching_that_fits(b.kept_vias, segs, vias, b.rules, Router(b, 0.1, "cpu").g)
    moved = [v for v in out if len(v) > 6]
    assert moved, "the board must make some vias move"
    assert (len(out), len(moved), _digest(out)) == EXPECTED["stitch_grid"]


def test_score_is_pinned(routed):
    _, dst, _, _ = routed
    s = quality.score(dst)
    assert _digest(s) == EXPECTED["score"], s


def test_fab_findings_are_pinned(routed):
    src, dst, _, _ = routed
    v = fab.check(dst, "jlcpcb", src)
    assert (len(v), _digest(v)) == EXPECTED["fab"], [(x["rule"], x["source"], x["count"], x["mm"]) for x in v]


# Values from the code before the speed-up (the stage functions in route.py, quality.py and fab.py).
EXPECTED = {"stitch_nogrid": (21, "6926d866a98264fc"), "stitch_grid": (77, 56, "aa0204feb18c7590"),
            "score": "4d9e250856503d4b", "fab": (12, "0b99938dbdda0b71")}
