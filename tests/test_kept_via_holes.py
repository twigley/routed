"""Tracks and vias keep the hole clearance from the design's vias in pads, not only the copper clearance."""
import json

import numpy as np
import pytest

from copperway.router import board as bmod
from copperway.router.grid import FREE, Grid, pad_dist
from copperway.router.route import drc_new_and_routing, input_copper, merge_vias, outcome, thermal_spokes
from copperway.verify import drc_kicad


def test_a_small_ring_does_not_let_a_track_into_the_hole_clearance(tmp_path):
    # imu-array-sensor: vias of 0.35 / 0.2 mm in exposed pads, clearance 0.1 mm, hole clearance 0.225 mm: other nets'
    # tracks stood 0.175 mm from the hole on the layers without the pad
    p = tmp_path / "k.kicad_pcb"
    pad = lambda ref, x, net, code, s: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "GND") (net 2 "S") '
                 f'{pad("U1", 5, "GND", 1, 2)} {pad("U2", 15, "GND", 1, 2)} {pad("S1", 10, "S", 2, 0.5)} {pad("S2", 18, "S", 2, 0.5)} '
                 f'(via (at 5 5) (size 0.35) (drill 0.2) (layers "F.Cu" "B.Cu") (net 1)) {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_hole_clearance": 0.225, "min_through_hole_diameter": 0.2, "min_via_diameter": 0.2}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.1, "track_width": 0.1, "via_diameter": 0.35, "via_drill": 0.2}]}}))
    b = bmod.load(p)
    assert [v[5] for v in b.kept_vias] == [True]
    g = Grid(b, 0.02)
    k = g.net_id["S"]
    ii, jj = np.mgrid[0:g.H, 0:g.W]
    d = np.hypot(g.x0 + jj * g.pitch - 5, g.y0 + ii * g.pitch - 5)
    for owner, w in ((g.owner_t, b.rules.track), (g.owner_n, b.rules.neck)):
        o = owner[g.net_cls[k], 1].numpy()  # B.Cu: only the via is there
        assert d[(o == FREE) | (o == k)].min() >= 0.1 + 0.225 + w / 2
        assert ((o == FREE) | (o == k))[(d > 0.1 + 0.225 + w / 2 + 0.05) & (d < 1)].all()  # and no farther than needed


NETS = {"GND": 1, "S": 2, "HV": 3}


def _pad(ref, x, y, net, w, h=None, layers='"F.Cu"'):
    return (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" smd rect (at 0 0) (size {w} {h or w}) (layers {layers}) ' + (f'(net {NETS[net]} "{net}")' if net else "") + "))")


def _via(x, y, net, size=0.35, drill=0.2, uid="v1"):
    return f'(via (at {x} {y}) (size {size}) (drill {drill}) (layers "F.Cu" "B.Cu") (net {NETS[net]}) (uuid "{uid}"))'


def _load(path, body, hole=0.225, hv=0.1, dru=""):
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") '
                    + " ".join(f'(net {k} "{n}")' for n, k in NETS.items()) + f" {body} {edge})")
    cls = {"track_width": 0.1, "via_diameter": 0.35, "via_drill": 0.2}
    path.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_hole_clearance": hole, "min_through_hole_diameter": 0.2, "min_via_diameter": 0.2}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.1, **cls}, {"name": "HV", "clearance": hv, **cls}],
                         "netclass_patterns": [{"netclass": "HV", "pattern": "HV"}]}}))
    if dru:
        path.with_suffix(".kicad_dru").write_text("(version 1)\n" + dru)
    return bmod.load(path)


def _free(g, owner, net):
    """(distance of each cell from (5, 5), whether the net may use the cell)"""
    k = g.net_id[net]
    ii, jj = np.mgrid[0:g.H, 0:g.W]
    o = owner[g.net_cls[k]].numpy()
    return np.hypot(g.x0 + jj * g.pitch - 5, g.y0 + ii * g.pitch - 5), (o == FREE) | (o == k)


def test_a_via_in_a_pad_keeps_the_clearance_of_its_own_net_class(tmp_path):
    # moteus-r5: 16 tracks stood too near to the thermal vias of a net with a larger class
    b = _load(tmp_path / "k.kicad_pcb", _pad("U1", 5, 5, "HV", 2) + _pad("U2", 15, 5, "HV", 2) + _pad("S1", 10, 5, "S", 0.5)
              + _pad("S2", 18, 5, "S", 0.5) + _via(5, 5, "HV"), hv=0.4)
    g = Grid(b, 0.02)
    d, ok = _free(g, g.owner_t[:, 1], "S")
    assert d[ok].min() >= 0.175 + 0.4 + b.rules.track / 2
    d, ok = _free(g, g.owner_vs[2], "S")
    assert d[ok].min() >= 0.175 + 0.4 + b.rules.via_d / 2


@pytest.mark.parametrize("cond, read", [("A.Type == 'Via' && B.Pad_Type == 'SMD'", True), ("B.Type == 'Via' && A.Type == 'Pad'", True),
                                        ("A.Type == 'Via' && B.Pad_Type == 'SMD' && A.NetName == 'S'", False),
                                        ("A.Type == 'Track' && B.Pad_Type == 'SMD'", False), ("A.Type == 'Via'", False)])
def test_a_rule_keeps_the_holes_of_vias_out_of_smd_pads(tmp_path, cond, read):
    # controlpanelv3s: the router put vias into exposed pads, which this rule of the board forbids
    b = _load(tmp_path / "k.kicad_pcb", _pad("U1", 5, 5, "GND", 3) + _pad("U2", 15, 5, "GND", 1) + _pad("P", 5, 5, "", 0.5, layers='"F.Paste"'),
              dru=f'(rule "no via in pad" (constraint physical_hole_clearance (min 0.3mm)) (condition "{cond}"))')
    assert b.rules.via_hole_pad == (0.3 if read else 0) and any("no via in pad" in w for w in b.rules.skipped) != read
    g = Grid(b, 0.02)
    k = g.net_id["GND"]
    for level in (0, 1, 2):
        ii, jj = np.nonzero(np.isin(g.owner_vs[level][g.net_cls[k]].numpy(), (FREE, k)))
        gap = pad_dist(b.pads[0], g.x0 + jj * g.pitch, g.y0 + ii * g.pitch).min() - 0.1
        assert gap >= 0.3 if read else level < 2 or gap < 0


def test_a_pin_escape_keeps_the_hole_clearance(tmp_path):
    # 0.2 mm pins at 0.4 mm pitch: their exact escapes knew no kept via, and no hole
    pins = "".join(f'(pad "{i + 1}" smd rect (at {0.4 * i - 0.8} 0) (size 0.2 0.8) (layers "F.Cu") (net {NETS[n]} "{n}"))'
                   for i, n in enumerate(["GND", "S", "HV", "S", "GND"]))
    body = f'(footprint "Q" (layer "F.Cu") (at 5 4) (property "Reference" "U1") {pins} (pad "9" smd rect (at 0 4) (size 0.6 0.6) (layers "F.Cu")))'
    body += _pad("R1", 12, 3, "S", 0.5) + _pad("R2", 12, 5, "HV", 0.5) + _pad("R3", 14, 5, "GND", 0.5)
    vias = [(5.86, 3.5)]  # 0.46 mm beside a pin: clear of the ring, but 0.26 mm from the hole
    body += "".join(_pad(f"T{i}", x, y, "GND", 0.3) + _via(x, y, "GND", 0.3, 0.2, f"v{i}") for i, (x, y) in enumerate(vias))
    p = tmp_path / "k.kicad_pcb"
    b = _load(p, body, hole=0.3)
    pro = json.loads(p.with_suffix(".kicad_pro").read_text())
    pro["board"]["design_settings"]["rules"]["min_track_width"] = 0.2
    for c in pro["net_settings"]["classes"]:
        c.update(clearance=0.2, track_width=0.2)
    p.with_suffix(".kicad_pro").write_text(json.dumps(pro))
    b = bmod.load(p)
    assert [v[5] for v in b.kept_vias] == [True]
    g = Grid(b, 0.05)
    found = 0
    for q, (_, pts, w) in g.escapes.items():
        if b.pads[q].net != "GND":
            found += 1
            for a, e in zip(pts, pts[1:]):
                t = np.linspace(0, 1, 200)[:, None]
                P = np.array(a) + t * (np.array(e) - a)
                for v in vias:
                    assert np.hypot(*(P - v).T).min() - 0.1 - w / 2 >= 0.3 - 1e-4
    assert found


def test_two_near_vias_of_wide_tracks_become_one():
    # moteus-r5: two holes over each other, because the 0.5 mm tracks were wider than the vias
    segs = [(0, 0, 0, 5, "F.Cu", "S", 0.5), (0, 5.1, 0, 9, "B.Cu", "S", 0.5)]
    vias = [(0, 5, "S"), (0, 5.1, "S")]
    assert merge_vias(segs, vias, 0.45, 0.458)[1] == vias  # (without a least width: as before)
    out, kept = merge_vias(segs, vias, 0.45, 0.458, 0.127)
    assert kept == [(0, 5, "S")]
    (stub,) = [s for s in out if s not in segs]
    assert stub[:4] == (0, 5.1, 0, 5) and stub[4] == "B.Cu" and 0.4 < stub[6] < 0.458
    far = [(0, 5, "S"), (0, 5.45, "S")]  # their rings touch in a point only: no stub fits
    assert merge_vias([segs[0], (0, 5.45, 0, 9, "B.Cu", "S", 0.5)], far, 0.46, 0.458, 0.127)[1] == far


def test_errors_of_the_designers_vias_are_not_ours(tmp_path):
    p = tmp_path / "k.kicad_pcb"
    b = _load(p, _pad("U1", 5, 5, "GND", 2) + _via(5, 5, "GND") + _via(9, 5, "GND", uid="v2") + _via(12, 5, "GND", 0.15, 0.1, "small"))
    ids = input_copper(p, b.rules)
    assert ids == {"v1": (5, 5), "v2": (9, 5)}  # (the small one is written larger)

    def err(uid, x, other="Pad 1 [S] of U3 on F.Cu", kind="hole_clearance"):
        return {"type": kind, "items": [{"description": "Via [GND] on F.Cu - B.Cu", "uuid": uid, "pos": {"x": x, "y": 5}},
                                        {"description": other, "uuid": "p", "pos": {"x": 1, "y": 1}}]}
    assert drc_new_and_routing([err("v1", 5)], [err("v1", 5)], ids) == ([], [])  # the input has it too (zynq-som-pinguz)
    assert drc_new_and_routing([err("v1", 5)], [], ids)[1]  # the input does not have it
    full = [err("x", n) for n in range(100, 299)]  # KiCad stops at 199: the rest is not in the list (ottercast-audio-v2)
    assert drc_new_and_routing([err("v1", 5)], full, ids) == ([], [])
    assert drc_new_and_routing([err("v1", 5)], full[1:], ids)[1]
    for ours in (err("v2", 9.5), err("new", 7), err("v1", 5, "Track [S] on F.Cu, length 1 mm"), err("v1", 5, "Zone [S] on F.Cu"),
                 err("small", 12), err("v1", 5, kind="starved_thermal")):
        assert drc_new_and_routing([ours], full, ids) == ([ours], [ours])


def test_a_full_list_of_errors_is_no_clean_board():
    d = drc_kicad.parse_drc_json({"violations": [{"type": "hole_clearance", "severity": "error"}] * 199 + [{"type": "a", "severity": "warning"}] * 199})
    assert d.capped_types == ["hole_clearance"]
    k = {"unconnected": 0, "errors": 199, "routing_errors": 0}
    assert outcome({"kicad_drc": k})["ok"]
    out = outcome({"kicad_drc": {**k, "capped_types": d.capped_types}})
    assert not out["ok"] and "199" in out["message"] and "hole_clearance" in out["message"]


def test_a_repair_spoke_keeps_the_hole_clearance_from_our_vias(tmp_path):
    pour = ('(zone (net 1) (net_name "GND") (layer "F.Cu") (uuid "z") (polygon (pts (xy 2 2) (xy 12 2) (xy 12 8) (xy 2 8))) '
            '(filled_polygon (layer "F.Cu") (pts (xy 6 3) (xy 9 3) (xy 9 7) (xy 6 7))))')
    # the pour lies to the right of U1, and vias of S with a small ring leave a gap of 0.7 mm on the straight way
    body = _pad("U1", 5, 5, "GND", 1) + _pad("U2", 8, 5, "GND", 0.5) + _pad("S1", 15, 5, "S", 0.5) + _pad("S2", 18, 5, "S", 0.5) + pour
    p = tmp_path / "k.kicad_pcb"
    err = [{"type": "starved_thermal", "description": "Thermal relief (layer F.Cu; zone min spoke count 2; actual 1)",
            "items": [{"description": "Zone [GND] on F.Cu", "uuid": "z", "pos": {"x": 2, "y": 2}},
                      {"description": "Pad 1 [GND] of U1 on F.Cu", "pos": {"x": 5, "y": 5}}]}]
    b = _load(p, body, hole=0.4)
    g = Grid(b, 0.02)
    text = p.read_text()
    ours = "".join(_via(5.75, y, "S", uid=f"o{y}") for y in (4.1, 4.8, 5.5))
    p.write_text(text[:-1] + ours + ")")
    for x1, y1, x2, y2, _, _, w in thermal_spokes(p, err, g):
        t = np.linspace(0, 1, 300)
        gap = min(np.hypot(x1 + t * (x2 - x1) - 5.75, y1 + t * (y2 - y1) - y).min() for y in (4.1, 4.8, 5.5)) - 0.1 - w / 2
        assert gap >= 0.4 - 1e-3
    p.write_text(text)
    assert len(thermal_spokes(p, err, g)) == 1
