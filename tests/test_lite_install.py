"""The install needs no routing engine: the checks, the verify command and the web page doctor run without it,
and nothing on the GPU path loads removed code. Runs without a GPU."""
import subprocess
import sys

from pathlib import Path

import pytest

from copperway import cli


def _board(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    b.write_text("(kicad_pcb (version 20241229))\n")
    return str(b)


def test_check_env_has_no_engine_rows():
    from copperway import check_env
    assert not [k for k in check_env.CHECKS if "engine" in k]


def test_check_env_askiff_failure_is_a_warning_only(monkeypatch):
    from copperway import check_env
    monkeypatch.setitem(check_env.CHECKS, "askiff_roundtrip", lambda: {"ok": False})
    monkeypatch.setitem(check_env.CHECKS, "platform", lambda: {"ok": True})
    monkeypatch.setitem(check_env.CHECKS, "kicad_cli_drc", lambda: {"ok": True})
    res = check_env.run_all(["platform", "askiff_roundtrip", "kicad_cli_drc"])
    assert res["ok"] and res["checks"]["askiff_roundtrip"]["optional"]


def test_doctor_has_no_engine_row():
    from copperway.ui import doctor
    assert not [name for name, _ in doctor.CHECKS if "engine" in name.lower()]


@pytest.mark.parametrize("name", ["b.kicad_pcb", "s.kicad_sch"])
def test_auto_rules_file_error_stops_before_work(tmp_path, capsys, name):
    """A wrong entry stops the run with its name, before placement."""
    path = _board(tmp_path) if name.endswith("pcb") else str(tmp_path / name)  # a schematic is never read here
    Path(path).touch()
    (tmp_path / "rules.yaml").write_text("via_necks: [{net: A}]\n")
    assert cli.main(["auto", path, "-c", str(tmp_path / "rules.yaml"), "-o", str(tmp_path / "o")]) == 1
    assert "via_necks[0].min_mm" in capsys.readouterr().err


def test_removed_commands_and_options_are_gone(capsys):
    for argv in (["route", "x"], ["bench", "--split", "D2-A"], ["constraints", "x"], ["auto", "x", "--router", "portfolio"]):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        assert e.value.code == 2
    capsys.readouterr()


def test_verify_without_kicad_cli_says_so(tmp_path, capsys, monkeypatch):
    from copperway.verify import drc_kicad
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda *a, **k: None)
    assert cli.main(["verify", _board(tmp_path)]) == 1
    assert "kicad-cli" in capsys.readouterr().err


def test_the_command_line_loads_no_removed_module():
    code = ("import sys, copperway.cli, copperway.place.run, copperway.router.route, copperway.verify.practice, "
            "copperway.ui.doctor, copperway.ui.__main__; "
            "print([m for m in sys.modules if m.split('.')[1:2] and m.split('.')[1] in "
            "('executor', 'planner', 'revise', 'select', 'grid', 'agent', 'portfolio', 'auto')])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
