"""The DRC runs without the user's global library tables, and never gives a result without a new report."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from copperway.place import kicad
from copperway.verify import drc_kicad

GOOD = {"kicad_version": "10.0.6", "violations": [{"type": "clearance", "severity": "error", "items": []},
                                                 {"type": "lib_footprint_issues", "severity": "warning", "items": []}],
        "unconnected_items": []}
CRASH = -1073741819


@pytest.fixture
def cli(monkeypatch):
    """kicad-cli that answers in turn with (exit code, report or None). It records the settings folder of each call."""
    monkeypatch.setattr(drc_kicad, "_quiet", {"home": None, "off": False})
    monkeypatch.delenv("KICAD_CONFIG_HOME", raising=False)
    monkeypatch.delenv("COPPERWAY_REFILL_POURS", raising=False)

    def use(*answers):
        homes = []

        def run(cmd, env=None, timeout=None, **_):
            homes.append((env or {}).get("KICAD_CONFIG_HOME"))
            code, report = answers[min(len(homes), len(answers)) - 1]
            if "--save-board" in cmd:
                Path(cmd[-1]).write_text("(half" if code else "(saved)")
            if report is not None:
                Path(cmd[cmd.index("-o") + 1]).write_text(report if isinstance(report, str) else json.dumps(report))
            return subprocess.CompletedProcess(cmd, code, "", "")

        monkeypatch.setattr(drc_kicad.subprocess, "run", run)
        return homes
    return use


@pytest.fixture
def board(tmp_path):
    path = tmp_path / "b.kicad_pcb"
    path.write_text("(kicad_pcb)")
    return path


def test_the_drc_gets_empty_tables_and_gives_no_library_checks(cli, board):
    homes = cli((0, GOOD))
    result = drc_kicad.run_drc(board, "kicad-cli")
    assert result.by_type() == {"clearance": 1} and len(homes) == 1
    folder = Path(homes[0]) / "10.0"
    assert sorted(p.name for p in folder.iterdir()) == ["design-block-lib-table", "fp-lib-table", "sym-lib-table"]
    assert (folder / "fp-lib-table").read_text().startswith("(fp_lib_table")
    drc_kicad.run_drc(board, "kicad-cli")
    assert homes[0] == homes[1] and "KICAD_CONFIG_HOME" not in os.environ


def test_the_library_checks_need_the_users_settings(cli, board):
    homes = cli((0, GOOD))
    assert drc_kicad.run_drc(board, "kicad-cli", libraries=True).by_type() == {"clearance": 1, "lib_footprint_issues": 1}
    board.with_suffix(".kicad_pro").write_text(json.dumps(
        {"board": {"design_settings": {"rule_severities": {"lib_footprint_mismatch": "error"}}}}))
    assert len(drc_kicad.run_drc(board, "kicad-cli").violations) == 2
    assert homes == [None, None]


@pytest.mark.parametrize("bad", [(CRASH, None), (0, None), (0, "{"), (0, {"violations": []}), (3, GOOD)])
def test_a_crash_or_a_missing_report_gets_a_call_with_the_users_settings(cli, board, bad):
    homes = cli(bad, (0, GOOD))
    before = board.read_text()
    seen = []
    real = drc_kicad.subprocess.run

    def run(cmd, **kw):
        seen.append(board.read_text())
        return real(cmd, **kw)

    drc_kicad.subprocess.run = run  # (undone by the fixture's monkeypatch)
    result = drc_kicad.run_drc(board, "kicad-cli", save=True, refill=True)
    assert result.by_type() == {"clearance": 1, "lib_footprint_issues": 1} and seen == [before, before]
    assert homes[0] and homes[1] is None and board.read_text() == "(saved)"
    drc_kicad.run_drc(board, "kicad-cli")
    assert homes[2] is None  # not tried again in this process


@pytest.mark.parametrize("bad", [(CRASH, None), (0, None), (0, "{"), (0, {"unconnected_items": []})])
def test_no_report_is_never_a_clean_board(cli, board, bad):
    homes = cli(bad)
    with pytest.raises(RuntimeError, match="kicad-cli drc failed"):
        drc_kicad.run_drc(board, "kicad-cli", save=True, refill=True)
    assert len(homes) == 2 and board.read_text() == "(kicad_pcb)"


def test_wsl_hands_the_folder_to_a_windows_kicad(cli, board, monkeypatch):
    monkeypatch.setattr(drc_kicad, "is_wsl", lambda: True)
    monkeypatch.setenv("WSLENV", "FOO/u")
    assert drc_kicad.quiet_env("/mnt/c/KiCad/bin/kicad-cli.exe", board)["WSLENV"] == "FOO/u:KICAD_CONFIG_HOME/p"
    assert drc_kicad.quiet_env("/usr/bin/kicad-cli", board)["WSLENV"] == "FOO/u"


def test_the_hidden_options_of_the_user_are_kept(cli, board, monkeypatch, tmp_path):
    (tmp_path / "10.0").mkdir()
    (tmp_path / "10.0/kicad_advanced").write_text("ZoneFillThing=1")
    monkeypatch.setenv("KICAD_CONFIG_HOME", str(tmp_path))
    home = Path(drc_kicad.quiet_env("kicad-cli", board)["KICAD_CONFIG_HOME"])
    assert home != tmp_path and (home / "10.0/kicad_advanced").read_text() == "ZoneFillThing=1"


def test_the_second_try_of_the_placer_has_the_users_settings(cli, board, monkeypatch, tmp_path):
    homes = cli((CRASH, None), (0, GOOD))
    out = tmp_path / "r.json"
    env = drc_kicad.quiet_env("kicad-cli", board)
    assert kicad.run_cli(["kicad-cli", "-o", str(out), str(board)], "check", 30, env=env).returncode == 0
    assert homes == [env["KICAD_CONFIG_HOME"], None] and drc_kicad.quiet_env("kicad-cli", board) is None
