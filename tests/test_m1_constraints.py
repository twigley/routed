"""M1: constraints -> RouteSpec (widths, clearances, inferred rules)."""
import json
from pathlib import Path

import pytest

from copperway.constraints import derive_rules, infer, ipc2221

FIX = Path(__file__).parent / "fixtures"


# --- pure ------------------------------------------------------------------------------------------
def test_board_facts_k9_and_k10():
    k9 = derive_rules.board_facts(FIX / "ecc83/ecc83-pp.kicad_pcb")
    k10 = derive_rules.board_facts(FIX / "ecc83_k10/ecc83-pp.kicad_pcb")
    assert set(k10["nets"]) <= set(k9["nets"]) and "GND" in k10["nets"]
    assert k9["stackup"]["copper_layers"] == 2 and k9["stackup"]["outer_copper_mm"] == pytest.approx(0.035)


def test_base_netclass_resolution():
    pro = json.loads((FIX / "pic_programmer/pic_programmer.kicad_pro").read_text())
    assert derive_rules.base_netclass_value(pro, "GND", "track_width") == 0.8      # POWER via pattern
    assert derive_rules.base_netclass_value(pro, "/RB7", "track_width") == 0.5     # Default


def test_derive_current_impedance_voltage_and_flags():
    facts = {"nets": ["VBUS", "CLK", "HV", "X"], "pro": {}, "stackup": {}}
    intent = {"fab": {"outer_copper_mm": 0.035, "dielectric_h_mm": 0.2, "er": 4.3, "temp_rise_c": 10,
                      "voltage_clearance_table": [[50, 0.6], [150, 1.5]]},
              "nets": {"VBUS": {"current_a": 3}, "CLK": {"z0_ohm": 50}, "HV": {"voltage_v": 120},
                       "NOPE*": {"current_a": 1}, "X": {"voltage_v": 500}}}
    specs, rules, report = derive_rules.derive(intent, facts)
    assert specs["VBUS"].width_mm == pytest.approx(ipc2221.width_mm(3, 10, 0.035), abs=1e-4)
    assert 0.3 < specs["CLK"].width_mm < 0.45 and "IPC-2141" in specs["CLK"].sources["width"]
    assert specs["HV"].clearance_mm == 1.5
    assert any("above table" in f for f in specs["X"].flags)
    assert any(r["target"] == "NOPE*" and "matches no net" in r["flags"] for r in report)


def test_voltage_without_table_uses_ipc2221b():
    from copperway.constraints import standards
    assert [standards.ipc2221b_b2(v) for v in (5, 30, 48, -48, 400, 600)] == [0.1, 0.1, 0.6, 0.6, 2.5, 3.0]
    pro = {"net_settings": {"classes": [{"name": "Default", "clearance": 0.2}]}}
    specs, _, rep = derive_rules.derive({"nets": {"HV": {"voltage_v": 400}, "LV": {"voltage_v": 24}}},
                                  {"nets": ["HV", "LV"], "pro": pro, "stackup": {}})
    assert specs["HV"].clearance_mm == 2.5 and "IPC-2221B" in specs["HV"].sources["clearance"]
    assert specs["LV"].clearance_mm is None  # the netclass's 0.2 mm already covers 24 V: never lowered


def test_opposite_rails_are_spaced_for_their_difference():
    pro = {"net_settings": {"classes": [{"name": "Default", "clearance": 0.05}]}}
    specs, _, _ = derive_rules.derive({"nets": {"P": {"voltage_v": 24}, "N": {"voltage_v": -24}, "L": {"voltage_v": 5}}},
                                {"nets": ["P", "N", "L"], "pro": pro, "stackup": {}})
    assert [specs[n].clearance_mm for n in "PNL"] == [0.6, 0.6, 0.1]  # 48 V, 48 V; L's 5 V pairs carry the larger net


def test_fab_floors():
    from copperway.constraints import standards
    assert standards.fab_floors("jlcpcb", 6)["min_track_width"] == 0.09
    assert standards.fab_floors("jlcpcb", 2, 0.07)["min_track_width"] == 0.16  # 2 oz
    assert standards.via_costs_extra("jlcpcb", 0.2, 0.35) and not standards.via_costs_extra("jlcpcb", 0.2, 0.45)
    assert not standards.via_costs_extra("pcbway", 0.2, 0.45) and standards.via_costs_extra("pcbway", 0.15, 0.45)


def test_infer_heuristics():
    facts = {"nets": ["VBUS", "+5V", "/usb/USB_D+", "/usb/USB_D-", "LVDS_P", "LVDS_N", "SW_NODE", "AUDIO_L", "MIC_IN", "Net-(R1-1)"],
             "pro": {"net_settings": {"classes": [{"name": "Default", "track_width": 0.25}]}}, "stackup": {}}
    got = infer.infer(facts)
    assert got["nets"]["VBUS"]["role"] == "power" and got["nets"]["VBUS"]["confidence"] < derive_rules.LOW_CONFIDENCE
    assert "current_a" not in got["nets"]["VBUS"]  # never invented
    assert got["nets"]["+5V"]["voltage_v"] == 5.0 and "voltage_v" not in got["nets"]["VBUS"]  # only when named
    usb = next(d for d in got["diff_pairs"] if "USB" in d["p"])
    assert usb["zdiff_ohm"] == 90 and usb["n"] == "/usb/USB_D-"
    assert any(d["p"] == "LVDS_P" and "zdiff_ohm" not in d for d in got["diff_pairs"])
    assert {(k["a"], k["b"]) for k in got["keepaway"]} == {("SW_NODE", "AUDIO_L"), ("SW_NODE", "MIC_IN")}
    assert "Net-(R1-1)" not in got["nets"]
