"""Exercise verify's exit codes, JSON and the corresponding auto check coverage."""
import json

import pytest

from pcbroute import cli
from pcbroute.verify import drc_kicad, practice


@pytest.fixture
def verify(tmp_path, monkeypatch, capsys):
    board = tmp_path / "demo.kicad_pcb"
    board.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) '
                     '(via (at 5 5) (size 0.18) (drill 0.1) (layers "F.Cu" "B.Cu") (net "GND")))')
    monkeypatch.setattr("pcbroute.executor.engine_client.engine_installed", lambda: False)
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    monkeypatch.setattr(drc_kicad, "run_drc", lambda b, **kw: drc_kicad.parse_drc_json(
        {"violations": [], "unconnected_items": []}))

    def run(*args):
        rc = cli.main(["verify", str(board), *args])
        output = capsys.readouterr()
        rep = json.loads(output.out)
        assert rep["ok"] == (rc == 0)
        return rc, rep, output.err
    return run


@pytest.mark.parametrize("strict,expected", [(False, 0), (True, 2)])
def test_mandatory_fab_findings(verify, strict, expected):
    rc, rep, _ = verify(*(["--strict"] if strict else []))
    assert rc == expected and rep["strict"] is strict
    assert rep["checks"] == {"kicad_cli": "passed", "engine": "unavailable", "fab": "failed"}
    assert rep["practice"]["counts"]["must"] == 3


@pytest.mark.parametrize("profile,practice_result,expected,status", [
    ("none", {"fab": "none", "must": []}, 2, "disabled"),
    ("jlcpcb", {"fab": "jlcpcb", "must": [], "cost": [{}], "should": [{}]}, 0, "passed"),
    ("jlcpcb", {"fab": "jlcpcb"}, 1, "unavailable"),
    ("jlcpcb", {"must": []}, 1, "unavailable"),
    ("jlcpcb", {"fab": "pcbway", "must": []}, 1, "unavailable"),
])
def test_strict_fab_evidence(verify, monkeypatch, profile, practice_result, expected, status):
    monkeypatch.setattr(practice, "check", lambda b, fab: practice_result)
    rc, rep, _ = verify("--strict", "--fab", profile)
    assert rc == expected and rep["checks"]["fab"] == status


@pytest.mark.parametrize("component,method,status", [
    (practice, "check", "fab"), (drc_kicad, "run_drc", "kicad_cli"),
])
def test_missing_evidence_keeps_json(verify, monkeypatch, component, method, status):
    def fail(*args, **kwargs):
        raise RuntimeError("check failed to run")

    monkeypatch.setattr(component, method, fail)
    rc, rep, err = verify("--strict")
    assert rc == 1 and rep["checks"][status] == "unavailable"
    assert "check failed to run" in err


@pytest.mark.parametrize("issues,expected", [
    ([{"severity": "error", "type": "missing_footprint"}], 2),
    ([{"severity": "warning", "type": "footprint_symbol_mismatch"}], 0),
    (None, 1),
])
def test_refilled_parity_snapshot(verify, tmp_path, monkeypatch, issues, expected):
    sch = tmp_path / "original.kicad_sch"
    sch.write_text('(kicad_sch (sheet (property "Sheetfile" "sub.kicad_sch")))')
    (tmp_path / "sub.kicad_sch").write_text("(kicad_sch)")
    src = tmp_path / "demo.kicad_pcb"
    src.with_suffix(".kicad_dru").write_text("(version 1)")
    original = src.read_bytes()

    def drc(board, **kw):
        assert board != src and board.stem == "original"
        assert kw == {"refill": True, "save": True, "parity": True}
        assert (board.parent / "sub.kicad_sch").is_file()
        assert board.with_suffix(".kicad_dru").read_text() == "(version 1)"
        board.write_text("refilled")
        return drc_kicad.parse_drc_json({"violations": [], "unconnected_items": [], "schematic_parity": issues})

    def check(board, fab):
        assert board.read_text() == "refilled" or issues is None
        return {"fab": fab, "must": []}

    monkeypatch.setattr(drc_kicad, "run_drc", drc)
    monkeypatch.setattr(practice, "check", check)
    rc, rep, _ = verify("--strict", "--schematic", str(sch))
    assert rc == expected and src.read_bytes() == original
    assert rep["parity"]["status"] == {0: "passed", 1: "unavailable", 2: "failed"}[expected]


def test_engine_error_keeps_other_checks(verify, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("engine crashed")

    monkeypatch.setattr("pcbroute.executor.engine_client.engine_installed", lambda: True)
    monkeypatch.setattr("pcbroute.executor.worker.evaluate_file", fail)
    rc, rep, err = verify("--strict")
    assert rc == 1 and "engine crashed" in err
    assert rep["checks"] == {"engine": "unavailable", "kicad_cli": "passed", "fab": "failed"}


def test_critical_nets_are_advisory(verify, monkeypatch, tmp_path):
    monkeypatch.setattr(practice, "check", lambda b, fab: {"fab": fab, "must": []})
    path = tmp_path / "nets.json"
    path.write_text(json.dumps({"CLK": {"reference": "GND"}}))
    rc, rep, _ = verify("--strict", "--critical-nets", str(path))
    assert rc == 0 and rep["critical_nets"]["nets"]["CLK"]["status"] == "unknown"


@pytest.mark.parametrize("raw,expected,status", [
    ({"violations": [{"type": "clearance", "severity": "error"}], "unconnected_items": []}, 2, "failed"),
    ({"violations": [], "unconnected_items": [{}]}, 2, "failed"),
    ({}, 1, "unavailable"),
])
def test_strict_whole_board(verify, monkeypatch, raw, expected, status):
    monkeypatch.setattr(drc_kicad, "run_drc", lambda b, **kw: drc_kicad.parse_drc_json(raw))
    monkeypatch.setattr(practice, "check", lambda b, fab: {"fab": fab, "must": []})
    rc, rep, _ = verify("--strict")
    assert rc == expected and rep["checks"]["kicad_cli"] == status


@pytest.mark.parametrize("have_cli,engine_clean,expected", [(False, True, 1), (True, False, 2), (True, True, 0)])
def test_engine_cannot_replace_or_contradict_kicad(verify, monkeypatch, have_cli, engine_clean, expected):
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli" if have_cli else None)
    monkeypatch.setattr(practice, "check", lambda b, fab: {"fab": fab, "must": []})
    monkeypatch.setattr("pcbroute.executor.engine_client.engine_installed", lambda: True)
    monkeypatch.setattr("pcbroute.executor.worker.evaluate_file", lambda b, python: {
        "clean_pass": engine_clean, "unrouted": 0, "drv": int(not engine_clean), "drv_by_type": {},
        "vias": 1, "wirelength_mm": 0})
    rc, rep, err = verify("--strict")
    assert rc == expected
    assert rep["checks"]["engine"] == ("passed" if engine_clean else "failed")
    assert ("disagreement" in rep) == (have_cli and not engine_clean)
    if not have_cli:
        assert "KiCad" in err and rep["checks"]["kicad_cli"] == "unavailable"
        assert verify()[0] == 0  # legacy engine-only verification


@pytest.mark.parametrize("fields,status", [
    ({"fab": {"profile": "pcbway", "violations": []}}, "passed"),
    ({"practice": {"fab": "jlcpcb", "must": []}}, "passed"),
    ({"practice": {"fab": "none", "must": []}}, "disabled"),
    ({}, "unavailable"),
])
def test_report_exposes_check_coverage(tmp_path, capsys, fields, status):
    rep = {"unrouted": 0, "drv": 0, "kicad_cli": {"errors": 0, "unconnected": 0},
           "skipped_rules": ["custom clearance ignored"], **fields}
    (tmp_path / "report.json").write_text(json.dumps(rep))
    assert cli.main(["report", str(tmp_path)]) == 0
    stdout = capsys.readouterr().out
    assert f"kicad-cli passed, fab {status}" in stdout and "custom clearance ignored" in stdout
