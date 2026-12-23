"""A smaller via for a connection that is still open after the search (router/small_via.py): its limits, that nothing else
changes, and a board that only the smaller via can finish."""
import json
import math

import pytest

from pcbroute.router import board as bmod
from pcbroute.router import route, small_via
from pcbroute.router.route import Router

MINS = {"min_via_diameter": 0.4, "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.1, "min_hole_clearance": 0.2,
        "min_hole_to_hole": 0.25, "min_copper_edge_clearance": 0.3, "min_track_width": 0.15}
CLASS = {"name": "Default", "clearance": 0.2, "track_width": 0.15, "via_diameter": 0.6, "via_drill": 0.3}


def _pad(ref, x, y, net, w=0.3, h=0.3, layer="F.Cu"):
    return (f'(footprint "{ref}" (layer "{layer}") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" smd rect (at 0 0) (size {w} {h}) (layers "{layer}") (net "{net}")))')


def _board(tmp_path, items: str, mins=None, cls=None, dru=None, name="b"):
    p = tmp_path / f"{name}.kicad_pcb"
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "12 0"), ("12 0", "12 8"), ("12 8", "0 8"), ("0 8", "0 0")])
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {items} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": MINS if mins is None else mins}},
        "net_settings": {"classes": [{**CLASS, **(cls or {})}]}}))
    if dru:
        p.with_suffix(".kicad_dru").write_text("(version 1)\n" + dru)
    return p


def _walled(s: float) -> str:
    """Pad A1 in a closed box of other copper on F.Cu, its walls s mm from the centre. The only way out is a via."""
    walls = "".join(_pad(f"W{n}", 4 + dx, 4 + dy, "W", w, h) for n, (dx, dy, w, h) in enumerate(
        [(s + 0.5, 0, 1, 2 * s + 2), (-s - 0.5, 0, 1, 2 * s + 2), (0, s + 0.5, 2 * s + 2, 1), (0, -s - 0.5, 2 * s + 2, 1)]))
    return _pad("A1", 4, 4, "A") + _pad("A2", 10, 4, "A") + walls


def _run(p, fab="jlcpcb", **kw):
    r = Router(bmod.load(p, fab), 0.05, "cpu")
    return r, r.run(30, kw.pop("budget", 60.0), log=lambda _: None)


# --- the limits
def _size(tmp_path, fab="jlcpcb", **kw):
    b = bmod.load(_board(tmp_path, _pad("A1", 4, 4, "A") + _pad("A2", 10, 4, "A"), **kw), fab)
    return small_via.size(b.rules, "A")


def test_the_fab_size_without_an_extra_price_is_the_limit(tmp_path):
    assert _size(tmp_path) == (0.45, 0.2)  # jlcpcb: a 0.2 mm hole costs nothing extra from 0.45 mm on
    assert _size(tmp_path, fab="pcbway") == (0.5, 0.2)  # its ring is at least 0.15 mm
    assert _size(tmp_path, fab=None) == (0.4, 0.2)  # no fab: the project's minimum


@pytest.mark.parametrize("change, want", [
    ({"min_via_diameter": 0.5}, (0.5, 0.2)),
    ({"min_through_hole_diameter": 0.25}, (0.45, 0.25)),
    ({"min_via_annular_width": 0.15}, (0.5, 0.2)),
    ({"min_via_diameter": 0.6}, None),
    ({"min_through_hole_diameter": 0.3, "min_via_annular_width": 0.15}, None),
])
def test_the_project_minimums_are_the_limit(tmp_path, change, want):
    assert _size(tmp_path, mins={**MINS, **change}) == want


def test_a_minimum_that_the_project_does_not_have_is_the_one_of_kicad(tmp_path):
    got = _size(tmp_path, fab=None, mins={k: v for k, v in MINS.items() if k != "min_through_hole_diameter"})
    assert got == (0.5, 0.3)  # KiCad: a hole of at least 0.3 mm


def test_a_minimum_of_zero_is_no_permission(tmp_path):
    assert _size(tmp_path, fab=None, mins={**MINS, "min_via_diameter": 0.0}) is None


@pytest.mark.parametrize("rule, want", [
    ("(constraint via_diameter (min 0.55mm))", (0.55, 0.2)),
    ("(constraint hole_size (min 0.25mm))", (0.45, 0.25)),
    ("(constraint annular_width (min 0.15mm))", (0.5, 0.2)),
    ("(constraint via_diameter (min 0.7mm))", None),
])
def test_a_custom_rule_is_a_limit_on_the_whole_board(tmp_path, rule, want):
    assert _size(tmp_path, dru=f'(rule "v" (condition "A.NetClass == \'Other\'") {rule})') == want


def test_nothing_when_the_class_via_is_already_the_smallest(tmp_path):
    assert _size(tmp_path, cls={"via_diameter": 0.45, "via_drill": 0.2}) is None
    assert _size(tmp_path, cls={"via_diameter": 0.4, "via_drill": 0.2}) is None  # (below the size without an extra price)


def test_no_smaller_via_without_a_project(tmp_path):
    p = _board(tmp_path, _walled(0.46))
    p.with_suffix(".kicad_pro").unlink()
    b = bmod.load(p, "jlcpcb")
    assert b.rules.via_least is None and small_via.size(b.rules, "A") is None


# --- the step
def test_a_board_that_only_the_smaller_via_can_finish(tmp_path, monkeypatch):
    p = _board(tmp_path, _walled(0.46))
    monkeypatch.setattr(small_via, "ON", False)
    assert _run(p)[1]["unrouted"] == 1
    monkeypatch.setattr(small_via, "ON", True)
    r, rep = _run(p)
    assert rep["unrouted"] == 0 and rep["joined_by_smaller_vias"] == 1
    segs, vias = r.items()
    sizes = {(round(x), round(y)): r.b.rules.via(n, x, y) for x, y, n in vias}
    assert sizes[4, 4] == (0.45, 0.2)
    x, y = next(v[:2] for v in vias if round(v[0]) == 4)
    assert abs(x - 4) <= 0.46 - 0.225 - 0.2 + 1e-6 and abs(y - 4) <= 0.46 - 0.225 - 0.2 + 1e-6  # clear of all four walls
    out = tmp_path / "out.kicad_pcb"
    route.write(p, out, segs, vias, r.b.rules)
    assert out.read_text().count("(size 0.45) (drill 0.2)") == sum(s == (0.45, 0.2) for s in sizes.values())
    note = small_via.report(r.b.rules, vias)
    assert note["nets"] == ["A"] and note["extra_price"] is False and note["count"] == len(vias)
    assert "smaller than their net class asks" in note["message"] and "no extra price at jlcpcb" in note["message"]


def test_a_box_that_is_too_small_for_the_smaller_via_stays_open_and_nothing_is_left_of_the_step(tmp_path):
    r, rep = _run(_board(tmp_path, _walled(0.38)))
    assert rep["unrouted"] == 1 and "joined_by_smaller_vias" not in rep
    assert r.small is None and len(r.g.owner_vs) == 3 and r.items()[1] == [] and r.b.rules.via_at == {}
    assert all(j.get("via_level", 0) < small_via.FIRST for j in r.jobs)


def test_only_the_open_connection_gets_the_smaller_via(tmp_path):
    # C must cross W on the other layer: it has the via of its class
    more = _pad("C1", 1.5, 6.8, "C") + _pad("C2", 1.5, 1.2, "C") + _pad("X1", 0.8, 4, "X", 0.8, 0.3) + _pad("X2", 2.0, 4, "X", 0.8, 0.3)
    r, rep = _run(_board(tmp_path, _walled(0.46) + more))
    assert rep["unrouted"] == 0
    for x, y, n in r.items()[1]:
        assert r.b.rules.via(n, x, y) == ((0.45, 0.2) if n == "A" else (0.6, 0.3))


def test_a_connected_board_does_not_change(tmp_path, monkeypatch):
    p = _board(tmp_path, _walled(0.6))  # room for the via of the class
    got = []
    for on in (False, True):
        monkeypatch.setattr(small_via, "ON", on)
        r, rep = _run(p)
        assert rep["unrouted"] == 0 and r.small is None and r.b.rules.via_at == {}
        got.append(r.items())
    assert got[0] == got[1] and small_via.report(r.b.rules, got[1][1]) is None


def _corridor(tmp_path, half: float):
    """On B.Cu only a corridor below A1 is free (4 mm +- half), and walls on F.Cu close the way beside it. B runs through it."""
    ko = "".join(f'(zone (net 0) (net_name "") (layers "B.Cu") (hatch edge 0.5) (keepout (tracks not_allowed) (vias not_allowed) '
                 f'(pads allowed) (copperpour allowed) (footprints allowed)) (polygon (pts {pts})))' for pts in (
                     f"(xy 0 0) (xy 12 0) (xy 12 {4 - half}) (xy 0 {4 - half})", f"(xy 0 {4 + half}) (xy 12 {4 + half}) (xy 12 8) (xy 0 8)"))
    p = _board(tmp_path, _walled(0.46) + _pad("B1", 1, 4, "B", layer="B.Cu") + _pad("B2", 11, 4, "B", layer="B.Cu") + ko
               + _pad("V1", 2.1, 4, "V", 0.4, 7.2) + _pad("V2", 7, 4, "V", 0.4, 7.2))
    return Router(bmod.load(p, "jlcpcb"), 0.05, "cpu")


def _open_a(r):
    """B is routed straight through the corridor, the walls are joined, and A is open, as after a search."""
    r.locked = set()
    j, o = (next(x for x in r.jobs if r.b.nets[x["net"]] == n) for n in "AB")
    for x in [o] + [x for x in r.jobs if x is not o and x is not j]:
        r.route_batch([x], 0.0, hard=True)
        r._refresh({x["net"]})
    assert [x for x in r.jobs if x["path"] is None] == [j]
    return j, o


def test_the_step_does_not_open_another_connection(tmp_path):
    r = _corridor(tmp_path, 0.4)  # with A's via there, B has no way
    j, o = _open_a(r)
    was, before = o["path"], r.items()
    assert small_via.connect(r, lambda: False) == 0
    assert o["path"] is was and j["path"] is None and r.items() == before and r.small is None
    assert not any(len(c) for c in r.all_conflicts())


def test_the_step_moves_another_connection_that_has_a_second_way(tmp_path):
    r = _corridor(tmp_path, 0.8)
    j, o = _open_a(r)
    was = o["path"]
    assert small_via.connect(r, lambda: False) == 1
    assert j["path"] is not None and o["path"] is not None and o["path"] is not was
    assert small_via.is_small(j) and not small_via.is_small(o)
    assert not any(len(c) for c in r.all_conflicts())


def test_no_new_attempt_after_the_time_or_a_stop(tmp_path, monkeypatch):
    r, _ = _run(_board(tmp_path, _walled(0.38)))
    monkeypatch.setattr(small_via, "SmallVias", lambda *_: pytest.fail("the step started"))
    assert small_via.connect(r, lambda: True) == 0
    monkeypatch.setattr(small_via.stop, "requested", lambda: True)
    assert small_via.connect(r, lambda: False) == 0


def test_legalisation_leaves_time_for_the_step_only_where_a_smaller_via_exists(tmp_path):
    r = Router(bmod.load(_board(tmp_path, _walled(0.46)), "jlcpcb"), 0.05, "cpu")
    assert small_via.reserve(r, 100.0) == 5.0 and small_via.reserve(r, 1800.0) == 15.0
    r = Router(bmod.load(_board(tmp_path, _walled(0.46), cls={"via_diameter": 0.45, "via_drill": 0.2}, name="c"), "jlcpcb"), 0.05, "cpu")
    assert small_via.reserve(r, 100.0) == 0.0


def test_smaller_vias_keep_their_distance(tmp_path):
    """The written vias and tracks against each other and the pads, without the raster."""
    r, rep = _run(_board(tmp_path, _walled(0.46) + _pad("B1", 3, 6.5, "B") + _pad("B2", 7, 1, "B")))
    assert rep["unrouted"] == 0
    segs, vias = r.items()
    for x, y, n in vias:
        d, h = r.b.rules.via(n, x, y)
        for s in segs:
            if s[5] != n:
                t = max(0.0, min(1.0, ((x - s[0]) * (s[2] - s[0]) + (y - s[1]) * (s[3] - s[1])) / max((s[2] - s[0]) ** 2 + (s[3] - s[1]) ** 2, 1e-12)))
                gap = math.dist((x, y), (s[0] + t * (s[2] - s[0]), s[1] + t * (s[3] - s[1]))) - s[6] / 2
                assert gap >= max(d / 2 + 0.2, h / 2 + 0.2) - 1e-4
