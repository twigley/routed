"""The swept placement search and detailed moves share their physical legality rules."""
import json
import math

import pytest

from copperway.io import sexpr
from copperway.place import footprints, function, placer, run
from copperway.place.netlist import Netlist


def part(ref, pads, *, court="", **pose):
    fp = footprints.info(ref, sexpr.parse(f'(footprint "{ref}" (layer "F.Cu") {court} {pads})'))
    return placer.Item(ref, fp, "other", **pose)


def test_ottercast_j1_r72_short_is_rejected_before_placement_selection():
    # The capacity trial put R72 pad 1 (+3V3) over the bottom corner of J1 pad 1 (GND).
    pads = ' '.join(f'(pad "{k}" thru_hole {"rect" if k == 1 else "oval"} (at 0 {y}) '
                    '(size 1.35 1.35) (drill 0.8) (layers "*.Cu" "*.Mask"))'
                    for k, y in enumerate((-3, -0.999999, 0.999999, 3), 1))
    j1 = part("J1", pads, x=83.65, y=82.8, rot=134.5, fixed=True)
    r72 = part("R72", '(pad "1" smd rect (at -0.47 0) (size 0.5 0.6) (layers "F.Cu"))'
                      '(pad "2" smd rect (at 0.47 0) (size 0.5 0.6) (layers "F.Cu"))', x=82.2, y=85.7)
    nl = Netlist({}, {"GND": [("J1", "1")], "+3V3": [("R72", "1")]})
    problem = placer.Problem([j1, r72], nl, function.Roles(), (70, 70, 125, 125))
    pose = r72.x, r72.y
    assert placer.pin_offset(j1, "1") == pytest.approx((-2.13975135, 2.10272779))
    assert not problem._free(r72, *pose, [placer._occ(j1)])
    assert problem.legalize() == []
    assert (j1.x, j1.y, j1.rot) == (83.65, 82.8, 134.5)
    assert math.dist((r72.x, r72.y), pose) > 0.2


def test_protruding_copper_checks_clearance_and_layers_independently_of_courtyards():
    court = '(fp_rect (start -0.25 -0.25) (end 0.25 0.25) (layer "F.CrtYd"))'
    left = part("L", '(pad "1" smd rect (at 2 0) (size 1 1) (layers "F.Cu"))',
                court=court, x=5, y=5, fixed=True)
    right = part("R", '(pad "1" smd rect (at -2 0) (size 1 1) (layers "F.Cu"))', court=court)
    nl = Netlist({}, {"A": [("L", "1")], "B": [("R", "1")]})
    problem = placer.Problem([left, right], nl, function.Roles(), (0, 0, 20, 20), clearance=0.3)
    others = [placer._occ(left)]
    assert not problem._free(right, 9.0, 5.0, others)
    assert not problem._free(right, 10.2, 5.0, others)
    assert problem._free(right, 10.3, 5.0, others)
    assert problem._search(right, 0.0, 0.05, others) is None  # origin is irrelevant to the pad conflict
    assert list(problem._spots(right, 9, 5, 0, 0.05, others)) == []
    right.bottom = True
    assert problem._free(right, 9.0, 5.0, others)
    assert list(problem._spots(right, 9, 5, 0, 0.05, others)) == [(9.0, 5.0)]


def test_power_clearance_survives_courtyard_screen_and_applies_only_to_its_pads(tmp_path):
    project = tmp_path / "test.kicad_pro"
    project.write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2}, {"name": "Power", "clearance": 0.5}],
        "netclass_patterns": [{"pattern": "PWR_*", "netclass": "Power"}],
    }}))
    left = part("U1", '(pad "1" smd rect (at 0 -1) (size 1 1) (layers "F.Cu"))'
                      '(pad "2" smd rect (at 0 1) (size 1 1) (layers "F.Cu"))',
                court='(fp_rect (start -0.65 -1.65) (end 0.65 1.65) (layer "F.CrtYd"))', x=5, y=5, fixed=True)
    right = part("R1", '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))',
                 court='(fp_rect (start -0.65 -0.65) (end 0.65 0.65) (layer "F.CrtYd"))', x=6.35, y=4)
    nets = {"PWR_5V": [("U1", "1")], "SIG_A": [("U1", "2")], "SIG_B": [("R1", "1")]}
    rules = run._placement_clearances(project, "none", 2, nets=nets)
    roles = function.Roles(owner={"R1": ("U1", "1")})  # owner and satellite courtyards may almost touch
    outline = (0, 0, 20, 20)
    problem = placer.Problem([left, right], Netlist({}, nets), roles, outline, **rules)
    others = [placer._occ(left)]
    assert not problem._free(right, 6.35, 4, others)
    assert not problem._free(left, 5, 5, [placer._occ(right)])
    assert not list(problem._spots(right, 6.35, 4, 0, 0.05, others))
    assert problem._free(right, 6.5, 4, others)
    assert problem._free(right, 6.35, 6, others)
    assert list(problem._spots(right, 6.35, 6, 0, 0.05, others))

    right.bottom = True
    assert problem._free(right, 6.35, 4, others)
    right.bottom = False
    nets["PWR_5V"] += nets.pop("SIG_B")
    same_net = placer.Problem([left, right], Netlist({}, nets), roles, outline, **rules)
    assert same_net._free(right, 6.35, 4, others)

    copper = sexpr.parse('(kicad_pcb (gr_rect (start 5.85 3.75) (end 6.05 4.25) (layer "F.Cu")))')
    drawn = placer.Problem([left], Netlist({}, nets), roles, outline, obstacles=list(run._drawn_copper(copper)),
                            **rules)
    assert not drawn._free(left, 5, 5, [])  # drawn copper beside the Power pad
    assert drawn._free(left, 5, 3, [])  # the same clearance beside the Default pad


def test_project_clearance_resolves_legacy_and_modern_netclass_assignments(tmp_path):
    project = tmp_path / "test.kicad_pro"
    project.write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_clearance": 0.24}}},
        "net_settings": {
            "classes": [{"name": "Default", "clearance": 0.2}, {"name": "Lower", "clearance": 0.22},
                        {"name": "Power", "clearance": 0.5, "nets": ["Legacy"]}],
            "netclass_assignments": {"Direct": "Power", "List": ["Power"], "Below floor": ["Lower"]},
            "netclass_patterns": [{"pattern": "PWR[0-9]+", "netclass": "Power"}],
        },
    }), encoding="utf-8-sig")
    rules = run._placement_clearances(project, "none", 2,
                                      nets=["Legacy", "Direct", "List", "PWR3", "Below floor", "Signal"])
    assert rules["clearance"] == 0.24
    assert rules["net_clearances"] == dict.fromkeys(("Legacy", "Direct", "List", "PWR3"), 0.5)


def test_npth_local_clearance_on_opposite_face():
    hole = part("H4", '(pad "" np_thru_hole circle (at 0 0) (size 3.9 3.9) (drill 3.9) '
                '(layers "*.Cu" "*.Mask") (clearance 1.4))', x=10, y=10, fixed=True)
    cap = part("C86", '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))', bottom=True)
    problem = placer.Problem([hole, cap], Netlist({}, {}), function.Roles(), (0, 0, 20, 20))
    others = [placer._occ(hole)]
    assert not problem._free(cap, 13.5, 10, others)
    assert not list(problem._spots(cap, 13.5, 10, 0, 0.05, others))
    assert problem._free(cap, 14.0, 10, others)


def test_mask_text_blocks_pads_on_the_correct_side():
    root = sexpr.parse('''(kicad_pcb (gr_text "mask" (at 10 10 90) (layer "B.Mask")
        (effects (font (size 1 1)) (justify left mirror))))''')
    [(kind, side, _, points)] = run.frame_obstacles(root)
    assert kind == "keepout" and side is True
    assert min(y for x, y in points) == pytest.approx(10)
    assert max(y for x, y in points) > 13


def test_frame_polygon_and_switch_arc_guard_copper_but_not_silkscreen():
    root = sexpr.parse('''(kicad_pcb
        (gr_poly (pts (xy 2 2) (xy 6 2) (xy 6 6) (xy 2 6))
          (layer "B.Cu") (stroke (width 0.2)) (fill yes))
        (gr_rect (start 0 0) (end 20 20) (layer "F.SilkS"))
        (footprint "switch" (at 10 10 90) (layer "F.Cu")
          (fp_arc (start 2 0) (mid 0 2) (end -2 0) (layers "F.Cu" "F.Mask")
            (stroke (width 1.4)))))''')
    obstacles = list(run._drawn_copper(root))
    assert len(obstacles) == 2
    cap = part("C28", '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))')
    problem = placer.Problem([cap], Netlist({}, {}), function.Roles(), (0, 0, 20, 20),
                             obstacles=obstacles)
    assert problem._free(cap, 4, 4, [])
    assert not problem._free(cap, 13.2, 10, [])  # arc radius, stroke, pad and clearance
    assert problem._free(cap, 13.6, 10, [])
    cap.bottom = True
    assert not problem._free(cap, 4, 4, [])
    assert not problem._free(cap, 6.75, 4, [])
    assert problem._free(cap, 6.9, 4, [])


def test_rotated_motor_cutout_is_a_board_obstacle():
    root = sexpr.parse('''(kicad_pcb (gr_rect (start 0 0) (end 30 30) (layer "Edge.Cuts"))
        (footprint "motor" (layer "B.Cu") (at 10 20 90)
          (fp_rect (start 1 2) (end 5 6) (layer "Edge.Cuts"))))''')
    loops = run.edge_loops(root)
    assert len(loops) == 2 and loops[1][0] == pytest.approx((12, 19))
    cap = part("C27", '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))')
    problem = placer.Problem([cap], Netlist({}, {}), function.Roles(), (0, 0, 30, 30), shape=loops)
    assert not problem._free(cap, 14, 17, [])
    assert problem._free(cap, 6, 17, [])


@pytest.mark.parametrize("bottom", [True, False])
def test_edge_connector_courtyard_reaches_opposite_face(bottom):
    court = ('(fp_rect (start -4 -2) (end 4 2) (layer "F.CrtYd")) '
             '(fp_rect (start -4 -2) (end 4 2) (layer "B.CrtYd"))')
    connector = part("J2", "", court=court, bottom=bottom, x=10, y=10, fixed=True)
    cap = part("C8", '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))', bottom=not bottom)
    problem = placer.Problem([connector, cap], Netlist({}, {}), function.Roles(), (0, 0, 20, 20))
    others = [placer._occ(connector)]
    assert connector.fp.has_courtyard and connector.fp.back_courtyard
    assert not problem._free(cap, 12, 10, others)
    assert not list(problem._spots(cap, 12, 10, 0, 0.05, others))
    assert problem._free(cap, 16, 10, others)


def test_rounded_pads_and_slotted_holes_use_their_real_shapes():
    pads = '(pad "1" thru_hole circle (at 0 0) (size 1 1) (drill 0.4) (layers "*.Cu"))'
    fixed = part("F", pads, x=5, y=5, fixed=True)
    q = part("Q", pads, bottom=True)
    problem = placer.Problem([fixed, q], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), clearance=0.2)
    others = [placer._occ(fixed)]
    assert problem._free(q, 5.9, 5.9, others)  # copper AABBs overlap but circular separation exceeds 0.2 mm
    assert not problem._free(q, 5.8, 5.8, others)

    slot = '(pad "" np_thru_hole oval (at 0 0 90) (size 2 0.4) (drill oval 2 0.4) (layers "*.Cu"))'
    q.fp = part("H", slot).fp
    assert not problem._free(q, 5, 6.3, others)  # slot ends 0.3 mm from anchor, inside the pad's copper clearance
    assert problem._free(q, 6, 6.3, others)


def test_pad_outside_courtyard_meets_cutout_and_edge_clearance():
    court = '(fp_rect (start -0.25 -0.25) (end 0.25 0.25) (layer "F.CrtYd"))'
    q = part("R", '(pad "1" smd rect (at 2 0) (size 1 1) (layers "F.Cu"))', court=court)
    loops = [[(0, 0), (20, 0), (20, 20), (0, 20)], [(5, 4), (6, 4), (6, 6), (5, 6)]]
    problem = placer.Problem([q], Netlist({}, {}), function.Roles(), (0, 0, 20, 20), shape=loops)
    assert not problem._free(q, 3, 5, [])
    assert not problem._free(q, 17.1, 5, [])
    assert problem._free(q, 16.9, 5, [])


def test_spiral_search_returns_exactly_the_spots_that_pass_the_exact_test():
    # The search screens whole rings with numpy before the exact test; the screen must not change the answer.
    import random

    import numpy as np
    random.seed(7)

    def box(ref, w, h, **pose):
        pads = (f'(pad "1" smd rect (at {-w / 2 + 0.4:g} 0) (size 0.6 {h * 0.8:g}) (layers "F.Cu"))'
                f'(pad "2" smd rect (at {w / 2 - 0.4:g} 0) (size 0.6 {h * 0.8:g}) (layers "F.Cu"))')
        court = f'(fp_rect (start {-w / 2:g} {-h / 2:g}) (end {w / 2:g} {h / 2:g}) (layer "F.CrtYd"))'
        return part(ref, pads, court=court, **pose)

    items = [box(f"P{i}", *random.choice([(2, 1.2), (3, 3), (6, 4)]), x=random.uniform(2, 38), y=random.uniform(2, 28),
                 fixed=True) for i in range(14)]
    for i in (0, 1, 2, 3):
        items[i].bottom = True
    probe = box("Q", 4, 3)
    problem = placer.Problem(items + [probe], Netlist({}, {}), function.Roles(), (0, 0, 40, 30), both_sides=True)
    placed = [placer._occ(it) for it in items]
    ox, oy, step = 20.0, 15.0, 1.0
    got = set(problem._spots(probe, ox, oy, 12.0, step, placed, rings=3))
    want, r = set(), 0.0
    while r <= 12.0 + 1e-9:
        n = max(1, int(2 * math.pi * r / step))
        for k in range(n):
            a = 2 * math.pi * k / n
            x, y = round((ox + r * math.cos(a)) / 0.05) * 0.05, round((oy + r * math.sin(a)) / 0.05) * 0.05
            if problem._free(probe, float(x), float(y), placed):
                want.add((float(x), float(y)))
        r += step
    assert got == want and 0 < len(got) < 300
    probe.bottom = True
    got = set(problem._spots(probe, ox, oy, 12.0, step, placed, rings=3))
    assert got and all(problem._free(probe, x, y, placed) for x, y in got)
