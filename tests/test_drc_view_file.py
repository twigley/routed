"""The KiCad check leaves no `.kicad_prl` beside the board, and never changes one that is there."""
import pytest

from copperway.verify import drc_kicad
from test_drc_failure import BOARD

pytestmark = pytest.mark.skipif(drc_kicad.find_kicad_cli() is None, reason="kicad-cli not installed")


@pytest.fixture
def board(tmp_path):
    path = tmp_path / "b.kicad_pcb"
    path.write_text(BOARD, encoding="utf-8")
    return path


def test_no_view_file_before_none_after(board):
    result = drc_kicad.run_drc(board)
    assert result.violations or result.unconnected  # the check ran
    assert sorted(p.name for p in board.parent.iterdir()) == ["b.kicad_pcb"]


def test_a_view_file_from_before_stays_the_same(board):
    prl = board.with_suffix(".kicad_prl")
    data = b'{"board": {"visible_layers": "keep me"}, "meta": {"version": 5}}\r\n'
    prl.write_bytes(data)
    drc_kicad.run_drc(board)
    assert prl.read_bytes() == data
    assert sorted(p.name for p in board.parent.iterdir()) == ["b.kicad_pcb", "b.kicad_prl"]


def test_the_view_file_is_restored_if_the_check_changes_or_removes_it(tmp_path):
    board = tmp_path / "b.kicad_pcb"
    prl = board.with_suffix(".kicad_prl")
    prl.write_bytes(b"old")
    with drc_kicad.keep_view_file(board):
        prl.write_bytes(b"new")
    assert prl.read_bytes() == b"old"
    with drc_kicad.keep_view_file(board):
        prl.unlink()
    assert prl.read_bytes() == b"old"


def test_the_view_file_is_removed_after_a_failed_check(tmp_path):
    board = tmp_path / "b.kicad_pcb"
    with pytest.raises(RuntimeError):
        with drc_kicad.keep_view_file(board):
            board.with_suffix(".kicad_prl").write_bytes(b"x")
            raise RuntimeError("late")
    assert not board.with_suffix(".kicad_prl").exists()


def test_a_view_file_that_cannot_be_read_is_left_alone(tmp_path, monkeypatch):
    prl = tmp_path / "b.kicad_prl"
    prl.write_bytes(b"mine")

    def locked(self):
        raise PermissionError(self)

    with monkeypatch.context() as m:
        m.setattr(type(prl), "read_bytes", locked)
        with drc_kicad.keep_view_file(tmp_path / "b.kicad_pcb"):
            pass
    assert prl.read_bytes() == b"mine"
