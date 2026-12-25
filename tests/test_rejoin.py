"""Nets that KiCad finds in pieces on the written board, although the router has a path for each connection."""

from copperway.router import board as bmod
from copperway.router import rejoin
from copperway.router.quality import _copper
from copperway.router.route import Router

EDGE = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
OPEN = [{"items": [{"description": "Zone [GND] on F.Cu, priority 0"}, {"description": "Zone [GND] on F.Cu, priority 0"}]}]


def _pad(ref, x, y=5, net="GND", code=1):
    return (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')


def _fill(x0, x1):
    return f'(filled_polygon (layer "F.Cu") (pts (xy {x0} 1) (xy {x1} 1) (xy {x1} 9) (xy {x0} 9)))'


def _board(path, body):
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "GND") '
                    f'(net 2 "S") {body} {EDGE})')
    return bmod.load(path)


def _zone(*fills):
    return ('(zone (net 1) (net_name "GND") (layer "F.Cu") (polygon (pts (xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9))) '
            + " ".join(fills) + ")")


def _cut(path):  # GND pads on two halves of a pour, a track of S from edge to edge between them on F.Cu
    return _board(path, f'{_pad("P1", 5)} {_pad("P2", 15)} {_pad("S1", 10, 1.2, "S", 2)} {_pad("S2", 10, 8.8, "S", 2)} '
                        f'{_zone(_fill(1, 9.4), _fill(10.6, 19))}')


def test_a_cut_pour_gets_a_track_from_one_half_to_the_other(tmp_path):
    p = tmp_path / "cut.kicad_pcb"
    r = Router(_cut(p), 0.1, "cpu")
    r.jobs = [j for j in r.jobs if r.b.nets[j["net"]] == "S"]  # (the pour joins GND, say: only S is routed)
    r.by_net = {j["net"]: [j] for j in r.jobs}
    r.route_batch(r.jobs, 0.0, hard=True)
    r._refresh(set(r.by_net))
    assert len(rejoin.pieces(r.b, "GND", *_copper(p, r.b))) == 2
    (j,) = rejoin.jobs(r, p, OPEN, 60)
    segs, vias = r.items()
    gnd = [s for s in segs if s[5] == "GND"]
    assert len([v for v in vias if v[2] == "GND"]) == 2 and any(s[4] == "B.Cu" for s in gnd)  # below the track of S
    xs = [x for s in gnd for x in (s[0], s[2])]
    assert min(xs) < 9.4 and max(xs) > 10.6
    assert not any(len(c) for c in r.all_conflicts())
    rejoin.drop(r, [j])
    assert r.items()[1] == [] and all(s[5] == "S" for s in r.items()[0])  # as before


def test_nothing_happens_where_the_router_knows_the_open_connection(tmp_path):
    p = tmp_path / "cut.kicad_pcb"
    r = Router(_cut(p), 0.1, "cpu")  # nothing is routed: one GND connection is open in the router too
    before = list(r.jobs)
    assert rejoin.jobs(r, p, OPEN, 60) == [] and r.jobs == before
    assert rejoin.jobs(r, p, [], 60) == []


def test_pieces_of_a_net(tmp_path):
    p = tmp_path / "p.kicad_pcb"
    body = (f'{_pad("P1", 3)} {_pad("P2", 8)} {_pad("P3", 16)} '
            '(segment (start 3 5) (end 5 5) (width 0.25) (layer "F.Cu") (net 1)) '
            '(segment (start 5 5) (end 8 5) (width 0.25) (layer "F.Cu") (net 1)) '
            '(segment (start 12 5) (end 13 5) (width 0.25) (layer "B.Cu") (net 1)) '
            '(gr_poly (pts (xy 12.5 4) (xy 14 4) (xy 14 6) (xy 12.5 6)) (width 0) (fill solid) (layer "B.Cu") (net 1))')
    b = _board(p, body)
    got = [(sorted(b.pads[q].ref for q in c["pads"]), len(c["tracks"]), len(c["shapes"])) for c in
           rejoin.pieces(b, "GND", *_copper(p, b))]
    assert sorted(got) == [([], 1, 1), (["P1", "P2"], 2, 0), (["P3"], 0, 0)]


def test_a_moved_stitching_via_keeps_its_old_place():
    kept = [(1.0, 1.0, 0.6, 0.3, "GND", False, (0.5, 0.5)), (4.0, 4.0, 0.6, 0.3, "GND", False), (9.0, 9.0, 0.6, 0.3, "GND", False)]
    fits = lambda vs: [vs[0], (5.0, 5.0, *vs[1][2:], vs[1][:2])]  # noqa: E731  (one stays, one moves, one goes)
    assert rejoin.stitching(fits, kept) == [kept[0], (5.0, 5.0, 0.6, 0.3, "GND", False, (4.0, 4.0))]


def test_a_pocket_of_the_pour_gets_a_via(tmp_path):
    # sparkfun-ideal-diode: the island on F.Cu holds one through-hole pad only, so KiCad counts none of its spokes
    p = tmp_path / "pocket.kicad_pcb"
    tht = lambda ref, x: (f'(footprint "J" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                          '(pad "1" thru_hole circle (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu") (net 1 "GND")))')
    island = '(filled_polygon (layer "F.Cu") (pts (xy 3 3) (xy 7 3) (xy 7 7) (xy 5 5.7) (xy 3 7)))'  # (it meets the pad)
    back = '(filled_polygon (layer "B.Cu") (pts (xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9)))'
    r = Router(_board(p, f'{tht("J1", 5)} {tht("J2", 15)} {_zone(island, back)}'), 0.1, "cpu")
    err = [{"type": "starved_thermal", "description": "Thermal relief (layer F.Cu; 2 spokes connected to isolated island)",
            "items": [{"description": "Zone [GND] on F.Cu", "pos": {"x": 0, "y": 0}},
                      {"description": "PTH pad 1 [GND] of J1", "pos": {"x": 5, "y": 5}}]}]
    r.jobs, r.by_net = [], {}
    assert rejoin.pocket_vias(r, p, [], 60) == []
    assert len(rejoin.pocket_vias(r, p, err * 2, 60)) == 1  # one, although the error is there twice
    ((x, y, net),) = r.items()[1]
    assert net == "GND" and 3 < x < 7 and 3 < y < 7 and (x - 5) ** 2 + (y - 5) ** 2 > 0.8 ** 2
