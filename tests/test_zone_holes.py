"""A zone with a hole: KiCad writes the hole as a second (polygon ...) item after the outline."""
from matplotlib.path import Path as MplPath
import pytest

from copperway.router import board as bmod
from copperway.router.grid import BLOCKED, _poly_area
from copperway.router.route import Router

RING = ("(polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))) "
        "(polygon (pts (xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9)))")


def _board(path, zone):
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    pad = lambda ref, x: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                          '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A")))')
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                    f'{pad("P1", 5)} {pad("P2", 15)} {zone} {edge})')
    return bmod.load(path)


def test_a_keepout_ring_leaves_the_middle_of_the_board_free(tmp_path):
    # glasgow-revc3: a keep-out along the board edge was read without its hole, and closed both outer layers
    b = _board(tmp_path / "k.kicad_pcb", '(zone (net 0) (net_name "") (layers "F&B.Cu") (keepout (tracks not_allowed) '
                                         f'(vias not_allowed) (pads allowed) (copperpour allowed)) {RING})')
    r = Router(b, 0.1, "cpu")
    i, j = r.g.cell(0.7, 5)
    assert (r.g.owner_t[0, :, i, j] == BLOCKED).all()  # in the ring
    assert r.run(20, 60)["unrouted"] == 0


@pytest.mark.parametrize("ring", [RING, RING.replace("(xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9)", "(xy 1 9) (xy 19 9) (xy 19 1) (xy 1 1)")])
def test_a_pour_with_a_hole_has_no_copper_in_it(tmp_path, ring):  # whichever way round KiCad wrote the hole
    b = _board(tmp_path / "p.kicad_pcb", f'(zone (net 1) (net_name "A") (layer "F.Cu") {ring})')
    (_, _, poly, _), = b.zones
    assert MplPath(poly).contains_points([(0.5, 5), (10, 5), (10, 9.5)]).tolist() == [True, False, True]
    assert _poly_area(poly) == pytest.approx(200 - 144)


def test_the_plane_score_and_the_bus_rule_leave_the_hole_out(tmp_path):
    from copperway.router import necks
    from copperway.router.route import plane_fill
    path = tmp_path / "n.kicad_pcb"
    _board(path, f'(zone (net 1) (net_name "A") (layer "F.Cu") {RING})')
    _, outlines, _ = necks.zone_fills(path, "A")
    assert _poly_area(outlines["F.Cu"][0]) == pytest.approx(200 - 144)
    assert isinstance(plane_fill(path), dict)
