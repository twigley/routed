import json

import pytest

from pcbroute.router.board import load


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
    assert clock["effective_mm"] == {"CLK": 0.45}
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


def test_global_clearance_preserves_stronger_track_rule(tmp_path):
    path = _pcb(tmp_path)
    path.with_suffix(".kicad_dru").write_text("""(version 1)
    (rule "clk" (condition "A.NetName == 'CLK' && A.Type != 'Pad'") (constraint clearance (min 0.45mm)))
    (rule "all" (constraint clearance (min 0.35mm)))
    (rule "relax" (constraint clearance (min 0.1mm)))""")
    r = load(path).rules
    assert r.clr("CLK") == 0.45 and r.clr_pad("CLK") == 0.35 and r.clr("OTHER") == 0.35
    assert r.audit["custom_rules"][1]["effective_mm"] == 0.35
    assert r.audit["custom_rules"][2]["status"] == "ignored"
