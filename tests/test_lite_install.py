"""Lite install: everything the KiCad 9 routing engine is needed for says so in plain words when it is missing.
Runs without the engine and without a GPU (the engine location is pointed at an empty folder)."""
import pytest

from pcbroute import cli
from pcbroute.executor import engine_client

INSTALL = "bash scripts/setup_env.sh --with-engine"


@pytest.fixture(autouse=True)
def _linux_host(monkeypatch):
    """These tests check the Linux and WSL2 install line. On a Windows host the product gives a different, correct
    text ("not possible on native Windows"; see test_native_windows.py), so the tests act as Linux."""
    monkeypatch.setenv("PCBROUTE_FAKE_WINDOWS", "0")
    # engine_client picks its text with sys.platform when it loads; check_env keeps its own copy of the name
    monkeypatch.setattr(engine_client, "ENGINE_INSTALL", INSTALL)
    from pcbroute import check_env
    monkeypatch.setattr(check_env, "ENGINE_INSTALL", INSTALL)


@pytest.fixture()
def no_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("PCBROUTE_ENGINE_DIR", str(tmp_path / "no-engine"))
    assert not engine_client.engine_installed()


def _board(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    b.write_text("(kicad_pcb (version 20241229))\n")
    return str(b)


def test_require_engine_message(no_engine):
    with pytest.raises(engine_client.EngineMissing) as e:
        engine_client.require_engine("This step")
    msg = str(e.value)
    assert "not installed" in msg and INSTALL in msg and "GPU router still works" in msg


def test_engine_client_refuses_early(no_engine):
    with pytest.raises(engine_client.EngineMissing):
        engine_client.EngineClient()


def test_check_env_engine_checks_are_optional(no_engine):
    from pcbroute import check_env
    res = check_env.run_all(["engine_route", "engine_kicad10_load"])
    assert res["ok"]
    for r in res["checks"].values():
        assert r["skipped"] and "only needed for --router portfolio" in r["note"] and INSTALL in r["note"]


def test_check_env_cli_prints_skip(no_engine, capsys):
    assert cli.main(["check-env", "--only", "engine_route"]) == 0
    out = capsys.readouterr().out
    assert "[SKIP] engine_route: engine not installed (only needed for --router portfolio): " + INSTALL in out
    assert "overall: OK" in out


def test_doctor_engine_row_is_optional(no_engine):
    from pcbroute.ui import doctor
    level, what, fix = doctor._engine()
    assert level == doctor.OK and "optional" in what and INSTALL in fix


def test_auto_portfolio_stops_at_once(no_engine, tmp_path, capsys):
    assert cli.main(["auto", _board(tmp_path), "--router", "portfolio", "-o", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert INSTALL in err and "Traceback" not in err and not (tmp_path / "o").exists()


@pytest.mark.parametrize("name", ["b.kicad_pcb", "s.kicad_sch"])
def test_auto_rules_file_never_needs_the_engine(no_engine, tmp_path, capsys, name):
    """A rules file goes to the GPU router. A wrong entry stops the run with its name, before placement, and asks for
    no engine."""
    path = _board(tmp_path) if name.endswith("pcb") else str(tmp_path / name)  # a schematic is never read here
    (tmp_path / "rules.yaml").write_text("via_necks: [{net: A}]\n")
    assert cli.main(["auto", path, "-c", str(tmp_path / "rules.yaml"), "-o", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert "via_necks[0].min_mm" in err and INSTALL not in err and "older (KiCad engine)" not in err


@pytest.mark.parametrize("argv", [["route", "{b}"], ["bench", "--split", "D2-A"]])
def test_engine_commands_stop_with_the_install_line(no_engine, tmp_path, capsys, argv):
    argv = [a.format(b=_board(tmp_path), t=tmp_path) for a in argv]
    assert cli.main(argv) == 1
    assert INSTALL in capsys.readouterr().err


def test_verify_without_engine_and_kicad_cli_says_so(no_engine, tmp_path, capsys, monkeypatch):
    from pcbroute.verify import drc_kicad
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda *a, **k: None)
    assert cli.main(["verify", _board(tmp_path)]) == 1
    assert INSTALL in capsys.readouterr().err


def test_gpu_path_never_loads_the_engine_client(no_engine):
    import subprocess
    import sys
    code = ("import sys, pcbroute.place.run, pcbroute.router.route, pcbroute.verify.practice, "
            "pcbroute.constraints.prepare, pcbroute.ui.doctor; "
            "print([m for m in sys.modules if m.startswith('pcbroute.executor')])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_revise_of_a_portfolio_run_stops_with_the_install_line(no_engine, tmp_path, capsys):
    """`revise` of a GPU run needs no engine (tests/test_gpu_rounds.py); of a portfolio run it does."""
    (tmp_path / "report.json").write_text('{"router": "portfolio", "work_board": "w.kicad_pcb"}')
    assert cli.main(["revise", str(tmp_path), "--guides", "g.yaml"]) == 1
    assert INSTALL in capsys.readouterr().err
