"""A copper layer with a user name ("PWR.Cu" for In2.Cu): KiCad's reports use the user name, the router the canonical one."""
import pytest

from copperway.router import board as bmod
from copperway.router.grid import Grid
from copperway.router.route import thermal_spokes
from tests.test_router import _board


def _renamed(tmp_path):
    p = _board(tmp_path)
    p.write_text(p.read_text().replace('(31 "B.Cu" signal)', '(1 "In1.Cu" power "GND.Cu") (2 "In2.Cu" signal "PWR.Cu") (31 "B.Cu" signal)'))
    return p


def test_user_layer_names_map_to_canonical_names(tmp_path):
    b = bmod.load(_renamed(tmp_path))
    assert b.copper == ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
    assert b.copper_layer("PWR.Cu") == "In2.Cu" and b.copper_layer("GND.Cu") == "In1.Cu"
    assert b.copper_layer("F.Cu") == "F.Cu" and b.copper_layer(" In2.Cu") == "In2.Cu"
    with pytest.raises(ValueError, match="Nope.Cu"):
        b.copper_layer("Nope.Cu")


def test_thermal_spokes_accepts_a_user_layer_name(tmp_path):
    p = _renamed(tmp_path)
    b = bmod.load(p)
    err = {"type": "starved_thermal", "description": "Thermal relief connection to zone has too few spokes (layer PWR.Cu)",
           "items": [{"description": "Pad 1 of A1", "pos": {"x": 3.0, "y": 5.0}}]}
    # the pad is on F.Cu only, so no spoke is made, but the layer lookup must not raise
    assert thermal_spokes(p, [err], Grid(b, 0.1, "cpu")) == []


def test_a_kept_via_below_the_board_minimums_is_written_at_the_minimums(tmp_path):
    """sparkfun-hstx-dvi: stitching vias of 0.45 mm in a design whose minimum is 0.5 mm gave 2 KiCad errors each."""
    import json
    import re

    from copperway.router.route import write
    p = _board(tmp_path)
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    via = lambda x, d: f'(via (at {x} 2) (size {d}) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'  # noqa: E731
    p.write_text(p.read_text().rstrip()[:-1] + zone + via(5, 0.45) + via(8, 0.7) + ")")
    p.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {"rules": {
        "min_via_diameter": 0.5, "min_via_annular_width": 0.1, "min_through_hole_diameter": 0.3}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25,
                                       "via_diameter": 0.6, "via_drill": 0.3}]}}))
    b = bmod.load(p)
    assert sorted((v[0], v[2]) for v in b.kept_vias) == [(5.0, 0.5), (8.0, 0.7)]  # raised; a larger one stays
    out = tmp_path / "out.kicad_pcb"
    write(p, out, [], [], b.rules, b.kept_vias)
    assert sorted(float(s) for s in re.findall(r"\(via .*?\(size ([\d.]+)\)", out.read_text())) == [0.5, 0.7]


def test_dangling_kept_vias_are_taken_out_after_the_drc():
    """opentendo-motherboard, twistedfields-driver-module: kept vias that KiCad reports as dangling (one layer only)."""
    from types import SimpleNamespace

    from copperway.router.route import loose_kept_vias
    via = lambda x, y: {"description": "Via [/GND] on F.Cu - B.Cu", "pos": {"x": x, "y": y}}  # noqa: E731
    kept = [(1.0, 1.0, 0.8, 0.4, "A", False), (2.0, 2.0, 0.8, 0.4, "A", True), (3.0, 3.0, 0.8, 0.4, "A", False),
            (4.0, 4.0, 0.8, 0.4, "A", True), (5.0, 5.0, 0.8, 0.4, "A", False)]
    drc = SimpleNamespace(
        errors=[{"type": "via_dangling", "items": [via(1.0, 1.0), via(2.0, 2.0000004)]},
                {"type": "clearance", "items": [via(5.0, 5.0)]}],
        unconnected=[{"items": [via(3.0, 3.0), via(4.0, 4.0)]}])
    # dangling: both (also the one on a pad); open: only the free-standing one; not a pad via, not another error
    assert loose_kept_vias(kept, drc) == kept[:3]
