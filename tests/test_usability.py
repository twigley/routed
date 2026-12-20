"""Friendly-front-end pieces: the schematic hint in `route`, Windows path handling, the UI's input check."""
import sys
import pytest

from pcbroute import cli
from pcbroute.ui import check_input, to_wsl_path


def test_route_on_schematic_points_to_auto(tmp_path, capsys):
    assert cli.main(["route", str(tmp_path / "d.kicad_sch"), "-o", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert "schematic" in err and "pcbroute auto" in err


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


def test_auto_defaults_to_the_gpu_router_and_falls_back_only_when_it_must(tmp_path, capsys):
    from types import SimpleNamespace
    sch = SimpleNamespace(board="x.kicad_sch", router=None, constraints=None, guides=None, rip_existing=False)
    cli._pick_router(sch)
    assert sch.router == "gpu"
    sch = SimpleNamespace(board="x.kicad_sch", router=None, constraints="rules.yaml", guides=None, rip_existing=False)
    cli._pick_router(sch)
    assert sch.router == "portfolio" and "-c/--constraints" in capsys.readouterr().err
    bare, routed = tmp_path / "a.kicad_pcb", tmp_path / "b.kicad_pcb"
    bare.write_text("(kicad_pcb (version 20241229))")
    routed.write_text('(kicad_pcb (version 20241229) (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net 1)))')
    for board, rip, want in ((bare, False, "gpu"), (routed, False, "portfolio"), (routed, True, "gpu")):
        a = SimpleNamespace(board=str(board), router=None, constraints=None, guides=None, rip_existing=rip)
        cli._pick_router(a)
        assert a.router == want
    a = SimpleNamespace(board=str(routed), router="gpu", constraints=None, guides=None, rip_existing=False)
    cli._pick_router(a)
    assert a.router == "gpu"  # an explicit choice is never overridden (the GPU router then refuses, loudly)


def test_frame_with_tracks_gets_a_warning(tmp_path):
    bare, routed = tmp_path / "a.kicad_pcb", tmp_path / "b.kicad_pcb"
    bare.write_text("(kicad_pcb (version 20241229))")
    routed.write_text('(kicad_pcb (version 20241229) (segment (start 0 0) (end 1 1) (width 0.2) (layer "F.Cu") (net 1))'
                      ' (via (at 2 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1)))')
    assert cli._frame_copper_warning(bare) is None
    w = cli._frame_copper_warning(routed)
    assert "1 track segment(s) and 1 via(s)" in w and "removes all existing" in w


def test_doctor_cpu_rows_hint_numba_only_when_missing(monkeypatch):
    import types
    from pcbroute.ui import doctor
    fake = types.SimpleNamespace(__version__="2.15.0", cuda=types.SimpleNamespace(is_available=lambda: False),
                                 xpu=types.SimpleNamespace(is_available=lambda: False))
    monkeypatch.setitem(__import__("sys").modules, "torch", fake)
    real = doctor.importlib.util.find_spec
    for have, level_mac in ((False, doctor.WARN), (True, doctor.OK)):
        monkeypatch.setattr(doctor.importlib.util, "find_spec", lambda n, r=real, h=have: object() if n == "numba" and h else (None if n == "numba" else r(n)))
        monkeypatch.setattr(doctor, "is_macos", lambda: True)
        level, what, fix = doctor._torch()
        assert level == level_mac and ("numba scans" in what) == have
        assert ("pip install numba" in fix) == (not have)
        monkeypatch.setattr(doctor, "is_macos", lambda: False)
        monkeypatch.setattr(doctor, "is_windows", lambda: False)
        level, what, fix = doctor._torch()
        assert ("pip install numba" in fix) == (not have)
