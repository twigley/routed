"""Differential pairs: a class width at the pair's gap, and the length between the parts. More tests of the pair coupling
trial are in commit e868ac6."""
import json
import time

import pytest

from copperway.router.route import PAIR_BAND, Router  # (first: it loads torch in the right order)
from copperway.router import board as bmod
from copperway.verify import si_rules


def _pad(ref, pads):
    """A part with the pads (number, x, y, w, h, net code, net)."""
    return (f'(footprint "U" (layer "F.Cu") (at 0 0) (property "Reference" "{ref}") ' + " ".join(
        f'(pad "{q}" smd rect (at {x} {y}) (size {w} {h}) (layers "F.Cu") (net {c} "{n}"))' for q, x, y, w, h, c, n in pads) + ")")


def _board(tmp_path, parts, width=0.2, size=(24, 12)):
    w, h = size
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", f"{w} 0"), (f"{w} 0", f"{w} {h}"), (f"{w} {h}", f"0 {h}"), (f"0 {h}", "0 0")])
    p = tmp_path / "d.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "USB_P") (net 2 "USB_N") '
                 f'{" ".join(parts)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {
        "classes": [{"name": "Default", "clearance": 0.15, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3},
                    {"name": "USB", "clearance": 0.15, "track_width": width, "via_diameter": 0.6, "via_drill": 0.3}],
        "netclass_patterns": [{"netclass": "USB", "pattern": "USB_*"}]}}))
    return bmod.load(p)


def test_series_resistors_end_a_pair_at_the_same_place(tmp_path):
    """The branch to a second connector pad does not count: the resistors R1 and R2 stand for one part."""
    from copperway.router.quality import pair_lengths
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.6, 0.6, 1, "USB_P"), (2, 2, 6, 0.6, 0.6, 2, "USB_N")]),
                          _pad("R1", [(1, 12, 4, 0.6, 0.6, 1, "USB_P")]), _pad("R2", [(1, 12, 6, 0.6, 0.6, 2, "USB_N")])])
    t = lambda x1, y1, x2, y2, n: (x1, y1, x2, y2, 0.2, 0, n)  # noqa: E731
    tracks = [t(2, 4, 12, 4, "USB_P"), t(5, 4, 5, 1, "USB_P"), t(2, 6, 12, 6, "USB_N")]
    lp, ln = pair_lengths(b, "USB_P", "USB_N", tracks, [])
    assert lp == pytest.approx(10) and ln == pytest.approx(10)


def _pair(tmp_path, width, x=22):
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.8, 0.8, 1, "USB_P"), (2, 2, 8, 0.8, 0.8, 2, "USB_N")]),
                          _pad("U1", [(1, 22, 4, 0.8, 0.8, 1, "USB_P"), (2, x, 6.2, 0.8, 0.8, 2, "USB_N")])], width)
    r = Router(b, 0.05, "cpu")
    r._pairs_first(time.monotonic(), 60)
    return r, *next(iter(r.follow.items()))


def test_a_pair_with_a_class_width_runs_at_its_gap(tmp_path):
    """rpi-rp2350a-minimal: the partner's footprint holds this net's class width, and the search widened it again. The
    nearest legal way was then 0.48 mm from the partner, outside the band where a net follows it: nothing was coupled."""
    r, n, p = _pair(tmp_path, 0.8)
    assert r._coupling(n, p) > 0.5
    assert not any(len(c) for c in r.all_conflicts())
    gaps = [abs(s[1] - o[1]) - (s[6] + o[6]) / 2 for s in r.items({n})[0] for o in r.items({p})[0]
            if s[1] == s[3] and o[1] == o[3] and min(s[0], s[2]) < max(o[0], o[2]) and min(o[0], o[2]) < max(s[0], s[2])]
    assert 0.15 - 1e-6 <= min(gaps) <= 0.15 + (PAIR_BAND + 1) * 0.05


def test_a_coupled_pair_with_a_class_width_can_be_tuned(tmp_path):
    """The start of a bump lies beside the partner: it must be legal there too."""
    r, n, p = _pair(tmp_path, 0.8, x=23.5)
    a, b = r._pair_lengths(n, p)
    assert abs(a - b) > 0.1 and r._tune_pair(n, p)
    assert not any(len(c) for c in r.all_conflicts())


def test_a_pair_without_a_class_width_does_not_change(tmp_path):
    r, n, p = _pair(tmp_path, 0.2)
    win = (0, r.g.H, 0, r.g.W)
    assert r._partner_wide(n, win) is None and r._partner_wide(p, win) is None


def _apart(r):
    """The length difference of the pair by the measure of the rules check (si_rules.pair_spans)."""
    li = {name: si_rules.layer_id(name) for name in r.b.copper}
    segs, vias = r.items()
    tracks = [si_rules.Track(*s[:4], s[6], li[s[4]], s[5]) for s in segs]
    vias = [si_rules.Via(x, y, *r.b.rules.via(net), net, 0, 2) for x, y, net in vias]
    a, b = si_rules.pair_spans(r.b.path, tracks, vias, [("USB_P", "USB_N", 0.15)])["USB_P", "USB_N"]
    return abs(a - b)


@pytest.mark.parametrize("x", [20, 21, 22])
def test_tuning_lowers_the_difference_that_the_check_measures(tmp_path, x):
    """rp2040_4layer: the tuning counted the track between two connector pads of one half as length. It put its bump on
    the half that was longer already between the connector and the series resistors: the check found 0.96 mm."""
    r = Router(_board(tmp_path, [_pad("J1", [(1, 2, 4, 0.6, 0.6, 1, "USB_P"), (2, 2, 1, 0.6, 0.6, 1, "USB_P"),
                                             (3, 2, 6, 0.6, 0.6, 2, "USB_N")]),
                                 _pad("R1", [(1, 20, 4, 0.6, 0.6, 1, "USB_P")]), _pad("R2", [(1, x, 6, 0.6, 0.6, 2, "USB_N")])]), 0.05, "cpu")
    r._pairs_first(time.monotonic(), 60)
    assert all(j["path"] is not None for j in r.jobs)
    before = _apart(r)
    r._tune_pairs(time.monotonic(), 60)
    assert before > 0.1 and _apart(r) <= 0.1
    assert not any(len(c) for c in r.all_conflicts())
