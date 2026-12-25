"""Fab minimums: what the router makes keeps them, and the written board is measured against them."""
import json

import pytest

from copperway.router import board as bmod
from copperway.router.route import outcome
from copperway.verify import fab


@pytest.mark.parametrize("profile,edge,expected", [("jlcpcb", 0.01, 0.2), ("pcbway", 0.01, 0.25),
                                                 ("none", 0.01, 0.01), ("jlcpcb", 0.5, 0.5)])
def test_placement_refill_uses_fab_edge_rule(tmp_path, profile, edge, expected):
    from copperway.place.run import _copy_project
    src = tmp_path / "in.kicad_pro"
    dst = tmp_path / "out.kicad_pro"
    key = "min_copper_edge_clearance"
    original = json.dumps({"board": {"design_settings": {"rules": {key: edge, "min_clearance": 0.15}}}})
    src.write_text(original)
    _copy_project(src, dst, profile, 2)
    assert src.read_text() == original
    assert json.loads(dst.read_text())["board"]["design_settings"]["rules"] == {key: expected, "min_clearance": 0.15}


EDGE = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
LOOSE = {"min_track_width": 0.05, "min_clearance": 0.05, "min_via_diameter": 0.2, "min_through_hole_diameter": 0.1,
         "min_copper_edge_clearance": 0.075, "min_hole_to_hole": 0.1, "min_hole_clearance": 0.1}


def _board(tmp_path, body, name="b"):
    p = tmp_path / f"{name}.kicad_pcb"
    p.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) {EDGE} {body})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {"rules": LOOSE}}, "net_settings": {
        "classes": [{"name": "Default", "clearance": 0.05, "track_width": 0.05, "via_diameter": 0.3, "via_drill": 0.1}]}}))
    return p


def _seg(x1, y1, x2, y2, net="A", w=0.2):
    return f'(segment (start {x1} {y1}) (end {x2} {y2}) (width {w}) (layer "F.Cu") (net "{net}"))'


def _via(x, y, net="A", size=0.6, drill=0.3):
    return f'(via (at {x} {y}) (size {size}) (drill {drill}) (layers "F.Cu" "B.Cu") (net "{net}"))'


def _pad(x, y, net="B", size="1 1", kind="smd rect", drill=""):
    return (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (pad "1" {kind} (at 0 0) (size {size}) {drill} '
            f'(layers "F.Cu") (net "{net}")))')


@pytest.mark.parametrize("name, track, clearance, via, drill, edge", [
    ("jlcpcb", 0.1, 0.1, 0.3, 0.15, 0.2), ("pcbway", 0.1, 0.1, 0.45, 0.15, 0.25)])
def test_our_rules_are_raised_to_the_fab(tmp_path, name, track, clearance, via, drill, edge):
    p = _board(tmp_path, "")
    r = bmod.load(p, name).rules
    assert (r.track, r.clearance, r.via_d, r.via_drill, r.edge) == pytest.approx((track, clearance, via, drill, edge))
    assert r.hole_to_hole >= 0.2 and r.neck >= 0.1
    own = bmod.load(p).rules  # without a fab: the board's own, and the user's file is never written
    assert (own.clearance, own.edge) == (0.05, 0.075)
    assert json.loads(p.with_suffix(".kicad_pro").read_text())["board"]["design_settings"]["rules"] == LOOSE


def test_a_default_via_with_a_thin_ring_is_not_used_where_the_fab_needs_more(tmp_path):
    p = _board(tmp_path, "")
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "via_diameter": 0.8, "via_drill": 0.4}]}}))
    assert (bmod.load(p, "jlcpcb").rules.via_d, bmod.load(p, "pcbway").rules.via_d) == (0.5, 0.6)


@pytest.mark.parametrize("body, rule, source, mm", [
    (_seg(2, 5, 8, 5, w=0.05), "track width", "routing", 0.05),
    (_via(5, 5, size=0.2, drill=0.1), "via drill", "routing", 0.1),
    (_via(5, 5, size=0.2, drill=0.1), "via pad", "routing", 0.2),
    (_via(5, 5, size=0.36, drill=0.3), "via ring", "routing", 0.03),
    (_seg(2, 0.225, 8, 0.225), "track to board edge", "routing", 0.125),
    (_via(5, 0.4), "via to board edge", "routing", 0.1),
    (_pad(5, 0.6), "pad to board edge", "input", 0.1),
    ('(zone (net "A") (net_name "A") (layers "F.Cu") (filled_polygon (layer "F.Cu") '
     '(pts (xy 1 0.1) (xy 9 0.1) (xy 9 4) (xy 1 4))))', "pour to board edge", "input", 0.1),
    (_seg(2, 5, 8, 5) + _seg(2, 5.26, 8, 5.26, "B"), "track to track clearance", "routing", 0.06),
    (_seg(2, 5, 8, 5) + _pad(5, 5.65), "track to pad clearance", "routing", 0.05),
    (_via(5, 5) + _pad(5.85, 5), "via to pad clearance", "routing", 0.05),
    (_via(5, 5) + _via(5.45, 5), "hole to hole", "routing", 0.15),
    (_via(5, 5, size=0.34) + _seg(2, 5.3, 8, 5.3, "B", 0.12), "via hole to track", "routing", 0.09),
    (_pad(5, 5, kind="thru_hole circle", size="0.6 0.6", drill="(drill 0.4)"), "plated pad annular ring", "input", 0.1),
    (_pad(5, 5, kind="thru_hole circle", drill="(drill 0.6)") + _seg(2, 5.6, 8, 5.6), "plated hole to track",
     "routing", 0.2),
    (_pad(5, 5) + _pad(6.05, 5, "C"), "pad to pad clearance", "input", 0.05),
])
def test_written_board_is_measured_against_the_fab(tmp_path, body, rule, source, mm):
    found = {(v["rule"], v["source"]): v["mm"] for v in fab.check(_board(tmp_path, body), "jlcpcb")}
    assert found[rule, source] == pytest.approx(mm, abs=0.002)


def test_a_legal_board_is_clean_and_the_designs_own_via_is_not_blamed_on_us(tmp_path):
    ok = _seg(2, 5, 8, 5) + _via(8, 5) + _pad(15, 5)
    assert fab.check(_board(tmp_path, ok), "jlcpcb") == []
    small = _board(tmp_path, _via(5, 5, size=0.2, drill=0.1), "in")
    assert {v["source"] for v in fab.check(small, "jlcpcb", small)} == {"input"}
    moved = _board(tmp_path, _via(7, 5, size=0.2, drill=0.1), "moved")  # a design via we moved: its size is the design's
    assert {v["source"] for v in fab.check(moved, "jlcpcb", small)} == {"input"}


def test_below_fab_minimums_is_not_ready_to_order():
    v = {"rule": "pour to board edge", "source": "input", "count": 4, "mm": 0.077, "limit": 0.2}
    r = outcome({"unrouted": 0, "kicad_drc": {"unconnected": 0, "routing_errors": 0, "errors": 0},
                 "fab": {"profile": "jlcpcb", "violations": [v]}})
    assert not r["ok"] and r["message"].startswith("NOT READY TO ORDER") and "0.077 mm, minimum 0.2" in r["message"]
