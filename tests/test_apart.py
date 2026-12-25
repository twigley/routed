"""A clearance between two groups of nets holds between these groups only: pads, kept copper, and routed copper."""
import json
import math

import numpy as np
import re

import pytest

from copperway.router import board as bmod
from copperway.router.board import Apart, _net_pairs
from copperway.router.grid import FREE, Grid, pad_dist
from copperway.router.route import Router

NETS = ["A1", "A2", "B1", "B2", "C"]
CODE = {n: i + 1 for i, n in enumerate(NETS)}
KEEP = "(condition \"A.NetClass == 'Bus' && B.NetClass == 'Logic'\")"


def _pad(ref, x, y, net, s=0.6):
    return (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '
            f'(pad "1" smd rect (at 0 0) (size {s} {s}) (layers "F.Cu") (net {CODE[net]} "{net}")))')


def _board(path, pads, rule="", extra="", w=30, h=14, **load):
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))' for a, b in
                    [("0 0", f"{w} 0"), (f"{w} 0", f"{w} {h}"), (f"{w} {h}", f"0 {h}"), (f"0 {h}", "0 0")])
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") '
                    + " ".join(f'(net {c} "{n}")' for n, c in CODE.items())
                    + " ".join(_pad(f"P{i}", *p) for i, p in enumerate(pads)) + f" {extra} {edge})")
    cls = lambda n: {"name": n, "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}  # noqa: E731
    path.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [cls("Default"), cls("Bus"), cls("Logic")],
        "netclass_patterns": [{"pattern": "A*", "netclass": "Bus"}, {"pattern": "B*", "netclass": "Logic"}]}}))
    if rule:
        path.with_suffix(".kicad_dru").write_text("(version 1)\n" + rule)
    return bmod.load(path, **load)


def _rule(mm, cond=KEEP, layer=""):
    return f'(rule "gap" {layer} {cond} (constraint clearance (min {mm}mm)))'


def _gap(b, segs, vias, one, two) -> float:
    """The smallest copper gap between tracks and vias of net group `one` and tracks, vias and pads of `two`."""
    def points(group):  # (x, y, half width, layer or None)
        for x1, y1, x2, y2, lay, net, w in segs:
            if net in group:
                for t in np.linspace(0, 1, int(math.dist((x1, y1), (x2, y2)) / 0.05) + 2):
                    yield x1 + t * (x2 - x1), y1 + t * (y2 - y1), w / 2, lay
        for x, y, net in vias:
            if net in group:
                yield x, y, b.rules.via(net)[0] / 2, None
    P, Q, best = list(points(one)), list(points(two)), math.inf
    for x, y, r, lay in P:
        for u, v, s, l2 in Q:
            if lay is None or l2 is None or lay == l2:
                best = min(best, math.dist((x, y), (u, v)) - r - s)
        for p in b.pads:
            if p.net in two and (lay is None or lay in p.layers):
                best = min(best, float(pad_dist(p, np.float64(x), np.float64(y))) - r)
    return best


def test_the_gap_holds_between_the_groups_and_nowhere_else(tmp_path):
    pads = [(3, 3, "A1"), (3, 11, "A1"), (4.2, 3, "A2"), (4.2, 11, "A2"), (4.2, 7, "C"), (20, 7, "C"),  # C crosses the gap
            (16, 3, "B1"), (16, 11, "B1"), (17.2, 3, "B2"), (17.2, 11, "B2")]
    b = _board(tmp_path / "b.kicad_pcb", pads, _rule(6))
    assert b.rules.net_clr == {} and b.rules.between("A1", "B2") == 6 and not b.rules.between("A1", "A2")
    assert b.rules.audit["custom_rules"][0]["status"] == "enforced"
    r = Router(b, 0.1, "cpu")
    assert r.run(40, 60)["unrouted"] == 0
    segs, vias = r.items()
    assert _gap(b, segs, vias, {"A1", "A2"}, {"B1", "B2"}) >= 6 - 1e-6
    assert _gap(b, segs, vias, {"B1", "B2"}, {"A1", "A2"}) >= 6 - 1e-6
    assert _gap(b, segs, vias, {"A1"}, {"A2"}) < 2  # 1.2 mm apart: impossible when the 6 mm counted against all nets


@pytest.mark.parametrize("mm", [1.0, 3.0])
def test_routed_tracks_of_the_groups_keep_apart(tmp_path, mm):
    # the straight ways of A1 and B1 are 0.8 mm apart, and their pads are far from each other's: only the routed copper meets
    pads = [(2, 6.6, "A1"), (28, 6.6, "A1"), (8, 1, "B1"), (22, 1, "B1"), (8, 13, "B2"), (22, 13, "B2"), (15, 5, "C"), (15, 9, "C")]
    b = _board(tmp_path / "b.kicad_pcb", pads, _rule(mm))
    r = Router(b, 0.1, "cpu")
    (a,), (c,) = r.by_net[r.g.net_id["A1"]], r.by_net[r.g.net_id["B1"]]
    row = lambda y, x0, x1: np.array([[0, r.g.cell(0, y)[0], j] for j in range(r.g.cell(x0, 0)[1], r.g.cell(x1, 0)[1])])  # noqa: E731
    a["path"], c["path"] = row(6.6, 2, 28), row(5.8, 8, 22)  # by hand: too near
    r._refresh(set(r.by_net))
    found = dict(zip(map(id, r.jobs), r.all_conflicts()))
    assert len(found[id(a)]) and len(found[id(c)]) and any(v is c for v in r._blockers(a))
    a["path"] = c["path"] = None
    r._refresh(set(r.by_net))
    assert all(not m.any() for maps in r.apart.maps.values() for m in maps)  # taken out again, to the last cell
    assert r.run(40, 60)["unrouted"] == 0
    assert _gap(b, *r.items(), {"A1", "A2"}, {"B1", "B2"}) >= mm - 1e-6


def test_kept_copper_counts(tmp_path):
    kept = f'(segment (start 10 2) (end 10 12) (width 0.3) (layer "B.Cu") (net {CODE["B1"]}) (locked yes))'
    b = _board(tmp_path / "b.kicad_pcb", [(3, 3, "A1"), (3, 11, "A1"), (20, 3, "C"), (20, 11, "C")], _rule(4), kept, keep="locked")
    g = Grid(b, 0.1)
    free = lambda net, x: int(g.owner_t[g.net_cls[g.net_id[net]], 1, g.cell(0, 7)[0], g.cell(x, 0)[1]]) in (FREE, g.net_id[net])  # noqa: E731
    assert not free("A1", 10 - 0.15 - 3.9) and free("A1", 10 - 0.15 - 4.4) and free("C", 10 - 0.15 - 0.6)


@pytest.mark.parametrize("cond, pairs", [  # the pairs of nets that keep the distance, "-" for copper without a net
    ("A.NetClass == 'Bus' && B.NetClass == 'Logic'", "A1B1 A2B1"),
    ("(A.NetName == 'A1' && B.NetName == 'B1') || (A.NetName == 'B1' && B.NetName == 'A1')", "A1B1"),
    ("(A.NetName == 'A1' || A.NetName == 'A2') && B.NetClass == 'Logic'", "A1B1 A2B1"),
    ("A.NetClass == 'Bus' && B.NetClass == 'Logic' && A.Type == 'Track'", "A1B1 A2B1"),
    # luxdmx: a part of the circuit apart from all the rest, but not from itself
    ("A.NetClass == 'Bus' && B.NetClass != 'Bus'", "A1B1 A2B1 A1C A2C A1- A2-"),
    ("A.NetClass == 'Bus' && B.NetClass != 'Bus' && !(A.insideCourtyard('U1') && B.insideCourtyard('U1'))",
     "A1B1 A2B1 A1C A2C A1- A2-"),
    ("(A.NetClass == 'Bus' && B.NetClass == 'Logic') || (A.NetName == 'C' && B.NetName != 'A1')", "A1B1 A2B1 B1C A2C C-"),
    ("(A.NetClass == 'Bus' || B.NetName == 'C') && B.NetClass == 'Logic'", "A1B1 A2B1"),
    ("!(A.NetClass == 'Bus') && B.NetClass == 'Logic'", "B1C B1-"),
    ("A.NetClass == 'Bus'", None)])  # one side only: against all nets
def test_the_names_in_a_condition_are_evaluated(tmp_path, cond, pairs):
    b = _board(tmp_path / "b.kicad_pcb", [(3, 3, "A1"), (5, 3, "A1"), (3, 9, "A2"), (5, 9, "A2"), (20, 3, "B1"), (22, 3, "B1"),
                                          (12, 3, "C"), (12, 9, "C")], _rule(1, f'(condition "{cond}")'))
    if pairs is None:
        assert not b.rules.apart and b.rules.clr("A1") == b.rules.clr("A2") == 1
        return
    names = ["A1", "A2", "B1", "C", ""]
    got = {frozenset((x, y)) for i, x in enumerate(names) for y in names[i + 1:] if b.rules.between(x, y) == 1}
    assert got == {frozenset(n.replace("-", "") for n in re.findall("A1|A2|B1|C|-", p)) for p in pairs.split()}
    assert not b.rules.net_clr
    assert any("courtyard" in w for w in b.rules.skipped) == ("Courtyard" in cond)


def test_a_net_name_that_kicad_never_finds_gives_a_warning(tmp_path):
    b = _board(tmp_path / "b.kicad_pcb", [(3, 3, "A1"), (5, 3, "A1"), (20, 3, "B1"), (22, 3, "B1")],
               _rule(1, "(condition \"A.Net == 'A1' && B.Net == 'B1'\")"))
    assert b.rules.between("A1", "B1") == 1 and any("A.NetName" in w for w in b.rules.skipped)


def test_pairs_of_a_condition():
    named = lambda what, name: {name}  # noqa: E731
    nets = {"x", "y", "z", "w", "q"}
    assert _net_pairs("(A.NetName == 'x' && B.NetName == 'y') || (B.NetName == 'z' && A.NetName == 'w')", named, nets) in \
        [([({"x"}, {"y"}), ({"w"}, {"z"})], True), ([({"w"}, {"z"}), ({"x"}, {"y"})], True)]
    assert _net_pairs("A.NetName == 'x' && B.NetName == 'y' && A.insideArea('q')", named, nets) == ([({"x"}, {"y"})], False)


def test_a_group_apart_from_itself(tmp_path):
    b = _board(tmp_path / "b.kicad_pcb", [(3, 3, "A1"), (20, 3, "A1"), (3, 9, "A2"), (20, 9, "A2")],
               _rule(3, "(condition \"A.NetClass == 'Bus' && B.NetClass == 'Bus'\")"))
    r = Router(b, 0.1, "cpu")
    assert r.run(40, 60)["unrouted"] == 0
    assert _gap(b, *r.items(), {"A1"}, {"A2"}) >= 3 - 1e-6


def test_keepaway_of_the_rules_file_leaves_a_fine_pitch_pin_open(tmp_path):
    # adc_frontend, buck_5v: the keep-away counted against the neighbour pins too, and closed the pin
    import yaml
    pins = [(5, 5 + 1.0 * i, n) for i, n in enumerate(["C", "A1", "C"])] + [(15, 6, "A1"), (15, 12, "B1"), (22, 12, "B1")]
    path = tmp_path / "b.kicad_pcb"
    _board(path, pins)
    (tmp_path / "r.yaml").write_text(yaml.safe_dump({"keepaway": [{"a": "A1", "b": "B*", "min_mm": 1.5}]}))
    from copperway.constraints import rules_file
    b = bmod.load(path, rules_file=rules_file.load(tmp_path / "r.yaml"))
    assert b.rules.apart == [Apart(frozenset({"A1"}), frozenset({"B1"}), 1.5)] and not b.rules.net_clr
    r = Router(b, 0.1, "cpu")
    assert r.run(40, 60)["unrouted"] == 0
    assert _gap(b, *r.items(), {"A1"}, {"B1"}) >= 1.5 - 1e-6


def test_no_rule_no_maps(tmp_path):
    b = _board(tmp_path / "b.kicad_pcb", [(3, 3, "A1"), (20, 3, "A1")])
    r = Router(b, 0.1, "cpu")
    assert r.apart is None and len(r.g.classes) == 1 and b.rules.far("A1") == ()


@pytest.mark.parametrize("radius", [0.0, 0.9, 1.0, 2.5, 5.0, 13.7])
def test_the_cells_near_a_path_are_the_same_as_by_measuring_each_distance(radius):
    from copperway.router.apart import _discs
    rng = np.random.default_rng(3)
    shape = L, h, w = 3, 21, 34
    cells = np.stack([rng.integers(0, 2, 9), rng.integers(0, h, 9), rng.integers(0, w, 9)], 1)  # (layer 2 stays empty)
    cells[0], cells[1] = (0, 0, 0), (1, h - 1, w - 1)  # corners: the discs reach out of the box
    at = np.stack(np.mgrid[:L, :h, :w], -1)[..., None, :] - np.concatenate([cells, cells[:3]])  # (a cell twice counts once)
    want = ((at[..., 0] == 0) & (np.hypot(at[..., 1], at[..., 2]) <= radius)).any(-1)
    assert np.array_equal(_discs(np.concatenate([cells, cells[:3]]), radius, shape), want)
