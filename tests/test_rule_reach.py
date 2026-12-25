"""Rules and drawn text that reached further than they do in KiCad, and closed pads (runs that stopped early)."""
import json

import pytest

from copperway.router import board as bmod
from copperway.router.grid import BLOCKED, Grid
from copperway.router.route import Router


def _pad(ref, x, y, net, code, w=0.45, h=1.3, kind="smd", layers='"B.Cu"', drill=""):
    return (f'(footprint "R" (layer "B.Cu") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" {kind} rect (at 0 0) (size {w} {h}) {drill} (layers {layers}) (net {code} "{net}")))')


def _write(path, body, dru=None):
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 14"), ("20 14", "0 14"), ("0 14", "0 0")])
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                    f'(31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "HV") {body} {edge})')
    path.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    if dru:
        path.with_suffix(".kicad_dru").write_text("(version 1)\n" + dru)
    return bmod.load(path)


RULE = "(rule hv {} (constraint clearance (min 0.6mm)) (condition \"A.NetName == 'HV'\"))"
PINS = [_pad("U1", 5, 5, "A", 1), _pad("U2", 5.65, 5, "HV", 2), _pad("U3", 4.35, 5, "HV", 2),
        _pad("J1", 12, 5, "A", 1), _pad("J2", 16, 5, "HV", 2, 1.6, 1.6, "thru_hole", '"*.Cu"', "(drill 0.8)")]


@pytest.mark.parametrize("layer, open_", [('(layer "In1.Cu") (layer "In2.Cu")', True), ("(layer inner)", True),
                                          ('(layer "B.Cu")', False), ("", False)])
def test_a_rule_for_inner_layers_leaves_smd_pins_open(tmp_path, layer, open_):
    # rootthecause-dcdc: 0.6 mm for -HV_in on In1 and In2 closed the pins beside it on B.Cu (0.65 mm pitch)
    b = _write(tmp_path / "b.kicad_pcb", " ".join(PINS), RULE.format(layer))
    g = Grid(b, 0.05)
    i, j = g.cell(5, 5.4)
    assert (g.owner_n[g.net_cls[g.net_id["A"]], 3, i, j] == g.net_id["A"]) == open_
    i, j = g.cell(16 - 0.8 - 0.5, 5)  # 0.5 mm from the through-hole pad of HV: closed to A on the inner layers
    assert g.owner_n[g.net_cls[g.net_id["A"]], 1, i, j] == g.net_id["HV"]


def test_a_later_rule_for_all_layers_counts_for_smd_pads_too(tmp_path):
    b = _write(tmp_path / "b.kicad_pcb", " ".join(PINS), RULE.format("(layer inner)")
               + RULE.format("").replace("A.NetName", "B.NetName").replace("0.6", "0.3"))
    assert b.rules.clr_smd("HV") == 0.3 and b.rules.clr("HV") == 0.6


def test_copper_text_that_ends_before_a_pad_does_not_close_it(tmp_path):
    # antmicro-poe-usbc-pd: the wide estimate of a text's length ran over both pads of a resistor
    text = ('(gr_text "ABCDEFGHIJ" (at 2 5 0) (layer "B.Cu") (effects (font (size 1 1) (thickness 0.15)) '
            '(justify left)))')
    b = _write(tmp_path / "t.kicad_pcb", f'{_pad("R1", 13, 5, "A", 1, 0.6, 0.6)} {_pad("R2", 13, 11, "A", 1)} {text}')
    (_, poly, _, _), = b.copper_shapes
    assert max(x for x, _ in poly) == pytest.approx(12)  # not 13.5
    r = Router(b, 0.1, "cpu")
    assert r.run(20, 60)["unrouted"] == 0
    i, j = r.g.cell(6, 5)
    assert r.g.owner_t[0, 3, i, j] == BLOCKED  # the text itself is still an obstacle
    far = _write(tmp_path / "u.kicad_pcb", f'{_pad("R1", 17, 5, "A", 1)} {_pad("R2", 17, 11, "A", 1)} {text}')
    assert max(x for x, _ in far.copper_shapes[0][1]) == pytest.approx(13.5)  # nothing there: the wide estimate stays
