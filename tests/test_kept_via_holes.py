"""Tracks and vias keep the hole clearance from the design's vias in pads, not only the copper clearance."""
import json

import numpy as np

from pcbroute.router import board as bmod
from pcbroute.router.grid import FREE, Grid


def test_a_small_ring_does_not_let_a_track_into_the_hole_clearance(tmp_path):
    # imu-array-sensor: vias of 0.35 / 0.2 mm in exposed pads, clearance 0.1 mm, hole clearance 0.225 mm: other nets'
    # tracks stood 0.175 mm from the hole on the layers without the pad
    p = tmp_path / "k.kicad_pcb"
    pad = lambda ref, x, net, code, s: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "GND") (net 2 "S") '
                 f'{pad("U1", 5, "GND", 1, 2)} {pad("U2", 15, "GND", 1, 2)} {pad("S1", 10, "S", 2, 0.5)} {pad("S2", 18, "S", 2, 0.5)} '
                 f'(via (at 5 5) (size 0.35) (drill 0.2) (layers "F.Cu" "B.Cu") (net 1)) {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_hole_clearance": 0.225, "min_through_hole_diameter": 0.2, "min_via_diameter": 0.2}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.1, "track_width": 0.1, "via_diameter": 0.35, "via_drill": 0.2}]}}))
    b = bmod.load(p)
    assert [v[5] for v in b.kept_vias] == [True]
    g = Grid(b, 0.02)
    k = g.net_id["S"]
    ii, jj = np.mgrid[0:g.H, 0:g.W]
    d = np.hypot(g.x0 + jj * g.pitch - 5, g.y0 + ii * g.pitch - 5)
    for owner, w in ((g.owner_t, b.rules.track), (g.owner_n, b.rules.neck)):
        o = owner[g.net_cls[k], 1].numpy()  # B.Cu: only the via is there
        assert d[(o == FREE) | (o == k)].min() >= 0.1 + 0.225 + w / 2
        assert ((o == FREE) | (o == k))[(d > 0.1 + 0.225 + w / 2 + 0.05) & (d < 1)].all()  # and no farther than needed
