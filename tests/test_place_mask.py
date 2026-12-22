"""Parts keep clear of solder mask openings only where KiCad reports a mask bridge (copper of two nets at one opening).

The table of cases was measured with kicad-cli 10 (docs/design/PLACEMENT_ROUTABILITY.md, "Solder mask openings").
"""
import pytest

from pcbroute.io import sexpr
from pcbroute.place import footprints, mask, placer, run
from pcbroute.place.function import Roles
from pcbroute.place.netlist import Netlist, Part

LINE = '(gr_line (start 5 10) (end 30 10) (stroke (width 0.2) (type solid)) (layer "F.Mask"))'
POUR = '(zone (net "GND") (layer "F.Cu") (polygon (pts (xy 0 0) (xy 40 0) (xy 40 20) (xy 0 20))))'


def _root(body, exp=0.0, web=0.0):
    return sexpr.parse('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) '
                       f'(setup (pad_to_mask_clearance {exp}) (solder_mask_min_width {web})) {body})')


def _fp(pads=1, extra=""):
    body = " ".join(f'(pad "{k + 1}" smd rect (at {3 * k} 0) (size 1 1) (layers "F.Cu" "F.Mask"))' for k in range(pads))
    return footprints.info("t:t", sexpr.parse(f'(footprint "t" (layer "F.Cu") {body} {extra})'))


def _free(body, nets, at=(10, 10), other=None, exp=0.0, web=0.0, bottom=False, placed=(), fp=None):
    """Whether part R1 with a pad for each net fits `at`. other: the net of R2, one pad 5 mm right of it."""
    parts = {"R1": Part("R1", "", "t:t", "/1", pins={str(k + 1): (n, "", "") for k, n in enumerate(nets) if n})}
    items = [placer.Item("R1", fp or _fp(len(nets)), "passive", *at)]
    if other is not None:
        parts["R2"] = Part("R2", "", "t:t", "/2", pins={"1": (other, "", "")} if other else {})
        items.append(placer.Item("R2", _fp(), "passive", at[0] + 5, at[1]))
    for it in items:
        it.bottom = bottom
    found = mask.openings(_root(body, exp, web), set(placed), parts, run._text_box)
    p = placer.Problem(items, Netlist(parts, {}), Roles(), (0, 0, 40, 20), openings=found)
    others = [placer._occ(q) for q in items[1:]]
    ok = p._free(items[0], *at, others)
    if other is not None:  # the search sees the same
        assert ok == (at in {(round(x, 6), round(y, 6)) for x, y in p._spots(items[0], *at, 0.1, 0.25, others)})
    return ok


def test_two_nets_at_one_opening_are_an_error_and_one_net_is_not():
    assert _free(LINE, ["A"])                        # the designer's opening over one pad
    assert not _free(LINE, ["A", "B"])               # two pads of the part
    assert not _free(LINE, ["A"], other="B") and _free(LINE, ["A"], other="A")
    assert _free(LINE, ["A"], other="") and _free(LINE, ["", "A"]) and _free(LINE, ["", ""])  # a pad without a net
    assert _free(LINE, ["A", "B"], at=(10, 12))      # beside the line
    assert _free(LINE, ["A", "B"], bottom=True)      # on the other side
    court = '(fp_rect (start -2 -4) (end 5 4) (layer "F.CrtYd"))'
    assert _free(LINE, ["A", "B"], at=(10, 13), fp=_fp(2, court))  # only the courtyard is over the line


def test_copper_of_the_board_under_the_opening_counts_as_a_net():
    assert not _free(LINE + POUR, ["A"]) and _free(LINE + POUR, ["GND"]) and _free(LINE + POUR, [""])
    track = '(segment (start 20 5) (end 20 15) (width 0.2) (layer "F.Cu") (net "B"))'
    assert not _free(LINE + track, ["A"]) and _free(LINE + track, ["B"])
    assert not _free(LINE + '(via (at 25 10) (size 0.6) (layers "F.Cu" "B.Cu") (net "B"))', ["A"])


def test_a_shield_frame_takes_parts_of_its_own_net_only():
    shield = ('(footprint "s:Shield" (layer "F.Cu") (at 20 10 180) (property "Reference" "SH1") '
              '(fp_line (start -10 0) (end 15 0) (stroke (width 0.2) (type solid)) (layer "F.Mask")) {} '
              '(pad "1" smd rect (at -9 0) (size 1 1) (layers "F.Cu" "F.Mask") (net "GND")))')
    assert not _free(shield.format(""), ["A"]) and _free(shield.format(""), ["GND"])
    assert _free(shield.format("(attr smd allow_soldermask_bridges)"), ["A"])
    of_a_moved_part = shield.format("").replace("SH1", "R1")  # its drawing moves with it
    part = {"R1": Part("R1", "", "t:t", "/1")}
    assert [len(mask.openings(_root(of_a_moved_part), fixed, part, run._text_box)) for fixed in (set(), {"R1"})] == [0, 1]


@pytest.mark.parametrize("shape", [
    "(gr_rect (start 5 5) (end 20 15) (stroke (width 0.2) (type solid)) (fill {}) (layer \"F.Mask\"))",
    "(gr_circle (center 11.5 10) (end 18 10) (stroke (width 0.2) (type solid)) (fill {}) (layer \"F.Mask\"))",
    "(gr_poly (pts (xy 5 5) (xy 20 5) (xy 20 15) (xy 5 15)) (stroke (width 0.2) (type solid)) (fill {}) (layer \"F.Mask\"))"])
def test_a_shape_that_is_not_filled_opens_only_its_line(shape):
    assert _free(shape.format("no"), ["A", "B"]) and not _free(shape.format("yes"), ["A", "B"])
    assert run.frame_obstacles(_root(shape.format("no")), mask_nets=True) == []


@pytest.mark.parametrize(("exp", "web", "reach"), [(0, 0, 0), (0.05, 0, 0.1), (0, 0.1, 0.1), (0.05, 0.1, 0.2)])
def test_the_distance_is_two_expansions_and_the_web(exp, web, reach):
    edge = 10 + 0.1 + 0.5  # line, half its width, half the pad
    assert not _free(LINE, ["A", "B"], at=(10, edge + reach - 0.01), exp=exp, web=web)
    assert _free(LINE, ["A", "B"], at=(10, edge + reach + 0.01), exp=exp, web=web)


def test_text_opens_the_mask():
    text = '(gr_text "HHHHHHHHHH" (at 11.5 10) (layer "F.Mask") (effects (font (size 1 1) (thickness 0.15))))'
    assert not _free(text, ["A", "B"]) and _free(text, ["A"]) and _free(text, ["A", "B"], at=(10, 14))
    assert run.frame_obstacles(_root(text), mask_nets=True) == [] != run.frame_obstacles(_root(text))


def test_the_pour_that_the_writer_adds_counts():
    line = LINE.replace("F.Mask", "B.Mask")
    found = mask.openings(_root(line), set(), {}, run._text_box, ("GND", (0, 0, 40, 20)))
    assert [(o.bottom, o.nets) for o in found] == [(True, {"GND"})]
    assert mask.openings(_root(""), set(), {}, run._text_box) == []


def test_user_text_of_a_footprint_is_read():
    # adsbee: (fp_text user "x" (at ...)) stopped the placement with an AttributeError
    for text in ('(fp_text user "X"', '(fp_text user unlocked "X"', '(property "Note" "X"', '(fp_text value "X"'):
        logo = (f'(footprint "l:L" (layer "F.Cu") (at 10 10) (property "Reference" "REF**") {text} (at 0 0) '
                '(layer "F.Mask") (effects (font (size 1 1) (thickness 0.1)))))')
        assert len(mask.openings(_root(logo), set(), {}, run._text_box)) == 1, text
        assert len(run._foreign_texts(_root(logo).child("footprint"))) == 1, text


def test_a_footprint_with_knockout_text_can_go_to_the_bottom():
    # thunderscope-rev53 stopped the placement with an AttributeError
    from pcbroute.place import board
    node = sexpr.parse('(footprint "l:L" (layer "F.Cu") (fp_text user "X" (at 1 0) (layer "F.SilkS" knockout)) '
                       '(fp_text user "Y" (at 1 0) (layer "F.Mask" (knockout yes))))')
    board._flip(node)
    assert [t.child("layer")[1] for t in node.children("fp_text")] == ['"B.SilkS"', '"B.Mask"']
