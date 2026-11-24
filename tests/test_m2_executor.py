"""M2 baseline executor on fixtures (benchmark runs live in `pcbroute bench`)."""
import sys
from pathlib import Path

import pytest

from pcbroute.executor import worker
from pcbroute.executor.engine_client import EngineClient, engine_paths

FIX = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(),
                                reason="engine not built")


def test_copper_layer_ids():
    assert worker.copper_layers(2) == [0, 2] and worker.copper_layers(4) == [0, 4, 6, 2]


def test_routes_ecc83_clean_and_deterministic(tmp_path):
    a = worker.route_file(FIX / "ecc83/ecc83-pp.kicad_pcb", out=tmp_path / "a.kicad_pcb", python=sys.executable)
    b = worker.route_file(FIX / "ecc83/ecc83-pp.kicad_pcb", out=tmp_path / "b.kicad_pcb", python=sys.executable)
    assert a.clean_pass and a.unrouted == 0 and a.drv == 0
    assert (a.wirelength_mm, a.vias, a.ripups) == (b.wirelength_mm, b.vias, b.ripups)


def test_failure_packet_when_blocked(tmp_path):
    # channel board with a 1.0 mm keep-away: A cannot be routed on F.Cu; B.Cu is free but SMD pads are F.Cu only
    text = (FIX / "clearance/clearance.kicad_pcb").read_text() \
        .replace('(at 110 101.5)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 103.85)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace('(at 110 106)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 96.15)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace("(start 90 90) (end 130 110)", "(start 90 92) (end 130 108)")
    b = tmp_path / "ch.kicad_pcb"
    b.write_text(text)
    (tmp_path / "ch.kicad_pro").write_text((FIX / "clearance/clearance.kicad_pro").read_text())
    (tmp_path / "ch.kicad_dru").write_text('(version 1)\n(rule "k" (condition "A.NetName == \'A\' || B.NetName == \'A\'")'
                                          ' (constraint clearance (min 1.0mm)))\n')
    res = worker.route_file(b, python=sys.executable, budget=worker.Budget(seconds=60))
    assert not res.clean_pass and res.drv == 0  # never commits a violating route
    pkt = next(p for p in res.failures if p["net"] == 1)
    assert pkt["attempts"] and pkt["suggested_category"] in ("blocked_by_net", "no_room_on_layer", "pin_escape_failed")
    assert set(pkt) >= {"from", "to", "corridor", "attempts", "blocking_nets", "last_position"}


def test_copper_zones_pours_opt_in(tmp_path, monkeypatch):
    from pcbroute.executor.worker import copper_zones
    b = tmp_path / "b.kicad_pcb"
    b.write_text('(kicad_pcb (version 20241229) (zone (net 1) (uuid "aa") (layer "F.Cu"))'
                 ' (zone (net 0) (uuid "ko") (layer "F.Cu") (keepout (tracks not_allowed))))')
    monkeypatch.delenv("PCBROUTE_REFILL_POURS", raising=False)
    assert copper_zones(b) == (frozenset(), {1})
    monkeypatch.setenv("PCBROUTE_REFILL_POURS", "1")
    assert copper_zones(b) == ({"aa"}, {1})
