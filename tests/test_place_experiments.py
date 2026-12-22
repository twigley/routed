import numpy as np
import pytest

from pcbroute.io import sexpr
from pcbroute.place import experiments, footprints, function, placer
from pcbroute.place.netlist import Netlist, Part


def _problem(net="SIG", obstacles=None):
    fp = footprints.info("demo", sexpr.parse(
        '(footprint "demo" (layer "F.Cu") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")))'))
    items = [placer.Item("U1", fp, "ic", 3, 3, fixed=True), placer.Item("R1", fp, "passive", 7, 3.5)]
    parts = {"U1": Part("U1", "power", "demo", "/u", pins={"1": (net, "power_out", "")})}
    nl = Netlist(parts, {net: [("U1", "1"), ("R1", "1")]})
    return placer.Problem(items, nl, function.Roles(power={"VCC"}), (0, 0, 10, 10), obstacles=obstacles)


def test_capacity_consumes_only_obstructed_layers(monkeypatch):
    p = _problem(obstacles=[(False, [(0, 0), (10, 0), (10, 10), (0, 10)])])
    available = experiments.capacity(p, (10, 10), 1, 2, 0.4)
    assert np.all(available == 0.5)
    monkeypatch.delenv("PCBROUTE_PLACE_CAPACITY", raising=False)
    base = p.congestion(2, 0.4)[0]
    monkeypatch.setenv("PCBROUTE_PLACE_CAPACITY", "1")
    assert np.allclose(p.congestion(2, 0.4)[0], 2 * base)
    assert base.max() > 0


@pytest.mark.parametrize("feature,net", [("ALIGN", "SIG"), ("POWER_ANCHORS", "VCC")])
def test_independent_moves_respect_fixed_and_deadline(monkeypatch, feature, net):
    for k in ("ALIGN", "POWER_ANCHORS"):
        monkeypatch.delenv("PCBROUTE_PLACE_" + k, raising=False)
    p = _problem(net)
    assert experiments.refine(p, 0, None) == 0
    monkeypatch.setenv("PCBROUTE_PLACE_" + feature, "1")
    assert experiments.refine(p, 0, 0) == 0
    assert experiments.refine(p, 0, None) == 1
    assert p.pin_xy(0, "1") == (3, 3)
    if net == "SIG":
        assert p.pin_xy(1, "1") == (7, 3)
    else:
        assert p.items[1].x < 7


def test_alignment_does_not_cross_keepout(monkeypatch):
    monkeypatch.setenv("PCBROUTE_PLACE_ALIGN", "1")
    p = _problem(obstacles=[(None, [(6, 2), (8, 2), (8, 2.8), (6, 2.8)])])
    assert experiments.refine(p, 0, None) == 0


# A 20 x 10 mm board with a slot at x = 12 to 12.6 that leaves a neck of `gap` mm at each end.
def _slotted(gap):
    return [[(0, 0), (20, 0), (20, 10), (0, 10)], [(12, gap), (12.6, gap), (12.6, 10 - gap), (12, 10 - gap)]]


def _island(refs, gap=0.4, box=1.0, **pose):
    """J1 is fixed right of the slot. J1 - R1 - R2 - ... is a chain of nets, and the free parts start on the left."""
    fp = footprints.info("demo", sexpr.parse(
        f'(footprint "demo" (layer "F.Cu") (fp_rect (start {-box} -0.6) (end {box} 0.6) (layer "F.CrtYd")) '
        '(pad "1" smd rect (at -0.3 0) (size 0.4 0.4) (layers "F.Cu")) '
        '(pad "2" smd rect (at 0.3 0) (size 0.4 0.4) (layers "F.Cu")))'))
    chain = ["J1", *refs]
    items = [placer.Item("J1", fp, "connector", 18, 5, rot=90, fixed=True)]
    items += [placer.Item(r, fp, "passive", 6, 5) for r in refs]
    items.append(placer.Item("R9", fp, "passive", 6, 5))
    nets = {f"N{k}": [(a, "2"), (b, "1")] for k, (a, b) in enumerate(zip(chain, chain[1:]))}
    nl = Netlist({}, {**nets, "X": [("R9", "1")]})
    make = lambda **kw: placer.Problem(items, nl, function.Roles(), (0, 0, 20, 10), shape=_slotted(gap),  # noqa: E731
                                       edge_clearance=0.2, **kw)
    return items, make


def test_regions_are_found_only_behind_necks_too_narrow_for_two_tracks(monkeypatch):
    monkeypatch.delenv("PCBROUTE_PLACE_REGIONS", raising=False)
    assert experiments.regions(_island(["R1"])[1](), 0.4, 6) is None  # off by default
    monkeypatch.setenv("PCBROUTE_PLACE_REGIONS", "1")
    assert experiments.regions(_island(["R1"], gap=1.1)[1](), 0.4, 6) is None  # room for two 0.2 mm tracks
    assert experiments.regions(_island(["R1"], gap=0.9)[1](), 0.4, 6).count == 2  # one track only
    found = experiments.regions(_island(["R1", "R2"])[1](), 0.4, 6)
    assert found.count == 2 and found.at(2, 2) == found.main != found.at(18, 2)
    assert found.home == {"R1": found.at(18, 2), "R2": found.at(18, 2), "R9": found.main}  # on through N1


def test_a_part_goes_into_the_region_of_its_nets(monkeypatch):
    monkeypatch.setenv("PCBROUTE_PLACE_REGIONS", "1")
    items, make = _island(["R1", "R2"])
    assert make().legalize() == [] and all(it.x < 12 for it in items if it.ref != "J1")  # today: the nearest spot
    items, make = _island(["R1", "R2"])
    found = experiments.regions(make(), 0.4, 6)
    p = make(regions=found)
    assert p.legalize() == [] and found.strays(items) == []
    x = {it.ref: it.x for it in items}
    assert x["R1"] > 12.6 and x["R2"] > 12.6 and x["R9"] < 12
    for it in items[1:]:
        assert p._free(it, it.x, it.y, [placer._occ(q) for q in items if q is not it])


def test_only_a_small_region_lets_the_courtyard_reach_the_edge(monkeypatch):
    monkeypatch.setenv("PCBROUTE_PLACE_REGIONS", "1")
    items, make = _island(["R1"])
    p = make(regions=experiments.regions(make(), 0.4, 6))
    r1, r9 = items[1], items[2]
    assert p._free(r1, 13.65, 5, []) and not p._free(r1, 13.55, 5, [])  # courtyard 0.05 mm off, then over the slot
    assert p._free(r9, 10.4, 5, []) and not p._free(r9, 10.95, 5, [])   # the large region keeps EDGE_MARGIN
    items, make = _island(["R1"], box=0.5)
    p = make(regions=experiments.regions(make(), 0.4, 6))
    assert not p._free(items[1], 13.15, 5, [])  # the pad would be 0.05 mm from the slot


def test_a_part_that_does_not_fit_its_region_is_placed_outside_and_named(monkeypatch):
    monkeypatch.setenv("PCBROUTE_PLACE_REGIONS", "1")
    refs = [f"R{k}" for k in range(1, 9)] + [f"C{k}" for k in range(1, 21)]
    items, make = _island(refs)
    p = make()
    res = placer.place(items, p.nl, p.roles, p.outline, shape=_slotted(0.4), seed=0, iters=40, restarts=1,
                       pitch=0.4, clearance=0.2, edge_clearance=0.2)
    outside = res["experiments"]["regions"]["outside"]
    assert res["failed"] == [] and res["experiments"]["regions"]["count"] == 2 and 0 < len(outside) < len(refs)
    assert set(outside) == {it.ref for it in items if it.ref in refs and it.x < 12}


def test_the_search_box_of_a_region_leaves_out_no_legal_spot(monkeypatch):
    monkeypatch.setenv("PCBROUTE_PLACE_REGIONS", "1")
    items, make = _island(["R1"])
    found = experiments.regions(make(), 0.4, 6)
    p, r1 = make(regions=found), items[1]
    spots = lambda: list(p._spots(r1, r1.x, r1.y, 25, 0.5, [placer._occ(items[0])]))  # noqa: E731
    with_box = spots()
    assert found.limits("R9", [(0, 0, 1, 1)]) is None  # the largest region: no box
    monkeypatch.setattr(experiments.Regions, "limits", lambda *_: None)
    assert with_box == spots() != []
