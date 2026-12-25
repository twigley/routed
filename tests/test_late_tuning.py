"""Length tuning also runs when the search used the whole time budget (fpga_bga_6layer: pairs stayed 2 to 5 mm apart)."""
import json

import pytest
import yaml

from copperway.constraints import rules_file
from copperway.router import board as bmod
from copperway.router import route
from copperway.router.route import Router


def _board(path, rules=None):
    code = {"D_P": 1, "D_N": 2, "CLK": 3}
    pad = lambda ref, x, y, net: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                  f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {code[net]} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "26 0"), ("26 0", "26 18"), ("26 18", "0 18"), ("0 18", "0 0")])
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "D_P") (net 2 "D_N") (net 3 "CLK") '
                    f'{pad("P1", 2, 5, "D_P")} {pad("P2", 18, 5, "D_P")} {pad("N1", 2, 8, "D_N")} {pad("N2", 18, 7, "D_N")} '
                    f'{pad("C1", 2, 14, "CLK")} {pad("C2", 22, 14, "CLK")} {edge})')
    path.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]}}))
    if rules:
        path.with_suffix(".yaml").write_text(yaml.safe_dump(rules))
        return bmod.load(path, rules_file=rules_file.load(path.with_suffix(".yaml")))
    return bmod.load(path)


@pytest.fixture
def out_of_time(monkeypatch, tmp_path_factory):
    """The clock passes the budget right after the search: at the first pass that tidies the tracks."""
    # numba compiles the scans at their first use on a computer. That takes about 10 s, and the tuning has only 5 s
    Router(_board(tmp_path_factory.mktemp("warm") / "b.kicad_pcb"), 0.1, "cpu").run(iters=10, budget_s=100, log=lambda *_: None)
    late, real, tidy = [0.0], route.time.monotonic, Router._straighten
    monkeypatch.setattr(route.time, "monotonic", lambda: real() + late[0])

    def straighten(self, t0, budget_s):
        late[0] += budget_s
        return tidy(self, t0, budget_s)
    monkeypatch.setattr(Router, "_straighten", straighten)


def _pair(r):
    a, b = r._pair_lengths(r.g.net_id["D_N"], r.g.net_id["D_P"])
    return abs(a - b)


def test_a_pair_is_tuned_after_the_time_limit(tmp_path, out_of_time):
    r = Router(_board(tmp_path / "b.kicad_pcb"), 0.1, "cpu")
    rep = r.run(iters=10, budget_s=100, log=lambda *_: None)
    assert rep["unrouted"] == 0 and rep["tuned"] == 1 and _pair(r) <= 0.1
    assert rep["seconds"] < 100 + 100 + 5  # (the clock jumped by the budget: the tuning itself is short)


def test_a_pair_in_a_length_group_stays_equal(tmp_path):
    rules = {"diff_pairs": [{"p": "D_P", "n": "D_N"}], "length_groups": [{"name": "G", "nets": ["D_P", "D_N", "CLK"], "max_skew_mm": 2.0}]}
    r = Router(_board(tmp_path / "b.kicad_pcb", rules), 0.1, "cpu")
    rep = r.run(iters=10, budget_s=100, log=lambda *_: None)
    L = [r._net_length(k) for k in r.g.net_id.values()]
    assert rep["length_groups_tuned"] == 1 and max(L) - min(L) <= 2.0 and _pair(r) <= 0.1
