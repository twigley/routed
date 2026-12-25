"""Friendly-front-end pieces: Windows path handling, the UI's input check."""
import sys
import pytest

from copperway import cli
from copperway.ui import check_input, to_wsl_path


@pytest.mark.parametrize("given, want", [
    ('"C:\\Users\\me\\My Boards\\a.kicad_pcb"', "/mnt/c/Users/me/My Boards/a.kicad_pcb"),
    ("d:/x/y.kicad_sch", "/mnt/d/x/y.kicad_sch"),
    ("\\\\wsl.localhost\\Ubuntu-24.04\\home\\me\\a.kicad_pcb", "/home/me/a.kicad_pcb"),
    pytest.param("/home/me/a.kicad_pcb", "/home/me/a.kicad_pcb", marks=pytest.mark.skipif(
        sys.platform == "win32", reason="pathlib turns POSIX paths into backslash paths on a Windows host")),
])
def test_windows_paths(wsl, given, want):
    assert to_wsl_path(given) == want


def test_check_input(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.kicad_pcb").write_text("x")
    assert "cannot find" in check_input(str(tmp_path / "nope.kicad_pcb"))
    assert ".kicad_pcb" in check_input(str(tmp_path / "a.txt"))
    assert check_input(str(tmp_path / "b.kicad_pcb")) is None


def test_ui_doctor_shape(monkeypatch):
    from copperway.ui import __main__ as ui
    from copperway.ui import doctor
    monkeypatch.setattr(doctor, "run", lambda: [{"name": "a", "level": "ok", "what": "w", "fix": ""},
                                                {"name": "b", "level": "warn", "what": "w", "fix": "f"}])
    d = ui.doctor()
    assert d["ready"] and d["rows"][1] == {"name": "b", "status": "warn", "detail": "w", "fix": "f"}


# A message must say what happened and what to do next (no traceback for a wrong input).
def test_auto_names_a_missing_file(tmp_path, capsys):
    from copperway import cli
    code = cli.main(["auto", str(tmp_path / "nope.kicad_pcb"), "-o", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert code == 1 and "I cannot find" in err and "Traceback" not in err


def test_auto_names_a_project_file_and_a_folder(tmp_path, capsys):
    from copperway import cli
    pro = tmp_path / "b.kicad_pro"
    pro.write_text("{}")
    assert cli.main(["auto", str(pro), "-o", str(tmp_path / "o1")]) == 1
    assert ".kicad_pcb" in capsys.readouterr().err
    assert cli.main(["auto", str(tmp_path), "-o", str(tmp_path / "o2")]) == 1
    assert "is a folder" in capsys.readouterr().err


def test_doctor_says_when_kicad_cli_does_not_start(monkeypatch):
    from copperway.ui import doctor
    from copperway.verify import drc_kicad
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "C:\\nope\\kicad-cli.exe")
    status, msg, fix = doctor._kicad_cli()
    assert status == doctor.FAIL and "does not start" in msg and "COPPERWAY_KICAD_CLI" in fix
