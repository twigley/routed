"""Footprint lookup for a schematic: the designer's board must be enough, and every missing footprint is named."""
import pytest

from pcbroute.place import board, footprints, run
from pcbroute.place.netlist import Netlist, Part

# A KiCad 6 board: reference and value are fp_text, not properties.
OLD_BOARD = """(kicad_pcb (version 20211014) (generator pcbnew)
  (footprint "keyswitches:Kailh_socket" (layer "F.Cu") (at 10 10)
    (fp_text reference "K1" (at 0 -3) (layer "F.SilkS"))
    (fp_text value "K" (at 0 3) (layer "F.Fab"))
    (fp_rect (start -7 -7) (end 7 7) (layer "F.CrtYd"))
    (pad "1" smd rect (at -3 0) (size 2 2) (layers "F.Cu" "F.Mask"))
    (pad "2" smd rect (at 3 0) (size 2 2) (layers "F.Cu" "F.Mask")))
  (footprint "footprints:CAPAE830X1050N" (layer "F.Cu") (at 30 10)
    (fp_text reference "C1" (at 0 -3) (layer "F.SilkS"))
    (fp_rect (start -4 -4) (end 4 4) (layer "F.CrtYd"))
    (pad "1" smd rect (at -3 0) (size 2 2) (layers "F.Cu" "F.Mask"))
    (pad "2" smd rect (at 3 0) (size 2 2) (layers "F.Cu" "F.Mask"))))
"""


def test_library_footprints_reads_kicad6_reference_and_bare_name(tmp_path):
    f = tmp_path / "old.kicad_pcb"
    f.write_text(OLD_BOARD, encoding="utf-8")
    got = board.library_footprints(f)
    assert {"keyswitches:Kailh_socket", "ref=K1", "name=Kailh_socket"} <= set(got)
    assert len(got["name=CAPAE830X1050N"].children("pad")) == 2  # a field with no library name finds it by name


def _place(tmp_path, monkeypatch, parts, fp_board):
    sch, out = tmp_path / "t.kicad_sch", tmp_path / "placed"
    monkeypatch.setattr(run.netlist, "from_schematic", lambda *_: Netlist(parts, {}))
    monkeypatch.setattr(run.footprints, "lib_dirs", lambda *_: {})  # no library at all: the board must be enough
    monkeypatch.setattr(run.placer, "place", lambda *a, **kw: dict(
        outline=(0, 0, 40, 30), hpwl_mm=0, refs_hidden=[], congestion_peak=0, assembly_gap_mm=0,
        escape_room={}, dropped_to_fit=[], failed=[]))
    monkeypatch.setattr(run.board, "write", lambda dst, *a, **kw: dst.write_text("(kicad_pcb)", encoding="utf-8"))
    monkeypatch.setattr(run, "_refill_and_check", lambda *a, **kw: {"status": "passed"})
    return run.place_schematic(sch, out, fp_board=fp_board)


def test_designer_board_is_enough_when_the_schematic_names_other_footprints(tmp_path, monkeypatch):
    brd = tmp_path / "old.kicad_pcb"
    brd.write_text(OLD_BOARD, encoding="utf-8")
    parts = {"K1": Part("K1", "K", "keyswitches:SW_reversible", "/k1"),   # another name: found by reference
             "C1": Part("C1", "C", "CAPAE830X1050N", "/c1")}               # no library name: found by name
    assert _place(tmp_path, monkeypatch, parts, brd)["parts"] == 2


def test_every_missing_footprint_is_named_in_one_message(tmp_path, monkeypatch):
    brd = tmp_path / "old.kicad_pcb"
    brd.write_text(OLD_BOARD, encoding="utf-8")
    parts = {"K1": Part("K1", "K", "keyswitches:SW_reversible", "/k1"),
             "R1": Part("R1", "R", "Resistor_SMD:R_1206", "/r1"),
             "R2": Part("R2", "R", "Resistor_SMD:R_1206", "/r2"),
             "H1": Part("H1", "H", "beekeeb_lib:Hole", "/h1"),
             "U1": Part("U1", "U", "NoLibraryName", "/u1")}
    with pytest.raises(FileNotFoundError) as e:
        _place(tmp_path, monkeypatch, parts, brd)
    msg = str(e.value)
    assert msg.startswith("4 part(s)")
    for want in ("'Resistor_SMD'", "R_1206: R1, R2", "'beekeeb_lib'", "Hole: H1", "NoLibraryName: U1", "--fp-board",
                 "(it was given"):
        assert want in msg
    assert "keyswitches" not in msg  # K1 was found on the board


def test_missing_message_without_a_board():
    msg = footprints.missing_message([("C1", "L:C", "x")], False)
    assert "library 'L'" in msg and "C: C1" in msg and "(it was given" not in msg


def test_the_library_comes_before_a_board_footprint_of_the_same_name(tmp_path, monkeypatch):
    """The board holds footprints:CAPAE830X1050N. A schematic that names mylib:CAPAE830X1050N gets mylib's."""
    brd = tmp_path / "old.kicad_pcb"
    brd.write_text(OLD_BOARD, encoding="utf-8")
    own = footprints.info("mylib:CAPAE830X1050N", board.library_footprints(brd)["keyswitches:Kailh_socket"])
    asked = []
    monkeypatch.setattr(run.footprints, "load", lambda fpid, _libs: asked.append(fpid) or own)
    _place(tmp_path, monkeypatch, {"C9": Part("C9", "C", "mylib:CAPAE830X1050N", "/c9")}, brd)
    assert asked == ["mylib:CAPAE830X1050N"]


def test_the_place_command_runs(tmp_path, monkeypatch, capsys):
    """`pcbroute place` has no --fab and no -c option: it stopped with an AttributeError before it placed a part."""
    from pcbroute import cli
    seen = {}

    def fake(sch, out, **kw):
        seen.update(kw)
        return dict(board="b.kicad_pcb", outline_mm=[40, 30], parts=1, bottom=[], hpwl_mm=0, unplaced=[],
                    kicad_check={"status": "passed"})
    monkeypatch.setattr(run, "place_schematic", fake)
    assert cli.main(["place", str(tmp_path / "t.kicad_sch"), "-o", str(tmp_path / "out")]) == 0
    assert seen["fab"] == "jlcpcb" and "placed:" in capsys.readouterr().out
