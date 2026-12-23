"""The length of a differential pair between its parts. More tests of the pair coupling trial are in commit e868ac6."""
import json

import pytest

from pcbroute.router import route  # noqa: F401  (first: it loads torch in the right order)
from pcbroute.router import board as bmod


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
    from pcbroute.router.quality import pair_lengths
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.6, 0.6, 1, "USB_P"), (2, 2, 6, 0.6, 0.6, 2, "USB_N")]),
                          _pad("R1", [(1, 12, 4, 0.6, 0.6, 1, "USB_P")]), _pad("R2", [(1, 12, 6, 0.6, 0.6, 2, "USB_N")])])
    t = lambda x1, y1, x2, y2, n: (x1, y1, x2, y2, 0.2, 0, n)  # noqa: E731
    tracks = [t(2, 4, 12, 4, "USB_P"), t(5, 4, 5, 1, "USB_P"), t(2, 6, 12, 6, "USB_N")]
    lp, ln = pair_lengths(b, "USB_P", "USB_N", tracks, [], series=True)
    assert lp == pytest.approx(10) and ln == pytest.approx(10)
    assert pair_lengths(b, "USB_P", "USB_N", tracks, []) == (pytest.approx(13), pytest.approx(10))  # (the length tuning)
