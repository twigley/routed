"""A teardrop is a small zone with a teardrop attribute: no pour, and it goes with the tracks that it joins."""
import json

from copperway.io import sexpr, teardrop
from copperway.router import board as bmod
from copperway.router.route import write, teardrop_notice
from tests.test_router import _board

POUR = ('(zone (net 1) (net_name "A") (layer "B.Cu") (uuid "pour") (hatch edge 0.5) (connect_pads (clearance 0.2)) '
        '(min_thickness 0.25) (fill yes) (polygon (pts (xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9))))')


def _drop(uid, kind, pts, net='(net 1) (net_name "A")', layer="F.Cu"):
    xy = " ".join(f"(xy {x} {y})" for x, y in pts)
    return (f'(zone {net} (layer "{layer}") (uuid "{uid}") (name "$teardrop_{kind}$") (hatch edge 0.5) (priority 30000) '
            f'(attr (teardrop (type {kind}))) (connect_pads yes (clearance 0)) (min_thickness 0.0254) '
            f'(fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts {xy})))')


def _seg(uid, x0, x1, locked=False):
    return (f'(segment {"(locked yes) " if locked else ""}(start {x0} 5) (end {x1} 5) (width 0.25) (layer "F.Cu") (net 1) '
            f'(uuid "{uid}"))')


def _tri(x):  # a teardrop of a track end at x, 0.6 mm wide
    return [(x - 0.4, 4.7), (x + 0.4, 4.85), (x + 0.4, 5.15), (x - 0.4, 5.3)]


def _board_with(tmp_path, td_kind="padvia"):
    p = _board(tmp_path)
    items = (POUR + _seg("kept", 3, 6, locked=True) + _seg("gone", 14, 17) + _seg("shared", 6, 8)
             + _drop("td_kept", td_kind, _tri(3.4)) + _drop("td_gone", td_kind, _tri(16.6))
             + _drop("td_shared", "track_end", _tri(6.0)))
    p.write_text(p.read_text().rstrip()[:-1] + items + ")")
    return p


def _uids(path):
    return {bmod._uid(z) for z in sexpr.parse(path.read_text()).children("zone")}


def test_the_attribute_marks_a_teardrop_and_the_name_does_not():
    z = sexpr.parse(_drop("t", "padvia", _tri(1)))
    assert teardrop.is_teardrop(z)
    assert teardrop.is_teardrop(sexpr.parse(_drop("t", "track_end", _tri(1))))
    assert not teardrop.is_teardrop(sexpr.parse(POUR.replace('(uuid "pour")', '(uuid "pour") (name "$teardrop_padvia$")')))
    assert not teardrop.mentions(POUR)


def test_load_reads_no_pour_from_a_teardrop(tmp_path):
    p = _board_with(tmp_path)
    b = bmod.load(p, keep="locked")
    assert len(b.zones) == 1  # the pour only: three teardrops are no pours
    assert b.zones[0][1] == ("B.Cu",)


def test_write_removes_the_teardrops_of_removed_tracks_only(tmp_path):
    p = _board_with(tmp_path)
    b = bmod.load(p, keep="locked")
    out = tmp_path / "out.kicad_pcb"
    got = write(p, out, [], [], b.rules, [], b.kept)
    assert got == {"removed": 1, "kept": 1, "doubt": 1}
    assert _uids(out) == {"pour", "td_kept", "td_shared"}  # (the track "shared" is gone, "kept" stays)
    assert 'uuid "kept"' in out.read_text() and 'uuid "gone"' not in out.read_text()


def test_write_removes_every_teardrop_when_no_track_stays(tmp_path):
    p = _board_with(tmp_path)
    b = bmod.load(p)  # nothing kept
    out = tmp_path / "out.kicad_pcb"
    assert write(p, out, [], [], b.rules, [], b.kept)["removed"] == 3
    assert _uids(out) == {"pour"}


def test_a_board_without_teardrops_is_written_as_before(tmp_path):
    p = _board(tmp_path)
    p.write_text(p.read_text().rstrip()[:-1] + POUR + _seg("kept", 3, 6, locked=True) + _seg("gone", 14, 17) + ")")
    b = bmod.load(p, keep="locked")
    out = tmp_path / "out.kicad_pcb"
    assert write(p, out, [], [], b.rules, [], b.kept) == {"removed": 0, "kept": 0, "doubt": 0}
    want = p.read_text().replace(_seg("gone", 14, 17), "")  # the one change: the track that the router removes
    end = want.rstrip().rfind(")")
    assert out.read_text() == want[:end] + "\n" + want[end:]  # byte for byte what write made before teardrops
    assert _uids(out) == {"pour"} and teardrop_notice({"removed": 0, "kept": 0, "doubt": 0}) == ""


def test_the_notice_says_how_to_add_teardrops_again():
    text = teardrop_notice({"removed": 4, "kept": 1, "doubt": 1})
    assert "4 teardrop" in text and "Edit > Edit Teardrops" in text and "1 of them shared" in text
