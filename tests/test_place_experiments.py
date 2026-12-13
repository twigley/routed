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
