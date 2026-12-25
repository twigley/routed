import json
import subprocess
from pathlib import Path

import pytest

from copperway.io import sexpr
from copperway.place import run
from copperway.verify import drc_kicad


@pytest.fixture
def placed(tmp_path):
    board = tmp_path / "OtterCastAudioV2.kicad_pcb"
    board.write_text('''(kicad_pcb
        (footprint "Terminal"
            (property "Reference" "J1")
            (pad "1" (uuid "905b154b-e92b-469d-b2e2-340d67daddb7")))
        (footprint "Resistor"
            (property "Reference" "R72")
            (pad "1" (uuid "e03fc627-e350-4f7f-a24f-2ccb847d3cef"))))''')
    return board


def _kicad(monkeypatch, report=None, exit_code=0, stderr=""):
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")

    def run_drc(cmd, **_):
        if report is not None:
            path = Path(cmd[cmd.index("-o") + 1])
            path.write_text(report if isinstance(report, str) else json.dumps(report), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, exit_code, stdout="", stderr=stderr)

    monkeypatch.setattr(run.subprocess, "run", run_drc)


def test_ottercast_short_includes_frame_j1_and_movable_r72(placed, monkeypatch):
    # Items from the capacity trial DRC. J1's pad UUID is retained from the fixed frame.
    j1 = "905b154b-e92b-469d-b2e2-340d67daddb7"
    r72 = "e03fc627-e350-4f7f-a24f-2ccb847d3cef"
    short = {"type": "shorting_items", "severity": "error",
             "description": "Items shorting two nets (nets GND and +3V3)",
             "items": [{"description": "PTH pad 1 [GND] of J1", "uuid": j1, "pos": {"x": 81.510249, "y": 84.902728}},
                       {"description": "Pad 1 [+3V3] of R72 on F.Cu", "uuid": r72, "pos": {"x": 81.73, "y": 85.7}}]}
    _kicad(monkeypatch, {"violations": [short, {"type": "hole_clearance", "severity": "error"},
                                      {"type": "silk_overlap", "severity": "warning"}],
                       "unconnected_items": [{"type": "unconnected_items", "severity": "error"}],
                       "schematic_parity": [{"type": "footprint_type_mismatch", "severity": "error"}]})
    frame = sexpr.parse(f'(kicad_pcb (footprint "Terminal" (property "Reference" "J1") (pad "1" (uuid "{j1}"))))')

    check = run._refill_and_check(placed, frame_root=frame)

    assert check["status"] == "failed"
    assert check["error_counts"] == {"shorting_items": 1, "hole_clearance": 1, "footprint_type_mismatch": 1}
    assert check["blocking_error_indices"] == [0]
    assert check["blocking_error_counts"] == {"shorting_items": 1}
    assert check["nonblocking_error_counts"] == {"hole_clearance": 1, "footprint_type_mismatch": 1}
    assert check["placement_issues"] == {"silk_overlap": 1}
    assert check["schematic_parity"] == {"footprint_type_mismatch": 1}
    assert check["unconnected"] == 1
    assert check["errors"][0] == {**short, "items": [
        {**short["items"][0], "reference": "J1", "placement_origin": "frame"},
        {**short["items"][1], "reference": "R72", "placement_origin": "movable"},
    ]}
    assert placed.is_file()
    assert placed.with_suffix(".drc.json").is_file()


def test_placement_gate_considers_type_and_mobility():
    fixed = {"placement_origin": "frame", "reference": "J8"}
    movable = {"placement_origin": "movable", "reference": "C27"}
    edge = {"placement_origin": "frame"}
    for kind in ("footprint_type_mismatch", "starved_thermal", "annular_width"):
        assert not run.placement_blocker({"type": kind, "items": [movable]})
    assert not run.placement_blocker({"type": "copper_edge_clearance", "items": [edge, fixed]})
    assert run.placement_blocker({"type": "copper_edge_clearance", "items": [edge, movable]})
    assert not run.placement_blocker({"type": "shorting_items", "items": [movable, movable]})
    assert not run.placement_blocker({"type": "shorting_items", "items": [fixed, edge]})
    assert run.placement_blocker({"type": "courtyards_overlap", "items": [fixed, movable]})


def test_expected_opens_and_ignored_check_are_visible(placed, monkeypatch):
    ignored = [{"key": "track_not_centered_on_via", "description": "Track endpoint not centered on via"}]
    _kicad(monkeypatch, {"violations": [], "unconnected_items": [{"type": "unconnected_items", "severity": "error"}],
                       "ignored_checks": ignored})
    check = run._refill_and_check(placed)
    assert check["status"] == "passed"
    assert check["unconnected"] == 1
    assert check["ignored_checks"] == ignored
    assert check["schematic_parity_skipped"] == "KiCad report omitted schematic parity"


@pytest.mark.parametrize(("report", "code", "stderr", "message"), [
    (None, 2, "failed to load board", "failed to load board"),
    ({"violations": [], "unconnected_items": []}, 2, "failed to save board", "failed to save board"),
    (None, 0, "", "no successful report produced"),
    ("{", 0, "", "Could not read KiCad DRC report"),
    ({"unconnected_items": []}, 0, "", "missing or invalid violations"),
    ({"violations": [], "unconnected_items": [], "included_severities": ["warning"]}, 0, "", "did not include error"),
])
def test_failed_check_cannot_use_stale_report(placed, monkeypatch, report, code, stderr, message):
    output = placed.with_suffix(".drc.json")
    output.write_text('{"violations": [], "unconnected_items": []}')
    _kicad(monkeypatch, report, code, stderr)
    check = run._refill_and_check(placed)
    assert check["status"] == "error"
    assert message in check["error"]
    assert placed.is_file()
    if report is None:
        assert not output.exists()


def test_missing_kicad_is_visible(placed, monkeypatch):
    report = placed.with_suffix(".drc.json")
    report.write_text('{"violations": [], "unconnected_items": []}')
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: None)
    check = run._refill_and_check(placed)
    assert check["status"] == "unavailable"
    assert "kicad-cli not found" in check["skipped"]
    assert not report.exists()


def test_project_and_fab_clearances_are_applied(tmp_path):
    project = tmp_path / "test.kicad_pro"
    project.write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_clearance": 0.1, "min_hole_clearance": 0.2,
                                               "min_hole_to_hole": 0.3, "min_copper_edge_clearance": 0.1}}},
        "net_settings": {"classes": [{"name": "Default", "clearance": 0.18}]},
    }))
    assert run._placement_clearances(project, "none", 2) == {
        "clearance": 0.18, "hole_clearance": 0.2, "hole_to_hole": 0.3, "edge_clearance": 0.1,
    }
    assert run._placement_clearances(project, "jlcpcb", 2) == {
        "clearance": 0.18, "hole_clearance": 0.28, "hole_to_hole": 0.45, "edge_clearance": 0.2,
    }


def test_a_hanging_check_restores_the_board_and_runs_again(placed, monkeypatch):
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    before, seen = placed.read_bytes(), []

    def hang(cmd, timeout=None, **_):
        seen.append(placed.read_bytes())
        placed.write_text("(kicad_pcb half")
        placed.with_suffix(".drc.json").write_text("{}")
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(run.subprocess, "run", hang)
    check = run._refill_and_check(placed)
    assert seen == [before, before] and placed.read_bytes() == before
    assert check["status"] == "error" and "did not finish the check of the placed board in 300 s" in check["error"]
    assert not placed.with_suffix(".drc.json").exists()


def test_a_hanging_upgrade_starts_again_from_the_frame(tmp_path, monkeypatch):
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    frame = tmp_path / "old.kicad_pcb"
    frame.write_text("(kicad_pcb (version 20221018))")
    seen = []

    def upgrade(cmd, timeout=None, **_):
        board = Path(cmd[-1])
        seen.append(board.read_text())
        board.write_text("(kicad_pcb half" if len(seen) == 1 else "(kicad_pcb (version 20260206))")
        if len(seen) == 1:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(run.subprocess, "run", upgrade)
    assert run.upgrade_frame(frame, tmp_path).read_text() == "(kicad_pcb (version 20260206))"
    assert seen == [frame.read_text()] * 2
