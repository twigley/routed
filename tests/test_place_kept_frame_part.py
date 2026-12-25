"""A symbol with an empty Footprint field: kept from the frame when the frame holds it, else reported as missing."""
from pathlib import Path

from copperway import cli
from copperway.io import sexpr
from copperway.place import run
from copperway.place.netlist import Netlist, Part

FRAME = """(kicad_pcb (version 20260206) (generator "pcbnew")
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
  (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))
  (footprint "MountingHole:MountingHole_2.2mm_M2" (layer "F.Cu") (at 5 5)
    (property "Reference" "H1" (at 0 -3 0) (layer "F.SilkS"))
    (pad "" np_thru_hole circle (at 0 0) (size 2.2 2.2) (drill 2.2) (layers "*.Cu" "*.Mask"))))
"""


def _place(tmp_path, monkeypatch, refs):
    sch, frame, out = tmp_path / "t.kicad_sch", tmp_path / "frame.kicad_pcb", tmp_path / "placed"
    frame.write_text(FRAME, encoding="utf-8")
    parts = {ref: Part(ref, "MountingHole", "", f"/{ref}") for ref in refs}
    monkeypatch.setattr(run.netlist, "from_schematic", lambda *_: Netlist(parts, {}))
    monkeypatch.setattr(run.footprints, "lib_dirs", lambda *_: {})
    monkeypatch.setattr(run, "upgrade_frame", lambda f, *_: f)
    monkeypatch.setattr(run, "frame_parts", lambda _f: ({"H1": (5.0, 5.0, 0.0, False)}, (0, 0, 40, 30), 2, [], []))
    monkeypatch.setattr(run.placer, "place", lambda *a, **kw: dict(
        outline=(0, 0, 40, 30), hpwl_mm=0, refs_hidden=[], congestion_peak=0, assembly_gap_mm=0,
        escape_room={}, dropped_to_fit=[], failed=[]))
    monkeypatch.setattr(run.board, "write", lambda dst, *a, **kw: dst.write_text(FRAME, encoding="utf-8"))
    monkeypatch.setattr(run, "_refill_and_check", lambda *a, **kw: {"status": "passed"})
    monkeypatch.setattr(run, "check_frame", lambda *a, **kw: None)
    return run.place_schematic(sch, out, frame=frame)


def test_symbol_without_footprint_is_kept_from_frame(tmp_path, monkeypatch):
    log = _place(tmp_path, monkeypatch, ["H1"])
    assert log["no_footprint"] == [] and log["frame_kept"] == ["H1"]
    assert cli._placement_problem(log) is None


def test_symbol_without_footprint_and_not_in_frame_is_missing(tmp_path, monkeypatch):
    log = _place(tmp_path, monkeypatch, ["H1", "H9"])
    assert log["no_footprint"] == ["H9"] and log["frame_kept"] == ["H1"]
    problem = cli._placement_problem(log)
    assert "Missing footprints: H9" in problem and "Footprint field" in problem


def _poly(obstacles, x, y):
    return [pts for kind, side, net, pts in obstacles
            if kind == "keepout" and min(p[0] for p in pts) <= x <= max(p[0] for p in pts)
            and min(p[1] for p in pts) <= y <= max(p[1] for p in pts)]


def test_mirrored_copper_text_reserves_its_full_ink(tmp_path):
    # Bitaxe: "204", 2 mm with 0.3 mm strokes, bottom-left justified and mirrored on B.Cu. The ink reaches 2.5 mm
    # above the baseline, and C20 pad 2 (top edge y = 82.71) came within 0.134 mm of it.
    root = sexpr.parse('(kicad_pcb (gr_text "204" (at 90.95 85.35) (layer "B.Cu") '
                       '(effects (font (size 2 2) (thickness 0.3)) (justify left bottom mirror))))')
    (kind, side, _net, pts), = run.frame_obstacles(root)
    assert kind == "keepout" and side is True
    assert min(y for _, y in pts) <= 82.85 - 0.1524  # the ink top (82.85) plus the clearance
    assert max(y for _, y in pts) >= 85.35 and max(x for x, _ in pts) >= 90.95 and min(x for x, _ in pts) <= 85.0


def test_hidden_mask_text_of_a_frame_footprint_is_a_keepout(tmp_path):
    # Bitaxe: the logo footprint (180 degrees) has a hidden "LOGO" on B.Mask, 3.17 / 9.735 mm from its origin.
    # KiCad counts it as a mask opening and reported a bridge to a pad of C21.
    f = sexpr.parse('(footprint "bitaxe:logo" (layer "B.Cu") (at 105.131305 89.685804 180) '
                    '(fp_text value "LOGO" (at -3.17 -9.735) (layer "B.Mask") hide '
                    '(effects (font (size 1.5 1.5) (thickness 0.3)) (justify mirror))))')
    boxes = run._foreign_texts(f)
    assert len(boxes) == 1 and boxes[0][0] == "keepout" and boxes[0][1] is True
    assert _poly(boxes, 108.30, 99.42) and _poly(boxes, 108.73, 98.85)


def test_mask_text_of_a_frame_footprint_reaches_the_placer_as_an_obstacle(tmp_path, monkeypatch):
    # The keep-out of test_hidden_mask_text_of_a_frame_footprint_is_a_keepout went to the placer in the shape of
    # frame_obstacles (kind, side, net, polygon), and Problem stopped with a TypeError on Bitaxe.
    from copperway.place import placer
    from copperway.place.function import Roles
    logo = ('  (footprint "bitaxe:logo" (layer "B.Cu") (at 20 15 180)\n'
            '    (property "Reference" "REF**" (at 0 0 0) (layer "B.SilkS"))\n'
            '    (fp_text value "LOGO" (at -3.17 -9.735) (layer "B.Mask") hide\n'
            '      (effects (font (size 1.5 1.5) (thickness 0.3)) (justify mirror))))\n')
    text = FRAME.rstrip()[:-1] + "\n" + logo + ")\n"
    seen = {}

    def fake_place(*a, **kw):
        seen["obstacles"] = kw["obstacles"]
        seen["openings"] = kw["openings"]
        return dict(outline=(0, 0, 40, 30), hpwl_mm=0, refs_hidden=[], congestion_peak=0, assembly_gap_mm=0,
                    escape_room={}, dropped_to_fit=[], failed=[])
    sch, frame, out = tmp_path / "t.kicad_sch", tmp_path / "frame.kicad_pcb", tmp_path / "placed"
    frame.write_text(text, encoding="utf-8")
    monkeypatch.setattr(run.netlist, "from_schematic", lambda *_: Netlist({}, {}))
    monkeypatch.setattr(run.footprints, "lib_dirs", lambda *_: {})
    monkeypatch.setattr(run, "upgrade_frame", lambda f, *_: f)
    monkeypatch.setattr(run, "frame_parts", lambda _f: ({}, (0, 0, 40, 30), 2, [], []))
    monkeypatch.setattr(run.placer, "place", fake_place)
    monkeypatch.setattr(run.board, "write", lambda dst, *a, **kw: dst.write_text(FRAME, encoding="utf-8"))
    monkeypatch.setattr(run, "_refill_and_check", lambda *a, **kw: {"status": "passed"})
    monkeypatch.setattr(run, "check_frame", lambda *a, **kw: None)
    run.place_schematic(sch, out, frame=frame)
    assert [o.bottom for o in seen["openings"]] == [True]  # by its nets (mask.py)
    monkeypatch.setenv("COPPERWAY_PLACE_MASK", "0")
    run.place_schematic(sch, out, frame=frame)
    assert seen["openings"] == []
    keepouts = [o for o in seen["obstacles"] if len(o) == 3 and o[0] is True and len(o[1]) == 4 and o[2] is False]
    assert keepouts, seen["obstacles"]
    placer.Problem([], Netlist({}, {}), Roles(), (0, 0, 40, 30), obstacles=seen["obstacles"])  # no TypeError


def test_the_reference_of_an_old_footprint_is_its_fp_text():
    old = '(footprint "R" (layer "B.Cu") (uuid "u1") (at 3 4 90) (fp_text value "10k" (at 0 0)) ' \
          '(fp_text reference "R7" (at 0 0)) (pad "1" (uuid "u2")))'
    new = '(footprint "R" locked (layer "F.Cu") (at 1 2) (property "Reference" "R8") (fp_text user "x" (at 0 0)))'
    root = sexpr.parse(f"(kicad_pcb {old} {new} {old.replace('(layer', 'locked (layer').replace('R7', 'R9')})")
    assert run.poses(root) == {"R7": (3, 4, 90, True), "R8": (1, 2, 0, False), "R9": (3, 4, 90, True)}
    assert run._locked_refs(root) == {"R8", "R9"}
    assert run._drc_items(sexpr.parse(f"(kicad_pcb {old})")) == {"u1": "R7", "u2": "R7"}


def test_the_log_and_the_text_say_when_cut_outs_divide_the_board(tmp_path, monkeypatch, capsys):
    log = _place(tmp_path, monkeypatch, ["H1"])
    assert "regions" not in log
    cli._report_placement(log)
    assert capsys.readouterr().err == ""
    place = run.placer.place

    def divided(items, nl, *a, **kw):
        return {**place(), "regions": {"count": 5, "in_small": ["C6", "R11"], "outside": ["R11"]}}

    monkeypatch.setattr(run.placer, "place", divided)
    sch, frame = tmp_path / "t.kicad_sch", tmp_path / "frame.kicad_pcb"
    log = run.place_schematic(sch, tmp_path / "again", frame=frame)
    assert log["regions"]["count"] == 5 and log["regions"]["outside"] == ["R11"]
    cli._report_placement(log)
    text = capsys.readouterr().err
    assert "Cut-outs divide this board into 5 areas" in text and "No room there for R11" in text
