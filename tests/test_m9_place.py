"""M9 placement: footprint geometry, function rules, placer maths and legalisation, board writer (no KiCad needed)."""
import math

import numpy as np

import pytest

from copperway.io import sexpr
from copperway.place import board, footprints, function, placer
from copperway.place.netlist import Netlist, Part, parse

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



def test_crystal_case_pins_on_a_prefixed_ground_pair_with_nothing():
    """mushak: a 4-pin crystal's case pins on POW_GND were paired with every IC ground pin (weight 10 each)."""
    nl = nl_small()
    for n in list(nl.nets):  # rename GND -> POW_GND
        if n == "GND":
            nl.nets["POW_GND"] = nl.nets.pop("GND")
    for p in nl.parts.values():
        p.pins = {k: ("POW_GND" if v[0] == "GND" else v[0], *v[1:]) for k, v in p.pins.items()}
    nl.parts["Y1"].pins.update({"3": ("POW_GND", "passive", ""), "4": ("POW_GND", "passive", "")})
    nl.nets["POW_GND"] += [("Y1", "3"), ("Y1", "4")]
    r = function.derive(nl)
    assert "POW_GND" in r.ground
    assert sorted((a, ap, b, bp) for a, ap, b, bp, _ in r.pairs if "Y1" in (a, b)) == [("Y1", "1", "U1", "4"), ("Y1", "2", "U1", "5")]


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
        for ref, q in boxes:  # a satellite may touch its owner, never overlap it
            g = 0.0 if roles.owner.get(it.ref, ("",))[0] == ref or roles.owner.get(ref, ("",))[0] == it.ref else placer.GAP
            assert not (b[0] < q[2] + g - 1e-6 and q[0] < b[2] + g - 1e-6 and
                        b[1] < q[3] + g - 1e-6 and q[1] < b[3] + g - 1e-6)
        boxes.append((it.ref, b))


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
    # a KiCad 6 footprint (the designer's copy of R26 serving every 0603) keeps its labels as fp_text
    k6 = footprints.info("Lib:R_0603", sexpr.parse('(footprint "R_0603" (layer "F.Cu") (fp_text reference "R26" (at 0 -1.4)'
                                                    ' (layer "F.SilkS")) (fp_text value "10k" (at 0 1.4) (layer "F.Fab"))'
                                                    ' (pad "1" smd rect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu")))'))
    n = board.footprint_node(placer.Item("R7", k6, "passive"), part)
    assert {t[1]: sexpr.unquote(t[2]) for t in n.children("fp_text")} == {"reference": "R7", "value": "4k7"}


def test_flip_mirrors_drill_offset_without_moving_3d_model():
    n = sexpr.parse('(footprint "J" (pad "1" thru_hole oval (drill 1 (offset 0.1 0.3))) '
                    '(model "J.step" (offset (xyz 1 2 3))))')
    board._flip(n)
    assert n.child("pad").child("drill").child("offset")[1:] == ["0.1", "-0.3"]
    assert n.child("model").child("offset").child("xyz")[1:] == ["1", "2", "3"]


def test_reused_footprint_does_not_keep_donor_pad_nets(tmp_path):
    donor = Part("R1", "1k", "Lib:R_0603", "/old", "/", "x.kicad_sch",
                 pins={"2": ("VCC", "passive", "old")})
    placed = board.footprint_node(placer.Item("R1", fp(), "passive"), donor)
    path = tmp_path / "source.kicad_pcb"
    path.write_text(f"(kicad_pcb {sexpr.dumps(placed)})")
    recovered = footprints.info("Lib:R_0603", board.library_footprints(path)["Lib:R_0603"])
    part = Part("R2", "1k", "Lib:R_0603", "/new", "/", "x.kicad_sch",
                pins={"1": ("SIG", "passive", "")})
    result = board.footprint_node(placer.Item("R2", recovered, "passive"), part)
    connected, unused = result.children("pad")
    assert sexpr.unquote(connected.child("net")[1]) == "SIG"
    assert all(unused.child(key) is None for key in ("net", "pintype", "pinfunction"))


def test_library_footprints_undo_footprint_node(tmp_path):
    part = Part("R7", "4k7", "Lib:R_0603", "/abc", "/", "x.kicad_sch", pins={"1": ("SIG", "passive", "")})
    lib = fp()
    for bottom in (False, True):  # a board's copy, rotated (and flipped), back to the library form
        placed = board.footprint_node(placer.Item("R7", lib, "passive", x=5, y=6, rot=90, bottom=bottom), part)
        f = tmp_path / "b.kicad_pcb"
        f.write_text(f"(kicad_pcb {sexpr.dumps(placed)})")
        got = board.library_footprints(f)["Lib:R_0603"]
        assert board.library_footprints(f)["ref=R7"] is not None
        assert got.child("at") is None and got.child("path") is None
        for p, q in zip(got.children("pad"), lib.node.children("pad")):
            assert [float(v) for v in p.child("at")[1:]] == [float(v) for v in q.child("at")[1:]]
            assert p.child("layers")[1:] == q.child("layers")[1:]
        assert footprints.info("Lib:R_0603", got).box == lib.box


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
    from copperway.place.run import edge_loops
    seg = lambda a, b: f'(gr_line (start {a[0]} {a[1]}) (end {b[0]} {b[1]}) (layer "Edge.Cuts"))'  # noqa: E731
    pts = [(0, 0), (20, 0), (20, 10), (10, 10), (10, 20), (0, 20)]  # L shape, drawn out of order + reversed piece
    lines = [seg(pts[i], pts[(i + 1) % 6]) for i in range(6)]
    lines[2] = seg(pts[3], pts[2])
    lines[1] = seg(pts[1], (20.009, 10))  # a designer's 0.009 mm gap still closes (funbox-v3)
    root = sexpr.parse("(kicad_pcb " + " ".join(lines[::-1]) +
                       ' (gr_circle (center 5 5) (end 6 5) (layer "Edge.Cuts")) (gr_line (start 0 0) (end 1 1) (layer "F.SilkS")))')
    loops = edge_loops(root)
    assert len(loops) == 2 and len(loops[0]) == 7  # outline (closed) first, then the hole
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), shape=loops)
    assert pr._in_shape((12, 2, 14, 4))          # in the top bar
    assert not pr._in_shape((12, 12, 14, 14))    # in the notch
    assert not pr._in_shape((4, 4, 6, 6))        # on the hole
    assert not pr._in_shape((8, 2, 12, 12))      # spans the inner corner (vertex inside the box)
    # the safe-cell grid only skips the exact test, never changes its answer
    import numpy as np
    rng = np.random.default_rng(0)
    xy = rng.uniform(-2, 22, (3000, 2))
    B = np.concatenate([xy, xy + rng.uniform(0.2, 6, (3000, 2))], 1)
    m = placer.EDGE_MARGIN
    exact = pr._in_shape_exact(B[:, 0] - m, B[:, 1] - m, B[:, 2] + m, B[:, 3] + m)
    assert exact.any() and (pr._in_shape_many(B) == exact).all()


def test_frame_obstacles_block_their_side():
    from copperway.place.run import frame_obstacles
    root = sexpr.parse('(kicad_pcb (via (at 5 5) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net "GND"))'
                       ' (zone (net "VBAT") (layer "F.Cu") (filled_polygon (layer "F.Cu") (pts (xy 10 0) (xy 14 0) (xy 14 4) (xy 10 4))))'
                       ' (zone (net "GND") (layer "B.Cu") (filled_polygon (layer "B.Cu") (pts (xy 0 0) (xy 20 0) (xy 20 20) (xy 0 20))))'
                       ' (zone (net "") (layers "B.Cu") (keepout (tracks allowed) (footprints not_allowed))'
                       '  (polygon (pts (xy 0 15) (xy 4 15) (xy 4 19) (xy 0 19)))))')
    obs = frame_obstacles(root)
    kinds = sorted((k, s, n) for k, s, n, _ in obs)
    assert kinds == [("keepout", True, None), ("via", None, "GND"), ("zone", False, "VBAT"), ("zone", True, "GND")]
    blocking = [(s, pts) for k, s, n, pts in obs if not (k == "zone" and n == "GND")]  # what run.py passes on
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), obstacles=blocking)
    top, bot = placer.Item("A", fp(), "passive"), placer.Item("B", fp(), "passive", bottom=True)
    assert not pr._free(top, 11.5, 1.5, []) and pr._free(bot, 11.5, 1.5, [])   # VBAT pour: top only
    assert not pr._free(bot, 2, 17, []) and pr._free(top, 2, 17, [])         # keep-out: bottom only
    assert not pr._free(top, 5.25, 5.25, []) and not pr._free(bot, 5.25, 5.25, [])  # via: both
    assert pr._free(bot, 7, 11, [])  # the GND pour itself does not block


def test_congestion_inflates_crowded_parts_only():
    parts = {f"R{i}": Part(f"R{i}", "1k", "L:R", f"/{i}", pins={"1": (f"N{i}", "", ""), "2": (f"M{i}", "", "")}) for i in range(4)}
    nets = {}
    for i in range(4):  # every resistor joins every other: dense, all crossing the same small area
        nets[f"N{i}"] = [(f"R{i}", "1")] + [(f"R{(i + 1) % 4}", "2")]
        nets[f"M{(i + 1) % 4}"] = nets[f"N{i}"]
    nl = Netlist(parts, {k: v for k, v in nets.items() if k.startswith("N")})
    items = [placer.Item(r, fp(), "passive", x=5 + i * 0.1, y=5) for i, r in enumerate(parts)]
    pr = placer.Problem(items, nl, function.Roles(), (0, 0, 10, 10))
    assert pr.inflate(layers=1, pitch=5.0) > 1 and all(it.inflate > 0 for it in items)
    assert pr.inflate(layers=6, pitch=0.1) < 1 and all(it.inflate == 0 for it in items)


def test_frame_nets_follow_schematic_names(tmp_path):
    frame = tmp_path / "f.kicad_pcb"
    frame.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))'
                     ' (gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts"))'
                     ' (footprint "L:R" (layer "F.Cu") (at 5 5) (property "Reference" "Q1")'
                     '  (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "M1_LS")))'
                     ' (zone (net "M1_LS") (layer "F.Cu") (polygon (pts (xy 0 0) (xy 4 0) (xy 4 4))))'
                     ' (via (at 2 2) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net "M1_LS")))')
    parts = {"Q1": Part("Q1", "FET", "L:R_0603", "/q1", pins={"1": ("Net-(U1-IN+)", "", "")})}
    assert board.frame_net_map(sexpr.parse(frame.read_text()), parts) == {"M1_LS": "Net-(U1-IN+)"}
    it = placer.Item("Q1", fp(), "ic", x=5, y=5, fixed=True)
    out = board.write(tmp_path / "o.kicad_pcb", [it], parts, (0, 0, 10, 10), frame=frame)
    root = sexpr.parse(out.read_text())
    assert {sexpr.unquote(z.child("net")[1]) for z in root.children("zone")} == {"Net-(U1-IN+)"}
    assert {sexpr.unquote(v.child("net")[1]) for v in root.children("via")} == {"Net-(U1-IN+)"}


def _qfn(n=16, pitch=0.5):
    side = n // 4
    pads = " ".join(f'(pad "{k + 1}" smd rect (at {(k % side - side / 2) * pitch:.2f} {-2 if k < side else 2}) (size 0.25 0.6) (layers "F.Cu"))'
                    for k in range(n))
    return footprints.info("L:QFN", sexpr.parse(f'(footprint "Q" (layer "F.Cu") (fp_rect (start -2.5 -2.5) (end 2.5 2.5) (layer "F.CrtYd")) {pads})'))


def test_escape_room_for_fine_pitch_ics_only():
    assert placer.fine_pitch(_qfn()) and not placer.fine_pitch(_qfn(pitch=1.27)) and not placer.fine_pitch(fp())
    u, r = placer.Item("U1", _qfn(), "ic"), placer.Item("R1", fp(), "passive", bottom=True)
    assert placer.set_escape([u, r], 0.5) == ["U1"] and u.clear_other and not r.clear_other
    assert placer.rect(u)[2] == pytest.approx(3.0) and placer.rect(u, inflated=False)[2] == pytest.approx(2.5)
    pr = placer.Problem([u, r], Netlist({}, {}), function.Roles(), (-10, -10, 10, 10))
    occ_u = placer._occ(u)   # a bottom-side part may cover the QFN's body, not its pad rows (escape vias)
    assert not pr._free(r, 0, 2, [occ_u]) and pr._free(r, 0, 0, [occ_u]) and pr._free(r, 6, 6, [occ_u])
    top = placer.Item("R2", fp(), "passive")    # same side: the courtyard (+ escape margin) still blocks
    assert not pr._free(top, 0, 0, [occ_u])


def test_frame_text_and_track_keepouts_block():
    from copperway.place.run import frame_obstacles
    root = sexpr.parse('(kicad_pcb (gr_text "BAT+" (at 5 5 0) (layer "F.SilkS") (effects (font (size 1 1))))'
                       ' (zone (net "") (layers "F.Cu") (keepout (tracks not_allowed) (footprints allowed))'
                       '  (polygon (pts (xy 10 10) (xy 14 10) (xy 14 14) (xy 10 14)))))')
    obs = {(k, s) for k, s, _, _ in frame_obstacles(root)}
    assert obs == {("text", False), ("track_keepout", False)}
    # a track keep-out (or pour) blocks pads, not bodies: a part may hang its courtyard over the edge
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20),
                        obstacles=[(False, [(10, 10), (14, 10), (14, 14), (10, 14)], "poly")])
    r = placer.Item("R1", fp(), "passive")
    reach = max(q[2] for q in placer.pad_boxes(r, 0, 0))
    assert placer._box(r, 0, 0)[2] > reach  # the courtyard reaches past the pads
    assert pr._free(r, 10 - reach - 0.05, 12, []) and not pr._free(r, 10 - reach + 0.1, 12, [])


def test_tht_part_meets_other_side_obstacles_with_pins_only():
    """Bottom silk text or copper only meets a top THT part's pins (pmw3360's sensor was refused by back labels)."""
    from dataclasses import replace
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20),
                        obstacles=[(True, [(10, 10), (14, 10), (14, 14), (10, 14)])])
    r = placer.Item("R1", replace(fp(), tht=True), "passive")
    reach = max(q[2] for q in placer.pad_boxes(r, 0, 0))
    x = 10 - reach - 0.05  # courtyard over the bottom text, pins clear
    assert pr._free(r, x, 12, []) and not pr._free(r, 10 - reach + 0.1, 12, [])
    r.bottom = True  # same side: the whole courtyard counts
    assert not pr._free(r, x, 12, [])


def test_translate_constraints(tmp_path):
    import yaml
    from copperway.place.run import translate_constraints
    src = tmp_path / "c.yaml"
    src.write_text("via_necks:\n  - {net: M1_LS, min_mm: 1.4}\nnets: {M1_LS: {width_mm: 2}, GND: {}}\n")
    out = translate_constraints(src, {"M1_LS": "Net-(U103-IN+)"}, tmp_path / "o.yaml")
    d = yaml.safe_load(out.read_text())
    assert d["via_necks"][0]["net"] == "Net-(U103-IN+)" and set(d["nets"]) == {"Net-(U103-IN+)", "GND"}


def test_pinned_frame_footprint_kept_as_drawn(tmp_path):
    frame = tmp_path / "f.kicad_pcb"
    frame.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))'
                     ' (gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts"))'
                     ' (footprint "My:Custom" (layer "F.Cu") (at 5 5) (property "Reference" "Q1")'
                     '  (fp_line (start 0 0) (end 1 0) (layer "F.Fab"))'
                     '  (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "OLD"))))')
    parts = {"Q1": Part("Q1", "FET", "L:R_0603", "/q1", "/", "x.kicad_sch", pins={"1": ("NEW", "passive", "")})}
    out = board.write(tmp_path / "o.kicad_pcb", [placer.Item("Q1", fp(), "ic", x=5, y=5, fixed=True)], parts,
                      (0, 0, 10, 10), frame=frame)
    fps = sexpr.parse(out.read_text()).children("footprint")
    assert len(fps) == 1 and sexpr.unquote(fps[0][1]) == "My:Custom" and fps[0].children("fp_line")
    assert sexpr.unquote(fps[0].children("pad")[0].child("net")[1]) == "NEW" and sexpr.unquote(fps[0].child("path")[1]) == "/q1"
    parts["Q1"] = Part("Q1", "MountingHole", "", "/q1", "/", "x.kicad_sch")  # symbol without a footprint field
    out = board.write(tmp_path / "o2.kicad_pcb", [], parts, (0, 0, 10, 10), frame=frame)
    assert [sexpr.unquote(f[1]) for f in sexpr.parse(out.read_text()).children("footprint")] == ["My:Custom"]  # was dropped


def test_power_stage_driver_found_through_gate_resistors():
    parts = {"U1": Part("U1", "DRV", "Package_DFN_QFN:QFN-24", "/u1", pins={"1": ("GHA", "", ""), "2": ("GHB", "", ""),
                                                                           "3": ("SIG", "", ""), "4": ("A", "", ""),
                                                                           "5": ("B", "", ""), "6": ("C", "", "")}),
             "R1": Part("R1", "4R7", "L:R", "/r1", pins={"1": ("GHA", "", ""), "2": ("GA", "", "")}),
             "R2": Part("R2", "4R7", "L:R", "/r2", pins={"1": ("GHB", "", ""), "2": ("GB", "", "")}),
             "Q1": Part("Q1", "FET", "L:DFN8", "/q1", pins={"1": ("GA", "", ""), "2": ("VBAT", "", ""), "3": ("A", "", "")}),
             "Q2": Part("Q2", "FET", "L:DFN8", "/q2", pins={"1": ("GB", "", ""), "2": ("VBAT", "", ""), "3": ("B", "", "")}),
             "U2": Part("U2", "MCU", "Package_DFN_QFN:QFN-32", "/u2", pins={"1": ("SIG", "", ""), **{str(k): (f"X{k}", "", "") for k in range(2, 8)}})}
    nets: dict = {}
    for ref, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((ref, pin))
    r = function.derive(Netlist(parts, nets))
    assert r.stack == {"U1": ["Q1", "Q2"]}                       # the MCU (U2) is not a power-stage driver
    assert ("U1", "", "Q1", "", function.W_STACK) in r.pairs
    u = placer.Item("U1", _qfn(24), "ic")
    assert placer.set_escape([u], 0.5, True, set(r.stack)) == [] and not u.clear_other  # sits under its FETs
    assert r.owner["R1"] == ("Q1", "1") and ("R1", "2", "Q1", "1", function.W_SATELLITE) in r.pairs  # at the gate


def test_sense_amp_pulled_to_its_shunt():
    assert [function._ohms(v) for v in ("0R0005", "R005", "4k7", "0.5m", "10R", "0R", "DNP")] == \
        [0.0005, 0.005, 4700.0, 0.0005, 10.0, 0.0, 0.0]
    parts = {"U1": Part("U1", "INA186", "Package_TO_SOT_SMD:SOT-363", "/u1",
                        pins={"1": ("GND", "", ""), "3": ("+3V3", "", ""), "4": ("LS", "", ""), "6": ("OUT", "", "")}),
             "R1": Part("R1", "0R0005", "L:R_1206", "/r1", pins={"1": ("LS", "", ""), "2": ("GND", "", "")}),
             "R2": Part("R2", "4R7", "L:R_1206", "/r2", pins={"1": ("LS", "", ""), "2": ("X", "", "")}),
             "Q1": Part("Q1", "FET", "L:DFN8", "/q1", pins={"1": ("G", "", ""), "5": ("LS", "", "")})}
    nets: dict = {}
    for ref, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((ref, pin))
    r = function.derive(Netlist(parts, nets))
    assert [q for q in r.pairs if q[2] in ("R1", "R2")] == [("U1", "4", "R1", "1", function.W_DECOUPLE)]


def test_buck_input_cap_and_inductor_pull_hard():
    parts = {"U1": Part("U1", "TPS62933", "Package_TO_SOT_SMD:SOT-583-8", "/u1",
                        pins={"1": ("GND", "", ""), "3": ("VBAT", "", ""), "5": ("SW", "", ""), "8": ("FB", "", "")}),
             "L1": Part("L1", "4u7", "L:L_1210", "/l1", pins={"1": ("SW", "", ""), "2": ("+5V", "", "")}),
             "C1": Part("C1", "10uF 25V", "L:C_0805", "/c1", pins={"1": ("VBAT", "", ""), "2": ("GND", "", "")}),
             "C2": Part("C2", "10uF", "L:C_0805", "/c2", pins={"1": ("+5V", "", ""), "2": ("GND", "", "")}),
             "U2": Part("U2", "LDO", "Package_TO_SOT_SMD:SOT-23-5", "/u2", pins={"1": ("+5V", "", ""), "2": ("GND", "", ""),
                                                                                 "5": ("+3V3", "", "")})}
    nets: dict = {}
    for ref, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((ref, pin))
    r = function.derive(Netlist(parts, nets))
    w = {q[0]: q[4] for q in r.pairs}
    assert w["C1"] == w["L1"] == function.W_DECOUPLE    # the buck's 10 uF input cap and its inductor: full pull
    assert w["C2"] == function.W_DECOUPLE / 4             # the LDO's 10 uF is ordinary bulk (10 * 1e-6 < 10e-6 once)


def test_vias_only_block_pads_and_inner_track_keepouts_ignored():
    from copperway.place.run import frame_obstacles
    root = sexpr.parse('(kicad_pcb (via (at 5 5) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net "GND"))'
                       ' (zone (net "") (layers "In2.Cu") (keepout (tracks not_allowed) (footprints allowed))'
                       '  (polygon (pts (xy 0 0) (xy 20 0) (xy 20 20) (xy 0 20)))))')
    obs = [(s, pts, k == "via") for k, s, n, pts in frame_obstacles(root)]
    assert len(obs) == 1  # the inner-layer track keep-out says nothing about surface parts
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), obstacles=obs)
    r = placer.Item("R1", fp(), "passive")
    assert pr._free(r, 5, 5, [])            # the via sits between the two pads, under the body: fine
    assert not pr._free(r, 5.8, 5, [])      # a pad on the via: not


def test_satellite_may_touch_its_owner_only():
    q = placer.Item("Q1", _qfn(pitch=1.27), "ic", fixed=True)  # courtyard -2.5..2.5
    roles = function.Roles()
    roles.owner["R1"] = ("Q1", "1")
    pr = placer.Problem([q], Netlist({}, {}), roles, (-10, -10, 10, 10))
    r1, r2 = placer.Item("R1", fp(), "passive"), placer.Item("R2", fp(), "passive")
    y = 2.5 + (r1.fp.box[3] - r1.fp.box[1]) / 2 - (r1.fp.box[1] + r1.fp.box[3]) / 2 + 0.05  # 0.05 mm below Q1's courtyard
    assert pr._free(r1, 0, y, [placer._occ(q)]) and not pr._free(r2, 0, y, [placer._occ(q)])
    r1.x, r1.y = 0, 1  # inside Q1: the batched search finds the touching spot, not one GAP further out
    x, y2 = pr._search(r1, 10, 0.05, [placer._occ(q)])
    assert math.hypot(x, y2 - 1) < y - 1 and pr._free(r1, x, y2, [placer._occ(q)])


def test_roles_sheet_paths_and_small_discretes():
    # "/GND" from a hierarchical sheet is ground; a SOT-23 diode or a 6-pin switch is a discrete part, not an IC
    from copperway.place import function
    from copperway.place.netlist import Netlist, Part
    nl = Netlist(parts={"U1": Part("U1", "", "Package_SO:SOIC-8", "", pins={str(i): ("/+3V3" if i == 8 else "/GND" if i == 4 else f"n{i}", "power_in", "") for i in range(1, 9)}),
                        "C1": Part("C1", "", "Capacitor_SMD:C_0805", "", pins={"1": ("/+3V3", "passive", ""), "2": ("/GND", "passive", "")}),
                        "D1": Part("D1", "", "Package_TO_SOT_SMD:SOT-23", "", pins={"1": ("/+3V3", "passive", ""), "2": ("n1", "passive", ""), "3": ("/GND", "passive", "")}),
                        "SW1": Part("SW1", "", "Button_Switch_THT:SW_DPDT", "", pins={str(i): (f"s{i}", "passive", "") for i in range(1, 7)})},
                 nets={})
    for ref, p in nl.parts.items():
        for pin, (net, *_) in p.pins.items():
            nl.nets.setdefault(net, []).append((ref, pin))
    r = function.derive(nl)
    assert "/GND" in r.ground and "/+3V3" in r.power
    assert r.kind["D1"] == r.kind["SW1"] == "discrete" and r.kind["U1"] == "ic"
    assert r.owner.get("C1", ("",))[0] == "U1"


def test_grow_frame_moves_only_free_sides(tmp_path):
    # a connector near the left edge holds that side; the right side, top and bottom grow, the pour follows
    from copperway.place.run import frame_parts, grow_frame
    fp = lambda ref, x, y: (f'(footprint "X" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                            f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")))')
    src = tmp_path / "f.kicad_pcb"
    src.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) '
                   f'{fp("J1", 1, 10)} {fp("U1", 20, 10)} '
                   '(zone (net 0) (net_name "") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 40 0) (xy 40 20) (xy 0 20)))) '
                   '(gr_rect (start 0 0) (end 40 20) (layer "Edge.Cuts")))')
    out = tmp_path / "g.kicad_pcb"
    assert grow_frame(src, out, 0.1) == {"r": 4.0, "t": 1.0, "b": 1.0}
    assert frame_parts(out)[1] == (0.0, -1.0, 44.0, 21.0)
    assert "(xy 44 21)" in out.read_text()


def test_foreign_frame_footprints_block_their_courtyard():
    # mounting holes all named REF** (not in the schematic) each block their own area; a schematic part does not
    from copperway.io import sexpr
    from copperway.place.run import _foreign
    hole = lambda x, y: (f'(footprint "MountingHole" (layer "F.Cu") (at {x} {y} 90) (property "Reference" "REF**") '  # noqa: E731
                         '(fp_circle (center 0 0) (end 3.45 0) (layer "F.CrtYd")) '
                         '(pad "" np_thru_hole circle (at 0 0) (size 3.2 3.2) (drill 3.2) (layers "*.Cu")))')
    root = sexpr.parse(f'(kicad_pcb {hole(5, 5)} {hole(50, 40)} '
                       '(footprint "R" (layer "F.Cu") (at 20 20) (property "Reference" "R1")))')
    obs = [_foreign(f, {"R1": None}) for f in root.children("footprint")]
    assert obs[2] is None and obs[0][0] is None and obs[1][0] is None
    for (_, pts), (x, y) in zip(obs[:2], ((5, 5), (50, 40))):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        assert min(xs) == pytest.approx(x - 3.45) and max(ys) == pytest.approx(y + 3.45)
    no_fp = Part("H1", "MountingHole", "", "/h1")  # in the schematic but with no footprint: the frame's copy stays
    assert _foreign(root.children("footprint")[0], {"REF**": no_fp}) is not None


def test_connector_keeps_to_the_edge_when_legalised():
    # J1 wants the middle of the left edge where a fixed part sits: it slides along the edge, not inward
    roles = function.Roles()
    roles.edge.add("J1")
    blk = placer.Item("U1", footprints.info("L:B", sexpr.parse(
        '(footprint "B" (layer "F.Cu") (fp_rect (start -1 -4) (end 1 4) (layer "F.CrtYd")))')), "ic", x=1.5, y=10, fixed=True)
    j = placer.Item("J1", fp(), "connector", x=2.5, y=10)
    pr = placer.Problem([blk, j], Netlist({}, {}), roles, (0, 0, 20, 20))
    assert pr.legalize() == []
    cx, cy, hw, hh = placer.rect(j)
    assert min(j.x + cx - hw, j.y + cy - hh, 20 - (j.x + cx + hw), 20 - (j.y + cy + hh)) <= placer.EDGE_BAND
    roles.edge.discard("J1")  # a plain part takes the nearest free spot: just right of the block
    j.x, j.y = 2.5, 10
    pr.legalize()
    assert j.x + cx - hw > placer.EDGE_BAND


def test_weighted_wirelength_counts_affinity_pairs():
    # restarts are picked on it: a decoupling cap far from its pin must cost more
    nl = nl_small()
    roles = function.derive(nl)
    items = [placer.Item(r, fp(), roles.kind[r], x=i * 3.0) for i, r in enumerate(sorted(nl.parts))]
    pr = placer.Problem(items, nl, roles, (0, 0, 40, 40))
    pull = sum(w * math.dist(pr.pin_xy(a, pa), pr.pin_xy(b, pb)) for a, pa, b, pb, w in pr.pairs)
    with_pairs = pr.hpwl(weighted=True)
    pr.pairs = []
    assert pull > 0 and with_pairs - pr.hpwl(weighted=True) == pytest.approx(pull)


def test_other_side_part_may_sit_under_a_tht_body_not_its_pins():
    """faderbuddy: SMD parts on the bottom under the fader's body; only its pins come through."""
    from dataclasses import replace
    big = footprints.info("L:F", sexpr.parse(
        '(footprint "F" (fp_rect (start -10 -3) (end 10 3) (layer "F.CrtYd"))'
        ' (pad "1" thru_hole circle (at -9 0) (size 1.5 1.5) (drill 0.8)) (pad "2" thru_hole circle (at 9 0) (size 1.5 1.5) (drill 0.8)))'))
    fader = placer.Item("A1", big, "other", x=20, y=20, fixed=True)
    r = placer.Item("R1", fp(), "passive", bottom=True)
    pr = placer.Problem([fader, r], Netlist({}, {}), function.Roles(), (0, 0, 40, 40))
    placed = [placer._occ(fader)]
    assert pr._free(r, 20, 20, placed)          # under the body
    assert not pr._free(r, 11, 20, placed)      # on a pin
    r.bottom = False
    assert not pr._free(r, 20, 20, placed)      # same side: the body counts
    r.bottom, r.x, r.y = True, 20, 20  # the batched search agrees: it stays under the body, and leaves a pin
    assert pr._search(r, 30, 0.25, placed) == (20, 20)
    r.x = 11
    assert pr._search(r, 30, 0.25, placed) != (11, 20)

def test_cost_of_moving_matches_local_cost():
    nl = nl_small()
    roles = function.derive(nl)
    items = [placer.Item(r, fp(), roles.kind[r], x=i * 3.0, y=i * 1.5, rot=90 * (i % 2)) for i, r in enumerate(sorted(nl.parts))]
    pr = placer.Problem(items, nl, roles, (0, 0, 40, 40))
    assert pr.pairs
    for i, it in enumerate(items):
        cost = pr.cost_of_moving(i)
        for x, y in ((it.x, it.y), (7.3, 2.1), (30, 25)):
            it.x, it.y = x, y
            assert cost() == pr.local_cost(i)

def test_rotate_at_keeps_unlocked_text():
    n = sexpr.parse('(fp_text reference "R1" (at 1 2 unlocked))')
    board._rotate_at(n, 90)
    assert n.child("at")[1:] == ["1", "2", "90", "unlocked"]


def test_far_silk_text_widens_box_at_most_silk_reach():
    node = sexpr.parse('(footprint "L:M" (fp_rect (start -10 -25) (end 10 25) (layer "F.CrtYd"))'
                       ' (fp_text user "GP0" (at -14 0) (layer "F.SilkS") (effects (font (size 1 1)))))')
    assert footprints.info("L:M", node).box == (-10 - footprints.SILK_REACH, -25, 10, 25)
    # a KiCad 6 library's reference text is the movable label, not part of the part (ottercast's 0603s)
    ref = sexpr.parse('(footprint "L:C" (fp_rect (start -1 -0.5) (end 1 0.5) (layer "F.CrtYd"))'
                      ' (fp_text reference "REF**" (at 0 -1.4) (layer "F.SilkS") (effects (font (size 1 1)))))')
    assert footprints.info("L:C", ref).box == (-1, -0.5, 1, 0.5)


def test_card_edge_fingers_on_both_sides_hold_both_sides():
    """m2-pcie: bottom parts were placed on the card-edge connector's bottom fingers (SMD pads, both layers)."""
    edge = sexpr.parse('(footprint "E" (pad "1" smd rect (at 0 0) (size 1 3) (layers "F.Cu" "F.Mask"))'
                       ' (pad "2" smd rect (at 0 0) (size 1 3) (layers "B.Cu" "B.Mask")))')
    one = sexpr.parse('(footprint "S" (pad "1" smd rect (at 0 0) (size 1 3) (layers "F.Cu" "F.Mask")))')
    assert footprints.info("L:E", edge).tht and not footprints.info("L:S", one).tht

def test_routing_layers_skip_inner_planes():
    from copperway.place.run import routing_layers
    z = lambda lay, x1: sexpr.parse(f'(zone (net 1) (net_name "GND") (layer "{lay}") (polygon (pts (xy 0 0) (xy {x1} 0) (xy {x1} 10) (xy 0 10))))')  # noqa: E731
    root = sexpr.parse("(kicad_pcb)")
    root[len(root):] = [z("In1.Cu", 10), z("In2.Cu", 10), z("In3.Cu", 3)]
    assert routing_layers(root, 6, (0, 0, 10, 10)) == 4  # In1, In2 planes; In3 a small pour; In4 free
    assert routing_layers(root, 2, (0, 0, 10, 10)) == 2

def test_sheets_become_blocks_that_hold_together():
    nl = nl_small()
    for r in ("U1", "C1", "R1", "Y1"):
        nl.parts[r].sheetname = "/mcu/"
    roles = function.derive(nl)
    roles.blocks = function.sheet_blocks(nl)
    assert roles.blocks == {"/mcu/": ["C1", "R1", "U1", "Y1"]}
    items = [placer.Item(r, fp(), roles.kind[r], x=i * 3.0) for i, r in enumerate(sorted(nl.parts))]
    bare = function.Roles(kind=roles.kind, ground=roles.ground, power=roles.power, pairs=roles.pairs)
    blk, no = placer.Problem(items, nl, roles, (0, 0, 40, 40)), placer.Problem(items, nl, bare, (0, 0, 40, 40))
    before = (blk.hpwl(weighted=True), no.hpwl(weighted=True))
    next(it for it in items if it.ref == "Y1").x = 30.0  # stretch the block
    assert blk.hpwl() == no.hpwl()  # the block is not wire
    assert blk.hpwl(weighted=True) - before[0] > no.hpwl(weighted=True) - before[1]  # but holding it together counts

def test_unquote_kicad_newline_round_trips():
    raw = r'"LogicAnalyzer V4.0\nby \"me\" \\ x"'
    assert sexpr.unquote(raw) == 'LogicAnalyzer V4.0\nby "me" \\ x'
    assert sexpr.quote(sexpr.unquote(raw)) == raw


def test_density_term_spreads_a_clump():
    """A chain of 30 resistors on a 40 x 40 board: wirelength alone packs them tight; the density term keeps the
    fill near its target, so the spread (and the area they cover) grows."""
    parts = {f"R{i}": Part(f"R{i}", "1k", "L:R", f"/{i}", pins={"1": (f"N{i}", "", ""), "2": (f"N{i + 1}", "", "")})
             for i in range(30)}
    nets = {f"N{i}": [(f"R{j}", p) for j, p in ((i - 1, "2"), (i, "1")) if 0 <= j < 30] for i in range(31)}
    nl = Netlist(parts, nets)

    def spread(on):
        placer.Problem.density = on
        try:
            items = [placer.Item(r, fp(), "passive") for r in parts]
            pr = placer.Problem(items, nl, function.Roles(), (0, 0, 40, 40))
            pr.solve(400, seed=1)
        finally:
            placer.Problem.density = True
        xs, ys = [it.x for it in items], [it.y for it in items]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    assert spread(True) > 1.5 * spread(False)


def test_refine_and_tidy_preserve_assembly_spacing():
    """esp32_canbus: refinement took a legal ~1 mm layout and pulled 37-41 of 47 parts back to 0.2-0.24 mm.
    Keep the legalised gaps (up to 1 mm) while still optimising wirelength; zero selects the old compact behaviour."""
    parts = {f"R{i}": Part(f"R{i}", "1k", "L:R", f"/{i}", pins={"1": (f"N{i}", "", ""), "2": (f"N{i + 1}", "", "")})
             for i in range(30)}
    nets = {f"N{i}": [(f"R{j}", p) for j, p in ((i - 1, "2"), (i, "1")) if 0 <= j < 30] for i in range(31)}
    nl = Netlist(parts, nets)

    def problem():
        items = [placer.Item(r, fp(), "passive", x=5 + 4 * (i % 6), y=5 + 4 * (i // 6)) for i, r in enumerate(parts)]
        return placer.Problem(items, nl, function.Roles(), (0, 0, 40, 40))

    compact, spaced = problem(), problem()
    before = spaced.hpwl(weighted=True)
    floors = spaced._spacing_floors(1.0)
    compact.refine(assembly_gap=0.0)  # negative control: the old objective really does collapse this layout
    spaced.refine(assembly_gap=1.0)
    spaced.tidy(assembly_gap=1.0)

    def violations(pr):
        return [(i, j) for i in range(len(pr.items)) for j in range(i + 1, len(pr.items))
                if placer._courtyard_gap(pr.items[i], pr.items[j]) + 1e-6 < floors[i, j]]

    assert violations(compact)
    assert not violations(spaced)
    assert spaced.hpwl(weighted=True) < before


def test_footprint_drawing_on_edge_cuts_is_pinned_in_the_frame():
    from copperway.bench.corpus import pinned
    fp = sexpr.parse('(kicad_pcb (footprint "lib:motor" (layer "F.Cu") (at 10 10) (property "Reference" "M1")'
                     ' (fp_circle (center 0 0) (end 3 0) (layer "Edge.Cuts"))))').children("footprint")[0]
    plain = sexpr.parse('(kicad_pcb (footprint "lib:R_0603" (layer "F.Cu") (at 10 10) (property "Reference" "R1")'
                        ' (fp_line (start 0 0) (end 1 0) (layer "F.SilkS")) (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))))').children("footprint")[0]
    assert pinned(fp) and not pinned(plain)
    # ground rules 2026-12-06 (owner's review): LEDs and pad-less graphics (logos) are designer-placed
    mk = lambda fpid, ref, pad=True: sexpr.parse(f'(kicad_pcb (footprint "{fpid}" (layer "F.Cu") (at 1 1) (property "Reference" "{ref}")'  # noqa: E731
                                                 + (' (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))' if pad else '') + '))').children("footprint")[0]
    assert pinned(mk("LED_SMD:LED_0603_1608Metric", "D1")) and pinned(mk("MyLib:LED_WS2812", "D7"))
    assert pinned(mk("Symbol:OSHW-Logo", "LOGO3", pad=False)) and not pinned(mk("Diode_SMD:D_SOD-123", "D2"))


def test_edge_loops_reads_kicad5_arcs():
    from copperway.place.run import edge_loops
    root = sexpr.parse('(kicad_pcb (gr_line (start 0 0) (end 10 0) (layer "Edge.Cuts"))'
                       ' (gr_arc (start 10 4) (end 14 4) (angle -90) (layer "Edge.Cuts"))'
                       ' (gr_line (start 14 4) (end 14 10) (layer "Edge.Cuts")) (gr_line (start 14 10) (end 0 10) (layer "Edge.Cuts"))'
                       ' (gr_line (start 0 10) (end 0 0) (layer "Edge.Cuts")))')
    loops = edge_loops(root)
    assert len(loops) == 1 and abs(loops[0][0][0] - loops[0][-1][0]) < 0.05 and abs(loops[0][0][1] - loops[0][-1][1]) < 0.05


def test_macro_search_leaves_anchored_parts():
    """Astra review 6: macro_search moved held / anchored big parts to their cheapest electrical spot."""
    nl = nl_small()
    roles = function.derive(nl)
    items = [placer.Item(r, fp(), roles.kind[r], x=30 + 4 * k, y=25, fixed=True) for k, r in enumerate(nl.parts)]
    u1 = items[0]  # its nets all pull it to the far corner
    u1.fixed = False
    u1.x, u1.y, u1.anchor, u1.hold = 2.0, 2.0, (2.0, 2.0), True
    pr = placer.Problem(items, nl, roles, (0, 0, 40, 30))
    pr.macro_search([u1])
    assert (u1.x, u1.y) == (2.0, 2.0)


def test_macro_search_moves_a_legal_but_costly_part():
    """Astra review 7: the first fallback loop skipped the grid whenever the current spot was legal."""
    nl = nl_small()
    roles = function.derive(nl)
    items = [placer.Item(r, fp(), roles.kind[r], x=30 + 4 * k, y=25, fixed=True) for k, r in enumerate(nl.parts)]
    u1 = items[0]  # legal at (2, 2), its nets all pull it to the far corner
    u1.fixed, u1.x, u1.y = False, 2.0, 2.0
    pr = placer.Problem(items, nl, roles, (0, 0, 40, 30))
    assert pr._free(u1, 2.0, 2.0, [placer._occ(q) for q in items if q.fixed])
    pr.macro_search([u1])
    assert u1.x > 20


def test_macro_search_tries_a_finer_grid_when_nothing_fits():
    """pico-ice: with escape / inflate margins U2, U3, U6 had no legal grid spot, so they stayed at an illegal
    home and the legaliser dragged them far from what they connect to."""
    nl = nl_small()
    roles = function.derive(nl)
    u1 = placer.Item("U1", fp(), roles.kind["U1"], x=2.0, y=2.0)
    _, cy, _, hh = placer.rect(u1, inflated=False)
    u1.inflate = 14.0 - hh  # legal centres y in [14.5, 15.5] - cy: between the coarse rows (13.75, 16.25), on fine ones
    u1.y -= cy
    pr = placer.Problem([u1], nl, roles, (0, 0, 40, 30))
    pr.macro_search([u1])
    assert pr._free(u1, u1.x, u1.y, [])


def test_shape_test_sees_a_slot_through_a_box():
    """Astra review 6: a thin slot crossing one end of a box, with no slot vertex inside it and none of the five
    samples (corners, centre) in the slot, was accepted."""
    board = [(0, 0), (40, 0), (40, 30), (0, 30)]
    slot = [(11.0, 5), (11.4, 5), (11.4, 25), (11.0, 25)]  # 0.4 mm wide, vertical
    pr = placer.Problem([], nl_small(), function.derive(nl_small()), (0, 0, 40, 30), shape=[board, slot])
    box = [np.array([v]) for v in (7.8, 12.0, 14.0, 18.0)]  # x 7.8..14: centre 10.9, left of the slot
    assert not pr._in_shape_exact(*box)[0]
    assert pr._in_shape_exact(*[np.array([v]) for v in (20.0, 12.0, 26.0, 18.0)])[0]  # clear of it


def test_carry_moves_owned_parts_with_their_owner():
    """pico-ice: legalising moved U3 20 mm and left its crystal (and the crystal's load cap) behind."""
    nl = nl_small()
    roles = function.derive(nl)
    nl.parts["C2"] = Part("C2", "22p", "C", "/c2", pins={"1": ("XI", "passive", ""), "2": ("GND", "passive", "")})
    roles.owner["C2"] = ("Y1", "1")  # owned by the crystal, which U1 owns
    items = [placer.Item(r, fp(), roles.kind.get(r, "passive"), x=1.0, y=1.0) for r in nl.parts]
    by = {it.ref: it for it in items}
    by["J1"].fixed = True
    by["U1"].x, by["U1"].y = 21.0, 11.0  # legalised from (1, 1)
    placer.carry(items, roles, {"U1": (1.0, 1.0)})
    assert (by["Y1"].x, by["Y1"].y) == (21.0, 11.0) and (by["C2"].x, by["C2"].y) == (21.0, 11.0)
    assert (by["C1"].x, by["R1"].x) == (21.0, 21.0)  # its decoupling cap and pull-up
    assert (by["J1"].x, by["H1"].x) == (1.0, 1.0)  # fixed, and not U1's


def test_fixed_moved_reports_moved_and_missing_frame_parts(tmp_path):
    """docs/design/V5_DECISION.md: a part the user placed is never moved; placement raises when the check finds one."""
    from copperway.place.run import fixed_moved
    fpx = lambda ref, x, rot=0, side="F.Cu": f'(footprint "L:X" (layer "{side}") (at {x} 5 {rot}) (property "Reference" "{ref}"))'  # noqa: E731
    frame, out = tmp_path / "f.kicad_pcb", tmp_path / "o.kicad_pcb"
    frame.write_text(f'(kicad_pcb {fpx("J1", 1)} {fpx("U1", 10, 90)} {fpx("H1", 20)} '
                     '(gr_rect (start 0 0) (end 40 10) (layer "Edge.Cuts")))')
    out.write_text(f'(kicad_pcb {fpx("J1", 1)} {fpx("U1", 10, 90)} {fpx("H1", 20)} {fpx("R1", 30)})')
    assert fixed_moved(frame, out) == []
    out.write_text(f'(kicad_pcb {fpx("J1", 1.5)} {fpx("U1", 10, 180)} {fpx("R1", 30)})')
    bad = fixed_moved(frame, out)
    assert [b.split(":")[0] for b in bad] == ["J1", "U1", "H1"] and bad[2] == "H1: missing"


def test_mask_openings_keep_parts_off():
    """Owner's review of am32: parts placed on a drawn solder-mask opening (bare power copper) would short."""
    from copperway.place.run import frame_obstacles
    root = sexpr.parse('(kicad_pcb (gr_rect (start 1 1) (end 4 6) (layer "F.Mask"))'
                       ' (gr_poly (pts (xy 10 10) (xy 14 10) (xy 12 14)) (layer "B.Mask"))'
                       ' (gr_rect (start 1 1) (end 4 6) (layer "F.SilkS")))')
    assert [(k, s, len(p)) for k, s, _, p in frame_obstacles(root)] == [("keepout", False, 4), ("keepout", True, 3)]


def test_led_resistor_belongs_to_its_led():
    """Owner's review of werkzeug: R14 between an MCU pin and LED D1 sits at the LED (it went to the MCU)."""
    parts = {"U1": Part("U1", "MCU", "Package_QFP:LQFP-32", "/u1", pins={"31": ("LED1", "", ""), "1": ("A", "", ""),
                                                                         "2": ("B", "", ""), "3": ("C", "", "")}),
             "R14": Part("R14", "536R", "Resistor_SMD:R_0402", "/r14", pins={"2": ("LED1", "", ""), "1": ("LEDC1", "", "")}),
             "D1": Part("D1", "LEDG", "LED_SMD:LED_0603", "/d1", pins={"1": ("LEDC1", "", ""), "2": ("+3V3", "", "")})}
    nets: dict = {}
    for ref, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((ref, pin))
    assert function.derive(Netlist(parts, nets)).owner["R14"] == ("D1", "1")


def test_tidy_lines_small_parts_up():
    """Owner's review: designers put passives in rows with one orientation. R3 is 0.6 mm off R1 / R2's row and
    turned 90 degrees; tidy slides it onto the row and turns it to match, at no real wiring cost."""
    parts = {f"R{k}": Part(f"R{k}", "10k", "Resistor_SMD:R_0603", f"/r{k}",
                           pins={"1": (f"N{k}", "passive", ""), "2": (f"M{k}", "passive", "")}) for k in (1, 2, 3)}
    nets = {n: [(f"R{k}", p)] for k in (1, 2, 3) for p, n in (("1", f"N{k}"), ("2", f"M{k}"))}
    nl = Netlist(parts, nets)
    roles = function.derive(nl)
    items = [placer.Item("R1", fp(), "passive", x=10, y=10), placer.Item("R2", fp(), "passive", x=14, y=10),
             placer.Item("R3", fp(), "passive", x=18, y=10.6, rot=90)]
    pr = placer.Problem(items, nl, roles, (0, 0, 30, 20))
    assert pr.tidy() >= 1
    r3 = items[2]
    assert (r3.y, r3.rot % 180) == (10, 0) and abs(r3.x - 18) <= placer.TIDY_REACH


def test_frame_parts_left_off_the_board_are_not_pinned(tmp_path):
    # KiCad's "Update PCB from Schematic" drops new parts beside the outline: those are unplaced, not the user's
    # choice; a connector hanging over the edge with a pad on the board is still pinned
    from copperway.place.run import frame_parts
    fp = lambda ref, x, y: (f'(footprint "X" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                            f'(pad "1" smd rect (at 2 0) (size 1 1) (layers "F.Cu")))')
    src = tmp_path / "f.kicad_pcb"
    src.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) '
                   f'{fp("U1", 20, 10)} {fp("J1", -2.5, 10)} {fp("R1", -40, 10)} '
                   '(gr_rect (start 0 0) (end 40 20) (layer "Edge.Cuts")))')
    assert sorted(frame_parts(src)[0]) == ["J1", "U1"]


def test_auto_reset_transistors_are_not_a_power_stage():
    # esp32_canbus: a USB-UART's DTR / RTS reach two bipolar transistors (bases, emitters): the ESP32 auto-reset
    # circuit, not a gate driver; as a "driver" the QFN lost its fan-out room and two of its pins were sealed in
    parts = {"U1": Part("U1", "CP2102", "Package_DFN_QFN:QFN-24", "/u1",
                        pins={"1": ("DTR", "", "DTR"), "2": ("RTS", "", "RTS"), **{str(k): (f"X{k}", "", "") for k in range(3, 9)}}),
             "R1": Part("R1", "10k", "L:R", "/r1", pins={"1": ("RTS", "", ""), "2": ("Q1_B", "", "")}),
             "R2": Part("R2", "10k", "L:R", "/r2", pins={"1": ("DTR", "", ""), "2": ("Q2_B", "", "")}),
             "Q1": Part("Q1", "MMBT2222A", "L:SOT-23", "/q1", pins={"1": ("Q1_B", "", "B_1"), "2": ("DTR", "", "E_2"), "3": ("EN", "", "C_3")}),
             "Q2": Part("Q2", "MMBT2222A", "L:SOT-23", "/q2", pins={"1": ("Q2_B", "", "B_1"), "2": ("RTS", "", "E_2"), "3": ("IO0", "", "C_3")})}
    nets: dict = {}
    for ref, p in parts.items():
        for pin, (n, _, _) in p.pins.items():
            nets.setdefault(n, []).append((ref, pin))
    assert function.derive(Netlist(parts, nets)).stack == {}


def test_edge_loops_read_bezier_curves():
    # corne-cherry-hotswap has 100 of them. Without them its edge was open, and no part fitted anywhere.
    from copperway.place.run import edge_loops
    root = sexpr.parse('(kicad_pcb (gr_line (start 0 0) (end 10 0) (layer "Edge.Cuts")) '
                       '(gr_line (start 10 5) (end 0 5) (layer "Edge.Cuts")) (gr_line (start 0 5) (end 0 0) (layer "Edge.Cuts")) '
                       '(gr_curve (pts (xy 10 0) (xy 14 0) (xy 14 5) (xy 10 5)) (layer "Edge.Cuts")))')
    loop, = edge_loops(root)
    assert loop[0] == loop[-1] and max(x for x, _ in loop) == 13 and (13, 2.5) in loop
