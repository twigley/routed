import json
from types import SimpleNamespace

import pytest

from pcbroute.place import pin_access, run


def _board(tmp_path, shape="rect", keepout=""):
    dst = tmp_path / "access.kicad_pcb"
    dst.write_text(f'''(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
      (footprint "IC" (layer "F.Cu") (at 2 2) (property "Reference" "U1")
        (pad "1" smd {shape} (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net "SIG") (uuid "a")))
      (footprint "TP" (layer "F.Cu") (at 5 5) (property "Reference" "TP1")
        (pad "1" thru_hole circle (at 0 0) (size 1 1) (drill 0.5) (layers "*.Cu") (net "SIG") (uuid "b")))
      {keepout})''')
    return dst


def test_blocked_pin_and_unconnected_evidence(tmp_path, monkeypatch):
    keepout = '''(zone (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed))
                (polygon (pts (xy 1 1) (xy 3 1) (xy 3 3) (xy 1 3))))'''
    path = _board(tmp_path, keepout=keepout)
    before = path.read_bytes()
    report = pin_access.diagnose(path, "jlcpcb")
    assert report["counts"] == {"access": 1, "blocked": 1, "unknown": 0}
    assert report["pins"][0]["status"] == "blocked"
    assert report["pins"][1]["track_exit_layers"] == ["F.Cu", "B.Cu"]
    monkeypatch.setattr("pcbroute.verify.drc_kicad.run_drc", lambda p: SimpleNamespace(
        kicad_version="test", unconnected=[{"items": [{"uuid": "a"}, {"uuid": "track"}]}]))
    result = pin_access.compare(report, path)
    assert result["matched_pads"] == 2
    assert result["unconnected_by_status"] == {"blocked": 1}
    assert path.read_bytes() == before


def test_opposite_side_via_keepout(tmp_path):
    path = _board(tmp_path)
    assert pin_access.diagnose(path)["pins"][0]["via_access_layers"] == ["F.Cu"]
    path = _board(tmp_path, keepout='''(zone (layer "B.Cu") (keepout (vias not_allowed))
                 (polygon (pts (xy 0 0) (xy 4 0) (xy 4 4) (xy 0 4))))''')
    pin = pin_access.diagnose(path)["pins"][0]
    assert pin["track_exit_layers"] == ["F.Cu"] and not pin["via_access_layers"]


def test_unmodelled_shape_is_unknown(tmp_path):
    pin = pin_access.diagnose(_board(tmp_path, shape="trapezoid"))["pins"][0]
    assert pin["status"] == "unknown" and pin["reason"] == "unsupported_shape"


def test_exact_escapes_are_accessible_on_zero_slack_qfn(tmp_path):
    # Same 0.4 mm pitch geometry as the router's staggered escape regression.
    pins = "".join(f'(pad "{i}" smd rect (at {(i-3)*0.4:.1f} 0) (size 0.2 0.875) '
                   f'(layers "F.Cu") (net "N{i}"))' for i in range(7))
    far = "".join(f'(footprint "R" (layer "F.Cu") (at {10+(i-3)*1.5} 3) '
                  f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net "N{i}")))' for i in range(7))
    path = tmp_path / "qfn.kicad_pcb"
    path.write_text(f'''(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
                        (footprint "QFN" (layer "F.Cu") (at 10 10) (property "Reference" "U1")
                        {pins} (pad "8" smd rect (at 0 2) (size 3 2) (layers "F.Cu")))
                        {far} (gr_rect (start 0 0) (end 20 15) (layer "Edge.Cuts")))''')
    path.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_track_width": 0.2}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25}]}}))
    report = pin_access.diagnose(path)
    assert report["counts"]["access"] == 14
    assert sum(p.get("exact_escape", False) for p in report["pins"]) >= 5


def test_placement_rejects_stale_or_conflicting_dru(tmp_path):
    sch = tmp_path / "test.kicad_sch"
    frame = tmp_path / "frame.kicad_pcb"
    out = tmp_path / "placed"
    out.mkdir()
    stale = out / "test.kicad_dru"
    stale.write_text("other")
    with pytest.raises(SystemExit, match="conflicts"):
        run._placement_rules(sch, None, out)
    dru = sch.with_suffix(".kicad_dru")
    dru.write_text("valid")
    with pytest.raises(SystemExit, match="conflicting"):
        run._placement_rules(sch, None, out)
    assert stale.read_text() == "other"
    stale.write_text("valid")
    frame.with_suffix(".kicad_dru").write_text("different")
    with pytest.raises(SystemExit, match="frame rules"):
        run._placement_rules(sch, frame, out)
    assert run._placement_rules(sch, None, out) == dru
    with pytest.raises(SystemExit, match="overwrite"):
        run._placement_rules(sch, None, tmp_path)


def test_check_only_affected_net_conditions(tmp_path):
    dru = tmp_path / "test.kicad_dru"
    dru.write_text("""# A.NetName == 'VCC'
                   (rule "gap" (condition "A.NetName == 'V*' || B.Net == 'OLD'"))""")
    assert run._renamed_rule_nets(dru, {"OLD": "NEW", "VCC": "VDD", "SIG": "SIG2", "VBUS": "USB"}) == ["OLD", "VBUS"]


def test_placement_embeds_opt_in_diagnostic_with_schematic_rules(tmp_path, monkeypatch):
    sch = tmp_path / "test.kicad_sch"
    dru = sch.with_suffix(".kicad_dru")
    dru.write_text("""(version 1)
                     (rule "gap" (condition "A.NetName == 'SIG'") (constraint clearance (min 0.35mm)))""")
    out = tmp_path / "placed"
    sample = _board(tmp_path)
    monkeypatch.setattr(run.netlist, "from_schematic", lambda *_: run.netlist.Netlist({}, {}))
    monkeypatch.setattr(run.footprints, "lib_dirs", lambda *_: {})
    monkeypatch.setattr(run.placer, "place", lambda *args, **kwargs: dict(
        outline=(0, 0, 6, 6), hpwl_mm=0, refs_hidden=[], congestion_peak=0, assembly_gap_mm=0,
        escape_room={}, dropped_to_fit=[], failed=[]))
    monkeypatch.setattr(run.board, "write", lambda dst, *args, **kwargs: dst.write_bytes(sample.read_bytes()))
    monkeypatch.setattr(run, "_refill_and_check", lambda p: {})
    monkeypatch.delenv("PCBROUTE_PIN_ACCESS", raising=False)
    assert "pin_access" not in run.place_schematic(sch, out, agent=False)
    assert (out / dru.name).read_bytes() == dru.read_bytes()
    monkeypatch.setenv("PCBROUTE_PIN_ACCESS", "1")
    diag = run.place_schematic(sch, out, agent=False)["pin_access"]
    assert diag["status"] == "complete"
    assert diag["pins"][0]["clearance_mm"] == 0.35
