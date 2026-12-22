"""Friendly-front-end pieces: Windows path handling, the UI's input check."""
import sys
import pytest

from pcbroute import cli
from pcbroute.ui import check_input, to_wsl_path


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
    from pcbroute.ui import __main__ as ui
    from pcbroute.ui import doctor
    monkeypatch.setattr(doctor, "run", lambda: [{"name": "a", "level": "ok", "what": "w", "fix": ""},
                                                {"name": "b", "level": "warn", "what": "w", "fix": "f"}])
    d = ui.doctor()
    assert d["ready"] and d["rows"][1] == {"name": "b", "status": "warn", "detail": "w", "fix": "f"}
