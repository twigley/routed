"""Board import with kicad-cli: mocked subprocess tests, plus one real run when kicad-cli is present."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from copperway import cli
from copperway.io import foreign
from copperway.verify import drc_kicad

SAMPLE = Path(__file__).parent / "samples" / "mini_geda.pcb"  # written for this repo, no outside licence

BOARD = """(kicad_pcb (version 20260206)
\t(net 0 "")
\t(net 1 "N1")
\t(gr_line (start 0 0) (end 10 0) (layer "Edge.Cuts") (width 0.1))
\t(segment (start 0 0) (end 5 0) (width 0.127) (layer "F.Cu") (net "N1"))
)
"""


class FakeKiCad:
    """Stands in for subprocess.run: the import writes a board (and optional rule files) and a JSON report."""

    def __init__(self, board=BOARD, report=None, rc=0, help_ok=True, extra=()):
        self.board, self.report, self.rc, self.help_ok, self.extra = board, report or {}, rc, help_ok, extra
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[1:4] == ["pcb", "import", "--help"]:
            return subprocess.CompletedProcess(cmd, 0 if self.help_ok else 1, "Usage: pcb import" if self.help_ok else "", "")
        if cmd[1:3] == ["pcb", "import"]:
            dest = Path(cmd[cmd.index("-o") + 1])
            if self.rc == 0:
                dest.write_text(self.board, encoding="utf-8")
                for sfx, text in self.extra:
                    dest.with_suffix(sfx).write_text(text, encoding="utf-8")
            Path(cmd[cmd.index("--report-file") + 1]).write_text(json.dumps(self.report), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, self.rc, "", "boom" if self.rc else "")
        return subprocess.CompletedProcess(cmd, 0, "10.0.6", "")  # --version


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "src" / "demo.PcbDoc"
    p.parent.mkdir()
    p.write_text("x")
    return p


def run(monkeypatch, fake, src, out):
    monkeypatch.setattr(subprocess, "run", fake)
    return foreign.import_board(src, out, cli="kicad-cli")


def test_suffixes():
    assert foreign.is_foreign_board("a.PcbDoc") and foreign.is_foreign_board("b.brd") and foreign.is_foreign_board("c.pcb")
    assert not foreign.is_foreign_board("d.kicad_pcb") and not foreign.is_foreign_board("e.kicad_sch")


def test_import_without_rules_warns_and_names_defaults(monkeypatch, src, tmp_path):
    res = run(monkeypatch, FakeKiCad(), src, tmp_path / "out")
    assert res.board == tmp_path / "out" / "demo.kicad_pcb" and res.board.exists()
    text = "\n".join(res.warnings)
    assert "no design rules" in text and "defaults" in text and "0.2 mm" in text
    assert "0.127 mm" in text  # tracks thinner than the default clearance
    assert "no outline" not in text and "no nets" not in text
    assert not (tmp_path / "src" / "demo.kicad_pcb").exists()  # KiCad wrote into the temporary copy only
    assert json.loads((tmp_path / "out" / "import_report.json").read_text())["warnings"]


def test_missing_outline_and_nets(monkeypatch, src, tmp_path):
    res = run(monkeypatch, FakeKiCad(board="(kicad_pcb (net 0 \"\"))"), src, tmp_path / "o")
    text = "\n".join(res.warnings)
    assert "no nets" in text and "no outline" in text


def test_undefined_layer_and_kicad_warnings(monkeypatch, src, tmp_path):
    board = BOARD.replace("F.Cu", "UNDEFINED")
    res = run(monkeypatch, FakeKiCad(board=board, report={"warnings": ["inner plane skipped"]}), src, tmp_path / "o")
    text = "\n".join(res.warnings)
    assert "undefined layer" in text and "KiCad: inner plane skipped" in text


def test_rule_files_are_carried(monkeypatch, src, tmp_path):
    pro = json.dumps({"net_settings": {"classes": [{"name": "Default"}]}, "board": {"design_settings": {"rules": {}}}})
    res = run(monkeypatch, FakeKiCad(extra=[(".kicad_pro", pro), (".kicad_dru", "(version 1)")]), src, tmp_path / "o")
    assert res.board.with_suffix(".kicad_pro").exists() and res.board.with_suffix(".kicad_dru").exists()
    text = "\n".join(res.warnings)
    assert "no design rules" not in text
    assert "only the Default net class" in text and "no board minimums" in text and ".kicad_dru" in text


def test_old_kicad_cli(monkeypatch, src, tmp_path):
    with pytest.raises(foreign.BoardImportError, match="no `pcb import` command"):
        run(monkeypatch, FakeKiCad(help_ok=False), src, tmp_path / "o")


def test_no_kicad_cli(monkeypatch, src, tmp_path):
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: None)
    with pytest.raises(foreign.BoardImportError, match="kicad-cli was not found"):
        foreign.import_board(src, tmp_path / "o")


def test_failed_import_gives_message(monkeypatch, src, tmp_path):
    with pytest.raises(foreign.BoardImportError, match="could not import demo.PcbDoc: bad function call"):
        run(monkeypatch, FakeKiCad(rc=1, report={"errors": ["bad function call"]}), src, tmp_path / "o")


def test_zip_hint(monkeypatch, tmp_path):
    z = tmp_path / "proj.zip"
    z.write_text("x")
    with pytest.raises(foreign.BoardImportError, match="several boards"):
        run(monkeypatch, FakeKiCad(rc=1), z, tmp_path / "o")


def test_cli_import_command(monkeypatch, src, tmp_path, capsys):
    monkeypatch.setattr(subprocess, "run", FakeKiCad())
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    assert cli.main(["import", str(src), "-o", str(tmp_path / "o"), "--json"]) == 0
    cap = capsys.readouterr()
    assert "no design rules" in cap.err and (tmp_path / "o" / "import" / "demo.kicad_pcb").exists()


def test_cli_import_error_exit(monkeypatch, src, tmp_path, capsys):
    monkeypatch.setattr(subprocess, "run", FakeKiCad(help_ok=False))
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    assert cli.main(["import", str(src), "-o", str(tmp_path / "o")]) == 1
    assert "no `pcb import` command" in capsys.readouterr().err


@pytest.mark.skipif(not drc_kicad.find_kicad_cli(), reason="kicad-cli not installed")
def test_real_kicad_cli_imports_geda_sample(tmp_path):
    cli_path = drc_kicad.find_kicad_cli()
    try:
        foreign.require_import(cli_path)
    except foreign.BoardImportError:
        pytest.skip("kicad-cli has no pcb import")
    res = foreign.import_board(SAMPLE, tmp_path / "o")
    assert res.board.exists()
    assert res.stats["footprints"] == 2 and res.stats["tracks"] == 1
    text = "\n".join(res.warnings)
    assert "no outline" in text and "no design rules" in text
    assert "no nets" in text  # KiCad's gEDA reader drops the Net() list: the check must say so
