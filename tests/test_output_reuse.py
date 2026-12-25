"""A routing attempt must only see its own project's KiCad rules."""
import errno
import json
from pathlib import Path
import sys

import pytest

from copperway import cli
from copperway.io import outputs
from copperway.io.outputs import publish
from copperway.router import route
from copperway.verify import drc_kicad


def _result(folder, version):
    folder.mkdir()
    for name in ("t.kicad_pcb", "t.kicad_pro", "t.kicad_dru", "report.json", "summary.json"):
        (folder / name).write_text(version)
    return folder / "t.kicad_pcb"


@pytest.mark.parametrize("error", [KeyboardInterrupt(), PermissionError(errno.EACCES, "denied")])
def test_failed_exchange_keeps_complete_previous_result(tmp_path, monkeypatch, error):
    out = tmp_path / "best"
    _result(out, "old")
    board = _result(tmp_path / "next", "new")

    def fail(staged, target):
        assert target == out and staged.parent == target.parent
        assert {p.read_text() for p in staged.iterdir()} == {"new"}
        assert {p.read_text() for p in target.iterdir()} == {"old"}
        raise error

    monkeypatch.setattr(outputs, "_exchange", fail)
    with pytest.raises(KeyboardInterrupt if isinstance(error, KeyboardInterrupt) else SystemExit):
        publish(board, out)
    assert {p.name: p.read_text() for p in out.iterdir()} == {p.name: "old" for p in board.parent.iterdir()}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["best", "next"]


def test_directory_with_unrelated_tree_is_untouched(tmp_path):
    out = tmp_path / "best"
    _result(out, "old")
    note = out / "notes" / "data"
    note.parent.mkdir()
    note.write_text("keep")
    with pytest.raises(SystemExit, match="another output folder"):
        publish(_result(tmp_path / "next", "new"), out)
    assert note.read_text() == "keep"
    assert (out / "t.kicad_pcb").read_text() == "old"


@pytest.fixture
def windows_drive(monkeypatch, tmp_path):
    def unsupported(*args):
        raise OSError(errno.EINVAL, "DrvFS does not support directory exchange")

    monkeypatch.setattr(outputs, "_exchange", unsupported)
    monkeypatch.setattr(outputs, "is_wsl", lambda: True)
    out = tmp_path / "out"
    out.mkdir()
    outputs.publish_auto(_result(tmp_path / "first", "old"), out, {"id": "old"})
    assert not (out / "report.json").is_symlink()
    return out


@pytest.mark.parametrize("legacy", [False, True])
def test_windows_rerun_writes_regular_report(windows_drive, tmp_path, legacy):
    out = windows_drive
    report = out / "report.json"
    if legacy:
        report.unlink()
        try:
            report.symlink_to("best/summary.json")
        except OSError:
            pytest.skip("cannot create a legacy symlink on this host")
    (out / "best/notes.txt").write_text("keep")
    outputs.publish_auto(_result(tmp_path / "next", "new"), out, {"id": "new"})
    assert not report.is_symlink()
    assert report.read_bytes() == (out / "best/summary.json").read_bytes()
    assert json.loads(report.read_text())["id"] == "new"
    assert (out / "best/t.kicad_pcb").read_text() == "new"
    assert (out / "best/notes.txt").read_text() == "keep"
    assert not list(out.glob(".publish-*"))


@pytest.mark.parametrize("failure", ["install", "report"])
def test_windows_rerun_rollback(windows_drive, tmp_path, monkeypatch, failure):
    out = windows_drive
    rename, replace = Path.rename, Path.replace

    def stop_install(src, dst):
        if dst == out / "best" and not src.name.endswith("-old"):
            raise KeyboardInterrupt
        return rename(src, dst)

    def locked_report(src, dst):
        if dst == out / "report.json":
            raise PermissionError("locked")
        return replace(src, dst)

    if failure == "install":
        monkeypatch.setattr(Path, "rename", stop_install)
    else:
        monkeypatch.setattr(Path, "replace", locked_report)
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    with pytest.raises(KeyboardInterrupt if failure == "install" else SystemExit):
        outputs.publish_auto(_result(tmp_path / "next", "new"), out, {"id": "new"})
    assert before == {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert not list(out.glob(".publish-*"))


@pytest.mark.skipif(sys.platform != "linux", reason="requires Linux directory exchange")
def test_directory_exchange(tmp_path):
    out = tmp_path / "best"
    _result(out, "old")
    old = out.stat().st_ino
    note = out / "notes.txt"
    note.write_text("keep")
    identity = note.stat().st_ino
    board = _result(tmp_path / "next", "new")
    publish(board, out)
    assert out.stat().st_ino != old
    assert note.stat().st_ino == identity and note.read_text() == "keep"
    for item in board.parent.iterdir():
        assert (out / item.name).read_text() == "new"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["best", "next"]


@pytest.mark.skipif(sys.platform != "linux", reason="requires Linux directory exchange")
def test_auto_report_switches_with_board_even_on_interrupt(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    outputs.publish_auto(_result(tmp_path / "first", "old"), out, {"id": "old"})
    exchange = outputs._exchange

    def interrupt(staged, dest):
        assert json.loads((out / "report.json").read_text())["id"] == "old"
        exchange(staged, dest)
        raise KeyboardInterrupt

    monkeypatch.setattr(outputs, "_exchange", interrupt)
    with pytest.raises(KeyboardInterrupt):
        outputs.publish_auto(_result(tmp_path / "second", "new"), out, {"id": "new"})
    assert json.loads((out / "report.json").read_text())["id"] == "new"
    assert (out / "best/t.kicad_pcb").read_text() == "new"


def test_missing_board_cannot_publish_over_an_old_result(tmp_path):
    out = tmp_path / "best"
    out.mkdir()
    old = out / "demo.kicad_pcb"
    old.write_text("previous")
    (tmp_path / "report.json").write_text("{}")
    with pytest.raises(SystemExit, match="No result was published"):
        publish(tmp_path / old.name, out)
    assert old.read_text() == "previous"
    assert not (out / "report.json").exists()


@pytest.mark.parametrize("exts", [(".kicad_pro",), (".kicad_dru",), (".kicad_pro", ".kicad_dru")])
def test_route_project_reuse(tmp_path, monkeypatch, exts):
    from test_router import _board

    out = tmp_path / "best"
    note = out / "notes.txt"
    a, b = tmp_path / "first", tmp_path / "second"
    a.mkdir()
    b.mkdir()
    first = _board(a)
    second = b / first.name
    second.write_bytes(first.read_bytes())
    for ext in exts:
        first.with_suffix(ext).write_text("{}" if ext == ".kicad_pro" else "(version 1)")
    if ".kicad_pro" not in exts:
        first.with_suffix(".kicad_pro").unlink()
    inputs = {p: p.read_bytes() for folder in (a, b) for p in folder.iterdir()}
    checked = []

    def check(path, save=False, timeout=600):
        if save:
            assert path.parent != out
            for ext in (".kicad_pro", ".kicad_dru"):
                assert path.with_suffix(ext).exists() == (ext in exts)
            checked.append(path)
        return drc_kicad.parse_drc_json({})

    monkeypatch.setattr(drc_kicad, "run_drc", check)
    args = [str(out), "--device", "cpu", "--budget", "5"]
    route.main([str(first), *args])
    note.write_text("keep")
    assert checked
    for ext in exts:
        assert (out / first.name).with_suffix(ext).read_bytes() == first.with_suffix(ext).read_bytes()
    previous = {p: p.read_bytes() for p in out.iterdir()}
    with pytest.raises(SystemExit, match="another output folder"):
        route.main([str(second), *args])
    assert previous == {p: p.read_bytes() for p in out.iterdir()}
    assert inputs == {p: p.read_bytes() for folder in (a, b) for p in folder.iterdir()}
    assert note.read_text() == "keep"


def test_schematic_reuse(tmp_path, monkeypatch):
    out = tmp_path / "out"
    sch = tmp_path / "t.kicad_sch"
    sch.touch()
    attempts = []

    def place(args, folder, *a, **kw):
        folder.mkdir(parents=True)
        board = folder / "t.kicad_pcb"
        board.write_text("new")
        attempts.append(board)
        return dict(board=str(board), outline_mm=[10, 10], unplaced=[], kicad_check={"status": "passed"})

    def gpu(board, folder, *a, **kw):
        folder.mkdir()
        (folder / board.name).write_bytes(board.read_bytes())
        return dict(clean_pass=True, unrouted=0, drv=0, output=str(folder / board.name))

    monkeypatch.setattr(cli, "_place", place)
    monkeypatch.setattr(cli, "_route_gpu", gpu)
    args = ["auto", str(sch), "-o", str(out)]
    assert cli.main(args) == 0
    attempts[0].with_suffix(".kicad_dru").write_text("stale")
    if sys.platform not in ("linux", "win32"):  # Windows swaps folders through a rename fallback, like WSL2
        with pytest.raises(SystemExit, match="another output folder"):
            cli.main(args)
        assert attempts[0] != attempts[1]
        return
    assert cli.main(args) == 0
    assert attempts[0] != attempts[1]
    assert Path(json.loads((out / "report.json").read_text())["placed"]) == attempts[1]
    best = out / "best"
    (best / "t.kicad_dru").write_text("user rules")
    (best / "t.kicad_pcb").write_text("old")
    old_report = (out / "report.json").read_bytes()
    with pytest.raises(SystemExit, match="another output folder"):
        cli.main(args)
    assert (best / "t.kicad_dru").read_text() == "user rules"
    assert (best / "t.kicad_pcb").read_text() == "old"
    assert (out / "report.json").read_bytes() == old_report
