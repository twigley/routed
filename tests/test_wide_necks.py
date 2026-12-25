"""A net with a required width (a current of the rules file, a net class) is only as narrow beside a pad as the board needs."""
import json
import math

import numpy as np

from copperway.router import board as bmod
from copperway.router.route import Router
from copperway.verify import si_rules
from copperway.verify.si_rules import Track

WIDE = 2.0


def _board(path, pads):
    code = {"VM": 1, "S": 2}
    pad = lambda i, x, y, w, h, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "P{i}") '  # noqa: E731
                                      f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu") (net {code[net]} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))' for a, b in
                    [("0 0", "24 0"), ("24 0", "24 12"), ("24 12", "0 12"), ("0 12", "0 0")])
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "VM") (net 2 "S") '
                    + " ".join(pad(i, *p) for i, p in enumerate(pads)) + f" {edge})")
    cls = lambda n, w: {"name": n, "clearance": 0.2, "track_width": w, "via_diameter": 0.6, "via_drill": 0.3}  # noqa: E731
    path.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [cls("Default", 0.25), cls("Power", WIDE)], "netclass_patterns": [{"pattern": "VM", "netclass": "Power"}]}}))
    return bmod.load(path)


def test_a_neck_is_as_wide_as_its_neighbours_allow(tmp_path):
    # motor_driver: the pin of a driver between two others. The neck had the normal 0.25 mm all the way (13.8 mm of it)
    b = _board(tmp_path / "b.kicad_pcb", [(5, 6, 2, 0.5, "VM"), (5, 4.6, 2, 0.5, "S"), (5, 7.4, 2, 0.5, "S"), (18, 6, 3, 3, "VM")])
    r = Router(b, 0.1, "cpu")
    assert r.run(30, 60)["unrouted"] == 0 and not any(len(c) for c in r.all_conflicts())
    segs, _ = r.items()
    vm = [s for s in segs if s[5] == "VM"]
    thin = sum(math.dist(s[:2], s[2:4]) for s in vm if s[6] < 1.0)
    assert max(s[6] for s in vm) == WIDE and thin < 0.6  # between the pins there is room for 1.9 mm
    for x1, y1, x2, y2, lay, net, w in vm:  # and still clear of the pins of S
        for t in np.linspace(0, 1, 20):
            x, y = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
            for py in (4.6, 7.4):
                assert math.hypot(max(abs(x - 5) - 1, 0), max(abs(y - py) - 0.25, 0)) - w / 2 >= 0.2 - 1e-6


def test_the_neck_leaves_room_for_the_tracks_of_other_nets(tmp_path):
    b = _board(tmp_path / "b.kicad_pcb", [(5, 6, 2, 0.5, "VM"), (18, 6, 3, 3, "VM"), (6.8, 1, 0.5, 0.5, "S"), (6.8, 11, 0.5, 0.5, "S")])
    r = Router(b, 0.1, "cpu")
    assert r.run(30, 60)["unrouted"] == 0
    segs, vias = r.items()

    def points(net):  # (x, y, half width, layer) along the tracks, and the vias on both layers
        for x1, y1, x2, y2, lay, n, w in segs:
            if n == net:
                yield from ((x1 + t * (x2 - x1), y1 + t * (y2 - y1), w / 2, lay) for t in np.linspace(0, 1, int(math.dist((x1, y1), (x2, y2)) / 0.03) + 2))
        for x, y, n in vias:
            if n == net:
                yield from ((x, y, 0.3, lay) for lay in ("F.Cu", "B.Cu"))
    P, Q = np.array([(*p[:3], p[3] == "F.Cu") for p in points("VM")]), np.array([(*p[:3], p[3] == "F.Cu") for p in points("S")])
    gap = np.hypot(P[:, None, 0] - Q[None, :, 0], P[:, None, 1] - Q[None, :, 1]) - P[:, None, 2] - Q[None, :, 2]
    assert gap[P[:, None, 3] == Q[None, :, 3]].min() >= 0.2 - 1e-6


def test_widths_of_the_rules_file():
    pads = [bmod.Pad(ref="U1", num="5", net="VM", x=0.0, y=0.0, w=1.0, h=0.5, angle=0.0, rr=0.0, layers=("F.Cu",))]
    t = [Track(0, 0, 2, 0, 0.5, 0, "VM"), Track(2, 0, 9, 0, 2.0, 0, "VM")]
    got = si_rules.check_widths(t, {"VM": {"width_mm": 2.0}}, pads)
    assert got["ok"] and got["nets"] == [{"net": "VM", "width_mm": 2.0, "narrower_mm": 2.0, "narrowest_mm": 0.5, "away_from_pads_mm": 0.0, "ok": True}]
    t.append(Track(9, 0, 14, 0, 0.25, 0, "VM"))
    got = si_rules.check_widths(t, {"VM": {"width_mm": 2.0}}, pads)
    assert not got["ok"] and si_rules.unmet({"widths": got}) == [
        "VM: 5 mm of track away from its pads is narrower than the 2 mm that the rule asks for (down to 0.25 mm)"]
