"""A smaller via for a connection that is still open after the search (router/small_via.py): its limits, that nothing else
changes, and a board that only the smaller via can finish."""
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from copperway.router import board as bmod
from copperway.router import route, small_via
from copperway.router.route import Router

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


def _corridor(tmp_path, half: float, more=""):
    """On B.Cu only a corridor below A1 is free (4 mm +- half), and walls on F.Cu close the way beside it. B runs through it."""
    ko = "".join(f'(zone (net 0) (net_name "") (layers "B.Cu") (hatch edge 0.5) (keepout (tracks not_allowed) (vias not_allowed) '
                 f'(pads allowed) (copperpour allowed) (footprints allowed)) (polygon (pts {pts})))' for pts in (
                     f"(xy 0 0) (xy 12 0) (xy 12 {4 - half}) (xy 0 {4 - half})", f"(xy 0 {4 + half}) (xy 12 {4 + half}) (xy 12 8) (xy 0 8)"))
    p = _board(tmp_path, _walled(0.46) + _pad("B1", 1, 4, "B", layer="B.Cu") + _pad("B2", 11, 4, "B", layer="B.Cu") + ko
               + _pad("V1", 2.1, 4, "V", 0.4, 7.2) + _pad("V2", 7, 4, "V", 0.4, 7.2) + more)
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
    assert small_via.connect(r, time.monotonic() + 100) == 0
    assert o["path"] is was and j["path"] is None and r.items() == before and r.small is None
    assert not any(len(c) for c in r.all_conflicts())


def test_the_step_moves_another_connection_that_has_a_second_way(tmp_path):
    r = _corridor(tmp_path, 0.8)
    j, o = _open_a(r)
    was = o["path"]
    assert small_via.connect(r, time.monotonic() + 100) == 1
    assert j["path"] is not None and o["path"] is not None and o["path"] is not was
    assert small_via.is_small(j) and not small_via.is_small(o)
    assert not any(len(c) for c in r.all_conflicts())


def test_no_new_attempt_after_the_time_or_a_stop(tmp_path, monkeypatch):
    r, _ = _run(_board(tmp_path, _walled(0.38)))
    monkeypatch.setattr(small_via, "SmallVias", lambda *_: pytest.fail("the step started"))
    assert small_via.connect(r, time.monotonic()) == 0
    monkeypatch.setattr(small_via.stop, "requested", lambda: True)
    assert small_via.connect(r, time.monotonic() + 100) == 0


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


# --- the maps of this version of the router
FIX = Path(__file__).parent / "fixtures"


def _classes(tmp_path, items: str, **a_class) -> Path:
    """A board whose net A has its own net class."""
    p = _board(tmp_path, items)
    d = json.loads(p.with_suffix(".kicad_pro").read_text())
    d["net_settings"]["classes"].append({**CLASS, "name": "Own", **a_class})
    d["net_settings"]["netclass_patterns"] = [{"pattern": "A", "netclass": "Own"}]
    p.with_suffix(".kicad_pro").write_text(json.dumps(d))
    return p


@pytest.mark.parametrize("board", ["si/si", "ecc83/ecc83-pp", "less", "more"])
def test_the_maps_for_the_size_of_the_class_are_those_of_the_grid(tmp_path, board):
    """SmallVias makes its maps with a call of its own: it must keep all that Grid keeps (firm rules, a pad's own clearance)."""
    if "/" in board:
        p = FIX / f"{board}.kicad_pcb"
    else:
        own = _pad("H1", 8, 6, "H").replace('(net "H")', '(net "H") (clearance 0.6)')
        p = _classes(tmp_path, _walled(0.6) + own, clearance=0.15 if board == "less" else 0.3, via_diameter=0.5, via_drill=0.25)
    b = bmod.load(p, "jlcpcb")
    if board == "more":
        b.rules.file_clr = {"A": 0.4}  # (as a rules file sets it: Rules.firm)
    r = Router(b, 0.05, "cpu")
    for ci, size in enumerate(r.g.vias):
        for want, got in zip(r.g.owner_vs, small_via.SmallVias._maps(r.g, ci, *size)):
            assert (want[ci].cpu().numpy() == got).all()


@pytest.mark.parametrize("clearance", [0.15, 0.3])
def test_a_net_class_with_another_clearance_keeps_it_with_the_smaller_via(tmp_path, clearance):
    """Below Default's clearance, the router has two maps of the footprints (Router.occ_up)."""
    half = max(clearance, 0.2) + 0.225 + 0.035
    r, rep = _run(_classes(tmp_path, _walled(half) + _pad("B1", 3, 7, "B") + _pad("B2", 7, 1, "B"), clearance=clearance))
    assert (r.occ_up is not None) == (clearance < 0.2)
    assert rep["unrouted"] == 0 and rep["joined_by_smaller_vias"] == 1 and "step_failures" not in rep
    assert not any(len(c) for c in r.all_conflicts())
    segs, vias = r.items()
    for x, y, n in vias:
        d, h = r.b.rules.via(n, x, y)
        for x1, y1, x2, y2, _, m, w in segs:
            if m != n:
                t = max(0.0, min(1.0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / max((x2 - x1) ** 2 + (y2 - y1) ** 2, 1e-12)))
                gap = math.dist((x, y), (x1 + t * (x2 - x1), y1 + t * (y2 - y1))) - w / 2
                assert gap >= max(d / 2 + max(r.b.rules.clr(n), r.b.rules.clr(m)), h / 2 + 0.2) - 1e-4


# --- its place at the end of a run
def test_the_step_comes_after_the_other_tries_and_has_time_left(tmp_path, monkeypatch):
    seen, spare, connect = [], Router._spare_time, small_via.connect
    monkeypatch.setattr(Router, "_spare_time", lambda self, end, *a: seen.append(("spare", end)) or spare(self, end, *a))
    monkeypatch.setattr(small_via, "connect", lambda r, end: seen.append(("small", end)) or connect(r, end))
    _, rep = _run(_board(tmp_path, _walled(0.46)))
    assert [n for n, _ in seen] == ["spare", "small"] and seen[1][1] - seen[0][1] >= 0.05 * 60  # its share of the budget
    assert rep["last_try"] == 0 and rep["joined_by_smaller_vias"] == 1 and rep["unrouted"] == 0


def test_a_complete_board_does_not_run_the_step(tmp_path, monkeypatch):
    monkeypatch.setattr(small_via, "connect", lambda *_: pytest.fail("called on a complete board"))
    assert _run(_board(tmp_path, _walled(0.6)))[1]["unrouted"] == 0


def test_an_open_board_without_a_smaller_via_does_not_change(tmp_path, monkeypatch):
    p = _board(tmp_path, _walled(0.4), cls={"via_diameter": 0.45, "via_drill": 0.2})
    got = []
    for on in (False, True):
        monkeypatch.setattr(small_via, "ON", on)
        monkeypatch.setattr(small_via, "SmallVias", lambda *_: pytest.fail("the step started"))
        r, rep = _run(p)
        assert rep["unrouted"] == 1 and small_via.reserve(r, 100.0) == 0.0
        got.append(r.items())
    assert got[0] == got[1]


def test_a_gain_that_a_later_pass_loses_brings_the_finished_board_back(tmp_path, monkeypatch):
    p = _board(tmp_path, _walled(0.46))
    monkeypatch.setattr(small_via, "ON", False)
    want = _run(p)[0].items()
    monkeypatch.setattr(small_via, "ON", True)
    widen = Router._widen

    def loses(self):
        for j in self.jobs if self.small is not None else ():
            j["path"] = None
        self._refresh(set(self.by_net))
        return widen(self)
    monkeypatch.setattr(Router, "_widen", loses)
    r, rep = _run(p)
    assert rep["unrouted"] == 1 and "joined_by_smaller_vias" not in rep
    _untouched(r, want)


# --- what ends the step, and what it may not touch
def _untouched(r, before):
    assert r.items() == before and r.small is None and len(r.g.owner_vs) == 3 and r.b.rules.via_at == {}
    assert not any(len(c) for c in r.all_conflicts())
    assert all(j.get("via_level", 0) < small_via.FIRST for j in r.jobs)


def test_the_step_does_not_start_when_the_memory_was_full(tmp_path, monkeypatch):
    r = _corridor(tmp_path, 0.8)
    _open_a(r)
    r.oom = True
    monkeypatch.setattr(small_via, "SmallVias", lambda *_: pytest.fail("the step started"))
    assert small_via.connect(r, time.monotonic() + 100) == 0


def test_a_memory_that_gets_full_in_the_step_opens_nothing(tmp_path, monkeypatch):
    real, seen = route.search, 0
    for last in range(40):  # the memory is full at the first search of the step, at the second, ... until it never is
        with monkeypatch.context() as m:
            r = _corridor(tmp_path, 0.8)
            j, o = _open_a(r)
            before, calls = r.items(), [0]

            def search(*a, **kw):
                calls[0] += 1
                if calls[0] > last:
                    raise torch.OutOfMemoryError("CUDA out of memory")
                return real(*a, **kw)
            m.setattr(route, "search", search)
            won = small_via.connect(r, time.monotonic() + 100)
        if not r.oom:
            assert won == 1 and seen >= 2  # (it was also full after B had lost its path)
            return
        assert won == 0 and calls[0] == last + 1 and o["path"] is not None and j["path"] is None
        seen += 1
        _untouched(r, before)
    pytest.fail("the step never ended")


def test_the_time_limit_ends_the_step_at_any_point(tmp_path, monkeypatch):
    for last in range(60):  # the time is over at the first look at the clock, at the second, ...
        r = _corridor(tmp_path, 0.8)
        j, o = _open_a(r)
        before, looks = r.items(), [0]

        def clock():
            looks[0] += 1
            return time.monotonic() + (1000 if looks[0] > last + 1 else 0)  # (the first look is the start)
        monkeypatch.setattr(small_via, "time", SimpleNamespace(monotonic=clock))
        if small_via.connect(r, time.monotonic() + 100):
            assert last >= 2 and j["path"] is not None and o["path"] is not None and not any(len(c) for c in r.all_conflicts())
            return
        _untouched(r, before)
    pytest.fail("the step never joined the connection")


@pytest.mark.parametrize("where", ["_maps", "_count_again"])
def test_a_step_that_fails_leaves_the_board_as_it_was(tmp_path, monkeypatch, where):
    r = _corridor(tmp_path, 0.8)
    _open_a(r)
    before, kernels = r.items(), (r.kern, r.koff, r.vgrow, r.via_small)

    def fails(*_):
        raise torch.OutOfMemoryError("CUDA out of memory")
    monkeypatch.setattr(small_via.SmallVias, where, staticmethod(fails))
    assert small_via.connect(r, time.monotonic() + 100) == 0
    assert r.step_failures[0]["step"] == "trying smaller vias" and not r.oom
    assert all(a is c for a, c in zip(kernels, (r.kern, r.koff, r.vgrow, r.via_small)))
    _untouched(r, before)


def _left_out(tmp_path, half: float):
    """The corridor with a track of B through it, and a run that routes A and the walls but not B."""
    p = _corridor(tmp_path, half).b.path
    track = '(segment (start 1 4) (end 11 4) (width 0.15) (layer "B.Cu") (net "B") (uuid "b1"))'
    p.write_text(p.read_text().rstrip()[:-1] + track + ")")
    r = Router(bmod.load(p, "jlcpcb", keep="all", skip=["B"]), 0.05, "cpu")
    return p, track, r, r.run(30, 60.0, log=lambda _: None)


def test_the_step_does_not_move_a_net_that_is_left_out(tmp_path):
    p, track, r, rep = _left_out(tmp_path, 0.8)  # (B as a chosen net moves: the test above)
    assert [r.b.nets[j["net"]] for j in r.jobs if j["path"] is None] == ["A"] and "joined_by_smaller_vias" not in rep
    segs, vias = r.items()
    assert not any(x[-2] == "B" for x in segs) and not any(n == "B" for *_, n in vias)
    route.write(p, tmp_path / "out.kicad_pcb", segs, vias, r.b.rules, (), r.b.kept)
    assert (tmp_path / "out.kicad_pcb").read_text().count(track) == 1


def test_the_step_joins_chosen_nets_only(tmp_path):
    two = _walled(0.46) + _pad("C1", 10, 6.8, "C") + _pad("C2", 1, 6.8, "C")
    r = Router(bmod.load(_board(tmp_path, two), "jlcpcb", only=["A"]), 0.05, "cpu")
    rep = r.run(30, 60.0, log=lambda _: None)
    assert rep["unrouted"] == 0 and rep["joined_by_smaller_vias"] == 1
    segs, vias = r.items()
    assert {s[5] for s in segs} == {n for *_, n in vias} == {n for n, _, _ in r.b.rules.via_at} == {"A"}
    r = Router(bmod.load(r.b.path, "jlcpcb", skip=["A"]), 0.05, "cpu")  # A is open, but nobody asked for it
    rep = r.run(30, 60.0, log=lambda _: None)
    assert "joined_by_smaller_vias" not in rep and r.small is None and not any(s[5] == "A" for s in r.items()[0])


@pytest.mark.parametrize("anywhere", [True, False])
def test_a_pad_of_a_plane_net_gets_the_smaller_via(tmp_path, anywhere):
    """A pad that goes to its plane with one via. Its pads are joined by kept copper, so there is no other pad to go to.
    Without a place for the normal via anywhere near, such a pad has no connection at all (Router.no_job)."""
    zone = '(zone (net "GND") (layer "In1.Cu") (hatch edge 0.5) (min_thickness 0.2) (fill yes) (polygon (pts (xy 0.5 0.5) (xy 11.5 0.5) (xy 11.5 7.5) (xy 0.5 7.5))))'
    track = '(segment (start 4 4) (end 4.02 4) (width 0.15) (layer "F.Cu") (net "GND") (locked yes) (uuid "g1"))'
    items = _walled(0.46).replace('"A"', '"X"').replace("(at 4 4) (property", "(at 1.5 7) (property")
    if not anywhere:  # no via beside the box
        items += "".join('(zone (net 0) (net_name "") (layers "F.Cu") (hatch edge 0.5) (keepout (tracks allowed) (vias not_allowed) (pads allowed) '
                         f'(copperpour allowed) (footprints allowed)) (polygon (pts {q})))' for q in (
                             "(xy 0 0) (xy 12 0) (xy 12 3.2) (xy 0 3.2)", "(xy 0 4.8) (xy 12 4.8) (xy 12 8) (xy 0 8)",
                             "(xy 0 3) (xy 3.2 3) (xy 3.2 5) (xy 0 5)", "(xy 4.8 3) (xy 12 3) (xy 12 5) (xy 4.8 5)"))
    p = _board(tmp_path, items + _pad("G1", 4, 4, "GND") + _pad("G2", 4.02, 4, "GND") + zone + track)
    p.write_text(p.read_text().replace('(2 "B.Cu" signal)', '(4 "In1.Cu" signal) (2 "B.Cu" signal)'))  # (a plane is an inner layer)
    r = Router(bmod.load(p, "jlcpcb", keep="locked"), 0.05, "cpu")
    assert [r.b.nets[k] for k, _ in r.no_job] == ([] if anywhere else ["GND"])
    rep = r.run(30, 60.0, log=lambda _: None)
    assert not r.no_job and rep["joined_by_smaller_vias"] == 1 and "step_failures" not in rep
    assert [r.b.rules.via(n, x, y) for x, y, n in r.items()[1] if n == "GND"] == [(0.45, 0.2)]


def test_a_repair_that_is_taken_back_gives_the_smaller_via_its_size_back(tmp_path):
    from copperway.router import rejoin
    r, _ = _run(_board(tmp_path, _walled(0.46)))
    segs, vias = r.items()
    was = dict(r.b.rules.via_at)
    j = next(j for j in r.jobs if small_via.is_small(j))
    new = {**{k: v for k, v in j.items() if not k.startswith("_")}, "via_level": 0}  # a repair with a normal via on that cell
    r.jobs.append(new)
    r.by_net[j["net"]].append(new)
    r.items()
    assert was and r.b.rules.via_at != was
    rejoin.drop(r, [new])
    assert r.b.rules.via_at == was


# --- the trial (docs/design/trials/small_via/trial.py)
def _trial(*args):
    script = Path(__file__).parents[1] / "docs/design/trials/small_via/trial.py"
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True, timeout=60)


def test_the_trial_reads_the_runs_of_another_tool_and_decides(tmp_path):
    runs = [json.loads(x) for x in _trial("list").stdout.splitlines()]
    assert len(runs) == 90 and runs[0] == {"board": "esp32-c3-iot-sensor-board", "version": "old", "order": 1}

    def report(r):
        left = 2 if r["board"] == "luxdmx" and r["version"] == "old" else 0
        return {"unrouted": left, "seconds": 1.0, "kicad_drc": {"unconnected": left, "unconnected_capped": False, "routing_errors": 0}}
    rows = [{**r, "gpu": "A10", "code": 0, "report": report(r), "log": 'text\nSTAGE {"round 0": "x", "nets": {}}\n'} for r in runs]
    f, out = tmp_path / "runs.jsonl", tmp_path / "out"
    write = lambda rows: f.write_text("\n".join(map(json.dumps, rows)))  # noqa: E731
    write(rows[1:])
    assert "1 of 90 have no row yet" in _trial("read", f, out).stdout
    assert "Not complete yet: ['esp32-c3-iot-sensor-board']" in _trial("table", out).stdout
    write([{**rows[0], "report": None}])  # a run without a result can be repeated
    assert _trial("read", f, out).returncode == 0 and "a run without a result" in _trial("table", out).stdout
    write(rows[:1])
    assert _trial("read", f, out).returncode == 0
    said = _trial("table", out).stdout
    assert "decide: 6 -> 0" in said and "do: 9 of 9" in said and "The rule says: keep it" in said
    again = _trial("read", f, out)
    assert again.returncode and "has a result already" in again.stderr  # one that has a result cannot
    write([{**r, "gpu": "A100" if n == 3 else "A10"} for n, r in enumerate(rows)])
    _trial("read", f, tmp_path / "other")
    assert "not all runs on the same type of GPU" in _trial("table", tmp_path / "other").stdout
    write([{k: v for k, v in rows[0].items() if k != "gpu"}])
    assert "line 1: no gpu" in _trial("read", f, tmp_path / "third").stderr and not (tmp_path / "third").exists()


def test_the_table_reads_the_rows_of_the_script_for_rented_gpus(tmp_path):
    """The names in a row are those of scripts/modal_trial.py (job, row_of). A run that failed and ran again has two rows."""
    runs = [json.loads(x) for x in _trial("list").stdout.splitlines()]
    rows = [dict(board=r["board"], arm=r["version"], order=r["order"], code=0, wall=9.0, host=["NVIDIA A10", "4"], stages={"round 0": "x"},
                 open=int(r["board"] == "luxdmx" and r["version"] == "old"), router=0, errors=0, joined=0, small=0) for r in runs]
    failed = {**{k: rows[0][k] for k in ("board", "arm", "order", "wall", "host", "stages")}, "code": "timeout", "error": "no report"}
    (tmp_path / "rows.jsonl").write_text("\n".join(map(json.dumps, [failed, *rows])))
    said = _trial("table", tmp_path).stdout
    assert "decide: 3 -> 0" in said and "do: 9 of 9" in said and "The rule says: keep it" in said
    # the README gives the boards of the list to that script
    boards = re.search(r"--boards (\S+)", (Path(__file__).parents[1] / "docs/design/trials/small_via/README.md").read_text(encoding="utf-8"))[1]
    given = {(b.split(":")[0], o) for b in boards.split(",") for o in range(1, int((b.split(":") + [3])[1]) + 1)}
    assert given == {(r["board"], r["order"]) for r in runs}


# --- two sizes side by side
@pytest.mark.parametrize("clearance", [0.1, 0.2])
def test_a_normal_and_a_smaller_via_keep_every_distance(tmp_path, clearance):
    """Each hole keeps the hole clearance to the other via's copper, whichever of the two is there first."""
    p = _board(tmp_path, _pad("A1", 4, 4, "A") + _pad("A2", 10, 4, "A"), mins={**MINS, "min_hole_clearance": 0.25},
               cls={"clearance": clearance})
    r = Router(bmod.load(p, "jlcpcb"), 0.05, "cpu")
    rules, big, small = r.b.rules, (0.6, 0.3), (0.45, 0.2)
    assert rules.via("A") == big
    r._make_kernels(small)
    least = max(clearance + (big[0] + small[0]) / 2, rules.hole_clearance + max(big[1] + small[0], small[1] + big[0]) / 2,
                rules.hole_to_hole + (big[1] + small[1]) / 2)

    def free(kernel, grow):  # the nearest centre that the footprint, grown by `grow` cells, leaves free, in mm
        n = kernel.shape[-1] // 2
        out = [math.hypot(i, k) for i in range(2 * n + 9) for k in range(2 * n + 9)
               if not (i <= n + grow and k <= n + grow and _covered(kernel, n, i, k, grow))]
        return min(out) * r.g.pitch
    assert free(r.kern[0]["via_via"], 0) >= least - 1e-9  # the normal via is there, the smaller one comes
    assert free(r._kernel(r.g.classes[0], *small)["via_via"], r._via_grow(*big)) >= least - 1e-9  # and the other way


def _covered(kernel, n: int, i: int, k: int, grow: int) -> bool:
    K = kernel.reshape(2 * n + 1, 2 * n + 1)
    return any(0 <= i + a + n <= 2 * n and 0 <= k + b + n <= 2 * n and bool(K[i + a + n, k + b + n])
               for a in range(-grow, grow + 1) for b in range(-grow, grow + 1))
