"""Parts keep clear of solder mask openings only where KiCad reports a mask bridge (copper of two nets at one opening).

The table of cases was measured with kicad-cli 10 (docs/design/PLACEMENT_ROUTABILITY.md, "Solder mask openings").
"""
import pytest

from copperway.io import sexpr
from copperway.place import footprints, mask, placer, run
from copperway.place.function import Roles
from copperway.place.netlist import Netlist, Part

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
    from copperway.place import board
    node = sexpr.parse('(footprint "l:L" (layer "F.Cu") (fp_text user "X" (at 1 0) (layer "F.SilkS" knockout)) '
                       '(fp_text user "Y" (at 1 0) (layer "F.Mask" (knockout yes))))')
    board._flip(node)
    assert [t.child("layer")[1] for t in node.children("fp_text")] == ['"B.SilkS"', '"B.Mask"']


# --- two pads with no drawing (geometry.mask_bridge). The cases were measured with kicad-cli 10.0.6.
SMD = '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask") {})'
HOLE = '(pad "" np_thru_hole circle (at 0 0) (size {0} {0}) (drill 1) (layers "*.Cu" "*.Mask"))'


def _beside(dist, nets=("A", "B"), pads=(SMD, SMD), margins=("", ""), exp=0.2, web=0.0, bottom=(False, False), own=""):
    """Whether R2 fits with its origin `dist` mm right of R1."""
    parts, items = {}, []
    for k, (net, pad, margin, x) in enumerate(zip(nets, pads, margins, (10, 10 + dist))):
        node = sexpr.parse(f'(footprint "t" (layer "F.Cu") {own} {pad.format(margin)})')
        parts[f"R{k}"] = Part(f"R{k}", "", "t:t", f"/{k}", pins={"1": (net, "", "")} if net else {})
        items.append(placer.Item(f"R{k}", footprints.info("t:t", node), "passive", x, 10))
        items[-1].bottom = bottom[k]
        items[-1].fp.box = (-0.5, -0.5, 0.5, 0.5)  # a courtyard as small as the pad, so that only the pads decide
    p = placer.Problem(items, Netlist(parts, {}), Roles(), (0, 0, 40, 20), clearance=0.1, hole_clearance=0.1,
                       mask=(exp, web))
    p.roles.owner["R1"] = ("R0", "1")
    ok = p._free(items[1], 10 + dist, 10, [placer._occ(items[0])])
    seen = {(round(x, 6), round(y, 6)) for x, y in p._spots(items[1], 10 + dist, 10, 0.1, 0.25, [placer._occ(items[0])])}
    assert ok == ((round(10 + dist, 6), 10.0) in seen)
    return ok


@pytest.mark.parametrize(("exp", "web"), [(0.2, 0), (0.05, 0.1), (0, 0.25)])
def test_two_pads_need_both_expansions_and_the_web(exp, web):
    far = 1 + round(2 * exp + web, 2)
    assert not _beside(far - 0.05, exp=exp, web=web) and _beside(far + 0.05, exp=exp, web=web)
    assert _beside(far - 0.05, nets=("A", "A"), exp=exp, web=web)


def test_a_pad_without_a_net_and_a_hole_without_copper_count():
    assert not _beside(1.3, nets=("", "B")) and not _beside(1.3, nets=("", ""))
    hole, wide = HOLE.format(1), HOLE.format(2)
    assert _beside(1.3, nets=("", "B"), pads=(hole.replace('"*.Cu" ', ""), SMD))  # on the mask layers only
    assert not _beside(1.3, nets=("", "B"), pads=(hole, SMD)) and not _beside(1.3, nets=("", ""), pads=(hole, SMD))
    assert _beside(1.3, nets=("", ""), pads=(hole, hole))
    assert not _beside(1.8, nets=("", "B"), pads=(wide, SMD)) and _beside(2.0, nets=("", "B"), pads=(wide, SMD))


def test_the_margin_of_the_pad_or_of_its_footprint_replaces_that_of_the_board():
    fiducial = "(solder_mask_margin 1)"
    assert not _beside(1.9, margins=(fiducial, ""), nets=("", "B"), exp=0) and _beside(2.1, margins=(fiducial, ""), exp=0)
    assert _beside(1.25, margins=("(solder_mask_margin 0)", "")) and not _beside(1.15, margins=("(solder_mask_margin 0)", ""))
    assert not _beside(1.5, own="(solder_mask_margin 0.3)", exp=0) and _beside(1.65, own="(solder_mask_margin 0.3)", exp=0)


def test_only_openings_on_one_side_of_the_board_meet():
    assert not _beside(1.3, bottom=(True, True)) and _beside(1.3, bottom=(True, False))
    closed = SMD.replace(' "F.Mask"', "")
    assert not _beside(1.3, pads=(closed, SMD)) and _beside(1.3, pads=(closed, closed))


def test_the_rule_is_off_where_the_clearance_covers_it():
    items = [placer.Item(r, _fp(), "passive", x, 10) for r, x in (("R1", 10), ("R2", 20))]
    make = lambda mask, **kw: placer.Problem(items, Netlist({}, {}), Roles(), (0, 0, 40, 20), mask=mask, **kw).mask  # noqa: E731
    assert make((0.05, 0.1)) is None and make((0.0, 0.0)) is None and make(None) is None
    assert make((0.06, 0.1)) == (0.06, 0.1)
    assert mask.settings(_root("", 0.05, 0.1)) == (0.05, 0.1) and mask.settings(sexpr.parse("(kicad_pcb)")) == (0, 0)


# --- a zone with holes: KiCad writes each hole as one more (polygon ...)
RING = ('(polygon (pts (xy 0 0) (xy 40 0) (xy 40 20) (xy 0 20))) (polygon (pts (xy 2 2) (xy 38 2) (xy 38 18) (xy 2 18)))')


def test_a_keepout_ring_blocks_the_ring_only():
    # glasgow-revc3: a ring along the board edge, read without its hole, closed the whole board
    ring = f'(zone (net 0) (layer "F.Cu") (keepout (tracks not_allowed) (footprints not_allowed)) {RING})'
    (kind, side, _net, points), = run.frame_obstacles(_root(ring))
    assert (kind, side) == ("keepout", False)
    item = placer.Item("R1", _fp(), "passive", 20, 10)
    p = placer.Problem([item], Netlist({}, {}), Roles(), (0, 0, 40, 20), obstacles=[(side, points, False)])
    assert p._free(item, 20, 10, []) and p._free(item, 4, 4, [])
    assert not p._free(item, 1.3, 10, []) and not p._free(item, 38, 10, [])


def test_an_opening_in_the_hole_of_a_pour_does_not_have_its_net():
    pour = f'(zone (net "GND") (layer "F.Cu") {RING})'
    inside, outside = LINE, LINE.replace("30 10", "39 10")
    assert [mask.openings(_root(pour + x), set(), {}, run._text_box)[0].nets for x in (inside, outside)] == [set(), {"GND"}]


def test_the_holes_of_a_plane_count_for_the_routing_layers():
    zones = "".join(f'(zone (net "GND") (layer "In{k}.Cu") {RING})' for k in (1, 2))
    assert run.routing_layers(_root(zones), 4, (0, 0, 40, 20)) == 4  # the ring covers 28 %
    assert run.routing_layers(_root(zones.replace(RING, RING.split(" (polygon")[0])), 4, (0, 0, 40, 20)) == 2


def test_a_project_that_ignores_mask_bridges_keeps_its_choice(tmp_path):
    project = tmp_path / "a.kicad_pro"
    assert mask.pads_checked(project)
    for level, want in (("ignore", False), ("warning", False), ("error", True)):
        project.write_text('{"board": {"design_settings": {"rule_severities": {"solder_mask_bridge": "%s"}}}}' % level)
        assert mask.pads_checked(project) == want


def test_a_mounting_hole_that_only_the_board_has_counts():
    # imu-array-sensor: H4 has a margin of 1.5 mm, and is not in the schematic
    hole = ('(footprint "m:H" (layer "{}") (at 20 10 90) (property "Reference" "{}") (pad "" np_thru_hole circle '
            '(at 3 0 90) (size 2 2) (drill 2) (layers "*.Cu" "*.Mask") (solder_mask_margin 1.5)))')
    parts = {"R1": Part("R1", "", "t:t", "/1", pins={"1": ("A", "", "")})}
    assert mask.board_pads(_root(hole.format("F.Cu", "R1")), parts) == []  # a part of the schematic
    item = placer.Item("R1", _fp(), "passive", 5, 5)
    for layer in ("F.Cu", "B.Cu"):  # the pad is 3 mm along the x axis of the footprint, turned by 90 degrees
        pads = mask.board_pads(_root(hole.format(layer, "H4")), parts)
        p = placer.Problem([item], Netlist(parts, {}), Roles(), (0, 0, 40, 20), mask=(0.0, 0.0), board_pads=pads)
        assert not p._free(item, 20, 7 + 2.9, []) and p._free(item, 20, 7 + 3.1, []) and not p._free(item, 22.9, 7, [])
        assert (20.0, 9.9) not in {(round(x, 6), round(y, 6)) for x, y in p._spots(item, 20, 9.9, 0.3, 0.1, [])}
    pad = '(footprint "m:F" (layer "F.Cu") (at 20 10) (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "X")))'
    assert mask.board_pads(_root(pad), {}, (), {"X": "Y"})[0][3] == {"1": "Y"}
    twice = _root(hole.format("F.Cu", "R1") + hole.format("F.Cu", "R1").replace("20 10 90", "30 10 90"))
    assert [q[1] for q in mask.board_pads(twice, parts, {"R1"})] == [20.0, 30.0]
    assert mask.board_pads(twice, parts) == []
