"""The last step cuts loose track ends off (trim.py). It opens no connection and leaves the copper of the user alone."""
import numpy as np
import pytest

from copperway.router import board as bmod
from copperway.router import route
from copperway.router.rejoin import pieces
from copperway.router.trim import trim
from copperway.verify import drc_kicad
from tests.test_small_boards import _fp, _load, _smd


def _seg(x1, y1, x2, y2, w=0.2, net="A"):
    return x1, y1, x2, y2, "F.Cu", net, w


def _plain(tmp_path, more="", **kw):
    return _load(tmp_path / "t.kicad_pcb", _fp("R1", 2, 6, _smd(1, 0, 0, 1, 1, "A")) + _fp("R2", 18, 6, _smd(1, 0, 0, 1, 1, "A")) + more, **kw)


LINE = [_seg(2, 6, 10, 6), _seg(10, 6, 18, 6)]


@pytest.mark.parametrize("tail", [
    [_seg(10, 6, 10, 7)],
    [_seg(10, 6, 10, 7), _seg(10, 7, 11, 8, 0.5), _seg(11.07, 8.07, 11, 8)],  # a chain, its last piece under a wide one
    [_seg(10, 6, 10, 7), _seg(10, 7, 11, 8), _seg(10, 7, 9, 8)],  # a fork
])
def test_a_tail_goes(tmp_path, tail):
    assert trim(_plain(tmp_path), LINE + tail, []) == sorted(LINE)


def test_a_tail_is_cut_where_other_copper_needs_it(tmp_path):
    b = _plain(tmp_path)
    # a tail that crosses the line below its start: the part between the start and the crossing joins the two
    segs = [_seg(2, 6, 18, 6), _seg(2, 6, 2, 8), _seg(2, 8, 5, 8), _seg(5, 8, 5, 3)]
    got = trim(b, segs, [])
    assert _seg(5, 8, 5, 6) in got and len(got) == 4
    # another track ends within the tail's copper, beside its centre line
    segs = LINE + [_seg(10, 6, 10, 9), _seg(10.08, 8, 12, 8), _seg(12, 8, 18, 6)]
    assert _seg(10, 6, 10, 8) in trim(b, segs, [])


@pytest.mark.parametrize("what", ["pad", "via", "pour", "shape", "kept track", "kept via", "stitching via", "held", "another net"])
def test_an_end_that_touches_something_stays(tmp_path, what):
    more = {"pad": _fp("R3", 10, 9, _smd(1, 0, 0, 1, 1, "A")), "another net": _fp("R3", 10, 9, _smd(1, 0, 0, 1, 1, "B"))}.get(what, "")
    b = _plain(tmp_path, more)
    square = [(9, 8), (11, 8), (11, 11), (9, 11)]
    vias, hold = [], []
    if what == "via":
        vias = [(10.0, 9.0, "A")]
    if what == "pour":
        b.zones.append(("A", ("F.Cu",), square, 0))
    if what == "shape":
        b.copper_shapes.append(("F.Cu", square, 0.0, ("A",)))
    if what == "kept track":
        b.kept.append(bmod.Kept("track", "A", ("F.Cu",), [(9, 9), (11, 9)], 0.2))
    if what == "kept via":
        b.kept.append(bmod.Kept("via", "A", ("F.Cu", "B.Cu"), [(10, 9)], 0.6))
    if what == "stitching via":
        b.kept_vias.append((10, 9, 0.6, 0.3, "A", False))
    if what == "held":
        hold = [(10, 9)]
    segs = sorted(LINE + [_seg(10, 6, 10, 9)])
    kept = len(b.kept)
    assert (trim(b, segs, vias, hold) == segs) == (what != "another net")
    assert len(b.kept) == kept


def test_a_tail_past_a_via_ends_at_the_via(tmp_path):
    b = _plain(tmp_path)
    segs = LINE + [_seg(10, 6, 10, 9), _seg(10, 9, 10.3, 9.3)]  # (merge_vias took out the via at the end)
    assert trim(b, segs, [(10.0, 9.0, "A")]) == sorted(segs[:3])


@pytest.mark.skipif(not drc_kicad.find_kicad_cli(), reason="no KiCad")
def test_kicad_sees_no_loose_end_after_the_trim(tmp_path):
    b = _plain(tmp_path)
    segs = [_seg(2, 6, 18, 6), _seg(2, 6, 2, 8), _seg(2, 8, 5, 8), _seg(5, 8, 5, 3), _seg(10, 6, 10, 9), _seg(10.08, 8, 12, 8), _seg(12, 8, 18, 6)]
    found = []
    for s in (segs, trim(b, route.split_at_tees(segs), [])):
        out = tmp_path / f"o{len(found)}.kicad_pcb"
        route.write(b.path, out, route.split_at_tees(s), [], b.rules)
        out.with_suffix(".kicad_pro").write_text(b.path.with_suffix(".kicad_pro").read_text())
        d = drc_kicad.run_drc(out)
        found.append((d.by_type().get("track_dangling", 0), len(d.unconnected)))
    assert found[0][0] and found[1] == (0, 0)


def test_random_tracks_keep_every_joint(tmp_path):
    rng = np.random.default_rng(0)
    pads = [(2 + 4 * (n % 4), 2 + 4 * (n // 4)) for n in range(12)]
    b = _load(tmp_path / "r.kicad_pcb", "".join(_fp(f"R{n}", x, y, _smd(1, 0, 0, 0.6, 0.6, "A")) for n, (x, y) in enumerate(pads)))
    cut = 0

    def joined(segs, vias):  # the groups of pads that the copper joins
        found = pieces(b, "A", [(*s[:4], s[6], 0, "A") for s in segs], [(x, y, b.rules.via("A", x, y)[0], "A") for x, y, _ in vias], {})
        return sorted(tuple(sorted(c["pads"])) for c in found if c["pads"])
    for _ in range(150):
        at, segs = np.array(pads[rng.integers(12)], float), []
        for _ in range(rng.integers(5, 40)):  # walks on a grid of 0.25 mm that start again at a pad or on a track
            if rng.random() < 0.2:
                at = np.array(pads[rng.integers(12)] if not segs or rng.random() < 0.5 else segs[rng.integers(len(segs))][2:4], float)
            to = at + rng.integers(-1, 2, 2) * 0.25 * rng.integers(1, 17)
            if (to != at).any():
                segs.append(_seg(*at.tolist(), *to.tolist(), w=float(rng.choice([0.15, 0.2, 0.5]))))
            at = to
        vias = [(*segs[n][2:4], "A") for n in rng.integers(0, len(segs), 2)] if segs else []
        segs = route.drop_doubles(route.split_at_tees(segs))
        got = route.split_at_tees(trim(b, segs, vias))
        # (KiCad does not join two tracks that only cross. A tail that is cut at the crossing ends there, and then it does)
        now = joined(got, vias)
        assert all(any(set(was) <= set(g) for g in now) for was in joined(segs, vias))
        cut += got != segs
    assert cut > 100
