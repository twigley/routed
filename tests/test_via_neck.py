from collections import namedtuple

import pytest

from pcbroute.executor.via_neck import ViaNecks

Via = namedtuple("Via", "x_mm y_mm diameter_mm net_name")
BOARD = """(kicad_pcb (version 20241229)
 (zone (net 1) (net_name "LS") (layer "F.Cu") (connect_pads yes (clearance 0.2))
  (filled_polygon (layer "F.Cu") (pts (xy 0 0) (xy 10 0) (xy 10 2.2) (xy 0 2.2)))))"""


@pytest.fixture
def necks(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    b.write_text(BOARD)
    return ViaNecks(b, [{"net": "LS", "min_mm": 1.4, "across": "y"}])


def test_one_via_leaves_bus_minus_antipad(necks):
    left = necks.left_at(necks.rules[0], 5.0, 1.1, [Via(5.0, 1.1, 0.35, "SIG")])
    assert left == pytest.approx(2.2 - 2 * (0.175 + 0.2), abs=0.05)
    assert necks.violations([Via(5.0, 1.1, 0.35, "SIG")]) == []


def test_two_vias_across_violate_own_net_and_off_bus_ignored(necks):
    two = [Via(5.0, 0.5, 0.35, "A"), Via(5.0, 1.7, 0.35, "B")]
    assert {v[1] for v in necks.violations(two)} == {"A", "B"}
    assert necks.violations([Via(5.0, 1.1, 0.35, "LS"), Via(5.0, 5.0, 0.35, "X")]) == []
