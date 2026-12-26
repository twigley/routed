"""A via that the designer put in a pad joins the layers: a connection may use it, and it stays on the board
(docs/design/trials/designer_copper/, fault 2)."""
import json
import re

import pytest

from copperway.router import board as bmod
from copperway.router import route, small_via
from copperway.router.route import Router


@pytest.fixture(autouse=True)
def no_smaller_via(monkeypatch):
    monkeypatch.setattr(small_via, "ON", False)  # (it would find a way out of the box at the end)


def _pad(ref, x, y, net, w=0.4, h=0.4):
    return (f'(footprint "{ref}" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "F.Cu") (net "{net}")))')


def _board(tmp_path, via: str, walls=True):
    """A1 in a closed box of other copper on F.Cu, too narrow for a via of ours (0.5 mm). The only way out is the design's via."""
    items = _pad("A1", 5, 5, "A") + _pad("A2", 12, 5, "A")
    if walls:
        items += "".join(_pad(f"W{n}", 5 + dx, 5 + dy, "W", w, h) for n, (dx, dy, w, h) in enumerate(
            [(0.66, 0, 0.6, 1.92), (-0.66, 0, 0.6, 1.92), (0, 0.66, 1.92, 0.6), (0, -0.66, 1.92, 0.6)]))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "16 0"), ("16 0", "16 10"), ("16 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "b.kicad_pcb"
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {items} {via} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_clearance": 0.15, "min_via_diameter": 0.4, "min_through_hole_diameter": 0.2,
                                                "min_hole_clearance": 0.15}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.15, "track_width": 0.15, "via_diameter": 0.8, "via_drill": 0.4}]}}))
    return p


VIA = '(via (at 5 5) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net "A"))'


def _run(p):
    r = Router(bmod.load(p, "jlcpcb"), 0.05, "cpu")
    return r, r.run(30, 60.0, log=lambda _: None)


def test_without_the_via_there_is_no_way(tmp_path):
    assert _run(_board(tmp_path, ""))[1]["unrouted"] == 1


def test_a_connection_uses_the_via_of_the_design_and_it_stays(tmp_path):
    p = _board(tmp_path, VIA)
    r, rep = _run(p)
    assert rep["unrouted"] == 0
    segs, vias = r.items()
    assert not [v for v in vias if abs(v[0] - 5) < 1 and abs(v[1] - 5) < 1]  # none of ours beside it
    ends = [(s[0], s[1]) for s in segs if s[4] == "B.Cu"] + [(s[2], s[3]) for s in segs if s[4] == "B.Cu"]
    assert min(((x - 5) ** 2 + (y - 5) ** 2) ** 0.5 for x, y in ends) <= 0.2  # the track ends on the via's copper
    kept = route.stitching_that_fits(r.b.kept_vias, segs, vias, r.b.rules, r.g)
    assert [v[:2] for v in kept] == [(5.0, 5.0)]
    out = tmp_path / "out.kicad_pcb"
    route.write(p, out, segs, vias, r.b.rules, kept_vias=kept)
    assert re.search(r"\(via\s+\(at 5(\.0)? 5(\.0)?\)", out.read_text())


def test_kicad_finds_the_connection_complete(tmp_path):
    from copperway.verify import drc_kicad
    cli = drc_kicad.find_kicad_cli()
    if not cli or not (drc_kicad.kicad_cli_version(cli) or "").startswith("10."):
        pytest.skip("needs kicad-cli 10")
    p = _board(tmp_path, VIA)
    r, _ = _run(p)
    segs, vias = r.items()
    kept = route.stitching_that_fits(r.b.kept_vias, segs, vias, r.b.rules, r.g)
    out = tmp_path / "out.kicad_pcb"
    route.write(p, out, segs, vias, r.b.rules, kept_vias=kept)
    out.with_suffix(".kicad_pro").write_text(p.with_suffix(".kicad_pro").read_text())
    d = drc_kicad.run_drc(out)
    assert not [u for u in d.unconnected if "[A]" in str(u)], d.unconnected
    ours = [e for e in d.errors if e["type"] in ("clearance", "hole_clearance", "shorting_items", "via_dangling", "track_dangling")]
    assert not ours, ours
    assert not route.loose_kept_vias(kept, d)


def test_a_via_of_another_net_or_beside_the_pad_gives_no_way(tmp_path):
    r = Router(bmod.load(_board(tmp_path, '(via (at 12 5) (size 0.4) (drill 0.2) (layers "F.Cu" "B.Cu") (net "A"))'), "jlcpcb"), 0.05, "cpu")
    k = r.g.net_id["A"]
    marked = (r.g.tht == k).nonzero().numpy()
    xy = [r.g.xy(int(i), int(j)) for i, j in marked]
    assert xy and all(abs(x - 12) <= 0.2 and abs(y - 5) <= 0.2 for x, y in xy)  # only on the via itself
    assert r.run(30, 60.0, log=lambda _: None)["unrouted"] == 1
