"""A connection can end on the track of another one (_improve, _share_vias). A later pass must not leave that end on nothing."""
import time

import numpy as np
import pytest

from copperway.router import route, small_via
from copperway.router.route import Router
from tests.test_share_net_copper import CROWD, _open_pieces, _pads
from tests.test_small_boards import _load
from tests.test_small_via import _corridor, _open_a, _pad


def _cells(r, net):
    return {tuple(c) for q, p in enumerate(r.b.pads) if p.net == net for c in r.g.pad_cells[q].tolist()}


@pytest.mark.parametrize("cost", [1.0, 0.2])
def test_a_connection_keeps_only_ends_that_stay(tmp_path, monkeypatch, cost):
    # _improve let each connection start and end anywhere on its side of the net, and left all these cells in it. Then another
    # connection of that side moved: 10 to 20 cells were left with no copper, and a later pass could start a path there
    monkeypatch.setattr(route, "OWN_COST", cost)
    r = Router(_load(tmp_path / "c.kicad_pcb", _pads(*CROWD)), 0.1, "cpu")
    assert r.run(iters=30, budget_s=90, log=lambda *_: None)["improved"]
    for j in r.jobs:
        net = r.b.nets[j["net"]]
        there = _cells(r, net).union(*(map(tuple, o["path"].tolist()) for o in r.by_net[j["net"]] if o is not j))
        assert {tuple(c) for c in np.concatenate([j["src"], j["dst"]]).tolist()} <= there


def _hanger(tmp_path):
    """The corridor of test_small_via.py: B's track runs straight through it, and has to move aside for A's smaller via. Pad B3 joins
    B by a short track that ends on the straight track, beside the place of the via."""
    r = _corridor(tmp_path, 0.8, _pad("B3", 4.55, 4.65, "B", layer="B.Cu"))
    k = r.g.net_id["B"]
    b3 = next(q for q, p in enumerate(r.b.pads) if p.ref == "B3")
    pads = [next(q for q, p in enumerate(r.b.pads) if p.ref == ref) for ref in ("B1", "B2")]
    one, two = r.by_net[k]
    one.update(r._pair(k, *pads))
    r.jobs, r.by_net[k] = [x for x in r.jobs if x is not two], [one]
    j, o = _open_a(r)
    assert o is one
    l, i, c = r.g.pad_cells[b3][0][0], *r.g.cell(4.55, 4.65)
    to = r.g.cell(4.55, 4.0)[0]
    o["path"] = np.array([(l, to, x) for x in range(r.g.cell(1, 4)[1], r.g.cell(11, 4)[1] + 1)])
    two["path"] = np.array([(l, y, c) for y in range(i, to - 1, -1)])
    r.jobs.append(two)
    r.by_net[k].append(two)
    r._refresh({k})
    return r, j, o, two


def test_a_track_that_another_one_ends_on_does_not_move_away(tmp_path):
    r, j, o, two = _hanger(tmp_path)
    assert r._hung(o).tolist() == [two["path"][-1].tolist()] and _open_pieces(r, "B") == 1
    small_via.connect(r, time.monotonic() + 100)
    assert _open_pieces(r, "B") == 1 and r._holds(o, two["path"][-1:])
    assert (j["path"] is None) == (r.small is None)


def test_an_end_on_a_pad_or_a_shared_via_counts_as_it_should(tmp_path):
    r, _, o, two = _hanger(tmp_path)
    end = two["path"][-1:]
    other = o["path"].copy()
    other[:, 1] += 3
    assert not r._holds({**o, "path": other, "_vias": None}, end) and not r._holds({**o, "path": None}, end)
    assert r._holds({**o, "path": other, "via_end": False, "_vias": (other, end + [1, 0, 0])}, end)  # a via joins all layers
    two["path"] = o["path"][:1]  # (on pad B1: it stays there when o moves)
    assert not len(r._hung(o))
