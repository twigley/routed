"""M1: constraints -> RouteSpec -> netclasses/.kicad_dru, and PNS honours what we write."""
import json
import math
import shutil
import sys
from pathlib import Path

import pytest

from pcbroute.constraints import engine, infer, ipc2221, writeback
from pcbroute.executor.engine_client import EngineClient, engine_paths
from pcbroute.verify import drc_kicad

FIX = Path(__file__).parent / "fixtures"
CLR = FIX / "clearance" / "clearance.kicad_pcb"   # A: (100,100)->(120,100); B pad at (110,101.5), 0.9 mm from the A line
needs_engine = pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(),
                                  reason="engine not built")


def _board(tmp_path, text=None):
    d = tmp_path / "in"
    d.mkdir(parents=True)
    (d / CLR.name).write_text(text or CLR.read_text())
    shutil.copy(CLR.with_suffix(".kicad_pro"), d / CLR.with_suffix(".kicad_pro").name)
    return d / CLR.name


def _work(tmp_path, intent, text=None):
    board = _board(tmp_path, text)
    facts = engine.board_facts(board)
    specs, rules, report = engine.derive(intent, facts)
    return writeback.write_working_copy(board, specs, rules, tmp_path / "out"), specs, report


def _route_a(work_board):
    with EngineClient(python=sys.executable) as e:
        e.construct(Path(work_board).resolve(), engine_seed=0)
        r = e.r
        r.set_routing_mode(2)
        r.start_route(100, 100, 0)
        sizes = r.get_route_sizes()
        ok = r.fix_route(120, 100, reject_if_stuck=True)
        if not ok and r.is_routing():
            r.cancel_route()
        return ok, sizes, [t for t in r.get_tracks() if t.net_name == "A"]


# --- pure ------------------------------------------------------------------------------------------
def test_board_facts_k9_and_k10():
    k9 = engine.board_facts(FIX / "ecc83/ecc83-pp.kicad_pcb")
    k10 = engine.board_facts(FIX / "ecc83_k10/ecc83-pp.kicad_pcb")
    assert set(k10["nets"]) <= set(k9["nets"]) and "GND" in k10["nets"]
    assert k9["stackup"]["copper_layers"] == 2 and k9["stackup"]["outer_copper_mm"] == pytest.approx(0.035)


def test_base_netclass_resolution():
    pro = json.loads((FIX / "pic_programmer/pic_programmer.kicad_pro").read_text())
    assert engine.base_netclass_value(pro, "GND", "track_width") == 0.8      # POWER via pattern
    assert engine.base_netclass_value(pro, "/RB7", "track_width") == 0.5     # Default


def test_derive_current_impedance_voltage_and_flags():
    facts = {"nets": ["VBUS", "CLK", "HV", "X"], "pro": {}, "stackup": {}}
    intent = {"fab": {"outer_copper_mm": 0.035, "dielectric_h_mm": 0.2, "er": 4.3, "temp_rise_c": 10,
                      "voltage_clearance_table": [[50, 0.6], [150, 1.5]]},
              "nets": {"VBUS": {"current_a": 3}, "CLK": {"z0_ohm": 50}, "HV": {"voltage_v": 120},
                       "NOPE*": {"current_a": 1}, "X": {"voltage_v": 500}}}
    specs, rules, report = engine.derive(intent, facts)
    assert specs["VBUS"].width_mm == pytest.approx(ipc2221.width_mm(3, 10, 0.035), abs=1e-4)
    assert 0.3 < specs["CLK"].width_mm < 0.45 and "IPC-2141" in specs["CLK"].sources["width"]
    assert specs["HV"].clearance_mm == 1.5
    assert any("above table" in f for f in specs["X"].flags)
    assert any(r["target"] == "NOPE*" and "matches no net" in r["flags"] for r in report)


def test_voltage_without_table_uses_ipc2221b():
    from pcbroute.constraints import standards
    assert [standards.ipc2221b_b2(v) for v in (5, 30, 48, -48, 400, 600)] == [0.1, 0.1, 0.6, 0.6, 2.5, 3.0]
    pro = {"net_settings": {"classes": [{"name": "Default", "clearance": 0.2}]}}
    specs, _, rep = engine.derive({"nets": {"HV": {"voltage_v": 400}, "LV": {"voltage_v": 24}}},
                                  {"nets": ["HV", "LV"], "pro": pro, "stackup": {}})
    assert specs["HV"].clearance_mm == 2.5 and "IPC-2221B" in specs["HV"].sources["clearance"]
    assert specs["LV"].clearance_mm is None  # the netclass's 0.2 mm already covers 24 V: never lowered


def test_opposite_rails_are_spaced_for_their_difference():
    pro = {"net_settings": {"classes": [{"name": "Default", "clearance": 0.05}]}}
    specs, _, _ = engine.derive({"nets": {"P": {"voltage_v": 24}, "N": {"voltage_v": -24}, "L": {"voltage_v": 5}}},
                                {"nets": ["P", "N", "L"], "pro": pro, "stackup": {}})
    assert [specs[n].clearance_mm for n in "PNL"] == [0.6, 0.6, 0.1]  # 48 V, 48 V; L's 5 V pairs carry the larger net


def test_fab_floors_only_raise(tmp_path):
    from pcbroute.constraints import prepare, standards
    assert standards.fab_floors("jlcpcb", 6)["min_track_width"] == 0.09
    assert standards.fab_floors("jlcpcb", 2, 0.07)["min_track_width"] == 0.16  # 2 oz
    assert standards.via_costs_extra("jlcpcb", 0.2, 0.35) and not standards.via_costs_extra("jlcpcb", 0.2, 0.45)
    assert not standards.via_costs_extra("pcbway", 0.2, 0.45) and standards.via_costs_extra("pcbway", 0.15, 0.45)
    board = _board(tmp_path)
    pro = json.loads(board.with_suffix(".kicad_pro").read_text())
    pro.setdefault("board", {}).setdefault("design_settings", {})["rules"] = {"min_clearance": 0.2, "min_track_width": 0.05}
    board.with_suffix(".kicad_pro").write_text(json.dumps(pro))
    w, rep = prepare.prepare(board, None, tmp_path / "o")  # inferred: JLCPCB by default
    mins = json.loads(w["pro"].read_text())["board"]["design_settings"]["rules"]
    assert mins["min_clearance"] == 0.2 and mins["min_track_width"] == standards.fab_floors("jlcpcb", 2)["min_track_width"]
    assert rep["fab"]["floors_raised"]["min_track_width"] == [0.05, 0.10] and "min_clearance" not in rep["fab"]["floors_raised"]
    w, rep = prepare.prepare(board, "none", tmp_path / "n")  # benchmarks: the board's own rules only
    assert rep["fab"] == {"profile": "none", "floors_raised": {}}


def test_infer_heuristics():
    facts = {"nets": ["VBUS", "+5V", "/usb/USB_D+", "/usb/USB_D-", "LVDS_P", "LVDS_N", "SW_NODE", "AUDIO_L", "MIC_IN", "Net-(R1-1)"],
             "pro": {"net_settings": {"classes": [{"name": "Default", "track_width": 0.25}]}}, "stackup": {}}
    got = infer.infer(facts)
    assert got["nets"]["VBUS"]["role"] == "power" and got["nets"]["VBUS"]["confidence"] < engine.LOW_CONFIDENCE
    assert "current_a" not in got["nets"]["VBUS"]  # never invented
    assert got["nets"]["+5V"]["voltage_v"] == 5.0 and "voltage_v" not in got["nets"]["VBUS"]  # only when named
    usb = next(d for d in got["diff_pairs"] if "USB" in d["p"])
    assert usb["zdiff_ohm"] == 90 and usb["n"] == "/usb/USB_D-"
    assert any(d["p"] == "LVDS_P" and "zdiff_ohm" not in d for d in got["diff_pairs"])
    assert {(k["a"], k["b"]) for k in got["keepaway"]} == {("SW_NODE", "AUDIO_L"), ("SW_NODE", "MIC_IN")}
    assert "Net-(R1-1)" not in got["nets"]


def test_writeback_files(tmp_path):
    intent = {"nets": {"A": {"width_mm": 0.5}}, "keepaway": [{"a": "A", "b": "B", "min_mm": 1.5}],
              "length_groups": [{"name": "G", "nets": ["A", "B"], "max_skew_mm": 2}]}
    w, _, _ = _work(tmp_path, intent)
    pro = json.loads(w["pro"].read_text())
    ours = [c for c in pro["net_settings"]["classes"] if c["name"].startswith("prt_")]
    assert ours == [{"name": "prt_0_A", "priority": -1, "track_width": 0.5}]
    assert {"netclass": "prt_0_A", "pattern": "A"} in pro["net_settings"]["netclass_patterns"]
    dru = w["dru"].read_text()
    assert dru.startswith("(version 1)") and "constraint clearance (min 1.5mm)" in dru and "constraint skew (max 2mm)" in dru
    # re-running replaces (not duplicates) our classes
    w2 = writeback.write_working_copy(w["board"], *engine.derive(intent, engine.board_facts(w["board"]))[:2], tmp_path / "out2")
    assert sum(c["name"].startswith("prt_") for c in json.loads(w2["pro"].read_text())["net_settings"]["classes"]) == 1


# --- PNS honours the written rules (M1 acceptance) --------------------------------------------------
@needs_engine
def test_pns_honours_written_keepaway(tmp_path):
    w, _, _ = _work(tmp_path, {"keepaway": [{"a": "A", "b": "B", "min_mm": 1.5}]})
    ok, _, tracks = _route_a(w["board"])

    def gap_to_pad_b(t, n=400):  # copper-to-copper: sampled segment vs pad B rect (109.5..110.5, 101..102)
        pts = [(t.x1_mm + (t.x2_mm - t.x1_mm) * i / n, t.y1_mm + (t.y2_mm - t.y1_mm) * i / n) for i in range(n + 1)]
        return min(math.hypot(max(109.5 - x, 0, x - 110.5), max(101 - y, 0, y - 102)) for x, y in pts) - t.width_mm / 2

    assert ok and min(gap_to_pad_b(t) for t in tracks) >= 1.5 - 1e-3


@needs_engine
def test_pns_refuses_when_written_clearance_cannot_fit(tmp_path):
    # Tall B pads leave a 1.4 mm channel for A and 1.0 mm to the board edge on either side.
    channel = CLR.read_text() \
        .replace('(at 110 101.5)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 103.85)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace('(at 110 106)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 96.15)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace("(start 90 90) (end 130 110)", "(start 90 92) (end 130 108)")
    assert channel.count("size 1 6.3") == 2
    w0, _, _ = _work(tmp_path / "stock", {}, channel)
    assert _route_a(w0["board"])[0], "stock 0.2 mm rules must fit the channel"
    w1, _, _ = _work(tmp_path / "tight", {"keepaway": [{"a": "A", "b": "B", "min_mm": 1.0}]}, channel)
    ok, _, tracks = _route_a(w1["board"])
    assert not ok and tracks == []


@needs_engine
def test_pns_uses_derived_width(tmp_path):
    w, specs, _ = _work(tmp_path, {"fab": {"outer_copper_mm": 0.035}, "nets": {"A": {"current_a": 3}}})
    ok, sizes, tracks = _route_a(w["board"])
    assert ok and sizes[0] == pytest.approx(specs["A"].width_mm, abs=1e-4)
    assert all(t.width_mm == pytest.approx(specs["A"].width_mm, abs=1e-4) for t in tracks)


@pytest.mark.skipif(drc_kicad.find_kicad_cli() is None, reason="no kicad-cli")
@needs_engine
def test_kicad10_drc_reads_written_rules(tmp_path):
    """Route with stock rules (0.9 mm gap), then KiCad 10 DRC with our 1.5 mm keep-away must flag it."""
    w0, _, _ = _work(tmp_path / "stock", {})
    with EngineClient(python=sys.executable) as e:
        e.construct(w0["board"].resolve(), engine_seed=0)
        e.r.start_route(100, 100, 0)
        assert e.r.fix_route(120, 100)
        e.r.save(str(w0["board"].resolve()))
    w1, _, _ = _work(tmp_path / "rules", {"keepaway": [{"a": "A", "b": "B", "min_mm": 1.5}]})
    shutil.copy(w0["board"], w1["board"])
    errs = drc_kicad.run_drc(w1["board"]).errors
    assert any(v["type"] == "clearance" and "prt_keepaway" in v["description"] for v in errs), errs


def test_drop_rules_the_engine_cannot_parse():
    from pcbroute.constraints.writeback import drop_rules
    dru = ('(version 1)\n(rule "Silk" (layer "?.Silkscreen") (constraint text_height (min 1mm)))\n'
           '(rule "BGA" (condition "A.intersectsCourtyard(\'U1\')") (constraint clearance (min 0.1mm)))\n')
    out = drop_rules(dru, "?.")
    assert "Silkscreen" not in out and '(rule "BGA"' in out and "intersectsCourtyard('U1')" in out
