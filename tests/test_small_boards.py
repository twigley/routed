"""Causes of open connections on small boards of the 2026-12-23 benchmark (docs/design/SMALL_BOARD_FAILURES.md)."""
import itertools
import json
import math

import numpy as np
import pytest

from copperway.router import board as bmod
from copperway.router import route
from copperway.router.grid import FREE, Grid, pad_dist
from copperway.router.route import Router, thermal_spokes
from copperway.verify import drc_kicad

NETS = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}


def _net(n):
    return f'(net {NETS[n]} "{n}")' if n else ""


def _fp(ref, x, y, body, attr=""):
    return f'(footprint "F" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") {attr} {body})'


def _smd(num, x, y, w, h, net, layers='"F.Cu"'):
    return f'(pad "{num}" smd rect (at {x} {y}) (size {w} {h}) (layers {layers}) {_net(net)})'


def _load(path, body, layers=2, w=20, h=12, minimum=0.0, **more):
    inner = " ".join(f'({k} "In{k}.Cu" signal)' for k in range(1, layers - 1))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))' for a, b in
                    [("0 0", f"{w} 0"), (f"{w} 0", f"{w} {h}"), (f"{w} {h}", f"0 {h}"), (f"0 {h}", "0 0")])
    path.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) {inner} (31 "B.Cu" signal) (38 "B.Mask" user) '
                    f'(39 "F.Mask" user)) (net 0 "") {" ".join(map(_net, NETS))} {body} {edge})')
    path.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_track_width": minimum}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6,
                                      "via_drill": 0.3, **more}]}}))
    return bmod.load(path)


def _routes(b, pitch=0.05):
    r = Router(b, pitch, "cpu")
    return r, r.run(iters=15, budget_s=60, log=lambda *_: None)["unrouted"]


@pytest.mark.parametrize("opening", [
    '(pad "" smd rect (at 0 0) (size 4.4 4.4) (layers "F.Mask"))',  # mm32, sf-motion: the opening is a pad of its own
    '(fp_line (start -2 0.6) (end 2 0.6) (stroke (width 1) (type solid)) (layer "F.Mask"))',  # not over the pad's centre
])
def test_an_opening_over_a_pad_belongs_to_the_net_of_the_pad(tmp_path, opening):
    b = _load(tmp_path / "m.kicad_pcb", _fp("Q1", 5, 5, _smd(1, 0, 0, 4, 1, "A") + opening) + _fp("R1", 15, 5, _smd(1, 0, 0, 1, 1, "A"))
              + _fp("R2", 5, 11, _smd(1, 0, 0, 1, 1, "B")) + _fp("R3", 15, 11, _smd(1, 0, 0, 1, 1, "B")))
    assert [m[3] for m in b.mask_openings] == [("A",)]
    g = Router(b, 0.05, "cpu").g
    at = lambda net, x, y: int(g.owner_t[g.net_cls[g.net_id[net]], 0][g.cell(x, y)]) in (FREE, g.net_id[net])  # noqa: E731
    assert at("A", 5, 6) and not at("B", 5, 6)  # in the opening, beside the pad
    assert _routes(b)[1] == 0


def test_a_ring_without_a_fill_is_open_inside(tmp_path):
    # oshw-recamera: a microphone with a copper ring around its middle pad, read as a disc, closed the pad
    ring = '(fp_circle (center 0 0) (end 2 0) (stroke (width 0.3) (type solid)) (fill none) (layer "F.Cu"))'
    b = _load(tmp_path / "r.kicad_pcb", _fp("M1", 6, 6, _smd(1, 0, 0, 0.8, 0.8, "A") + ring) + _fp("R1", 15, 6, _smd(1, 0, 0, 1, 1, "A")))
    r, unrouted = _routes(b)
    segs, vias = r.items()
    assert unrouted == 0 and any(math.dist(v[:2], (6, 6)) < 1.6 for v in vias)  # under the ring, by a via inside it
    assert not any(s[4] == "F.Cu" and abs(math.dist(p, (6, 6)) - 2) < 0.4 for s in segs for p in (s[:2], s[2:4]))
    solid = _load(tmp_path / "s.kicad_pcb", _fp("M1", 6, 6, _smd(1, 0, 0, 0.8, 0.8, "A") + ring.replace("none", "solid"))
                  + _fp("R1", 15, 6, _smd(1, 0, 0, 1, 1, "A")))
    assert _routes(solid)[1] == 1


def test_each_pad_of_a_net_tie_keeps_a_way_out(tmp_path):
    # tobycm: an antenna whose legs are drawn wider than its pads, with one net at each foot
    leg = lambda x: f'(fp_poly (pts (xy {x - 0.45} 0) (xy {x + 0.45} 0) (xy {x + 0.45} 4) (xy {x - 0.45} 4)) (stroke (width 0) (type solid)) (fill yes) (layer "F.Cu"))'  # noqa: E731,E501
    body = (_fp("AE1", 8, 6, _smd(1, 0, 0.1, 0.2, 0.2, "A") + _smd(2, 2, 0.1, 0.2, 0.2, "B") + leg(0) + leg(2),
                '(net_tie_pad_groups "1, 2")')
            + _fp("R1", 5, 2, _smd(1, 0, 0, 1, 1, "A")) + _fp("R2", 14, 2, _smd(1, 0, 0, 1, 1, "B")))
    r, unrouted = _routes(_load(tmp_path / "t.kicad_pcb", body))
    assert unrouted == 0
    for s in r.items()[0]:  # out at the top, not along the antenna
        assert max(s[1], s[3]) < 6.5
    assert _routes(_load(tmp_path / "n.kicad_pcb", body.replace("(net_tie_pad_groups \"1, 2\")", "")))[1] == 2


@pytest.mark.skipif(not drc_kicad.find_kicad_cli(), reason="kicad-cli not installed")
@pytest.mark.parametrize("depth", [0.1, 0.22])  # the pad at the end of the leg, and 0.12 mm behind it
@pytest.mark.parametrize("first", ["0", "f"])
def test_kicad_accepts_the_way_out_of_a_net_tie_in_each_uuid_order(tmp_path, monkeypatch, first, depth):
    # KiCad starts each comparison at the item with the lower uuid. For a sense pad inside a larger pad (cynthion) the
    # result depends on that, so the tracks here come before the copper of the tie, then after it
    count = itertools.count(1)
    uid = lambda c: f'{c}0000000-0000-4000-8000-{next(count):012d}'  # noqa: E731
    named = lambda text: text[:-1] + f' (uuid "{uid("8")}"))'  # noqa: E731
    leg = lambda x: named(f'(fp_poly (pts (xy {x - 0.45} 0) (xy {x + 0.45} 0) (xy {x + 0.45} 4) (xy {x - 0.45} 4)) (stroke (width 0) (type solid)) (fill yes) (layer "F.Cu"))')  # noqa: E731,E501
    body = (_fp("AE1", 8, 6, named(_smd(1, 0, depth, 0.2, 0.2, "A")) + named(_smd(2, 2, depth, 0.2, 0.2, "B")) + leg(0) + leg(2),
                '(net_tie_pad_groups "1, 2")')
            + _fp("R1", 5, 2, named(_smd(1, 0, 0, 1, 1, "A"))) + _fp("R2", 14, 2, named(_smd(1, 0, 0, 1, 1, "B"))))
    src, dst = tmp_path / "t.kicad_pcb", tmp_path / "out.kicad_pcb"
    b = _load(src, body)
    r, unrouted = _routes(b)
    monkeypatch.setattr(route.uuid, "uuid4", lambda: uid(first))
    route.write(src, dst, *r.items(), b.rules)
    dst.with_suffix(".kicad_pro").write_text(src.with_suffix(".kicad_pro").read_text())
    d = drc_kicad.run_drc(dst)
    assert unrouted == 0 and not d.unconnected and not d.errors


@pytest.mark.parametrize("option, inner_ok", [("(remove_unused_layers yes) (keep_end_layers yes)", False),
                                              ("(remove_unused_layers no)", True), ("", True)])
def test_a_track_on_an_inner_layer_reaches_the_hole_of_a_pad_without_a_ring_there(tmp_path, option, inner_ok):
    # sparkfun-iot-redboard-rp2350: KiCad found 3 connections open that ended on a ring that is not there. Its check
    # accepts a track end inside the hole (measured: 0.05 mm beyond it too, not more)
    pad = f'(pad "1" thru_hole circle (at 0 0) (size 2 2) (drill 1) (layers "*.Cu") {option} {_net("A")})'
    b = _load(tmp_path / "h.kicad_pcb", _fp("J1", 5, 6, pad) + _fp("R1", 15, 6, _smd(1, 0, 0, 1, 1, "A")), layers=4)
    g = Grid(b, 0.05, "cpu")
    ring = [(int(g.tht[g.cell(5 + x, 6)]) == g.net_id["A"]) for x in (0.0, 0.4, 0.8)]
    assert ring == [True, True, inner_ok]


def _row(front=""):
    """Five 0.2 mm pins at 0.4 mm pitch with 0.2 mm rules: each has one way out only, along its own axis."""
    pins = "".join(_smd(i + 1, 0.4 * i - 0.8, 0, 0.2, 0.8, n) for i, n in enumerate("ABCDE"))
    far = "".join(_fp(f"R{n}", 3 + 3.5 * i, 10.5, _smd(1, 0, 0, 1, 1, n)) for i, n in enumerate("ABCDE"))
    body = _smd(9, 0, 4.5, 0.6, 0.6, "")  # the rest of the part: the pins are at its upper side
    return _fp("U1", 10, 4, pins + body) + far + front


def test_a_pin_with_a_part_in_front_escapes_below_its_own_part(tmp_path):
    # composermidicv, mnt-reform2-trackball2, e-paper-climate-logger: a pin that found no way outward stayed closed
    wall = _fp("C1", 10, 2.9, _smd(1, 0, 0, 3, 0.8, "E"))
    b = _load(tmp_path / "w.kicad_pcb", _row(wall), minimum=0.2)
    g = Grid(b, 0.05, "cpu")
    pins = [q for q, p in enumerate(b.pads) if p.ref == "U1" and p.net in ("B", "C", "D")]
    assert set(pins) <= set(g.escapes)
    for q in pins:
        layer, pts, w = g.escapes[q]
        assert pts[-1][1] > 4.4  # inward
        for a, e in zip(pts, pts[1:]):  # and legal: 0.2 mm from the copper of every other net
            t = np.linspace(0, 1, 200)
            x, y = a[0] + t * (e[0] - a[0]), a[1] + t * (e[1] - a[1])
            for o in b.pads:
                if o.net != b.pads[q].net:
                    assert pad_dist(o, x, y).min() - w / 2 > 0.2 - 1e-4
    assert _routes(b)[1] == 0


def test_a_starved_pad_gets_a_spoke_that_adds_copper(tmp_path):
    fill = lambda x0, y0, x1, y1: (f'(filled_polygon (layer "F.Cu") (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) '  # noqa: E731
                                   f'(xy {x0} {y1})))')
    zone = lambda uid, *fills: ('(zone (net 1) (net_name "A") (layer "F.Cu") (uuid "%s") (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.4)) (polygon (pts (xy 1 1) (xy 19 1) '  # noqa: E731
                                '(xy 19 11) (xy 1 11))) %s)' % (uid, " ".join(fills)))
    pads = _fp("U1", 5, 5, _smd(1, 0, 0, 1, 3, "A")) + _fp("U2", 5, 9, _smd(1, 0, 0, 1, 1, "A"))
    err = [{"type": "starved_thermal", "description": "Thermal relief (layer F.Cu; zone min spoke count 2; actual 1)",
            "items": [{"description": "Zone [A] on F.Cu", "uuid": "z1", "pos": {"x": 1, "y": 1}},
                      {"description": "Pad 1 [A] of U1 on F.Cu", "pos": {"x": 5, "y": 5}}]}]
    # the pour of the zone touches the lower end of the pad by its one spoke, and lies beside the pad with a gap
    spoke = fill(4.8, 6.3, 5.2, 7.2)
    p = tmp_path / "z.kicad_pcb"
    b = _load(p, pads + zone("z1", spoke.replace("(xy 5.2 7.2)", "(xy 5.2 7.0) (xy 9 7.0) (xy 9 9.4) (xy 4.8 9.4)")))
    ((x1, y1, x2, y2, *_),) = thermal_spokes(p, err, Grid(b, 0.05, "cpu"))
    assert y1 > 5.5 and y2 > 7.0  # from the lower end of the long pad: 2 mm from its centre do not reach the pour
    assert abs(x2 - 5) > 0.2 or abs(x1 - 5) > 0.2  # not on the spoke that is there
    # only another zone of the net is near: KiCad would not count a track into it
    b = _load(p, pads + zone("z1", fill(14, 2, 18, 9)) + zone("z2", fill(4, 6.8, 9, 9.4)))
    assert thermal_spokes(p, err, Grid(b, 0.05, "cpu")) == []
