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


def test_a_pair_leaves_a_doubled_connector_from_neighbouring_pads(tmp_path):
    """usbc_uart: the pads of a USB-C connector alternate (N P N P). The nearest pads of the two nets are the outer ones."""
    pads = [("B7", 2, 4.5, 1.2, 0.3, 2, "USB_N"), ("A6", 2, 5.0, 1.2, 0.3, 1, "USB_P"),
            ("A7", 2, 5.5, 1.2, 0.3, 2, "USB_N"), ("B6", 2, 6.0, 1.2, 0.3, 1, "USB_P")]
    b = _board(tmp_path, [_pad("J1", pads), _pad("U1", [(1, 22, 3, 0.8, 0.8, 2, "USB_N"), (2, 22, 7, 0.8, 0.8, 1, "USB_P")])])
    r = Router(b, 0.05, "cpu")
    across = [j for j in r.jobs if len({b.pads[q].fp for q in j["pads"]}) == 2]
    assert len(across) == 2 and all(len({tuple(c) for c in j["src"]} | {tuple(c) for c in j["dst"]}) ==
                                    sum(len(r.g.pad_cells[q]) for q, p in enumerate(b.pads) if p.net == b.nets[j["net"]]) for j in across)
    assert r.run(iters=10, budget_s=60, log=lambda *_: None)["unrouted"] == 0
    n, p = next(iter(r.follow.items()))
    assert r._coupling(n, p) > 0.6


def test_a_tuning_bump_goes_where_the_pair_is_apart(tmp_path):
    b = _board(tmp_path, [_pad("J1", [(1, 2, 5, 0.6, 0.6, 1, "USB_P"), (2, 2, 9, 0.6, 0.6, 2, "USB_N")]),
                          _pad("U1", [(1, 22, 5, 0.6, 0.6, 1, "USB_P"), (2, 22, 5.8, 0.6, 0.6, 2, "USB_N")])])
    r = Router(b, 0.05, "cpu")
    r._pairs_first(time.monotonic(), 60)
    n, p = next(iter(r.follow.items()))
    ln, lp = r._pair_lengths(n, p)
    j = r.by_net[p if lp < ln else n][0]
    before, was = r._beside_partner(j).sum(), len(j["path"])
    if r._bump(j, 1.0 / r.g.pitch, apart_only=True):
        assert len(j["path"]) > was and r._beside_partner(j).sum() >= before
    assert r._tune_pair(n, p)


def test_series_resistors_end_a_pair_at_the_same_place(tmp_path):
    """The branch to a second connector pad does not count: the resistors R1 and R2 stand for one part."""
    from pcbroute.router.quality import pair_lengths
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.6, 0.6, 1, "USB_P"), (2, 2, 6, 0.6, 0.6, 2, "USB_N")]),
                          _pad("R1", [(1, 12, 4, 0.6, 0.6, 1, "USB_P")]), _pad("R2", [(1, 12, 6, 0.6, 0.6, 2, "USB_N")])])
    t = lambda x1, y1, x2, y2, n: (x1, y1, x2, y2, 0.2, 0, n)  # noqa: E731
    tracks = [t(2, 4, 12, 4, "USB_P"), t(5, 4, 5, 1, "USB_P"), t(2, 6, 12, 6, "USB_N")]
    lp, ln = pair_lengths(b, "USB_P", "USB_N", tracks, [])
    assert lp == pytest.approx(10) and ln == pytest.approx(10)


def test_a_ripped_pair_goes_back_to_its_place(tmp_path):
    """usbc_uart: a supply pin without a way ripped one half. What stands in the pair's place moves."""
    x = [_pad("R1", [(1, 12, 2, 0.6, 0.6, 3, "X")]), _pad("R2", [(1, 12, 10, 0.6, 0.6, 3, "X")])]
    b = _board(tmp_path, [_pad("J1", [(1, 6, 5, 0.6, 0.6, 1, "USB_P"), (2, 6, 7, 0.6, 0.6, 2, "USB_N")]),
                          _pad("U1", [(1, 18, 5, 0.6, 0.6, 1, "USB_P"), (2, 18, 7, 0.6, 0.6, 2, "USB_N")]), *x])
    r = Router(b, 0.05, "cpu")
    r._pairs_first(time.monotonic(), 60)
    n, p = next(iter(r.follow.items()))
    good, first = r._coupling(n, p), r.by_net[n][0]["path"]
    r.locked = set()
    r.by_net[n][0]["path"] = None
    r._refresh({n})
    other = next(j for j in r.jobs if j["net"] not in (n, p))
    other["win"] = (0, r.g.H, 0, r.g.W)
    r.by_net[p][0]["path"], keep = None, r.by_net[p][0]["path"]
    r._refresh({p})
    r.route_batch([other], 0.0, hard=True)  # straight through the place of the pair
    r._refresh({other["net"]})
    r.by_net[p][0].update(path=None), r.by_net[n][0].update(path=None)
    for k in (p, n):
        r.by_net[k][0]["win"] = (0, r.g.H, 0, r.g.W)
        r.route_batch([r.by_net[k][0]], 0.0, hard=True)
        r._refresh({k})
    assert keep is not None and all(j["path"] is not None for j in r.jobs)
    was = r._coupling(n, p)
    assert was < good - 0.05 and r._put_back(n, p)
    assert (r.by_net[n][0]["path"] == first).all() and r._coupling(n, p) == pytest.approx(good)
    assert not any(len(c) for c in r.all_conflicts()) and all(j["path"] is not None for j in r.jobs)


def test_coupling_a_pair_never_makes_it_worse(tmp_path):
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.8, 0.8, 1, "USB_P"), (2, 2, 8, 0.8, 0.8, 2, "USB_N")]),
                          _pad("U1", [(1, 22, 4, 0.8, 0.8, 2, "USB_N"), (2, 22, 8, 0.8, 0.8, 1, "USB_P")])])
    r = Router(b, 0.05, "cpu")
    r._pairs_first(time.monotonic(), 60)
    n, p = next(iter(r.follow.items()))
    was = r._coupling(n, p)
    r.locked = set()
    r._couple(time.monotonic(), 60)
    assert r._coupling(n, p) >= was
