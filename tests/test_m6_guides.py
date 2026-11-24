"""M6 guides: schema validation and mapping into executor hints/patches."""
from collections import namedtuple

import pytest

from pcbroute.agent import guides

E = namedtuple("E", "x1_mm y1_mm x2_mm y2_mm net_code layer1 layer2")


def _g():
    return {"version": 1, "nets": {
        "A": {"order": 2, "mode_pref": "shove", "lock_on_success": True,
              "corridors": [{"layer": "F.Cu", "polygon": [[0, 0], [2, 0], [2, 2], [0, 2]]},
                            {"layer": "B.Cu", "polygon": [[4, 0], [6, 0], [6, 2], [4, 2]]}],
              "via_regions": [{"center": [3, 1], "radius": 0.5}]},
        "B": {"order": 1}, "NOPE": {"order": 0}}}


def test_validate_rejects_bad_patch():
    assert guides.validate(_g()) == []
    bad = {"version": 1, "nets": {"A": {"mode_pref": "teleport", "corridors": [{"layer": "X.Cu", "polygon": [[0, 0]]}]}}}
    errs = guides.validate(bad)
    assert len(errs) >= 2 and any("mode_pref" in e for e in errs)


def test_to_executor_and_edge_hint():
    plan, patch, warn = guides.to_executor(_g(), {"A": 1, "B": 2})
    assert patch["order_first"] == [2, 1] and patch["net_mode"] == {1: "shove"} and patch["lock_on_success"] == [1]
    assert warn and "NOPE" in warn[0]
    wps = plan["net_hints"][1]["waypoints"]
    assert wps == [(1.0, 1.0, 0), (3, 1, 0), (3, 1, 2), (5.0, 1.0, 2)]     # via in the via region
    h = guides.edge_hint(plan["net_hints"][1], E(-1, 1, 7, 1, 1, 0, 0))      # both pads SMD on F.Cu
    assert h["waypoints"][0] == (-1, 1, 0) and h["waypoints"][-1] == (7, 1, 0)
    assert h["waypoints"][-2] == (3, 1, 0) and h["corridor"] == (-1, 0, 7, 2)   # via region nearest the pad


def test_merge_overrides_per_net():
    m = guides.merge(_g(), {"nets": {"A": {"mode_pref": "walkaround"}, "C": {"order": 5}}})
    assert m["nets"]["A"]["mode_pref"] == "walkaround" and m["nets"]["A"]["order"] == 2 and m["nets"]["C"] == {"order": 5}


def test_layer_ids():
    assert [guides.layer_id(n) for n in ("F.Cu", "B.Cu", "In1.Cu", "In2.Cu")] == [0, 2, 4, 6]


def test_load_rejects_invalid_file(tmp_path):
    p = tmp_path / "g.yaml"
    p.write_text("version: 1\nnets: {A: {order: first}}\n")
    with pytest.raises(ValueError, match="invalid guides"):
        guides.load(p)
