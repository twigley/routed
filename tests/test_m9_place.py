"""M9 placement: footprint geometry, function rules, placer maths and legalisation, board writer (no KiCad needed)."""
import math

import pytest

from pcbroute.io import sexpr
from pcbroute.place import board, footprints, function, placer
from pcbroute.place.netlist import Netlist, Part, parse

FP_R = """(footprint "R_0603" (version 20260206) (generator "x") (layer "F.Cu")
 (property "Reference" "REF**" (at 0 -1.4 0) (layer "F.SilkS"))
 (property "Value" "R" (at 0 1.4 0) (layer "F.Fab"))
 (fp_rect (start -1.5 -0.7) (end 1.5 0.7) (layer "F.CrtYd"))
 (pad "1" smd roundrect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Mask"))
 (pad "2" smd roundrect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Mask")))"""


def fp(text=FP_R, fpid="Lib:R_0603"):
    return footprints.info(fpid, sexpr.parse(text))


def test_courtyard_circle_and_arc_extents():
    c = footprints.info("L:C", sexpr.parse('(footprint "C" (layer "F.Cu") (fp_circle (center 1 0) (end 3 0) (layer "F.CrtYd")))'))
    assert c.box == pytest.approx((-1, -2, 3, 2))
    a = footprints.info("L:A", sexpr.parse('(footprint "A" (layer "F.Cu") (fp_arc (start -1 0) (mid 0 -1) (end 1 0) (layer "F.CrtYd")))'))
    assert a.box == pytest.approx((-1, -1, 1, 0), abs=1e-6)  # the bulge counts, not just the 3 points


def test_info_pads_and_courtyard():
    f = fp()
    assert f.box == (-1.5, -0.7, 1.5, 0.7) and f.pads == {"1": [(-0.8, 0.0)], "2": [(0.8, 0.0)]} and not f.tht


def nl_small():
    parts = {"U1": Part("U1", "MCU", "Package_QFP:LQFP-8", "/u1", pins={"1": ("+3V3", "power_in", ""), "2": ("GND", "power_in", ""),
                                                                         "3": ("SIG", "bidirectional", ""), "4": ("XI", "input", ""),
                                                                         "5": ("XO", "output", ""), "6": ("A", "", ""), "7": ("B", "", ""), "8": ("C", "", "")}),
             "C1": Part("C1", "100nF", "Capacitor_SMD:C_0402", "/c1", pins={"1": ("+3V3", "passive", ""), "2": ("GND", "passive", "")}),
             "R1": Part("R1", "10k", "Resistor_SMD:R_0402", "/r1", pins={"1": ("SIG", "passive", ""), "2": ("+3V3", "passive", "")}),
             "Y1": Part("Y1", "8MHz", "Crystal:Crystal_SMD", "/y1", pins={"1": ("XI", "passive", ""), "2": ("XO", "passive", "")}),
             "J1": Part("J1", "CONN", "Connector_PinHeader_2.54mm:PinHeader_1x02", "/j1", pins={"1": ("+3V3", "passive", ""), "2": ("GND", "passive", "")}),
             "H1": Part("H1", "MH", "MountingHole:MountingHole_3.2mm", "/h1")}
    nets: dict = {}
    for r, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((r, pin))
    return Netlist(parts, nets)


def test_function_rules():
    r = function.derive(nl_small())
    assert r.kind["U1"] == "ic" and r.kind["J1"] == "connector" and r.kind["H1"] == "mount" and r.kind["Y1"] == "crystal"
    assert r.owner["C1"] == ("U1", "1")      # decoupling cap -> the IC's power pin
    assert r.owner["R1"] == ("U1", "3")      # pull-up -> its IC pin
    assert r.owner["Y1"][0] == "U1"
    assert "J1" in r.edge and "H1" in r.corner and "GND" in r.ground and "+3V3" in r.power


def test_rotation_and_flip_convention():
    # KiCad: board offset = rotate(local, orientation) with y down; bottom mirrors local y first
    assert placer.local_to_board(1, 0, 90, False) == pytest.approx((0, -1))
    assert placer.local_to_board(0, 1, 0, True) == pytest.approx((0, -1))
    it = placer.Item("R1", fp(), "passive", rot=90)
    assert placer.rect(it)[2:] == pytest.approx((0.7, 1.5))  # courtyard half sizes swap at 90 degrees


def test_legalize_no_overlap_inside_outline():
    nl = nl_small()
    roles = function.derive(nl)
    items = [placer.Item(r, fp(), roles.kind[r]) for r in nl.parts]
    res = placer.place(items, nl, roles, outline=(0, 0, 12, 10), iters=300)
    assert not res["failed"]
    boxes = []
    for it in items:
        cx, cy, hw, hh = placer.rect(it)
        b = (it.x + cx - hw, it.y + cy - hh, it.x + cx + hw, it.y + cy + hh)
        assert b[0] >= placer.EDGE_MARGIN - 1e-6 and b[2] <= 12 - placer.EDGE_MARGIN + 1e-6
        assert b[1] >= placer.EDGE_MARGIN - 1e-6 and b[3] <= 10 - placer.EDGE_MARGIN + 1e-6
        for q in boxes:
            assert not (b[0] < q[2] + placer.GAP - 1e-6 and q[0] < b[2] + placer.GAP - 1e-6 and
                        b[1] < q[3] + placer.GAP - 1e-6 and q[1] < b[3] + placer.GAP - 1e-6)
        boxes.append(b)


def test_footprint_node_rotates_flips_and_nets():
    part = Part("R7", "4k7", "Lib:R_0603", "/abc", "/", "x.kicad_sch", pins={"1": ("SIG", "passive", "")},
                fields={"MPN": "RC0603"})
    top = board.footprint_node(placer.Item("R7", fp(), "passive", x=10, y=20, rot=90), part)
    assert top.child("at")[1:] == ["10", "20", "90"]
    pad1 = top.children("pad")[0]
    assert pad1.child("at")[1:] == ["-0.8", "0", "90"] and sexpr.unquote(pad1.child("net")[1]) == "SIG"
    props = {sexpr.unquote(p[1]): sexpr.unquote(p[2]) for p in top.children("property")}
    assert props["Reference"] == "R7" and props["Value"] == "4k7" and props["MPN"] == "RC0603"
    assert sexpr.unquote(top.child("path")[1]) == "/abc"
    bot = board.footprint_node(placer.Item("R7", fp(), "passive", x=0, y=0, bottom=True), part)
    assert sexpr.unquote(bot.child("layer")[1]) == "B.Cu"
    assert [sexpr.unquote(a) for a in bot.children("pad")[0].child("layers")[1:]] == ["B.Cu", "B.Mask"]
    crt = next(c for c in bot.children("fp_rect"))
    assert crt.child("start")[1:] == ["-1.5", "0.7"] and sexpr.unquote(crt.child("layer")[1]) == "B.CrtYd"


def test_netlist_parse(tmp_path):
    f = tmp_path / "n.net"
    f.write_text('(export (components (comp (ref "R1") (value "1k") (footprint "L:R") (fields (field (name "MPN") "X1"))'
                 ' (sheetpath (names "/sub/") (tstamps "/s1/")) (tstamps "u1"))) (nets (net (code "1") (name "A")'
                 ' (node (ref "R1") (pin "1") (pintype "passive")))))')
    nl = parse(f)
    p = nl.parts["R1"]
    assert p.path == "/s1/u1" and p.sheetname == "/sub/" and p.fields == {"MPN": "X1"}
    assert p.pins == {"1": ("A", "passive", "")} and nl.nets == {"A": [("R1", "1")]}


def test_auto_outline_fits_largest():
    big = footprints.info("L:B", sexpr.parse('(footprint "B" (layer "F.Cu") (fp_rect (start 0 0) (end 30 2) (layer "F.CrtYd")))'))
    x0, y0, x1, y1 = placer.auto_outline([placer.Item("B", big, "other")], False)
    assert x1 - x0 >= 30 + 2 * placer.EDGE_MARGIN and math.isclose(x0, 100)


def test_edge_loops_and_shape_containment():
    from pcbroute.place.run import edge_loops
    seg = lambda a, b: f'(gr_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (layer "Edge.Cuts"))'  # noqa: E731
    pts = [(0, 0), (20, 0), (20, 10), (10, 10), (10, 20), (0, 20)]  # L shape, drawn out of order + reversed piece
    lines = [seg(pts[i], pts[(i + 1) % 6]) for i in range(6)]
    lines[2] = seg(pts[3], pts[2])
    root = sexpr.parse("(kicad_pcb " + " ".join(lines[::-1]) +
                       ' (gr_circle (center 5 5) (end 6 5) (layer "Edge.Cuts")) (gr_line (start 0 0) (end 1 1) (layer "F.SilkS")))')
    loops = edge_loops(root)
    assert len(loops) == 2 and len(loops[0]) == 7  # outline (closed) first, then the hole
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), shape=loops)
    assert pr._in_shape((12, 2, 14, 4))          # in the top bar
    assert not pr._in_shape((12, 12, 14, 14))    # in the notch
    assert not pr._in_shape((4, 4, 6, 6))        # on the hole
    assert not pr._in_shape((8, 2, 12, 12))      # spans the inner corner (vertex inside the box)
