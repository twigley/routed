"""M7: SI routing helpers + the USB / SPI / audio fixture passes the SI rules and engine DRC."""
import math
import sys
from pathlib import Path

import pytest

from pcbroute.constraints import engine
from pcbroute.constraints.prepare import prepare
from pcbroute.executor import si_route, worker
from pcbroute.executor.engine_client import engine_paths
from pcbroute.verify import si_rules

FIX = Path(__file__).parent / "fixtures" / "si"


def _len(pts):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def test_offset_polyline_is_parallel():
    path = [(0, 0), (10, 0), (20, 10)]
    off = si_route.offset_polyline(path, 0.5)
    line = lambda p, a, b: abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / math.hypot(b[0] - a[0], b[1] - a[1])  # noqa: E731
    assert off[0] == pytest.approx((0, 0.5))
    # the mitered corner vertex is 0.5 from both adjoining segment lines; the end vertex 0.5 from the last one
    assert line(off[1], path[0], path[1]) == pytest.approx(0.5) and line(off[1], path[1], path[2]) == pytest.approx(0.5)
    assert line(off[2], path[1], path[2]) == pytest.approx(0.5)


def test_meander_adds_exact_length():
    for extra in (0.8, 3.3, 10.0):
        wps = si_route.detour_waypoints((0, 0), (30, 0), extra, 1.0, 0, amp=1.0, pitch=1.5)
        assert _len([w[:2] for w in wps]) == pytest.approx(30 + extra)
        assert max(abs(w[1]) for w in wps) <= 1.0 + 1e-9
    assert si_route.detour_waypoints((0, 0), (5, 0), 20, 1.0, 0) == []   # too short a run: refuse


def test_si_checks_detect_problems():
    from collections import namedtuple
    T = namedtuple("T", "x1_mm y1_mm x2_mm y2_mm width_mm layer net_code net_name uuid")
    p = T(0, 0, 20, 0, 0.25, 0, 1, "P", "a")
    n_far = T(0, 3, 20, 3, 0.25, 0, 2, "N", "b")
    assert not si_rules.check_diff_pairs([p, n_far], [("P", "N", 0.2)])["ok"]
    n_close = T(0, 0.45, 20, 0.45, 0.25, 0, 2, "N", "b")
    assert si_rules.check_diff_pairs([p, n_close], [("P", "N", 0.2)])["ok"]
    g = si_rules.check_length_groups({"A": 30, "B": 32}, [{"name": "G", "nets": ["A", "B"], "max_mm": 1.0}])
    assert not g["ok"] and g["groups"][0]["skew_mm"] == 2
    k = si_rules.check_keepaway([p, n_close], [{"a": "P", "b": "N", "min_mm": 2.0}])
    assert not k["ok"] and k["rules"][0]["violating_run_mm"] > 19


@pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(), reason="engine not built")
def test_fixture_routes_and_passes_si(tmp_path):
    w, rep = prepare(FIX / "si.kicad_pcb", str(FIX / "constraints.yaml"), tmp_path)
    plan = si_rules.si_plan(rep)
    assert plan["diff_pairs"] == [["USB_D+", "USB_D-", 0.2]] and plan["length_groups"][0]["max_mm"] == 1.0
    res = worker.route_file(w["board"], out=tmp_path / "routed.kicad_pcb", python=sys.executable, plan=plan)
    assert res.clean_pass and res.drv == 0
    si = si_rules.si_report(Path(res.saved), rep, rep["stackup"])
    assert si["ok"], {k: v for k, v in si.items() if isinstance(v, dict) and not v.get("ok", True)}
    assert si["diff_pairs"]["pairs"][0]["coupled_fraction"] >= 0.8
    assert si["length_groups"]["groups"][0]["skew_mm"] <= 1.0
    # without the SI plan the same board routes but fails coupling and skew: the SI router is doing the work
    plain = worker.route_file(w["board"], out=tmp_path / "plain.kicad_pcb", python=sys.executable)
    si0 = si_rules.si_report(Path(plain.saved), rep, rep["stackup"])
    assert plain.clean_pass and not si0["diff_pairs"]["ok"] and not si0["length_groups"]["ok"]
