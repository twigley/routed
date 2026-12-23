"""Differential pairs side by side: a class width, doubled pads, the place of the tuning bumps."""
import json
import time

import pytest

from pcbroute.router.route import Router  # (first: it loads torch in the right order)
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


@pytest.mark.parametrize("width", [0.2, 0.8])
def test_a_wide_pair_runs_at_its_gap(tmp_path, width):
    """rpi-rp2350a-minimal: the search counted the class width twice between the halves of a pair. The nearest legal
    way was 0.48 mm from the partner, outside the band where a net follows it, and nothing was coupled."""
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.8, 0.8, 1, "USB_P"), (2, 2, 8, 0.8, 0.8, 2, "USB_N")]),
                          _pad("U1", [(1, 22, 4, 0.8, 0.8, 1, "USB_P"), (2, 22, 8, 0.8, 0.8, 2, "USB_N")])], width)
    r = Router(b, 0.05, "cpu")
    r.locked = set()
    r._pairs_first(time.monotonic(), 60)
    n, p = next(iter(r.follow.items()))
    assert r._coupling(n, p) > 0.6
    assert not any(len(c) for c in r.all_conflicts())
    clear = min(abs(s[1] - o[1]) - width for s in r.items({n})[0] for o in r.items({p})[0]
                if s[1] == s[3] and o[1] == o[3] and min(s[0], s[2]) < max(o[0], o[2]) and min(o[0], o[2]) < max(s[0], s[2]))
    assert 0.15 - 1e-6 <= clear < 0.15 + 0.05 + 1e-6  # the clearance, and no more than one cell of the grid over it
