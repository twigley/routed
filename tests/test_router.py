import json
from dataclasses import replace
import math
import time

import numpy as np
import pytest
import torch

from pcbroute.router import board as bmod
from pcbroute.router.route import Router, stitching_that_fits, write


DEVICES = ["cpu", pytest.param("cuda", marks=pytest.mark.skipif(not torch.cuda.is_available(), reason="no CUDA"))]


def _board(tmp_path):
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "t.kicad_pcb"
    # A1 and A2 must connect; B1-B2 is a wall of net B straight between them on F.Cu
    wall = pad("B1", 10, 3, "B", 2) + pad("B2", 10, 7, "B", 2) + \
        '(footprint "W" (layer "F.Cu") (at 10 5) (property "Reference" "W1") (pad "1" smd rect (at 0 0) (size 1 9) (layers "F.Cu") (net 2 "B")))'
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") '
                 f'{pad("A1", 3, 5, "A", 1)} {pad("A2", 17, 5, "A", 1)} {wall} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


@pytest.mark.parametrize("dev", DEVICES)
def test_router_goes_under_a_wall_with_vias(tmp_path, dev):
    b = bmod.load(_board(tmp_path))
    assert b.nets == ["A", "B"] and b.rules.clearance == 0.2
    r = Router(b, 0.1, dev)
    rep = r.run(iters=10, budget_s=60, log=lambda *_: None)
    assert rep["unrouted"] == 0
    segs, vias = r.items()
    a = [s for s in segs if s[5] == "A"]
    assert {s[4] for s in a} == {"F.Cu", "B.Cu"} and len([v for v in vias if v[2] == "A"]) == 2  # under the wall
    out = tmp_path / "out.kicad_pcb"
    write(b.path, out, segs, vias, b.rules)
    assert out.read_text().count("(segment") == len(segs) and "(net 1)" in out.read_text()


@pytest.mark.parametrize("dev", DEVICES)
def test_plane_net_fans_out_to_vias_and_prefers_to_keep_off_the_plane(tmp_path, dev):
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    plane = '(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    p = tmp_path / "p.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                 '(31 "B.Cu" signal)) (net 0 "") (net 1 "GND") (net 2 "S") '
                 f'{pad("G1", 3, 5, "GND", 1)} {pad("G2", 17, 5, "GND", 1)} {pad("S1", 3, 8, "S", 2)} {pad("S2", 17, 8, "S", 2)} '
                 f'{plane} {edge})')
    b = bmod.load(p)
    assert list(bmod.planes(b)) == ["GND"]
    r = Router(b, 0.1, dev)
    assert sum(1 for j in r.jobs if j.get("via_end")) == 2 and len(r.jobs) == 3  # 2 fan-outs + S1-S2
    fan = [j for j in r.jobs if j.get("via_end")][0]
    gx, gy = r.g.xy(*fan["dst"][:, 1:].T)
    assert ((abs(gx - 3) > 0.5) | (abs(gy - 5) > 0.5)).all()  # no via inside a passive's 1 mm pad

    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, vias = r.items()
    assert len([v for v in vias if v[2] == "GND"]) == 2
    assert all(s[4] != "In1.Cu" for s in segs)


def test_same_net_vias_closer_than_the_hole_rule_merge():
    from pcbroute.router.route import merge_vias
    segs = [(0, 0, 1, 0, "F.Cu", "G", .2), (1.2, 0, 2, 0, "F.Cu", "G", .2), (1.2, 0, 1.2, 1, "B.Cu", "G", .15)]
    vias = [(1, 0, "G"), (1.2, 0, "G"), (1.2, 0.2, "S"), (3, 0, "G")]
    s, v = merge_vias(segs, vias, 0.55, 0.6)
    assert v == [(1, 0, "G"), (1.2, 0.2, "S"), (3, 0, "G")]  # other nets and far vias stay
    assert {x for x in s if x not in segs} == {(1.2, 0, 1, 0, "F.Cu", "G", .2), (1.2, 0, 1, 0, "B.Cu", "G", .15)}
    assert merge_vias(segs, vias, 0.8, 0.25)[1] == vias  # 0.2 mm track, pads r 0.125 0.2 apart: no room, both stay
    assert merge_vias([], [(1, 0, "G"), (1.2, 0, "G")], 0.55, 0.6)[1] == [(1, 0, "G"), (1.2, 0, "G")]  # no track ends: kept


def test_slot_holes_custom_pad_offsets_and_plane_cuts(tmp_path):
    p = tmp_path / "s.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) (31 "B.Cu" signal)) '
                 '(net 0 "") (net 1 "GND") (net 2 "V")'
                 '(footprint "M" (layer "F.Cu") (at 10 10) (property "Reference" "M1") '
                 '(pad "" np_thru_hole oval (at 0 0) (size 1 2) (drill oval 1 2) (layers "*.Mask")) '
                 '(pad "5" smd custom (at 3 0) (size 1 1) (layers "F.Cu") (net 1 "GND") '
                 '(primitives (gr_poly (pts (xy 0 -0.5) (xy 2 -0.5) (xy 2 0.5) (xy 0 0.5)) (width 0))))'
                 '(pad "6" thru_hole oval (at 0 5 90) (size 3 1.6) (drill 1 (offset -0.8 0)) (layers "*.Cu") (net 1 "GND"))'
                 '(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '
                 '(polygon (pts (xy 1 1) (xy 2 1) (xy 2 2)))))'
                 '(zone (net 1) (net_name "GND") (layer "In1.Cu") (priority 0) (polygon (pts (xy 0 0) (xy 20 0) (xy 20 20) (xy 0 20))))'
                 '(zone (net 2) (net_name "V") (layer "In1.Cu") (priority 1) (polygon (pts (xy 0 0) (xy 5 0) (xy 5 5) (xy 0 5)))))')
    b = bmod.load(p)
    slot, cus, off = b.pads
    assert [round(v, 6) for v in (off.x, off.y, *off.hole_off)] == [10.0, 15.8, 0.0, -0.8]  # shape offset turns with the pad
    assert len(b.keepouts) == 1  # a keep-out inside a footprint (stored in board coordinates)
    assert slot.hole == (1.0, 2.0) and slot.npth
    assert (cus.x, cus.w) == (13.75, 2.5)  # bbox -0.5..2 around the anchor at x=13: centre +0.75
    assert [len(c) for _, _, c in bmod.planes(b)["GND"]] == [1]  # V's corner pour fills over the GND plane


def test_mask_opening_stroke_widens_it(tmp_path):
    p = tmp_path / "m.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (setup (solder_mask_min_width 0.1)) '
                 '(gr_rect (start 0 0) (end 2 2) (layer "B.Mask") (stroke (width 0.15) (type solid)) (fill solid)) '
                 '(gr_rect (start 3 0) (end 4 1) (layer "F.Mask") (width 0.2) (fill solid)) '
                 '(footprint "TP" (layer "F.Cu") (at 8 8) (fp_text reference "TP1") '
                 '(pad "1" smd circle (at 0 0) (size 0.8 0.8) (layers "F.Mask") (solder_mask_margin 0.05))))')
    b = bmod.load(p)
    assert [(s, w, o) for s, _, w, o in b.mask_openings] == [("B", 0.15, None), ("F", 0.2, None), ("F", 0.1, None)]
    assert b.rules.mask_web == 0.1
    assert [round(v, 6) for v in b.mask_openings[2][1][0]] == [7.6, 7.6]  # the mask-only pad's square


def test_net_tie_copper_keeps_vias_out_and_lets_its_own_nets_in(tmp_path):
    p = tmp_path / "n.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "G") (net 2 "H") '
                 '(footprint "NetTie" (layer "F.Cu") (at 10 10 90) (fp_text reference "NT1") '
                 '(fp_poly (pts (xy -0.5 -0.25) (xy 0.5 -0.25) (xy 0.5 0.25) (xy -0.5 0.25)) (stroke (width 0)) (fill solid) (layer "F.Cu")) '
                 '(pad "1" smd circle (at -0.5 0 90) (size 0.5 0.5) (layers "F.Cu") (net 1 "G")) '
                 '(pad "2" smd circle (at 0.5 0 90) (size 0.5 0.5) (layers "F.Cu") (net 2 "H"))) '
                 '(footprint "R" (layer "F.Cu") (at 5 5) (fp_text reference "R1") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "G"))) '
                 '(footprint "R" (layer "F.Cu") (at 15 15) (fp_text reference "R2") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 2 "H"))))')
    b = bmod.load(p)
    (layer, poly, _, nets), = b.copper_shapes
    assert layer == "F.Cu" and sorted(nets) == ["G", "H"] and [round(v, 6) for v in poly[0]] == [9.75, 10.5]
    from pcbroute.router.grid import BLOCKED, Grid
    g = Grid(b, 0.05)
    G = g.net_id["G"]
    assert g.owner_v[(0, *g.cell(10, 10))] == BLOCKED             # no via (hole) in the tie's copper
    assert g.owner_t[(0, 0, *g.cell(10, 10.5))] == G           # G's pad (local -0.5, 0 turned 90) stays reachable for G
    assert g.owner_t[(0, 0, *g.cell(10.6, 10))] == BLOCKED     # beside the copper, clear of both pads: no tracks


@pytest.mark.parametrize("dev", DEVICES)
def test_fine_pitch_pin_escapes_with_a_narrow_track(tmp_path, dev):
    import numpy as np
    pad = lambda ref, x, y, net, code, w, h: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                              f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu") (net {code} "{net}")))')
    row = [("X", 1, 9.5, 5), ("Y", 2, 10.0, 10), ("Z", 3, 10.5, 15)]  # 0.3 mm pins at 0.5 mm pitch, 0.2 mm gaps
    pads = " ".join(pad(f"U{c}", x, 10, n, c, 0.3, 1.5) + pad(f"T{c}", fx, 3, n, c, 1, 1) for n, c, x, fx in row)
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 15"), ("20 15", "0 15"), ("0 15", "0 0")])
    p = tmp_path / "f.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "X") (net 2 "Y") '
                 f'(net 3 "Z") {pads} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_track_width": 0.15}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]}}))
    b = bmod.load(p)
    assert (b.rules.track, b.rules.neck) == (0.25, 0.15)
    r = Router(b, 0.056, dev)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, _ = r.items()
    y = [s for s in segs if s[5] == "Y" and s[4] == "F.Cu"]
    assert any(s[6] == 0.15 for s in y)
    for x1, y1, x2, y2, _, _, w in y:  # exact clearance to the neighbour pins
        t = np.linspace(0, 1, 200)
        px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        for cx in (9.5, 10.5):
            qx, qy = np.abs(px - cx) - 0.15, np.abs(py - 10) - 0.75
            d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
            assert d.min() - w / 2 >= 0.2 - 1e-6


@pytest.mark.parametrize("dev", DEVICES)
def test_zero_slack_pins_get_exact_staggered_escapes(tmp_path, dev):
    import numpy as np
    from pcbroute.router.escape import _seg_seg
    # RP2040-style: 0.2 mm pins at 0.4 mm pitch, 0.2 mm clearance, 0.2 mm minimum width -> only the pin axis is legal
    xs = [10 + (i - 3) * 0.4 for i in range(7)]
    pins = " ".join(f'(pad "{i + 1}" smd rect (at {(i - 3) * 0.4:.1f} 0) (size 0.2 0.875) (layers "F.Cu") (net {i + 1} "N{i}"))'
                    for i in range(7))
    chip = f'(footprint "QFN" (layer "F.Cu") (at 10 10) (property "Reference" "U1") {pins} (pad "8" smd rect (at 0 2) (size 3 2) (layers "F.Cu")))'
    far = " ".join(f'(footprint "R" (layer "F.Cu") (at {10 + (i - 3) * 1.5} 3) (property "Reference" "T{i}") '
                   f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {i + 1} "N{i}")))' for i in range(7))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 15"), ("20 15", "0 15"), ("0 15", "0 0")])
    p = tmp_path / "q.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") '
                 + " ".join(f'(net {i + 1} "N{i}")' for i in range(7)) + f' {chip} {far} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_track_width": 0.2}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]}}))
    b = bmod.load(p)
    assert abs(b.rules.neck - 0.2) < 1e-9
    r = Router(b, 0.056, dev)
    inner = {q for q, pd in enumerate(b.pads) if pd.ref == "U1" and pd.num in "23456"}  # (the row's end pins
    assert inner <= set(r.g.escapes)  # have a legal cell on their open side: no escape needed)
    assert r.run(iters=20, budget_s=120, log=lambda *_: None)["unrouted"] == 0
    segs, _ = r.items()
    for i, x in enumerate(xs):  # every pin is reached: a track ends on its pad, an escaped one at its centre
        on_pad = [s for s in segs if s[4] == "F.Cu" and s[5] == f"N{i}" and any(
            abs(px - x) <= 0.1 + 1e-9 and abs(py - 10) <= 0.4375 + 1e-9 for px, py in (s[:2], s[2:4]))]
        assert on_pad and (i in (0, 6) or any((x, 10) in (s[:2], s[2:4]) for s in on_pad))
    pinpads = [(x, f"N{i}") for i, x in enumerate(xs)]
    t = np.linspace(0, 1, 400)
    for x1, y1, x2, y2, lay, net, w in segs:
        if lay != "F.Cu":
            continue
        px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        for cx, n in pinpads:  # exact clearance to the other pins
            if n != net:
                qx, qy = np.abs(px - cx) - 0.1, np.abs(py - 10) - 0.4375
                d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
                assert d.min() - w / 2 >= 0.2 - 1e-6
    f = [s for s in segs if s[4] == "F.Cu"]
    for a in f:  # and between tracks of different nets
        for c in f:
            if a[5] < c[5]:
                gap = _seg_seg(np.array(a[:2]), np.array(a[2:4]), np.array(c[:2]), np.array(c[2:4]))
                assert gap - (a[6] + c[6]) / 2 >= 0.2 - 1e-6, (a, c)


@pytest.mark.parametrize("dev", DEVICES)
def test_search_does_not_start_on_a_blocked_source(tmp_path, dev):
    # hard routing: a terminal cell inside another net's footprint must not be a free start
    import numpy as np
    from pcbroute.router import grid
    g = Router(bmod.load(_board(tmp_path)), 0.1, dev).g
    job = {"net": 0, "win": (0, 20, 0, 20), "src": np.array([[0, 5, 5]]), "dst": np.array([[0, 5, 15]])}
    C, CV = torch.ones((1, g.L, 20, 20), device=dev), torch.full((1, 20, 20), 50.0, device=dev)
    assert grid.search(g, [job], C, CV)[0] is not None
    C[0, 0, 5, 5] = float("inf")
    assert grid.search(g, [job], C, CV)[0] is None


@pytest.mark.parametrize("dev", DEVICES)
def test_cheap_through_hole_via_only_where_every_layer_is_free(tmp_path, dev):
    # the search does not check the layer a via lands on; a via in an own through-hole pad costs ~nothing and
    # skips the via rules, so it must not be offered where another net's footprint covers the pad on a layer
    # (pico-ice: a GND via in a header pin left B.Cu inside /ICE_3's footprint)
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "h.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 '(footprint "J" (layer "F.Cu") (at 5 5) (property "Reference" "J1") (pad "1" thru_hole circle (at 0 0) '
                 '(size 1.7 1.7) (drill 1) (layers "*.Cu") (net 1 "A"))) '
                 '(footprint "R" (layer "F.Cu") (at 15 5) (property "Reference" "R1") (pad "1" smd rect (at 0 0) '
                 f'(size 1 1) (layers "F.Cu") (net 1 "A"))) {edge})')
    r = Router(bmod.load(p), 0.1, dev)
    j, g = r.jobs[0], r.g
    i0, _, j0, _ = j["win"]
    ci, cj = g.cell(5, 5)
    _, CV = r._costs([j], 1.0, hard=True)
    assert CV[0, ci - i0, cj - j0] == 0.5
    r.occ_t.view(g.L, g.H, g.W)[1, ci - 1:ci + 2, cj - 1:cj + 2] += 1  # another net's footprint on B.Cu only
    r.occ_v.view(g.H, g.W)[ci - 1:ci + 2, cj - 1:cj + 2] += 1
    _, CV = r._costs([j], 1.0, hard=True)
    assert torch.isinf(CV[0, ci - i0, cj - j0]) and CV[0, ci - i0 + 4, cj - j0] == 0.5


def test_scan_relaxation_matches_the_plain_one():
    from pcbroute.router import grid, sweep
    D = torch.full((3, 2, 70, 50), float("inf"), device="cuda" if torch.cuda.is_available() else "cpu")
    if not sweep.available(D):
        pytest.skip("needs CUDA + Triton")
    g = torch.Generator(device=D.device).manual_seed(0)
    C = torch.rand(D.shape, generator=g, device=D.device) * 5 + 1
    C[torch.rand(D.shape, generator=g, device=D.device) < 0.25] = float("inf")
    D[:, 0, 35, 25] = 0
    pp = torch.nn.functional.pad(torch.isfinite(C), (1, 1, 1, 1), value=False)  # the corner rule, as grid.search
    ok = {(dy, dx): pp[..., 1 - dy:71 - dy, 1:51] & pp[..., 1:71, 1 - dx:51 - dx] for dy, dx, _ in grid.DIRS[4:]}
    step = {(dy, dx): C if not (dy and dx) else torch.where(ok[(dy, dx)], ln * C, float("inf")) for dy, dx, ln in grid.DIRS}
    CV = torch.full((3, 1, 70, 50), 20.0, device=D.device)
    a, b = D.clone(), D.clone()
    na, nb = grid.relax(a, step, CV, 10_000, scan=False), grid.relax(b, C, CV, 10_000, scan=True)  # scans: C itself
    assert torch.allclose(a, b, rtol=1e-5) and torch.isfinite(a).sum() > 1000 and nb < na


def test_relax_stops_at_the_deadline(monkeypatch):
    """Project review: the budget was only checked between negotiation rounds; one CPU search could run 100 s past a
    60 s budget. Past grid.DEADLINE the plain relaxation stops within 8 rounds (unreached targets: unrouted)."""
    from pcbroute.router import grid
    D = torch.full((1, 1, 400, 400), float("inf"))
    D[0, 0, 0, 0] = 0
    C = torch.ones_like(D)
    step = {(dy, dx): C for dy, dx, _ in grid.DIRS}
    CV = torch.full((1, 1, 400, 400), 20.0)
    monkeypatch.setattr(grid, "DEADLINE", 0.0)  # long past
    assert grid.relax(D.clone(), step, CV, 10_000, scan=False) == 8
    monkeypatch.setattr(grid, "DEADLINE", None)
    assert grid.relax(D.clone(), step, CV, 10_000, scan=False) > 300  # the far corner is ~400 rounds away


def test_blocked_connection_rips_the_one_in_its_way(tmp_path):
    # a keep-out wall with a one-track gap: Y can only pass through the gap; B fits through it or over the wall's
    # top end. B is routed first (net order) and takes the gap; Y then rips B, and B goes over the top.
    pad = lambda ref, x, y, net, code, s: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                           f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {code} "{net}")))')
    wall = lambda y0, y1: (f'(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '  # noqa: E731
                           f'(polygon (pts (xy 9.5 {y0}) (xy 10.5 {y0}) (xy 10.5 {y1}) (xy 9.5 {y1}))))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 20"), ("20 20", "0 20"), ("0 20", "0 0")])
    p = tmp_path / "r.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "B") (net 2 "Y") '
                 f'{pad("Y1", 5, 11, "Y", 2, 1)} {pad("Y2", 15, 11, "Y", 2, 1)} {pad("B1", 5, 12.5, "B", 1, 0.6)} '
                 f'{pad("B2", 15, 12.5, "B", 1, 0.6)} {wall(0, 10.7)} {wall(11.3, 15)} {edge})')
    r = Router(bmod.load(p), 0.05, "cpu")
    r._grow = lambda j: False  # (a wider window finds Y the way over the top: this is about ripping)
    blockers, orig = [], r._blockers
    r._blockers = lambda j: blockers.append(r.b.nets[j["net"]]) or orig(j)
    assert r.run(iters=0, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    assert blockers == ["Y"]
    at_wall = {r.b.nets[j["net"]]: [r.g.xy(c[1], c[2])[1] for c in j["path"] if abs(r.g.xy(c[1], c[2])[0] - 10) < 0.03]
               for j in r.jobs}
    assert all(10.7 < y < 11.3 for y in at_wall["Y"]) and all(y > 15 for y in at_wall["B"])


@pytest.mark.parametrize("dev", DEVICES)
def test_netclass_clearance_is_kept_between_classes(tmp_path, dev):
    import numpy as np
    pad = lambda ref, x, y, net, code, s: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                           f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "c.kicad_pcb"
    # HV runs from x=3 to 17 at y=5; D's pad sits 0.275 mm from HV's straight line: fine for Default, not for HV
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "D") '
                 f'(net 2 "HV1") (net 3 "K") {pad("H1", 3, 5, "HV1", 2, 1)} {pad("H2", 17, 5, "HV1", 2, 1)} '
                 f'{pad("D1", 10, 5.6, "D", 1, 0.4)} {pad("D2", 10, 9, "D", 1, 0.4)} {pad("K1", 2, 10, "K", 3, 0.4)} '
                 f'{pad("K2", 4, 10, "K", 3, 0.4)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}, {"name": "HV", "clearance": 0.5},
                    {"name": "Old", "clearance": 0.3, "nets": ["K"]}],
        "netclass_patterns": [{"netclass": "HV", "pattern": "HV*"}], "netclass_assignments": {"D": "Default"}}}))
    b = bmod.load(p)
    assert (b.rules.clearance, b.rules.clr("HV1"), b.rules.clr("D"), b.rules.clr("K")) == (0.2, 0.5, 0.2, 0.3)
    r = Router(b, 0.05, dev)
    assert r.g.classes == [0.2, 0.3, 0.5]
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, _ = r.items()
    for x1, y1, x2, y2, _, n, w in (s for s in segs if s[5] == "HV1"):
        t = np.linspace(0, 1, 400)
        px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        qx, qy = np.abs(px - 10) - 0.2, np.abs(py - 5.6) - 0.2
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
        assert d.min() - w / 2 >= 0.5 - 1e-6


def test_thermal_pad_fans_out_through_its_own_pad(tmp_path):
    pins = " ".join(f'(pad "{k + 1}" smd rect (at {-1.6 if k < 4 else 1.6} {-0.75 + 0.5 * (k % 4)}) (size 0.6 0.25) '
                    f'(layers "F.Cu") (net {k + 3} "S{k}"))' for k in range(8))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "q.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                 '(31 "B.Cu" signal)) (net 0 "") (net 1 "GND") '
                 f'(footprint "QFN" (layer "F.Cu") (at 10 5) (property "Reference" "U1") {pins} '
                 '(pad "9" smd rect (at 0 0) (size 2 2) (layers "F.Cu") (net 1 "GND"))) '
                 '(footprint "R" (layer "F.Cu") (at 3 5) (property "Reference" "R1") (pad "1" smd rect (at 0 0) (size 1 1) '
                 '(layers "F.Cu") (net 1 "GND"))) '
                 '(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10)))) '
                 f'{edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    ep = next(j for j in r.jobs if j.get("via_end") and r.b.pads[j["pads"][0]].num == "9")
    gx, gy = r.g.xy(*ep["dst"][:, 1:].T)
    assert ((abs(gx - 10) < 0.9) & (abs(gy - 5) < 0.9)).any()  # via-in-pad allowed in an IC's exposed pad


def test_custom_pad_is_its_shapes_not_their_bounding_box(tmp_path):
    p = tmp_path / "a.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "ANT") (net 2 "S") '
                 '(footprint "AE" (layer "F.Cu") (at 10 10) (fp_text reference "AE1") '
                 '(pad "1" smd custom (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net 1 "ANT") (options (anchor rect)) '
                 '(primitives (gr_line (start 0 0) (end 5 0) (width 0.2)) (gr_line (start 5 0) (end 5 4) (width 0.2))))) '
                 '(footprint "R" (layer "F.Cu") (at 2 2) (fp_text reference "R1") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "ANT"))) '
                 '(footprint "R" (layer "F.Cu") (at 2 8) (fp_text reference "R2") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 2 "S"))) '
                 '(footprint "R" (layer "F.Cu") (at 18 18) (fp_text reference "R3") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 2 "S"))))')
    b = bmod.load(p)
    ae = next(q for q in b.pads if q.ref == "AE1")
    assert (round(ae.w, 6), round(ae.h, 6)) == (5.35, 4.35) and len(ae.prims) == 3
    from pcbroute.router.grid import FREE, Grid
    g = Grid(b, 0.05)
    A = g.net_id["ANT"]
    assert g.owner_t[(0, 0, *g.cell(11, 13))] == FREE   # inside the bounding box, far from the copper
    assert g.owner_t[(0, 0, *g.cell(12.5, 10))] == A     # on the first line
    assert g.owner_t[(0, 0, *g.cell(15, 12))] == A       # on the second


def test_footprint_mask_opening_keeps_its_pad_reachable(tmp_path):
    p = tmp_path / "o.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "V") (net 2 "W") '
                 '(footprint "DFN" (layer "F.Cu") (at 10 10) (fp_text reference "U8") '
                 '(pad "1" smd rect (at 0 0) (size 0.6 0.3) (layers "F.Cu") (net 1 "V")) '
                 '(pad "2" smd rect (at 0 1) (size 0.6 0.3) (layers "F.Cu") (net 2 "W")) '
                 '(fp_poly (pts (xy -0.5 -0.4) (xy 1.5 -0.4) (xy 1.5 0.4) (xy -0.5 0.4)) (layer "F.Mask") (width 0) (fill solid))) '
                 '(footprint "R" (layer "F.Cu") (at 15 3) (fp_text reference "R2") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 2 "W"))) '
                 '(footprint "R" (layer "F.Cu") (at 15 15) (fp_text reference "R1") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "V"))))')
    b = bmod.load(p)
    assert [o for *_, o in b.mask_openings] == [("V",)]  # pad 2 (W) is outside this opening
    from pcbroute.router.grid import BLOCKED, Grid
    g = Grid(b, 0.05)
    assert g.owner_t[(0, 0, *g.cell(10, 10))] == g.net_id["V"]  # the pad its opening exposes
    assert g.owner_t[(0, 0, *g.cell(11.2, 10))] == g.net_id["V"]  # the opening's ring belongs to its pad's net
    assert g.owner_t[(0, 0, *g.cell(10, 11))] != g.net_id["V"]      # (W's pad, outside it, is not V's)


def test_plane_cut_by_a_track_gets_its_island_reconnected(tmp_path):
    import numpy as np
    tht = lambda ref, x, y: (f'(footprint "TP" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                             f'(pad "1" thru_hole circle (at 0 0) (size 1.5 1.5) (drill 0.8) (layers "*.Cu") (net 1 "GND")))')
    smd = lambda ref, x, y: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                             f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net 2 "S")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "k.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                 '(31 "B.Cu" signal)) (net 0 "") (net 1 "GND") (net 2 "S") '
                 f'{tht("G1", 3, 5)} {tht("G2", 17, 5)} {tht("G3", 15, 2)} {smd("S1", 10, 0.6)} {smd("S2", 10, 9.4)} '
                 '(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10)))) '
                 f'{edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    s = next(j for j in r.jobs if r.b.nets[j["net"]] == "S")
    i0, i1 = r.g.cell(10, -1)[0], r.g.cell(10, 11)[0]
    jc = r.g.cell(6, 5)[1]
    s["path"] = np.array([[1, i, jc] for i in range(i0, i1)])  # S down In1 at x = 6: the GND plane cut in two
    r._refresh({s["net"]})
    n = len(r.jobs)
    r._repair_planes(time.monotonic() - 1000, 60)  # over budget: G1 stays stranded, nothing is added or ripped
    assert len(r.jobs) == n and s["path"] is not None
    r._repair_planes(time.monotonic(), 60)
    new = r.jobs[n:]
    assert [r.b.pads[j["pads"][0]].ref for j in new] == ["G1"] and new[0]["path"] is not None  # G2 + G3: the main side


def test_custom_rules_raise_clearances_and_copper_text_is_copper(tmp_path):
    pad = lambda ref, x, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                                     f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    p = tmp_path / "d.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "D") (net 2 "POE1") (net 3 "GND") '
                 + " ".join(pad(f"R{i}", 2 * i, n, c) for i, (n, c) in enumerate([("D", 1), ("D", 1), ("POE1", 2), ("POE1", 2), ("GND", 3), ("GND", 3)]))
                 + ' (gr_text "AB\\nC" (at 10 10) (layer "F.Cu") (effects (font (size 1 1) (thickness 0.15)))))')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2}, {"name": "PoE", "clearance": 0.2}],
        "netclass_patterns": [{"netclass": "PoE", "pattern": "POE*"}]}}))
    p.with_suffix(".kicad_dru").write_text(
        '(version 1)\n# PoE keeps away from the rest\n'
        '(rule clearance_PoE (condition "A.NetClass == \'Default\' && B.NetClass == \'PoE\'") (constraint clearance (min 0.5mm)))\n'
        '(rule "holes" (constraint hole_clearance (min 0.3mm)) (condition "A.NetName == \'GND\'"))\n'
        '(rule relax (condition "A.NetName == \'D\'") (constraint clearance (min 2mil)))\n'
        '(rule "via to track" (constraint clearance (min 0.25mm)) (condition "A.Type == \'via\' && B.Type == \'track\'"))\n'
        '(rule tracks (constraint clearance (min 0.22mm)) (condition "A.Type == \'track\' && B.Type == A.Type"))\n'
        '(rule vv (constraint hole_to_hole (min 0.5mm)) (condition "A.Type == \'via\' && B.Type == \'via\'"))\n'
        '(rule "Track-edge clearance" (condition "A.Type == \'Track\'") (constraint edge_clearance (min 0.8mm)))\n'
        '(rule pad_clearance (condition "A.Pad_Type == \'SMD\'") (constraint clearance (min 0.27mm)))\n'
        '(rule audio (condition "A.NetName == \'GND\' && A.Type != \'Pad\' && B.Type != \'Pad\'") (constraint clearance (min 0.4mm)))\n')
    b = bmod.load(p)
    assert (b.rules.clr("POE1"), b.rules.clr("D"), b.rules.clr("GND"), b.rules.hole_clearance) == (0.2, 0.2, 0.4, 0.3)
    assert [b.rules.between("POE1", n) for n in ("D", "GND", "POE1")] == [0.5, 0.5, 0]  # (the two classes, not all nets)
    assert (b.rules.clr_pad("GND"), b.rules.between("POE1", "D", pad=True)) == (0.2, 0.5)  # (clearbell: not against pads)
    assert b.rules.pair_clr == {"track/via": 0.25, "track/track": 0.22, "pad/track": 0.27, "pad/via": 0.27} \
        and b.rules.hole_to_hole == 0.5 and b.rules.edge == 0.8  # (default 0.5; zynq-som-pinguz: SMD pads 0.127)
    (layer, poly, th, nets), = b.copper_shapes
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    assert (layer, th, nets) == ("F.Cu", 0.15, ()) and (round(min(xs), 6), round(max(xs), 6)) == (8.85, 11.15) and (round(min(ys), 6), round(max(ys), 6)) == (8.4, 11.6)


def test_via_keeps_the_minimum_annular_ring(tmp_path):
    p = tmp_path / "v.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)))')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_via_annular_width": 0.15, "min_through_hole_diameter": 0.4}}},
        "net_settings": {"classes": [{"name": "Default", "via_diameter": 0.6, "via_drill": 0.3}]}}))
    r = bmod.load(p).rules
    assert (r.via_drill, round(r.via_d, 6)) == (0.4, 0.7)  # 0.4 hole + 2 x 0.15 ring
    assert r.edge == 0.5  # unset: KiCad's default
    p.with_suffix(".kicad_pro").write_text(json.dumps({  # a 0.8 mm class via, minimums that allow 0.5 / 0.3; edge 0
        "board": {"design_settings": {"rules": {"min_via_annular_width": 0.05, "min_via_diameter": 0.4,
                                                "min_copper_edge_clearance": 0.0}}},
        "net_settings": {"classes": [{"name": "Default", "via_diameter": 0.8, "via_drill": 0.4}]}}))
    r = bmod.load(p).rules
    assert (r.via_d, r.via_drill, r.edge) == (0.5, 0.3, 0.3)  # (eurorack-pmod)


def test_outlines_with_arcs_are_read(tmp_path):
    p = tmp_path / "ko.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) '
                 '(zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '
                 '(polygon (pts (arc (start 9 10) (mid 10 9) (end 11 10)) (arc (start 11 10) (mid 10 11) (end 9 10))))))')
    (lays, no_t, no_v, poly), = bmod.load(p).keepouts
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    assert lays == ("F.Cu", "B.Cu") and no_t and len(poly) > 20 and (round(min(xs), 3), round(max(ys), 3)) == (9.0, 11.0)


def test_review_fixes_footprints_planes_holes_and_stale_fills(tmp_path):
    """Review points Q1, Q5, Q6, Q10 (docs/history/M10_REVIEW.md)."""
    from pcbroute.router.grid import BLOCKED, Grid
    from pcbroute.router.route import write
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "r.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                 '(31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") (net 3 "C") '
                 # a net tie with a blank reference, and another blank-reference part on net C
                 '(footprint "NT" (layer "F.Cu") (at 5 5) (fp_text reference "") (net_tie_pad_groups "1, 2") '
                 '(fp_poly (pts (xy -0.5 -0.25) (xy 0.5 -0.25) (xy 0.5 0.25) (xy -0.5 0.25)) (fill solid) (layer "F.Cu")) '
                 '(pad "1" smd rect (at -0.5 0) (size 0.4 0.4) (layers "F.Cu") (net 1 "A")) '
                 '(pad "2" smd rect (at 0.5 0) (size 0.4 0.4) (layers "F.Cu") (net 2 "B"))) '
                 '(footprint "TP" (layer "F.Cu") (at 15 5) (fp_text reference "") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 3 "C"))) '
                 '(footprint "TP" (layer "F.Cu") (at 3 8) (fp_text reference "TP2") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A"))) '
                 # a plated pad that lists the outer layers only
                 '(footprint "J" (layer "F.Cu") (at 10 8) (fp_text reference "J1") '
                 '(pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 1) (layers "F.Cu" "B.Cu") (net 3 "C"))) '
                 # a GND-less plane on In1 for net A, and a keep-out without pour over part of it
                 '(zone (net 1) (net_name "A") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))) '
                 '(filled_polygon (layer "In1.Cu") (pts (xy 0 0) (xy 20 0) (xy 20 10)))) '
                 '(zone (net 0) (net_name "") (layer "In1.Cu") (keepout (tracks allowed) (vias allowed) (copperpour not_allowed)) '
                 '(polygon (pts (xy 12 0) (xy 20 0) (xy 20 10) (xy 12 10)))) '
                 f'{edge})')
    b = bmod.load(p)
    assert sorted(b.copper_shapes[0][3]) == ["A", "B"]  # the tie's own nets only, not C from the other blank ref
    g = Grid(b, 0.1)
    j1 = next(q for q in b.pads if q.ref == "J1")
    assert "In1.Cu" in j1.layers and g.owner_t[(0, 1, *g.cell(10, 8))] == g.net_id["C"]  # plated: copper on every layer (KiCad)
    assert g.plane_layers[g.net_id["A"]][1][g.cell(16, 5)] == False  # noqa: E712  no pour inside the keep-out
    assert g.plane_layers[g.net_id["A"]][1][g.cell(6, 5)] == True    # noqa: E712
    r = Router(b, 0.1, "cpu")
    paths = [j["path"] for j in r.jobs]
    r._repair_planes(time.monotonic() - 1000, 60)  # over budget: nothing may change
    assert [j["path"] for j in r.jobs] == paths
    out = tmp_path / "o.kicad_pcb"
    write(p, out, [], [], b.rules)
    assert "filled_polygon" not in out.read_text() and "(zone" in out.read_text()


def test_quality_metrics_compare_with_the_designer(tmp_path):
    from pcbroute.router.route import design_stats
    p = _board(tmp_path)
    t = p.read_text()
    p.write_text(t[:t.rfind(")")] + ' (segment (start 3 5) (end 7 5) (width 0.25) (layer "F.Cu") (net 1)) '
                 '(arc (start 7 5) (mid 8 6) (end 9 5) (width 0.25) (layer "F.Cu") (net 1)) '
                 '(via (at 9 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1)))')
    d = design_stats(p)
    assert d["vias"] == 1 and abs(d["length_mm"] - (4 + 3.14159)) < 0.05  # a 4 mm segment + a half circle of r 1
    assert d["width"] == {"A": 0.25}
    b = bmod.load(p)
    r = Router(b, 0.1, "cpu")
    r.run(iters=10, budget_s=60, log=lambda *_: None)
    q = r.quality(*r.items())
    assert q["vias"] == 2 and 13 < q["length_mm"] < 25 and q["neck_share"] == 0 and q["netclass_wider"] == []


def test_copper_in_a_non_tie_footprint_is_no_nets_and_edge_defaults_to_kicads(tmp_path):
    p = tmp_path / "sj.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") '
                 '(footprint "SolderJumper" (layer "F.Cu") (at 10 10) (fp_text reference "SJ1") '
                 '(fp_poly (pts (xy -0.2 -0.5) (xy 0.2 -0.5) (xy 0.2 0.5) (xy -0.2 0.5)) (fill solid) (layer "F.Cu")) '
                 '(pad "1" smd rect (at -0.6 0) (size 0.4 1) (layers "F.Cu") (net 1 "A")) '
                 '(pad "2" smd rect (at 0.6 0) (size 0.4 1) (layers "F.Cu") (net 2 "B"))))')
    b = bmod.load(p)
    assert b.copper_shapes[0][3] == () and b.rules.edge == 0.5


def test_same_net_vias_keep_the_hole_rule_while_routing():
    import numpy as np
    from pcbroute.router.route import Router
    r = Router.__new__(Router)  # only the hole helpers: no board needed
    r.dev, n, hole = "cpu", 4, 3.5
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    r.hole_off = np.stack(np.nonzero((xx * xx + yy * yy < hole * hole) & ((xx != 0) | (yy != 0))), 1) - n
    r.hole_r2, r.tht_np, r._nv = hole * hole, np.full((20, 20), -1), {}
    r.occ_t, r.occ_v = torch.zeros(2 * 20 * 20), torch.zeros(20 * 20)
    r.g, r.vgrow = type("G", (), {"H": 20, "W": 20, "net_cls": np.zeros(1, int)})(), [0]
    job = lambda i, j: {"net": 0, "win": (0, 20, 0, 20), "path": np.array([[0, i, j], [1, i, j]]), "via_end": False}  # noqa: E731
    a, d, c = job(5, 5), job(5, 5), job(5, 12)  # a and d share one via; c is far
    r.by_net, r.jobs = {0: [a, d, c]}, [a, d, c]
    assert [len(x) for x in r.all_conflicts()] == [0, 0, 0]
    c["path"] = np.array([[0, 5, 7], [1, 5, 7]])  # c's via 2 cells from the shared one
    assert all(len(x) for x in r.all_conflicts())
    near = {tuple(x) for x in r._same_net_holes(c).tolist()}
    assert (5, 6) in near and (5, 5) not in near  # beside the shared via, but the via cell itself may be reused


@pytest.mark.parametrize("dev", DEVICES)
def test_power_netclass_runs_wide_and_keeps_clearance(tmp_path, dev):
    import numpy as np
    pad = lambda ref, x, y, net, code, s: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                           f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "w.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "D") (net 2 "VBUS") '
                 f'{pad("P1", 3, 6, "VBUS", 2, 1.5)} {pad("P2", 17, 6, "VBUS", 2, 1.5)} {pad("D1", 10, 6.75, "D", 1, 0.5)} '
                 f'{pad("D2", 10, 10, "D", 1, 0.5)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}, {"name": "Power", "clearance": 0.2, "track_width": 0.8}],
        "netclass_patterns": [{"netclass": "Power", "pattern": "VBUS"}]}}))
    b = bmod.load(p)
    assert b.rules.net_width == {"VBUS": 0.8}
    r = Router(b, 0.05, dev)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, _ = r.items()
    v = [s for s in segs if s[5] == "VBUS"]
    assert max(s[6] for s in v) == 0.8
    # D1's edge is 0.5 from VBUS's straight line: a 0.8 mm track must detour or narrow there
    for x1, y1, x2, y2, _, _, w in v:  # exact clearance to D1 at the width each piece really has
        t = np.linspace(0, 1, 400)
        px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        qx, qy = np.abs(px - 10) - 0.25, np.abs(py - 6.75) - 0.25
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
        assert d.min() - w / 2 >= 0.2 - 1e-6


def test_improve_pass_shortens_a_detour(tmp_path):
    import numpy as np
    pad = lambda ref, x, y: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                             f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "i.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'{pad("A1", 3, 5)} {pad("A2", 10, 5)} {pad("A3", 17, 5)} {edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    assert r.run(iters=5, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    j = next(x for x in r.jobs if {r.b.pads[q].ref for q in x["pads"]} == {"A1", "A2"})
    a, c = j["path"][0], j["path"][-1]
    top = r.g.cell(0, 8)[0]  # a detour up to y = 8 and back
    up = [[0, i, a[2]] for i in range(a[1], top - 1, -1 if top < a[1] else 1)]
    across = [[0, top, x] for x in range(a[2], c[2] + 1)] if c[2] >= a[2] else [[0, top, x] for x in range(a[2], c[2] - 1, -1)]
    down = [[0, i, c[2]] for i in range(top, c[1] + 1)] if c[1] >= top else [[0, i, c[2]] for i in range(top, c[1] - 1, -1)]
    j["path"] = np.array(up + across[1:] + down[1:])
    r._refresh({j["net"]})
    detour = r._cost(j["path"], j)
    assert r._improve(time.monotonic(), 60) >= 1 and r._cost(j["path"], j) < detour - 20


def test_plane_fill_reads_kicads_islands(tmp_path):
    from pcbroute.router.route import plane_fill
    p = tmp_path / "f.kicad_pcb"
    pad = lambda ref, x: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                          f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "GND")))')
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) (31 "B.Cu" signal)) '
                 f'(net 0 "") (net 1 "GND") {pad("R1", 2)} {pad("R2", 8)} '
                 '(gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts")) '
                 '(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 10 0) (xy 10 10) (xy 0 10))) '
                 '(filled_polygon (layer "In1.Cu") (pts (xy 0 0) (xy 6 0) (xy 6 10) (xy 0 10))) '
                 '(filled_polygon (layer "In1.Cu") (pts (xy 8 0) (xy 10 0) (xy 10 10) (xy 8 10)))))')
    assert plane_fill(p) == {"GND@In1.Cu": {"main": 0.6, "islands": 2}}


def _net_split(r, k) -> bool:
    """True if net k's pads are not all joined by its paths (grid terms: 8-neighbours per layer, vias, THT pads)."""
    import numpy as np
    from scipy import ndimage
    g, jobs = r.g, r.by_net[k]
    P = np.concatenate([g.pad_cells[q] for j in jobs for q in set(j["pads"])] + [j["path"] for j in jobs])
    m = np.zeros((g.L, g.H, g.W), bool)
    m[P[:, 0], P[:, 1], P[:, 2]] = True
    labs, off = [], 0
    for l in range(g.L):
        lab, n = ndimage.label(m[l], structure=np.ones((3, 3), int))
        labs.append(np.where(lab > 0, lab + off, 0))
        off += n
    lab, parent = np.stack(labs), list(range(off + 1))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    for j in jobs:
        for v in r._vias(j):
            ids = [int(x) for x in lab[:, v[1], v[2]] if x > 0]
            for x in ids[1:]:
                parent[find(x)] = find(ids[0])
    return len({find(int(lab[tuple(g.pad_cells[q][0])])) for j in jobs for q in j["pads"]}) > 1


def test_improve_pass_keeps_every_net_connected(tmp_path):
    pad = lambda ref, x, y: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                             f'(pad "1" smd rect (at 0 0) (size 0.8 0.8) (layers "F.Cu") (net 1 "A")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 20"), ("20 20", "0 20"), ("0 20", "0 0")])
    p = tmp_path / "s.kicad_pcb"
    pts = [(10, 10), (3, 4), (17, 4), (3, 16), (17, 16)]  # a star: MST edges meet at the middle pad, Steiner can do better
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 + " ".join(pad(f"A{i}", x, y) for i, (x, y) in enumerate(pts)) + f" {edge})")
    r = Router(bmod.load(p), 0.1, "cpu")
    rep = r.run(iters=10, budget_s=120, log=lambda *_: None)
    assert rep["unrouted"] == 0 and rep["improved"] >= 1
    assert not any(_net_split(r, k) for k in r.by_net)


def test_window_grows_when_the_only_way_is_outside_it(tmp_path):
    # A1-A2 across a keep-out wall whose only gap (y 17.5-19) lies far outside A's first window (y ~2-8)
    pad = lambda ref, x: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                          f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A")))')
    wall = ('(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '
            '(polygon (pts (xy 9.5 0) (xy 10.5 0) (xy 10.5 17.5) (xy 9.5 17.5))))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 20"), ("20 20", "0 20"), ("0 20", "0 0")])
    p = tmp_path / "g.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'{pad("A1", 4)} {pad("A2", 16)} {wall} {edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    assert r.run(iters=10, budget_s=120, log=lambda *_: None)["unrouted"] == 0 and r.jobs[0].get("grown", 0) >= 1


def test_quality_score_reads_pairs_reference_power_and_shape(tmp_path):
    from pcbroute.router.quality import score
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net {code} "{net}")))')
    seg = lambda x1, y1, x2, y2, w, code: (f'(segment (start {x1} {y1}) (end {x2} {y2}) (width {w}) (layer "F.Cu") '  # noqa: E731
                                           f'(net {code}))')
    pads = " ".join([pad("A1", 2, 5, "D_P", 1), pad("A2", 18, 5, "D_P", 1), pad("B1", 2, 5.4, "D_N", 2), pad("B2", 18, 5.4, "D_N", 2),
                     pad("S1", 2, 2, "SIG", 3), pad("S2", 7, 2, "SIG", 3), pad("V1", 2, 8, "+5V", 4), pad("V2", 18, 8, "+5V", 4)])
    stairs = " ".join(seg(2 + k * 0.2, 2 + (k % 2) * 0.2, 2.2 + k * 0.2, 2 + ((k + 1) % 2) * 0.2, 0.2, 3) for k in range(25))
    tracks = seg(2, 5, 18, 5, 0.2, 1) + seg(2, 5.4, 18, 5.4, 0.2, 2) + stairs + seg(2, 8, 18, 8, 0.25, 4)
    gnd = ('(zone (net 5) (net_name "GND") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))) '
           '(filled_polygon (layer "B.Cu") (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "q.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "D_P") '
                 f'(net 2 "D_N") (net 3 "SIG") (net 4 "+5V") (net 5 "GND") {pads} {tracks} {gnd} {edge})')
    q = score(p, {"+5V": 0.5})
    assert q["pairs"]["n"] == 1 and q["pairs"]["coupled"] == 1.0 and q["pairs"]["mismatch_mm"] == 0.0
    assert q["reference"]["covered"] == 1.0 and q["reference"]["on_plane_layers"] == 0.0
    assert q["power_width_ratio"] == 0.5
    assert q["shape"]["short_share"] > 0.8 and q["shape"]["sharp_per_100mm"] == 0  # the staircase: tiny pieces (90-degree turns)


def test_pool_draw_spans_strata_and_is_seeded():
    from pcbroute.bench.pool import draw, stratum
    m = [{"slug": f"{c}{k}", "category": c, "copper_layers": layers, "footprints": fps, "looks_routed": True}
         for c, layers, fps in [("fpga", 6, 300), ("power", 2, 30), ("rf", 4, 120)] for k in range(5)]
    m.append({"slug": "unrouted", "category": "power", "copper_layers": 2, "footprints": 30, "looks_routed": False})
    a = draw(m, 3, seed=7)
    assert len({stratum(next(e for e in m if e["slug"] == s)) for s in a}) == 3  # one from each stratum first
    assert a == draw(m, 3, seed=7) and "unrouted" not in draw(m, 20)
    assert "fpga0" not in draw(m, 20, exclude={"fpga0"}) and len(draw(m, 20)) == 15


@pytest.mark.parametrize("dev", DEVICES)
def test_pair_runs_side_by_side_and_lengths_match(tmp_path, dev):
    from pcbroute.router.quality import score
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "d.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "USB_P") '
                 f'(net 2 "USB_N") {pad("P1", 2, 5, "USB_P", 1)} {pad("P2", 18, 5, "USB_P", 1)} {pad("N1", 2, 7, "USB_N", 2)} '
                 f'{pad("N2", 18, 7, "USB_N", 2)} {edge})')
    b = bmod.load(p)
    r = Router(b, 0.1, dev)
    assert r.follow == {r.g.net_id["USB_N"]: r.g.net_id["USB_P"]}
    rep = r.run(iters=10, budget_s=120, log=lambda *_: None)
    assert rep["unrouted"] == 0 and rep["coupled"] == 1 and rep["tuned"] == 1 and len(r.locked) == 2  # routed first, held
    assert not any(len(c) for c in r.all_conflicts())
    segs, vias = r.items()
    out = tmp_path / "out.kicad_pcb"
    write(p, out, segs, vias, b.rules)
    q = score(out)
    assert q["pairs"]["coupled"] > 0.6 and q["pairs"]["mismatch_mm"] <= 0.1



@pytest.mark.parametrize("dev", DEVICES)
def test_pair_tuning_bumps_beside_a_blocked_middle(tmp_path, dev):
    # otter-iron / gmsl: the shorter net's partner runs alongside on one side and a pad sits over the middle of
    # its run on the other, so a bump fits only off-centre
    pad = lambda ref, x, y, net, code, w=0.6, h=0.6: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                                      f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "d.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "USB_P") (net 2 "USB_N") '
                 f'(net 3 "X") {pad("P1", 2, 5, "USB_P", 1)} {pad("P2", 18, 5, "USB_P", 1)} {pad("N1", 2, 8, "USB_N", 2)} '
                 f'{pad("N2", 18, 7, "USB_N", 2)} {pad("X1", 10, 4.3, "X", 3, 1.0, 0.6)} {edge})')
    b = bmod.load(p)
    r = Router(b, 0.1, dev)
    rep = r.run(iters=10, budget_s=120, log=lambda *_: None)
    assert rep["unrouted"] == 0 and rep["tuned"] == 1
    assert not any(len(c) for c in r.all_conflicts())

def test_pair_connections_start_without_vias_in_pads(tmp_path):
    p = tmp_path / "d.kicad_pcb"
    pads = " ".join(f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "U{x}{y}") (pad "1" smd rect (at 0 0) '
                    f'(size 1 1) (layers "F.Cu") (net {c} "{n}")))' for x, y, n, c in
                    [(2, 3, "USB_P", 1), (8, 3, "USB_P", 1), (2, 7, "USB_N", 2), (8, 7, "USB_N", 2)])
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "10 0"), ("10 0", "10 10"), ("10 10", "0 10"), ("0 10", "0 0")])
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "USB_P") '
                 f'(net 2 "USB_N") {pads} {edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    assert r.follow and not any(j.get("pad_ok") for j in r.jobs)  # only legalisation allows it, when nothing else routes


def test_pair_tuning_bump_legs_do_not_overlap(tmp_path):
    # aioc / otter: legs 4 cells apart (0.2 mm here) overlapped into one blob of copper that added no length
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "d.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "USB_P") (net 2 "USB_N") '
                 f'{pad("P1", 2, 5, "USB_P", 1)} {pad("P2", 18, 5, "USB_P", 1)} {pad("N1", 2, 8, "USB_N", 2)} '
                 f'{pad("N2", 18, 7, "USB_N", 2)} {edge})')
    b = bmod.load(p)
    r = Router(b, 0.05, "cpu")
    assert r.run(iters=10, budget_s=120, log=lambda *_: None)["tuned"] == 1
    segs = r.items()[0]
    for n, s_ in enumerate(segs):  # the bumps' corners are cut: tracks of a net never meet at a right angle
        for o in segs[:n]:
            ends = {s_[:2], s_[2:4]} & {o[:2], o[2:4]}
            if s_[5] == o[5] and ends:
                u, v = ((q[2] - q[0], q[3] - q[1]) for q in (s_, o))
                assert abs(u[0] * v[0] + u[1] * v[1]) > 1e-6, (s_, o)
    for n, s in enumerate(segs):
        for o in segs[:n]:
            if s[4:6] != o[4:6]:
                continue
            u, v, w = ((q[0] - s[0], q[1] - s[1]) for q in ((s[2], s[3]), (o[0], o[1]), (o[2], o[3])))
            L = math.hypot(*u)
            side = [(u[0] * q[1] - u[1] * q[0]) / L for q in (v, w)]  # distance of o's ends from s's line
            at = sorted((u[0] * q[0] + u[1] * q[1]) / L for q in (v, w))
            if abs(side[0] - side[1]) < 1e-6 and abs(side[0]) > 1e-6 and min(L, at[1]) - max(0, at[0]) > 1e-6:
                assert abs(side[0]) - (s[6] + o[6]) / 2 >= b.rules.clearance - 1e-6, (s, o)


def test_mask_opening_drawn_as_a_line_blocks_other_nets(tmp_path):
    # sf-motion draws solder-mask openings as lines: a track under one is exposed and bridges other nets' copper
    p = tmp_path / "m.kicad_pcb"
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu" "F.Mask") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (39 "F.Mask" user)) (net 0 "") '
                 f'(net 1 "A") {pad("A1", 3, 5, "A", 1)} {pad("A2", 17, 5, "A", 1)} '
                 '(gr_line (start 10 0.5) (end 10 9.5) (stroke (width 1) (type solid)) (layer "F.Mask")) ' + edge + ')')
    b = bmod.load(p)
    assert any(s[0] == "F" for s in b.mask_openings)
    r = Router(b, 0.1, "cpu")
    i, j = r.g.cell(10, 5)
    assert r.g.owner_t[0, 0, i, j] == -2  # BLOCKED on F.Cu under the line
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, vias = r.items()
    assert all(not (min(s[0], s[2]) < 10.6 and max(s[0], s[2]) > 9.4) for s in segs if s[4] == "F.Cu")  # crosses on B.Cu


@pytest.mark.parametrize("dev", DEVICES)
def test_batched_footprints_equal_one_by_one(tmp_path, dev):
    b = bmod.load(_board(tmp_path))
    r = Router(b, 0.1, dev)
    r.run(iters=5, budget_s=60, log=lambda *_: None)
    live = [j for j in r.jobs if j["path"] is not None]
    one = []
    for j in live:
        j.pop("_foot", None)
        one.append(r._job_foot(j))
    for j in live:
        j.pop("_foot", None)
    r._prefetch_foot(live + live)  # (twice the same: no harm)
    for j, (a, c) in zip(live, one):
        x, y = j["_foot"][1]
        assert torch.equal(x, a) and torch.equal(y, c)


def test_board_shape_over_one_nets_pad_is_that_nets(tmp_path):
    # i3cblaster draws rectangles on B.Cu and both masks around each header pin (pads drawn larger): they belong to
    # the pin's net; read as nobody's copper they sealed every pin in
    pad = lambda ref, x, y, net, code: (f'(footprint "J" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" thru_hole circle (at 0 0) (size 1.7 1.7) (drill 1) (layers "*.Cu" "*.Mask") (net {code} "{net}")))')
    rect = lambda lay: f'(gr_rect (start 4.1 3.7) (end 5.9 6.3) (stroke (width 0.1) (type solid)) (fill no) (layer "{lay}"))'  # noqa: E731
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "r.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (39 "F.Mask" user) (38 "B.Mask" user)) '
                 f'(net 0 "") (net 1 "A") (net 2 "B") {pad("J1", 5, 5, "A", 1)} {pad("J2", 15, 5, "A", 1)} {pad("J3", 10, 8.5, "B", 2)} '
                 f'{rect("B.Cu")} {rect("F.Mask")} {rect("B.Mask")} {edge})')
    b = bmod.load(p)
    assert [s[3] for s in b.copper_shapes] == [("A",)] and {s[3] for s in b.mask_openings} == {("A",)}
    assert Router(b, 0.1, "cpu").run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0


def test_full_circle_arc_is_a_circle():
    # quiver-fc's round keep-outs are one arc with start == end: they read as a 6 mm line, and tracks crossed them
    import math
    from pcbroute.place.footprints import _arc
    pts = _arc((121.0, 81.25), (127.0, 81.25), (121.0, 81.25))
    assert len(pts) > 8 and all(abs(math.dist(p, (124.0, 81.25)) - 3.0) < 1e-9 for p in pts)
    xs = [p[0] for p in pts]
    assert min(xs) == 121.0 and abs(max(xs) - 127.0) < 1e-9


def test_plated_hole_clearance_mask_text_and_netted_shapes(tmp_path):
    from pcbroute.router.grid import BLOCKED, FREE, Grid
    p = tmp_path / "h.kicad_pcb"
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (39 "F.Mask" user)) (net 0 "") '
                 '(net 1 "A") (net 2 "GND") '
                 # a plated pad barely wider than its drill (cm5-minima's USB shield pins)
                 '(footprint "J" (layer "F.Cu") (at 5 5) (fp_text reference "J1") (pad "1" thru_hole circle (at 0 0) '
                 '(size 1.05 1.05) (drill 1) (layers "*.Cu") (net 1 "A"))) '
                 '(footprint "J" (layer "F.Cu") (at 15 5) (fp_text reference "J2") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A"))) '
                 '(gr_text "URL" (at 10 2) (layer "F.Mask") (effects (font (size 1 1) (thickness 0.15)))) '
                 '(gr_poly (pts (xy 8 7) (xy 12 7) (xy 12 9) (xy 8 9)) (stroke (width 0.1) (type solid)) (fill yes) (layer "F.Cu") (net 2)) '
                 f'{edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {"rules": {"min_hole_clearance": 0.4}}},
                                                       "net_settings": {"classes": [{"name": "Default", "clearance": 0.1, "track_width": 0.2}]}}))
    b = bmod.load(p)
    assert any(m[0] == "F" for m in b.mask_openings)  # the text opens the mask
    assert [c[3] for c in b.copper_shapes] == [("GND",)]  # the polygon's own net
    g = Grid(b, 0.05)
    i, j = g.cell(5 + 0.5 + 0.3, 5)  # 0.3 from the hole: outside the pad and its copper clearance, inside the hole clearance
    assert g.owner_t[0, 0, i, j] == g.net_id["A"]  # its own net may come close, other nets may not
    assert BLOCKED != g.net_id["A"] != FREE


def test_pad_half_under_a_keepout_is_reached_outside_it(tmp_path):
    # sethernet: a connector pad half under a tracks-not-allowed keep-out; its centre is too near the keep-out for a
    # track to start there, so the route must start on the pad's part outside it
    p = tmp_path / "k.kicad_pcb"
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    pad = lambda ref, x, y, w, h: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                   f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu") (net 1 "A")))')
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'{pad("P1", 5, 5.05, 0.3, 0.5)} {pad("P2", 15, 2, 1, 1)} '
                 '(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias allowed) (pads allowed) (copperpour allowed)) '
                 '(polygon (pts (xy 0 5.05) (xy 20 5.05) (xy 20 10) (xy 0 10)))) ' + edge + ')')
    b = bmod.load(p)
    r = Router(b, 0.05, "cpu")
    q = next(i for i, x in enumerate(b.pads) if x.ref == "P1")
    ys = [r.g.xy(c[1], c[2])[1] for c in r.g.pad_cells[q]]
    assert ys and max(ys) <= 5.05 - 0.125 + 1e-9  # every start cell keeps half a track out of the keep-out


def test_shape_on_several_layers(tmp_path):
    # KiCad 9: pocketmage's key-contact rings are one fp_arc on (layers "F.Cu" "F.Mask"): copper and a mask opening
    p = tmp_path / "s.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (39 "F.Mask" user)) (net 0 "") '
                 '(footprint "K" (layer "F.Cu") (at 10 5) (property "Reference" "SW1") '
                 '(fp_arc (start -3 0) (mid 0 -3) (end 3 0) (stroke (width 1.4) (type solid)) (layers "F.Cu" "F.Mask"))))')
    b = bmod.load(p)
    assert [c[0] for c in b.copper_shapes] == ["F.Cu"] and [m[0] for m in b.mask_openings] == ["F"]


def test_split_at_tees():
    # a track ending on the middle of another of its net and layer: KiCad calls that end dangling, so split there
    from pcbroute.router.route import split_at_tees
    segs = [(0.0, 0.0, 1.0, 1.0, "F.Cu", "A", 0.2), (0.5, 0.5, 0.5, 2.0, "F.Cu", "A", 0.2),
            (0.0, 0.0, 2.0, 0.0, "B.Cu", "A", 0.2), (1.0, 0.0, 1.0, 1.0, "F.Cu", "B", 0.2)]
    out = split_at_tees(segs)
    assert (0.0, 0.0, 0.5, 0.5, "F.Cu", "A", 0.2) in out and (0.5, 0.5, 1.0, 1.0, "F.Cu", "A", 0.2) in out
    assert len(out) == 5  # B.Cu (other layer) and net B (other net) untouched


def test_arcs_are_sampled_finely_enough():
    import math
    from pcbroute.place.footprints import _arc
    pts = _arc((-3.3, 0.0), (0.0, 3.3), (3.3, 0.0))  # a half circle of radius 3.3
    worst = max(3.3 - math.hypot((x0 + x1) / 2, (y0 + y1) / 2) for (x0, y0), (x1, y1) in zip(pts, pts[1:]))
    assert worst <= 0.001 + 1e-9  # no chord more than 1 um inside the arc


@pytest.mark.parametrize("dev", DEVICES)
def test_corridor_routes_big_windows_coarse_to_fine(tmp_path, dev, monkeypatch):
    import numpy as np
    from pcbroute.router import route
    monkeypatch.setattr(route, "CORRIDOR_CELLS", 1000)  # (every window counts as board-sized here)
    monkeypatch.setattr(route, "CORRIDOR_PIECE", 4)
    b = bmod.load(_board(tmp_path))
    r = Router(b, 0.1, dev)
    called = []
    orig = r._corridor
    r._corridor = lambda *a: called.append(1) or orig(*a)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0 and called
    assert not any(len(c) for c in r.all_conflicts())
    for j in r.jobs:  # one continuous path: unit steps on a layer, or a via (same cell, other layer)
        d = np.abs(np.diff(j["path"], axis=0))
        assert ((d[:, 0] == 0) & (d[:, 1:].max(1) == 1) | (d[:, 0] > 0) & (d[:, 1:].sum(1) == 0)).all()


@pytest.mark.parametrize("dev", DEVICES)
def test_a_big_window_checks_the_via_at_the_end_of_a_fan_out(tmp_path, dev, monkeypatch):
    """A fan-out ends in a via on every layer. In a board-sized window, no search may put that via on another net's
    track (open-can-keypad: a +5V via on /EN and /RG_D55)."""
    from pcbroute.router import route
    monkeypatch.setattr(route, "CORRIDOR_CELLS", 1000)
    p = _board(tmp_path)
    p.write_text(p.read_text().replace('(31 "B.Cu" signal)', '(1 "In1.Cu" signal) (2 "In2.Cu" signal) (31 "B.Cu" signal)')[:-1] +
                 '(zone (net 1) (net_name "A") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10)))))')
    r = Router(bmod.load(p), 0.1, dev)
    a = next(j for j in r.jobs if j.get("via_end") and r.g.xy(*j["src"].mean(0)[1:])[0] < 10)
    b = next(j for j in r.jobs if r.b.nets[j["net"]] == "B")
    i, j = np.round(a["src"][:, 1:].mean(0)).astype(int)
    n, side = 9, np.arange(-9, 9)  # a ring of net B's track on B.Cu, 0.9 mm from the middle of A1: on its nearest vias
    ring = np.concatenate([np.column_stack([np.full(18, -n), side]), np.column_stack([side, np.full(18, n)]),
                           np.column_stack([np.full(18, n), -side]), np.column_stack([-side, np.full(18, -n)])])
    b["path"] = np.column_stack([np.full(len(ring), r.g.L - 1), ring + (i, j)])
    r._refresh({b["net"]})
    called, orig = [], r._corridor
    r._corridor = lambda *x: called.append(1) or orig(*x)
    r.route_batch([a], 1.0, hard=True)
    r._refresh({a["net"]})
    assert called and a["path"] is not None and not any(len(c) for c in r.all_conflicts())


def test_tuning_profile_width_caps_tracks_per_layer(tmp_path):
    # hw-pdnode (KiCad 10): the 100R_DP class's tuning profile is 0.1 mm on F.Cu; KiCad's DRC takes it as the maximum
    p = _board(tmp_path)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25},
                    {"name": "DP", "clearance": 0.2, "track_width": 0.25, "tuning_profile": "100R"}],
        "netclass_patterns": [{"netclass": "DP", "pattern": "A"}]},
        "tuning_profiles": {"tuning_profiles_impedance_geometric": [
            {"profile_name": "100R", "layer_entries": [{"signal_layer": "F.Cu", "width": 100000}]}]}}))
    b = bmod.load(p)
    assert b.rules.net_layer_max == {"A": {"F.Cu": 0.1}}
    r = Router(b, 0.1, "cpu")
    r.run(iters=10, budget_s=60, log=lambda *_: None)
    segs, _ = r.items()
    assert all(s[6] == (0.1 if s[4] == "F.Cu" else b.rules.track) for s in segs if s[5] == "A")
    assert any(s[5] == "A" for s in segs)


def test_netclass_patterns_match_as_regex_or_wildcard():
    # hw-pdnode: "/Ethernet PHY/(RD_N|RD_P)" is a regular expression; "+3.3V" is not one, so only a wildcard
    ns = {"netclass_patterns": [{"netclass": "DP", "pattern": "/PHY/(RD_N|RD_P)"}, {"netclass": "P", "pattern": "+3.3V"},
                                {"netclass": "W", "pattern": "CAN_*"}]}
    m = bmod._net_classes(ns, ["/PHY/RD_N", "/PHY/RD_NX", "+3.3V", "CAN_TX", "X"])
    assert m == {"/PHY/RD_N": {"DP"}, "/PHY/RD_NX": {"Default"}, "+3.3V": {"P"}, "CAN_TX": {"W"}, "X": {"Default"}}


def test_text_box_expands_variables_and_drops_trailing_blank_lines():
    # lpddr4: "Rev. ${REVISION}" is "Rev. 1.2.2" on the board; its mask copy ends in "\n", which draws nothing
    from pcbroute.io import sexpr
    g = sexpr.parse('(gr_text "AB\\nRev. ${REVISION}\\n" (at 0 0 0) (layer "F.Mask") '
                    '(effects (font (size 1 1) (thickness 0.1)) (justify left)))')
    poly, _ = bmod._text_box(g, {"REVISION": "1.2"})
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    assert max(xs) - min(xs) == pytest.approx(len("Rev. 1.2")) and max(ys) - min(ys) == pytest.approx(2 * 1.6)



def test_via_cleanup_takes_out_a_hop_a_short_detour_avoids(tmp_path):
    # A1-A2 with a short B wall between (not edge to edge): routed with vias nearly free, A hops under the wall;
    # the clean-up pass at the normal price goes round it on one layer instead
    pad = lambda ref, x, y, net, code, h=1: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                             f'(pad "1" smd rect (at 0 0) (size 1 {h}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "u.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") '
                 f'{pad("A1", 3, 5, "A", 1)} {pad("A2", 17, 5, "A", 1)} {pad("B1", 10, 5, "B", 2, 3)} {pad("B2", 10, 9, "B", 2)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    r = Router(bmod.load(p), 0.1, "cpu")
    normal = r.via_cost
    r.via_cost = 0.01  # vias nearly free: the straight line under the wall wins
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    assert sum(len(r._vias(j)) for j in r.jobs) == 2  # (B1-B2 runs beside the wall: no via)
    r.via_cost = normal
    a = next(j for j in r.jobs if len(r._vias(j)))
    b = next(j for j in r.jobs if j is not a)
    b["att"] = (("job", id(a)), ("pad", b["pads"][1]))  # something hangs on A's track: A must not move
    assert r._unvia(time.monotonic(), 60) == 0
    del b["att"]
    assert r._unvia(time.monotonic(), 60) == 2
    assert sum(len(r._vias(j)) for j in r.jobs) == 0 and all(j["path"] is not None for j in r.jobs)


def test_via_cleanup_moves_the_crossed_track_out_of_the_way(tmp_path, monkeypatch):
    # A1-A2 across the board, B1-B2 straight across A: one of them hops; with B rerouted round A's end, neither has to
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "x.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") '
                 f'{pad("A1", 4, 5, "A", 1)} {pad("A2", 16, 5, "A", 1)} {pad("B1", 10, 2, "B", 2)} {pad("B2", 10, 8, "B", 2)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    r = Router(bmod.load(p), 0.1, "cpu")
    unvia = Router._unvia
    monkeypatch.setattr(Router, "_unvia", lambda *a, **k: 0)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    assert sum(len(r._vias(j)) for j in r.jobs) == 2  # the crossing
    assert unvia(r, time.monotonic(), 60) == 2
    assert sum(len(r._vias(j)) for j in r.jobs) == 0 and all(j["path"] is not None for j in r.jobs)


def test_net_graph_counts_each_track_once(monkeypatch):
    from types import SimpleNamespace as NS
    from scipy.sparse.csgraph import dijkstra
    from pcbroute.router import quality
    monkeypatch.setattr(quality, "pad_dist", lambda p, x, y: np.hypot(p.x - x, p.y - y) - 0.2)
    pad = lambda x: NS(x=x, y=0.0, drill=0, layers=["F.Cu"], net="n")  # noqa: E731
    b = NS(copper=["F.Cu", "B.Cu"], pads=[pad(0.0), pad(10.0)])
    for tracks in ([(0.0, 0.0, 10.0, 0.0, 0.25, 0, "n")],
                   [(0.0, 0.0, 4.0, 0.0, 0.25, 0, "n"), (4.0, 0.0, 10.0, 0.0, 0.25, 0, "n")]):
        g, ids = quality._net_graph(b, "n", tracks, [], {})
        assert dijkstra(g, indices=ids[("pad", 0)])[ids[("pad", 1)]] == pytest.approx(10.0, abs=1e-6)


def test_pair_names_with_a_hyphen():
    from pcbroute.router.quality import _pairs
    assert _pairs(["/USB-DP", "/USB-DN", "/X_DP", "/X_DN"]) == [("/USB-DP", "/USB-DN"), ("/X_DP", "/X_DN")]


def test_widened_tracks_are_in_the_footprints(tmp_path, monkeypatch):
    orig, checked = Router._widen, []

    def widen(self):
        n = orig(self)
        for k in {j["net"] for j in self.jobs if self.extra[j["net"]]}:
            for j in self.by_net.get(k, []):
                if j.get("wide") is not None and j["wide"][1].any():
                    cached = j["_foot"][1]
                    j.pop("_foot")
                    checked.append(len(self._job_foot(j)[0]) == len(cached[0]))
        return n

    monkeypatch.setattr(Router, "_widen", widen)
    p = _board(tmp_path)
    p.write_text(p.read_text().replace('"A"', '"VCC"'))  # a supply routes wide: twice the track, widened afterwards
    Router(bmod.load(p), 0.1, "cpu").run(10, 60, log=lambda *_: None)
    assert checked and all(checked)


def test_no_via_in_an_smd_pad(tmp_path):
    g = Router(bmod.load(_board(tmp_path)), 0.1, "cpu").g
    i, j = g.cell(3, 5)  # pad A1 (1 x 1 mm SMD)
    assert int(g.owner_v[0, i, j]) != -1 and int(g.owner_v[0, i, j]) != g.net_id["A"]  # not FREE, not even for its own net
    assert int(g.owner_v[0, *g.cell(6, 5)]) in (-1, g.net_id["A"])


def test_via_ring_keeps_clear_of_smd_pads_unless_there_is_no_other_way(tmp_path):
    r = Router(bmod.load(_board(tmp_path)), 0.1, "cpu")
    g, rules = r.g, r.b.rules
    k, edge = g.net_id["A"], 3.5  # pad A1: 1 x 1 mm SMD at (3, 5)
    ok = lambda level, d: int(g.owner_vs[level][0, *g.cell(edge + d, 5)]) in (-1, k)  # noqa: E731
    near = round(rules.via_d / 2, 1)  # the ring touches the pad, the hole is clear of it
    assert not ok(0, near) and ok(1, near) and ok(0, near + 0.2) and not ok(1, 0) and ok(2, 0)
    g.owner_vs[0][:] = -2  # no spot clear of pads anywhere: a fan-out takes a nearer one rather than none
    j = r._fanout(k, 0, area=torch.ones((g.H, g.W), dtype=torch.bool))
    assert j["via_level"] == 1 and len(j["dst"])
    r = Router(bmod.load(_board(tmp_path)), 0.1, "cpu")  # a loosened connection with a strict way after all: moved back
    j = r._fanout(k, 0, area=torch.ones((g.H, g.W), dtype=torch.bool), level=2)
    r.jobs, r.by_net = [j], {k: [j]}
    r.route_batch([j], 0.0, hard=True)
    r._tighten(time.monotonic(), 60)
    assert j["via_level"] == 0 and j["path"] is not None


def test_stitching_vias_stay_and_are_obstacles(tmp_path):
    p = _board(tmp_path)
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    via = lambda x, y: f'(via (at {x} {y}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'  # noqa: E731
    old = '(segment (start 15 8) (end 16 8) (width 0.25) (layer "F.Cu") (net 2))'
    p.write_text(p.read_text().rstrip()[:-1] + zone + via(5, 2) + via(15, 8) + old + ")")
    b = bmod.load(p)
    assert [v[:2] for v in b.kept_vias] == [(5.0, 2.0)]  # the via with a track on it is routing: dropped
    g = Router(b, 0.1, "cpu").g
    i, j = g.cell(5, 2)
    assert int(g.owner_t[0, 0, i, j]) == -1  # free-standing: routed over, dropped afterwards only where it collides
    r = b.rules
    assert stitching_that_fits(b.kept_vias, [(0, 8, 20, 8, "F.Cu", "A", 0.25)], [], r) == b.kept_vias
    assert stitching_that_fits(b.kept_vias, [(0, 2.2, 20, 2.2, "F.Cu", "A", 0.25)], [], r) == []
    assert stitching_that_fits(b.kept_vias, [(0, 2, 20, 2, "F.Cu", "B", 0.25)], [], r) == b.kept_vias  # its own net
    out = tmp_path / "out.kicad_pcb"
    write(p, out, [], [], b.rules, b.kept_vias)
    assert out.read_text().count("(via") == 1 and "(at 5 2)" in out.read_text() and "(segment" not in out.read_text()


def test_default_track_width_is_used_where_it_fits(tmp_path):
    p = _board(tmp_path)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "track_width": 0.5}]}}))
    b = bmod.load(p)
    assert (b.rules.track, b.rules.track_wanted) == (0.25, 0.5)
    r = Router(b, 0.1, "cpu")
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    assert max(s[6] for s in r.items()[0]) == 0.5


def test_narrow_supply_connection_reroutes_to_where_its_width_fits(tmp_path):
    p = tmp_path / "f.kicad_pcb"
    pad = lambda ref, x, y, code, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.3 0.3) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "+5V") (net 2 "S") '
                 f'{pad("P1", 3, 5, 1, "+5V")} {pad("P2", 17, 5, 1, "+5V")} {pad("S1", 3, 5.6, 2, "S")} '
                 f'{pad("S2", 17, 5.6, 2, "S")} {edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    k, s = r.g.net_id["+5V"], r.g.net_id["S"]

    def straight(net, y):  # a path on F.Cu along y, pad to pad
        (i, j0), (_, j1) = r.g.cell(3, y), r.g.cell(17, y)
        return np.array([[0, i, j] for j in range(j0, j1 + 1)])
    for q in r.jobs:  # the signal runs 0.5 mm beside the supply: no room for its 0.5 mm
        q["path"] = straight(q["net"], 5.0 if q["net"] == k else 5.5)
    r._refresh({k, s})
    assert r._fatten(time.monotonic(), 60) == 1
    r._widen()
    S = r.items()[0]
    wide = sum(math.dist(a[:2], a[2:4]) for a in S if a[5] == "+5V" and a[6] == 0.5)
    assert wide > 0.8 * sum(math.dist(a[:2], a[2:4]) for a in S if a[5] == "+5V")


def test_jogs_are_pulled_straight(tmp_path):
    r = Router(bmod.load(_board(tmp_path)), 0.1, "cpu")
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    q = next(q for q in r.jobs if q["net"] == r.g.net_id["A"])
    i, j = r.g.cell(5, 2)
    q["path"] = np.array([[0, i + (t // 5) % 2, j + t] for t in range(40)])  # a staircase in open copper
    q["win"] = (0, r.g.H, 0, r.g.W)
    r._refresh({q["net"]})
    ends = q["path"][[0, -1]].tolist()
    assert r._pull(time.monotonic(), 60) > 0
    assert q["path"][[0, -1]].tolist() == ends and len({tuple(s) for s in np.diff(q["path"], axis=0).tolist()}) <= 2


def test_output_over_the_input_is_refused(tmp_path):
    from pcbroute.router import route
    p = _board(tmp_path)
    before = p.read_text()
    with pytest.raises(SystemExit, match="overwrite the input"):
        route.main([str(p), str(tmp_path), "--device", "cpu", "--no-drc", "--budget", "60"])
    assert p.read_text() == before


@pytest.mark.parametrize("extra", [
    '(segment (locked yes) (start 3 5) (end 4 5) (width 0.25) (layer "F.Cu") (net 1))',
    '(via locked (at 4 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))',
    '(segment (start 3 5) (end 4 5) (width 0.25) (layer "F.Cu") (net 1) (uuid "s1")) (group "" (locked yes) (members "s1"))'])
def test_locked_copper_is_kept_not_refused(tmp_path, extra):
    from pcbroute.io import sexpr
    from pcbroute.router import route
    p = _board(tmp_path)
    p.write_text(p.read_text().rstrip()[:-1] + extra + ")")
    assert route.locked_copper(p) == 1
    assert route.main([str(p), str(tmp_path / "out"), "--device", "cpu", "--no-drc", "--budget", "60"]) == 0
    text = p.read_text()
    item = next(text[a:b] for h, a, b in sexpr.top_level_spans(text) if h in ("segment", "via"))
    assert item in (tmp_path / "out" / p.name).read_text()  # the locked item, unchanged


def test_a_collided_stitching_via_moves_and_stays_in_its_pour(tmp_path):
    p = _board(tmp_path)
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 3) (xy 0 3))))'
    via = '(via (at 5 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'
    p.write_text(p.read_text().rstrip()[:-1] + zone + via + ")")
    b = bmod.load(p)
    segs = [(0, 2.2, 20, 2.2, "F.Cu", "A", 0.25)]
    g = Router(b, 0.1, "cpu").g
    (v,) = stitching_that_fits(b.kept_vias, segs, [], b.rules, g)
    assert v[6] == (5.0, 2.0) and v[1] < 3 and abs(v[1] - 2.2) >= 0.3 + 0.125 + b.rules.clearance - 1e-4
    assert math.dist(v[:2], (5, 2)) < 1  # the nearest spot
    out = tmp_path / "out.kicad_pcb"
    write(p, out, [], [], b.rules, [v])
    assert [w[:2] for w in bmod.load(out).kept_vias] == [v[:2]]
    # the other net's class clearance counts, and so does the hole clearance
    far = [(0, 3.2, 20, 3.2, "F.Cu", "A", 0.25)]
    assert stitching_that_fits(b.kept_vias, far, [], b.rules) == b.kept_vias
    assert stitching_that_fits(b.kept_vias, far, [], replace(b.rules, net_clr={"A": 1.0})) == []
    assert stitching_that_fits(b.kept_vias, far, [], replace(b.rules, hole_clearance=1.0)) == []
    near = [(5, 2.85, "A")]  # a routed via of another net, clear but for a via-to-via rule
    assert stitching_that_fits(b.kept_vias, [], near, b.rules) == b.kept_vias
    assert stitching_that_fits(b.kept_vias, [], near, replace(b.rules, pair_clr={"via/via": 0.5})) == []


def test_a_collided_via_near_the_end_of_its_own_long_pad_is_not_moved_off_it(tmp_path):
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    pad = ('(footprint "U" (layer "F.Cu") (at 15 5) (property "Reference" "U1") '
           '(pad "1" smd rect (at 0 0) (size 2 6) (layers "F.Cu") (net 2 "B")))')
    via = '(via (at 15 7.5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'
    p = _board(tmp_path)
    p.write_text(p.read_text().rstrip()[:-1] + pad + zone + via + ")")
    b = bmod.load(p)
    assert [v[5] for v in b.kept_vias] == [False]  # the circle test calls it free-standing
    g = Router(b, 0.1, "cpu").g
    assert stitching_that_fits(b.kept_vias, [(0, 7.5, 20, 7.5, "B.Cu", "A", 0.25)], [], b.rules, g) == []


def test_a_via_near_the_end_of_a_thermal_pad_is_in_the_pad(tmp_path):
    small = lambda n, x, y: f'(pad "{n}" smd rect (at {x} {y}) (size 0.3 0.3) (layers "F.Cu"))'  # noqa: E731
    pad = ('(footprint "U" (layer "F.Cu") (at 10 5) (property "Reference" "U1") '
           '(pad "7" smd rect (at 0 0) (size 4 2) (layers "F.Cu") (net 2 "B")) '
           + " ".join(small(i, x, y) for i, (x, y) in enumerate([(-3, -2), (0, -2), (3, -2), (-3, 2), (0, 2), (3, 2)]))
           # a paste aperture over it (no copper, no net), and the designer's track ends on the via
           + ' (pad "" smd rect (at 1.5 0) (size 1 1) (layers "F.Paste")))')
    p = _board(tmp_path)
    p.write_text(p.read_text().rstrip()[:-1] + pad
                 + '(via (at 11.7 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2)) '
                 + '(segment (start 11.7 5) (end 11 5) (width 0.2) (layer "F.Cu") (net 2)))')
    b = bmod.load(p)
    assert [v[5] for v in b.kept_vias] == [True]  # 1.7 mm from the centre, the circle of the 2 mm side says outside
    g = Router(b, 0.1, "cpu").g
    assert int(g.owner_t[0, 0, *g.cell(11.7, 5)]) == g.net_id["B"]  # an obstacle on every layer before routing
    p.write_text(p.read_text().replace('(layers "F.Cu" signal)', '(layers "F.Cu" signal) (1 "In1.Cu" signal)').rstrip()[:-1]
                 + '(zone (net 2) (net_name "B") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10)))))')
    r = Router(bmod.load(p), 0.1, "cpu")  # B has a plane: the pad's own via reaches it, no fan-out of ours
    assert not any(j["net"] == r.g.net_id["B"] and j.get("via_end") and r.b.pads[j["pads"][0]].num == "7" for j in r.jobs)


def test_a_stitching_via_on_the_end_of_another_nets_long_pad_is_dropped(tmp_path):
    pad = lambda ref, x, net, code: (f'(footprint "U" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                                     f'(pad "1" smd rect (at 0 0) (size 2 6) (layers "F.Cu") (net {code} "{net}")))')
    via = lambda x: f'(via (at {x} 7.5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'  # noqa: E731
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    p = tmp_path / "t.kicad_pcb"
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'(net 2 "B") {pad("U1", 5, "B", 2)} {pad("U2", 15, "A", 1)} {zone} {via(5)} {via(15)})')
    assert [v[:2] for v in bmod.load(p).kept_vias] == [(5.0, 7.5)]  # the one in A's pad shorts: gone


def test_a_starved_pad_gets_a_track_into_the_pour_that_reaches_the_net(tmp_path):
    from pcbroute.router.route import thermal_spokes
    pad = lambda ref, y: (f'(footprint "R" (layer "F.Cu") (at 5 {y}) (property "Reference" "{ref}") '  # noqa: E731
                          '(pad "1" smd rect (at 0 0) (size 0.4 0.8) (layers "F.Cu") (net 2 "B")))')
    fill = lambda y0, y1: f'(filled_polygon (layer "F.Cu") (pts (xy 4 {y0}) (xy 6 {y0}) (xy 6 {y1}) (xy 4 {y1})))'  # noqa: E731
    # a pocket above the pad that ends there, and the pour below it that reaches U2
    zone = (f'(zone (net 2) (net_name "B") (layer "F.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))) '
            f'{fill(3.9, 4.5)} {fill(5.9, 8)})')
    p = tmp_path / "t.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'(net 2 "B") {pad("U1", 5)} {pad("U2", 7)} {zone})')
    g = Router(bmod.load(p), 0.1, "cpu").g
    err = [{"type": "starved_thermal", "description": "Thermal relief connection to zone incomplete (layer F.Cu; x)",
            "items": [{"description": "Zone [B] on F.Cu", "pos": {"x": 0, "y": 0}},
                      {"description": "Pad 1 [B] of U1 on F.Cu", "pos": {"x": 5, "y": 5}}]}]
    ((x1, y1, x2, y2, layer, net, _),) = thermal_spokes(p, err, g)
    assert (x1, y1, layer, net) == (5, 5, "F.Cu", "B") and x2 == pytest.approx(5) and 5.9 < y2 < 6.2
    # a track that leads out of the pocket (sra-dev-board): it carries something now, and it is nearer
    out = '(segment (start 5 4.2) (end 9 4.2) (width 0.25) (layer "F.Cu") (net 2))'
    text = p.read_text()
    p.write_text(text[:-1] + out + ")")
    ((*_, y3, _, _, _),) = thermal_spokes(p, err, g)
    assert 4.2 < y3 < 4.5
    p.write_text(text[:-1] + out.replace("9 4.2", "5 5") + ")")  # from this pad only: still a pocket
    assert thermal_spokes(p, err, g)[0][3] > 5.9
    p.write_text(text)
    cross = '(segment (start 2 5.6) (end 8 5.6) (width 0.25) (layer "F.Cu") (net 1))'
    p.write_text(p.read_text()[:-1] + cross + ")")
    assert thermal_spokes(p, err, g) == []  # another net's track in the way
    assert thermal_spokes(p, [], g) == []


def test_pair_length_is_between_the_shared_parts_not_the_whole_copper(tmp_path):
    from pcbroute.router.quality import pair_lengths
    def fp(ref, pads):  # (number, x, y, net)
        return (f'(footprint "U" (layer "F.Cu") (at 0 0) (property "Reference" "{ref}") ' + " ".join(
            f'(pad "{k}" smd rect (at {x} {y}) (size 0.3 1) (layers "F.Cu") (net {c} "{n}")))'[:-1]
            for k, x, y, c, n in pads) + ")")
    p = tmp_path / "t.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "D_P") '
                 f'(net 2 "D_N") {fp("J1", [(1, 0, 0, 1, "D_P"), (2, 2, 0, 2, "D_N")])} '
                 f'{fp("U1", [(1, 0, 10, 1, "D_P"), (2, 2, 10, 2, "D_N")])} {fp("R1", [(1, 6, 5, 1, "D_P")])})')
    b = bmod.load(p)
    t = lambda x1, y1, x2, y2, n: (x1, y1, x2, y2, 0.2, 0, n)
    tracks = [t(0, 0, 0, 10, "D_P"), t(0, 5, 6, 5, "D_P"),  # the branch to R1 does not count
              t(2, 0.2, 2, 3, "D_N"), t(2, 3, 2, 10, "D_N")]
    lp, ln = pair_lengths(b, "D_P", "D_N", tracks, [])
    assert lp == pytest.approx(10) and ln == pytest.approx(10)


def test_two_connections_running_along_each_other_are_written_once():
    from pcbroute.router.route import drop_doubles, split_at_tees
    t = lambda x1, x2, w=0.2, n="A": (x1, 0.0, x2, 0.0, "F.Cu", n, w)
    got = drop_doubles(split_at_tees([t(0, 10), t(15, 5, 0.3), t(0, 10, n="B")]))
    assert sorted((min(s[0], s[2]), max(s[0], s[2]), s[5], s[6]) for s in got) == \
        [(0, 5, "A", 0.2), (0, 10, "B", 0.2), (5, 10, "A", 0.3), (10, 15, "A", 0.3)]


def test_speakers_and_leds_are_not_signal_pairs():
    from pcbroute.router.quality import _pairs
    no = ["/AUDIO/SPK", "LED", "HEATER", "/C1", "OUTA", "VLED", "IN", "A_SHA_V"]
    yes = ["/USB/D", "d", "USB_MCU", "ETH0_A", "Ethernet_P0.D1", "CSI2_CLK", "PCIe.TX0", "PHY_D", "TD", "HDMI_D0"]
    got = _pairs([n + s for n in no + yes for s in "+-"])
    assert sorted(p[:-1] for p, _ in got) == sorted(yes)


def test_via_ratio_compares_the_written_boards_vias(tmp_path):
    from pcbroute.router import route
    p = _board(tmp_path)
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    stitch = '(via (at 5 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'  # kept, so on both boards
    p.write_text(p.read_text().rstrip()[:-1] + zone + stitch + ")")
    route.main([str(p), str(tmp_path / "out"), "--device", "cpu", "--no-drc", "--budget", "60"])
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    n = (tmp_path / "out" / p.name).read_text().count("(via ")
    assert n > 1 and rep["quality"]["via_ratio"] == n  # the designer has 1


def _two_nets(tmp_path, other, classes, patterns):
    """Nets A and `other`, pads at the top and bottom of an empty 20 x 10 board; routed paths are set by hand."""
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "n.kicad_pcb"
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'(net 2 "{other}") {pad("A1", 3, 1, "A", 1)} {pad("A2", 17, 1, "A", 1)} {pad("O1", 3, 9, other, 2)} '
                 f'{pad("O2", 17, 9, other, 2)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": classes, "netclass_patterns": patterns}}))
    r = Router(bmod.load(p), 0.05, "cpu")
    a, o = r.g.net_id["A"], r.g.net_id[other]
    ja, jo = r.by_net[a][0], r.by_net[o][0]
    ja["path"] = _line(r, 8, 4, 12, 4)
    r._refresh({a})
    return r, o, jo


def _line(r, x0, y0, x1, y1):
    (i0, j0), (i1, j1) = r.g.cell(x0, y0), r.g.cell(x1, y1)
    n = max(abs(i1 - i0), abs(j1 - j0))
    return np.array([[0, i0 + (i1 - i0) * t // n, j0 + (j1 - j0) * t // n] for t in range(n + 1)])


def test_wide_track_asks_only_the_room_it_needs(tmp_path):
    r, k, _ = _two_nets(tmp_path, "VCC", [{"name": "Default", "clearance": 0.2, "track_width": 0.25}], [])
    assert r.width[k] == 0.5
    i, j = r.g.cell(10, 4)
    below = r._room(k, (0, r.g.H, 0, r.g.W))[0, i:, j]
    gap = int(torch.nonzero(below)[0]) * r.g.pitch  # centre to centre, to A's track
    need = 0.5 / 2 + 0.25 / 2 + 0.2
    assert need <= gap <= need + 3 * r.g.pitch


def test_pull_keeps_a_larger_netclass_clearance(tmp_path):
    r, k, job = _two_nets(tmp_path, "H", [{"name": "Default", "clearance": 0.2, "track_width": 0.25},
                          {"name": "HV", "clearance": 0.5, "track_width": 0.25}], [{"netclass": "HV", "pattern": "H"}])
    # H detours below A's track; straight at y = 4.6 would clear A by 0.35 mm, not H's 0.5
    job["path"] = np.concatenate([_line(r, 6, 4.6, 7, 4.6), _line(r, 7, 4.6, 7, 6)[1:], _line(r, 7, 6, 13, 6)[1:],
                                  _line(r, 13, 6, 13, 4.6)[1:], _line(r, 13, 4.6, 14, 4.6)[1:]])
    job["win"] = (0, r.g.H, 0, r.g.W)
    r._refresh({k})
    r._pull(time.monotonic(), 60)
    other = r.by_net[r.g.net_id["A"]][0]["path"][:, 1:]
    gap = np.linalg.norm(job["path"][:, None, 1:] - other[None], axis=2).min() * r.g.pitch
    assert gap >= 0.25 + 0.5


def test_drc_errors_compare_by_item_not_by_count():
    from pcbroute.router.route import drc_new_and_routing, outcome
    err = lambda x, what="Pad 1 of U1": {"type": "starved_thermal", "items": [{"description": what, "pos": {"x": x, "y": 0}}]}  # noqa: E731
    new, routing = drc_new_and_routing([err(1), err(3), err(4, "Track [A] on F.Cu")], [err(1), err(2), err(4, "Track [A] on F.Cu")])
    assert new == [err(3)] and routing == [err(3), err(4, "Track [A] on F.Cu")]  # one fixed, one introduced: seen
    bad = outcome({"kicad_drc": {"unconnected": 0, "errors": 2, "routing_errors": 2}})
    assert not bad["ok"] and "NOT READY" in bad["message"]
    assert outcome({"unrouted": 0})["ok"] and not outcome({"unrouted": 1})["ok"]


def test_search_drops_a_walk_that_does_not_reach_its_source(monkeypatch):
    from pcbroute.router import cpu_scan, grid
    monkeypatch.setattr(cpu_scan, "available", lambda D: False)  # the plain trace-back
    tgt_only = lambda D, *a, **k: D[0, 0, 0].__setitem__(3, 1.0) or 1  # noqa: E731  (stopped early: no chain back)
    monkeypatch.setattr(grid, "relax", tgt_only)
    job = {"win": (0, 1, 0, 4), "src": np.array([[0, 0, 0]]), "dst": np.array([[0, 0, 3]])}
    g = type("G", (), {"device": "cpu", "L": 1})()
    assert grid.search(g, [job], torch.ones(1, 1, 1, 4), torch.ones(1, 1, 4)) == [None]


def test_only_exposed_pads_take_vias():
    from pcbroute.router.board import Pad
    from pcbroute.router.grid import exposed_pads
    pad = lambda x, y, w, h, fp: Pad("U", "1", "A", x, y, w, h, 0.0, 0.0, ("F.Cu",), fp=fp)  # noqa: E731
    pins = lambda fp: [pad(x, y, 0.3, 0.8, fp) for x in (-1, 0, 1) for y in (-3, 3)]  # noqa: E731
    ep, shield = pad(0, 0, 3, 3, 0), [pad(x, 0, 1.6, 2, 1) for x in (-3, 3)]
    tab, part = pad(0, 6, 6, 5, 2), pad(2, 7, 1.6, 2, 2)  # a power tab off to one side, drawn with a part on it
    got = exposed_pads([ep, *pins(0), *shield, *pins(1), tab, part, *pins(2)])
    assert got == {id(ep), id(tab), id(part)}


def test_a_pad_shares_the_neighbouring_via_of_its_net(tmp_path):
    pad = lambda ref, x, y: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                             f'(pad "1" smd rect (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net 1 "GND")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    plane = '(zone (net 1) (net_name "GND") (layer "In1.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    p = tmp_path / "p.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (1 "In1.Cu" signal) (2 "In2.Cu" signal) '
                 f'(31 "B.Cu" signal)) (net 0 "") (net 1 "GND") {pad("G1", 3, 5)} {pad("G2", 4, 5)} {plane} {edge})')
    r = Router(bmod.load(p), 0.1, "cpu")
    for j, x in zip(r.jobs, (3, 4)):  # each pad straight up to its own via, 1 mm apart
        (a, c), (b, _) = r.g.cell(x, 5), r.g.cell(x, 6)
        j["path"] = np.array([[0, i, c] for i in range(a, b + 1)])
    r._refresh({0})
    assert len(r.items()[1]) == 2
    assert r._share_vias(time.monotonic(), 60) == 1
    assert len(r.items()[1]) == 1 and not any(len(c) for c in r.all_conflicts())


def test_a_collided_stitching_via_beside_another_of_its_net_is_not_moved(tmp_path):
    p = _board(tmp_path)
    zone = '(zone (net 2) (net_name "B") (layer "B.Cu") (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
    via = lambda x: f'(via (at {x} 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2))'  # noqa: E731
    p.write_text(p.read_text().rstrip()[:-1] + zone + via(5) + via(5.8) + ")")
    b = bmod.load(p)
    segs = [(4.6, 1, 4.6, 3, "F.Cu", "A", 0.25)]  # collides with the via at 5 only
    out = stitching_that_fits(b.kept_vias, segs, [], b.rules, Router(b, 0.1, "cpu").g)
    assert [v[:2] for v in out] == [(5.8, 2.0)]


def test_a_netclass_width_is_a_limit_not_a_preference(tmp_path):
    pad = lambda ref, x, y, code, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "w.kicad_pcb"  # G1 / G2 leave a 1 mm gap on the straight line: room for 0.25 mm, not for 0.8 mm
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "G") '
                 f'{pad("P1", 3, 5, 1, "A")} {pad("P2", 17, 5, 1, "A")} {pad("P3", 17, 8, 1, "A")} {pad("G1", 10, 4, 2, "G")} '
                 f'{pad("G2", 10, 6, 2, "")} {edge})')
    classes = [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]
    wide = {"name": "Power", "clearance": 0.2, "track_width": 0.8}
    classes = [*classes, wide]
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": classes, "netclass_patterns": [{"netclass": "Power", "pattern": "A"}]}}))
    r = Router(bmod.load(p), 0.1, "cpu")
    assert r.run(iters=20, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, vias = r.items()
    assert {s[6] for s in segs if s[5] == "A"} == {0.8}
    assert r.quality(segs, vias)["below_class_width"] == {}
    def feet():
        return [[set(x.tolist()) for x in r._job_foot(o)] for o in r.jobs]
    for o in r.jobs:
        o.pop("_foot", None), o.pop("wide", None)  # as during negotiation
    r._prefetch_foot(r.jobs)  # the batched footprints must be as wide as the single ones
    batched = feet()
    for o in r.jobs:
        o.pop("_foot", None)
    assert batched == feet()


def test_each_netclass_gets_its_own_via(tmp_path):
    pad = lambda ref, x, y, side, code, net: (  # noqa: E731
        f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "{side}.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "v.kicad_pcb"  # each net goes from the front to the back, so it needs a via
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "S") (net 2 "PWR") '
                 f'{pad("A", 3, 3, "F", 1, "S")} {pad("B", 17, 3, "B", 1, "S")} '
                 f'{pad("C", 3, 7, "F", 2, "PWR")} {pad("D", 17, 7, "B", 2, "PWR")} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3},
        {"name": "Power", "clearance": 0.2, "via_diameter": 1.2, "via_drill": 0.6}],
        "netclass_patterns": [{"netclass": "Power", "pattern": "PWR"}]}}))
    b = bmod.load(p)
    assert b.rules.net_via == {"PWR": (1.2, 0.6)} and b.rules.via("S") == (0.6, 0.3)
    r = Router(b, 0.1, "cpu")
    assert r.run(iters=20, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    out = tmp_path / "out.kicad_pcb"
    write(p, out, *r.items(), b.rules)
    text = out.read_text()
    assert "(size 1.2) (drill 0.6)" in text and "(size 0.6) (drill 0.3)" in text


@pytest.mark.parametrize("name", ["Usb", "Default"])
def test_a_netclass_pair_width_and_gap_are_followed(tmp_path, name):
    pad = lambda ref, x, y, code, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "30 0"), ("30 0", "30 12"), ("30 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "d.kicad_pcb"  # the two nets' pads 4 mm apart: the routes must come together by themselves
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "USB_P") (net 2 "USB_N") '
                 f'{pad("A", 3, 4, 1, "USB_P")} {pad("B", 27, 4, 1, "USB_P")} '
                 f'{pad("C", 3, 8, 2, "USB_N")} {pad("D", 27, 8, 2, "USB_N")} {edge})')
    classes = [{"name": "Default", "clearance": 0.2, "track_width": 0.25, "diff_pair_width": 0.2, "diff_pair_gap": 0.25}]
    if name != "Default":
        classes.append({"name": name, "clearance": 0.2, "track_width": 0.25, "diff_pair_width": 0.4, "diff_pair_gap": 0.6})
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": classes, "netclass_patterns": [{"netclass": "Usb", "pattern": "USB_*"}]}}))
    b = bmod.load(p)
    r = Router(b, 0.1, "cpu")
    assert r.run(iters=20, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    segs, vias = r.items()
    q = r.quality(segs, vias)
    if name == "Default":  # as before: no class limit
        assert not b.rules.pair_gap and not r.gap and q["pair_gap"] == {} and {s[6] for s in segs} == {0.25}
        return
    assert {s[6] for s in segs} == {0.4} and q["below_class_width"] == {}
    got = q["pair_gap"]["USB_P/USB_N"]
    assert got["gap_mm"] == 0.6 and got["held"] > 0.5 and got["closer_mm"] == 0, got


def test_a_pair_gap_under_the_clearance_is_reported(tmp_path):
    p = tmp_path / "d.kicad_pcb"
    pad = lambda x, n, net: (f'(footprint "R" (layer "F.Cu") (at {x} 1) (pad "1" smd rect (at 0 0) (size 1 1) '  # noqa: E731
                             f'(layers "F.Cu") (net {n} "{net}")))')
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "USB_P") (net 2 "USB_N") '
                 f'{pad(1, 1, "USB_P")} {pad(4, 2, "USB_N")})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2},
                    {"name": "Usb", "clearance": 0.3, "diff_pair_gap": 0.15}],
        "netclass_patterns": [{"netclass": "Usb", "pattern": "USB_*"}]}}))
    assert any("pair gap 0.15 mm is smaller" in x for x in bmod.load(p).rules.skipped)


def test_pulling_a_jog_straight_keeps_room_for_a_required_width(tmp_path):
    pad = lambda ref, x, y, code, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "j.kicad_pcb"  # beside G, the straight line has room for 0.25 mm but not for 0.8 mm
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "G") '
                 f'{pad("P1", 3, 5, 1, "A")} {pad("P2", 17, 5, 1, "A")} {pad("G1", 10, 5.9, 2, "G")} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}, {"name": "Power", "clearance": 0.2, "track_width": 0.8}],
        "netclass_patterns": [{"netclass": "Power", "pattern": "A"}]}}))
    r = Router(bmod.load(p), 0.1, "cpu")
    (i0, j0), (_, j1), (up, _) = r.g.cell(3, 5), r.g.cell(17, 5), r.g.cell(3, 4)
    n = i0 - up  # up at 45 degrees, along, back down: a path with room for the wide track
    rows = [i0 - t for t in range(n)] + [up] * (j1 - j0 - 2 * n) + [up + t for t in range(n + 1)]
    path = np.array([[0, i, j0 + t] for t, i in enumerate(rows)])
    job = next(j for j in r.jobs)
    job["path"], job["win"] = path, (0, r.g.H, 0, r.g.W)
    r._refresh({job["net"]})
    r._room = lambda k, win: torch.zeros((1, r.g.H, r.g.W), dtype=torch.bool)  # (no help from the width preference)
    r._pull(time.monotonic(), 30)
    assert job["path"][:, 1].min() < i0 - 1 and r._cost(job["path"], job) > 0
    beside = job["path"][job["path"][:, 2] == r.g.cell(10, 5)[1]]
    assert all(r.g.xy(c[1], c[2])[1] <= 4.8 + 1e-6 for c in beside)  # 5.4 (pad edge) - 0.2 - 0.4


def test_two_large_class_vias_too_close_are_a_conflict(tmp_path):
    pad = lambda ref, y, code, net: (f'(footprint "R" (layer "F.Cu") (at 2 {y}) (property "Reference" "{ref}") '  # noqa: E731
                                     f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "vv.kicad_pcb"
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") (net 3 "S") '
                 f'{pad("P1", 2, 1, "A")} {pad("P2", 3, 1, "A")} {pad("P3", 7, 2, "B")} {pad("P4", 8, 2, "B")} '
                 f'{pad("P5", 5, 3, "S")} {pad("P6", 6, 3, "S")} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.4, "via_drill": 0.2},
                    {"name": "Big", "clearance": 0.2, "via_diameter": 1.0, "via_drill": 0.5}],
        "netclass_patterns": [{"netclass": "Big", "pattern": x} for x in ("A", "B")]}}))
    r = Router(bmod.load(p), 0.1, "cpu")
    g = r.g

    def via_job(net, x):  # one via at (x, 5), nothing else
        i, j = g.cell(x, 5)
        return {"net": g.net_id[net], "path": np.array([[0, i, j], [1, i, j]]), "win": (0, g.H, 0, g.W),
                "src": np.zeros((1, 3), int), "dst": np.zeros((1, 3), int)}
    for apart, hit in ((1.05, True), (1.3, False)):  # two 1.0 mm vias need 1.2 mm between centres
        r.jobs = [via_job("A", 8.0), via_job("B", 8.0 + apart)]
        r.by_net = {o["net"]: [o] for o in r.jobs}
        r.foot, r.occ_t, r.occ_v = {}, torch.zeros_like(r.occ_t), torch.zeros_like(r.occ_v)
        r._refresh(set(r.by_net))
        assert [bool(len(c)) for c in r.all_conflicts()] == [hit, hit]
        assert bool(r._blockers(r.jobs[0])) == hit


def test_a_narrower_netclass_does_not_make_the_grid_finer(tmp_path):
    """A class narrower than Default lowers the base track for its own nets, but the grid pitch keeps following
    Default's width: a finer grid on every net cost zynq-som-pinguz about 40 connections."""
    p = tmp_path / "n.kicad_pcb"
    p.write_text('(kicad_pcb (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "A") '
                 '(footprint "R" (layer "F.Cu") (at 3 5) (property "Reference" "P1") '
                 '(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A"))))')
    classes = [{"name": "Default", "clearance": 0.09, "track_width": 0.12},
               {"name": "Fine", "clearance": 0.09, "track_width": 0.104}]
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": classes, "netclass_patterns": [{"netclass": "Fine", "pattern": "A"}]}}))
    r = bmod.load(p).rules
    assert r.track == 0.104 and r.net_width == {"A": 0.104}  # (the class width is still the limit for its nets)
    assert r.pitch() == 0.026  # (0.12 + 0.09) / 8, not (0.104 + 0.09) / 8 = 0.025


@pytest.mark.parametrize("e", [0, 1, 2, 3, 7, 40])
def test_a_large_window_is_pooled_by_rows_and_columns_with_the_same_values(e):
    import torch.nn.functional as F
    from pcbroute.router.route import _box_max
    t = torch.rand((2, 37, 91), generator=torch.Generator().manual_seed(e))
    assert torch.equal(_box_max(t, e), torch.nn.functional.max_pool2d(t, 2 * e + 1, 1, e)) if e < 19 else torch.equal(_box_max(t, e)[0, 0], torch.stack([t[0, :e + 1, max(0, x - e):x + e + 1].max() for x in range(91)]))
    z = F.pad(t, (e, e, e, e), value=1.0)
    assert torch.equal(_box_max(z, e, pad=False), F.max_pool2d(z, 2 * e + 1, 1))
