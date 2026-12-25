"""The netlist export must hold every part of the schematic (KiCad leaves out a sheet that it cannot read)."""
import subprocess
from pathlib import Path

import pytest

from copperway.place import kicad, netlist


def _symbol(uid, uses, extra="", prop="R?"):
    """uses: {path of sheet uuids: (reference, unit)}; empty for a KiCad 6 file."""
    paths = "".join(f'(path "{p}" (reference "{r}") (unit {u}))' for p, (r, u) in uses.items())
    return (f'(symbol (lib_id "Device:R") {extra} (uuid "{uid}") (property "Reference" "{prop}") '
            + (f'(instances (project "demo" {paths}))' if uses else "") + ")")


def _sheet(uid, name, file, extra="", old=False):
    a, b = ("Sheet name", "Sheet file") if old else ("Sheetname", "Sheetfile")
    return f'(sheet (at 0 0) {extra} (uuid {uid}) (property "{a}" "{name}") (property "{b}" "{file}"))'


def _write(path: Path, uid, *body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'(kicad_sch (version 20250114) (uuid "{uid}") (lib_symbols (symbol "Device:R")) {" ".join(body)})',
                    encoding="utf-8")
    return path


@pytest.fixture
def sch(tmp_path):
    """R1 in the root file. The sheet file sub/amp.kicad_sch is used twice (left and right)."""
    _write(tmp_path / "sub/amp.kicad_sch", "ffff",
           _symbol("s2", {"/root/l": ("R2", 1), "/root/r": ("R3", 1)}),
           _symbol("s4", {"/root/l": ("U1", 1), "/root/r": ("U1", 2)}))  # one part, one unit on each sheet
    return _write(tmp_path / "top.kicad_sch", "root", _symbol("s1", {"/root": ("R1", 1)}),
                  _symbol("p", {"/root": ("#PWR01", 1)}), _symbol("d", {"/root": ("R8", 1)}, "(dnp yes)"),
                  _symbol("b", {"/root": ("R9", 1)}, "(in_bom no) (on_board no)"),
                  _sheet("l", "left", "sub/amp.kicad_sch"), _sheet("r", "right", "sub\\\\amp.kicad_sch"))


def _net(*refs):
    return "(export (components " + " ".join(f'(comp (ref "{r}"))' for r in refs) + ") (nets))"


@pytest.fixture
def cli(monkeypatch):
    """kicad-cli that answers with each result in turn: (exit code, netlist text or None, stderr) or "hang"."""
    def use(*results):
        calls = []

        def run(cmd, timeout=None, **_):
            calls.append(cmd)
            assert timeout
            result = results[min(len(calls), len(results)) - 1]
            if result == "hang":
                raise subprocess.TimeoutExpired(cmd, timeout)
            code, text, err = result
            if text is not None:
                Path(cmd[cmd.index("-o") + 1]).write_text(text, encoding="utf-8")
            return subprocess.CompletedProcess(cmd, code, "", err)
        monkeypatch.setattr(netlist, "find_kicad_cli", lambda: "kicad-cli")
        monkeypatch.setattr(kicad.subprocess, "run", run)
        return calls
    return use


ALL = ("R1", "R2", "R3", "R8", "U1")


def test_references_follow_each_use_of_a_sheet(sch):
    got = netlist.references(sch)
    assert set(got) == set(ALL)  # no power symbol, no symbol that is off the board; a DNP part is on the board
    assert got["R2"][0] == "/left/" and got["R3"] == ("/right/", sch.parent / "sub/amp.kicad_sch", True)


def test_a_sheet_that_is_not_on_the_board_has_no_parts(tmp_path):
    _write(tmp_path / "a.kicad_sch", "f", _symbol("s2", {"/root/l": ("R2", 1)}))
    top = _write(tmp_path / "top.kicad_sch", "root", _symbol("s1", {"/root": ("R1", 1)}),
                 _sheet("l", "left", "a.kicad_sch", "(on_board no)"))
    assert set(netlist.references(top)) == {"R1"}


def test_kicad_6_keeps_the_references_in_the_root_file(tmp_path):
    _write(tmp_path / "a.kicad_sch", "f", _symbol("s2", {}))
    top = _write(tmp_path / "top.kicad_sch", "root", _symbol("s1", {}), _symbol("s3", {}, prop="C7"),
                 _sheet("l", "left", "a.kicad_sch", old=True), _sheet("r", "right", "a.kicad_sch", old=True),
                 '(symbol_instances (path "/s1" (reference "R1")) (path "/l/s2" (reference "R2")) '
                 '(path "/r/s2" (reference "R3")))')
    assert set(netlist.references(top)) == {"R1", "R2", "R3", "C7"}


def test_a_complete_netlist_is_accepted_at_once(sch, cli, tmp_path):
    calls = cli((0, _net(*ALL), ""))
    assert set(netlist.from_schematic(sch, tmp_path / "out").parts) == set(ALL) and len(calls) == 1
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["top.net"]


def test_an_export_that_loses_a_sheet_runs_again(sch, cli, tmp_path):
    calls = cli((0, _net("R1", "R2", "U1", "R8"), ""), (0, _net(*ALL), ""))
    assert set(netlist.from_schematic(sch, tmp_path / "out").parts) == set(ALL) and len(calls) == 2


def test_a_lost_sheet_stops_the_run_and_is_named(sch, cli, tmp_path):
    calls = cli((0, _net("R1", "R2", "U1"), ""))
    with pytest.raises(netlist.NetlistError) as err:
        netlist.from_schematic(sch, tmp_path / "out")
    text = str(err.value)
    assert "all parts of the sheet /right/ (amp.kicad_sch): R3" in text and len(calls) == 2
    assert "; parts of" not in text.split("R3")[0] and "parts of the sheet / (top.kicad_sch): R8" in text
    assert not (tmp_path / "out/top.net").exists()


def test_a_symbol_without_a_definition_is_explained(tmp_path, cli):
    top = _write(tmp_path / "top.kicad_sch", "root", _symbol("s1", {"/root": ("R1", 1)}),
                 _symbol("s2", {"/root": ("J16", 1)}, '(lib_name "Shield_1")'))
    cli((0, _net("R1"), ""))
    with pytest.raises(netlist.NetlistError, match="no symbol definition for J16"):
        netlist.from_schematic(top, tmp_path / "out")


def test_a_missing_or_damaged_sheet_file_stops_before_the_export(sch, cli, tmp_path):
    calls = cli((0, _net(*ALL), ""))
    sub = sch.parent / "sub/amp.kicad_sch"
    sub.write_text(sub.read_text()[:-20])
    with pytest.raises(netlist.NetlistError, match="Could not read .*amp.kicad_sch of the sheet /left/"):
        netlist.from_schematic(sch, tmp_path / "out")
    sub.unlink()
    with pytest.raises(netlist.NetlistError, match="uses the sheet /left/, but its file .* does not exist"):
        netlist.from_schematic(sch, tmp_path / "out")
    assert not calls


@pytest.mark.parametrize("result", [(3, None, "Failed to load schematic"), (0, None, "Failed to load schematic"),
                                    (3, _net(*ALL), "Failed to load schematic")])
def test_an_old_file_never_hides_a_failed_export(sch, cli, tmp_path, result):
    out = tmp_path / "out"
    out.mkdir()
    (out / "top.net").write_text(_net(*ALL))
    cli(result)
    with pytest.raises(RuntimeError, match="Failed to load schematic"):
        netlist.from_schematic(sch, out)


def test_a_hang_gets_one_more_try(sch, cli, tmp_path):
    calls = cli("hang", (0, _net(*ALL), ""))
    assert netlist.from_schematic(sch, tmp_path / "out") and len(calls) == 2
    calls = cli("hang")
    with pytest.raises(RuntimeError, match="did not finish the netlist export in 120 s"):
        netlist.from_schematic(sch, tmp_path / "out")
    assert len(calls) == 2


def test_a_call_gets_the_time_that_is_left_and_no_second_try_after_it(monkeypatch):
    limits, clock = [], [100.0]

    def run(cmd, timeout=None, **_):
        limits.append(timeout)
        clock[0] += timeout
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(kicad.subprocess, "run", run)
    monkeypatch.setattr(kicad.time, "monotonic", lambda: clock[0])
    with pytest.raises(RuntimeError, match="in 45 s, and the time budget is used up"):
        kicad.run_cli(["kicad-cli"], "check", 300, stop=145)
    with pytest.raises(RuntimeError, match="in 20 s, and the time budget"):  # each call gets a least time
        kicad.run_cli(["kicad-cli"], "check", 300, stop=145)
    with pytest.raises(RuntimeError, match="It had two tries"):
        kicad.run_cli(["kicad-cli"], "check", 30, stop=10_000)
    assert limits == [45, 20, 30, 30]
