import json
from pathlib import Path

import pytest

from copperway.router.board import load
from copperway.verify import drc_kicad


def _pcb(tmp_path):
    path = tmp_path / "board.kicad_pcb"
    path.write_text("""(kicad_pcb (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
        (footprint "ic" (at 1 1) (layer "F.Cu")
          (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "CLK"))))""")
    return path


def test_effective_rules(tmp_path):
    path = _pcb(tmp_path)
    path.with_suffix(".kicad_dru").write_text("""(version 1)
    (rule "clock" (condition "A.NetName == 'CLK'") (constraint clearance (min 10mil)))
    (rule "area" (condition "A.insideArea('RF')") (constraint clearance (min 1mm)))
    (rule "vias" (condition "A.Type == 'Via'") (constraint hole_clearance (min 0.4mm)))
    (rule "limit" (constraint length (max 5mm)))
    (rule "edge" (constraint edge_clearance (min 0.25mm)))
    (rule "stronger" (condition "A.NetName == 'CLK'") (constraint clearance (min 0.45mm)))""")
    path.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {
        "rules": {"min_copper_edge_clearance": 0.01}}}}))
    audit = json.loads(json.dumps(load(path, "jlcpcb").rules.audit))
    clock, area, vias, limit, edge, _ = audit["custom_rules"]
    assert clock["requested_mm"] == pytest.approx(0.254)
    assert clock["status"] == "overridden" and clock["overridden_by"] == 6
    assert audit["custom_rules"][-1]["effective_mm"] == {"CLK": 0.45}
    assert area["status"] == limit["status"] == "ignored"
    assert vias["status"] == "approximated" and vias["scope"] == "board"
    assert vias["effective_mm"] == 0.4
    assert edge["status"] == "enforced" and edge["effective_mm"] == 0.25
    assert audit["project_minima_mm"]["min_copper_edge_clearance"] == 0.01
    assert audit["fab"]["floors_mm"]["min_copper_edge_clearance"] == 0.2
    assert audit["assumptions"] and audit["fab"]["profile_sha256"]


def test_no_project_applies_hole_limits(tmp_path):
    path = _pcb(tmp_path)
    r = load(path, "pcbway").rules
    assert not r.audit["project_present"]
    assert r.hole_clearance == 0.254 and r.hole_to_hole == 0.28
    assert load(path, "none").rules.audit["fab"] is None


def test_specific_rule_after_global_preserves_pad_floor(tmp_path):
    path = _pcb(tmp_path)
    path.with_suffix(".kicad_dru").write_text("""(version 1)
    (rule "all" (constraint clearance (min 0.35mm)))
    (rule "clk" (condition "A.NetName == 'CLK' && A.Type != 'Pad'") (constraint clearance (min 0.45mm)))""")
    r = load(path).rules
    assert r.clr("CLK") == 0.45 and r.clr_pad("CLK") == 0.35 and r.clr("OTHER") == 0.35
    assert r.audit["custom_rules"][0]["effective_mm"] == 0.35


@pytest.mark.parametrize("last, expected", [
    ('(rule "override" (constraint clearance (min 0.3mm)))', 0.3),
    ('(rule "off" (severity ignore) (constraint clearance (min 0.9mm)))', 0.2),
    ('(rule "stronger" (constraint clearance (min 0.7mm)))', 0.7),
])
def test_last_matching_constraint_including_ignore(tmp_path, last, expected):
    path = _pcb(tmp_path)
    path.with_suffix(".kicad_dru").write_text(
        '(version 1)\n(rule "first" (constraint clearance (min 0.6mm)) '
        '(constraint edge_clearance (min 0.85mm)))\n' + last)
    r = load(path).rules
    assert r.clearance == expected and r.edge == 0.85
    rows = r.audit["custom_rules"]
    assert rows[0]["overridden_by"] == 2 and rows[-1]["order"] == 2
    if expected == 0.2:
        assert rows[-1]["severity"] == "ignore" and rows[-1]["status"] == "ignored"


@pytest.mark.skipif(not drc_kicad.find_kicad_cli(), reason="KiCad CLI unavailable")
@pytest.mark.parametrize("first,last,ignore", [(1.5, 0.3, False), (0.3, 1.5, False), (1.5, 1.6, True)])
def test_search_matches_kicad_for_global_priority(tmp_path, first, last, ignore):
    # The inserted track passes 0.9 mm from B. Only an active 1.5 mm rule should fail.
    source = Path(__file__).parent / "fixtures/clearance/clearance.kicad_pcb"
    board = tmp_path / source.name
    board.write_text(source.read_text().rstrip()[:-1] +
                     '(segment (start 100 100) (end 120 100) (width 0.2) (layer "F.Cu") (net 1)))')
    board.with_suffix(".kicad_pro").write_text("{}")
    severity = "(severity ignore)" if ignore else ""
    board.with_suffix(".kicad_dru").write_text(
        f'(version 1)\n(rule "first" (constraint clearance (min {first}mm)))\n'
        f'(rule "last" {severity} (constraint clearance (min {last}mm)))')
    errors = drc_kicad.run_drc(board).errors
    failed = any(v["type"] == "clearance" for v in errors)
    assert failed == (last == 1.5) == (load(board).rules.clearance > 0.9)
