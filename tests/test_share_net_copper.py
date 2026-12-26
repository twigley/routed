"""Connections of one net and the copper of their own net during the negotiation (route.Router._share_own, OWN_COST)."""
import numpy as np
import pytest
import torch

from copperway.router import route
from copperway.router.rejoin import pieces
from copperway.router.route import Router
from tests.test_small_boards import _fp, _load, _smd

DEVICES = ["cpu", pytest.param("cuda", marks=pytest.mark.skipif(not torch.cuda.is_available(), reason="no CUDA"))]


def _pads(*at, first=1):
    return "".join(_fp(f"P{n}", x, y, _smd(1, 0, 0, 0.8, 0.8, net)) for n, (x, y, net) in enumerate(at, first))


def _fork(tmp_path, dev="cpu"):
    """Net A: pad P1 below, P2 and P3 above to its left and right. Two connections: P1 to P2 and P1 to P3, both not routed. Then a
    path for the first one by hand: straight up from P1, then a diagonal to P2. Net B has two pads."""
    b = _load(tmp_path / "f.kicad_pcb", _pads((10, 10, "A"), (5.9, 3, "A"), (14.1, 3, "A"), (2, 10, "B"), (2, 3, "B")))
    r = Router(b, 0.1, dev)
    one, two = r.by_net[r.g.net_id["A"]]
    if 1 not in one["pads"]:
        one, two = two, one
    assert all(0 in j["pads"] for j in (one, two))  # both start at P1
    i, c = r.g.cell(10, 10)
    up = [(0, i - t, c) for t in range(30)]
    one["path"] = np.array(up + [(0, i - 29 - t, c - t) for t in range(1, 42)])
    r._refresh({one["net"]})
    return r, one, two


def _at(r, j, C, l, i, c):
    return float(C[0, l, i - j["win"][0], c - j["win"][2]])


def test_the_plain_router_gives_no_discount_on_the_own_net(tmp_path):
    r, one, two = _fork(tmp_path)
    C, _ = r._costs([two], 0.5, False)
    l, i, c = one["path"][15]
    assert _at(r, two, C, l, i, c) == 1.0 == _at(r, two, C, l, i, c + 20)  # free to use, but not cheaper than an empty cell
    assert _at(r, two, r._costs([two], 0.5, True)[0], l, i, c) == 1.0  # also with every other net as a hard obstacle
    ends = {tuple(x) for x in np.concatenate([two["src"], two["dst"]]).tolist()}
    pads = {tuple(x) for q in two["pads"] for x in r.g.pad_cells[q].tolist()}
    assert ends == pads  # a path starts and ends on its two pads, never on the net's track


def test_the_plain_router_joins_the_own_copper_only_on_a_complete_net(tmp_path):
    r, one, two = _fork(tmp_path)
    assert r._improve(0.0, float("inf")) == 0 and two["path"] is None  # one connection of the net is open: the pass skips it
    r.route_batch([two], 0.5)
    P1, P3 = (two["path"][x] for x in ((0, -1) if two["pads"][0] == 0 else (-1, 0)))
    # a detour for the second connection: right along the bottom, then up. Its last part is needed, the rest is not
    along = [(0, P1[1], x) for x in range(P1[2], P3[2] + 1)]
    two["path"] = np.array(along + [(0, y, P3[2]) for y in range(P1[1] - 1, P3[1] - 1, -1)])[:: 1 if two["pads"][0] == 0 else -1]
    r._refresh({two["net"]})
    assert r._improve(0.0, float("inf")) >= 1
    assert any(a[0] == "job" for j in (one, two) for a in j["att"])  # now one path ends on the other one's track
    assert _open_pieces(r, "A") == 1


@pytest.mark.parametrize("dev", DEVICES)
@pytest.mark.parametrize("core", ["0", "1"])
def test_a_track_of_the_own_net_is_cheaper_where_it_conflicts_with_no_other_net(tmp_path, monkeypatch, dev, core):
    monkeypatch.setenv("COPPERWAY_CORE", core)
    monkeypatch.setattr(route, "OWN_COST", 0.2)
    r, one, two = _fork(tmp_path, dev)
    plain, plain_v = r._costs([two], 0.5, False)
    r.sharing = True
    C, CV = r._costs([two], 0.5, False)
    l, i, c = one["path"][15]
    assert _at(r, two, C, l, i, c) == pytest.approx(0.2) and _at(r, two, C, l, i, c + 1) == 1.0
    own, (i0, i1, j0, j1) = np.unique(one["path"], axis=0), two["win"]
    own = own[(own[:, 1] >= i0) & (own[:, 1] < i1) & (own[:, 2] >= j0) & (own[:, 2] < j1)]
    assert int((C != plain).sum()) == len(own) and torch.equal(CV, plain_v)
    # the connection's own old path is no reason to stay on it
    assert _at(r, one, r._costs([one], 0.5, False)[0], l, i, c) == 1.0
    # another net's footprint on the track: the full price, so that both connections look for another way
    r.occ_t.view(r.g.L, r.g.H, r.g.W)[l, i, c] += 1
    assert _at(r, two, r._costs([two], 0.5, False)[0], l, i, c) == pytest.approx(1.5)
    assert not np.isfinite(_at(r, two, r._costs([two], 0.5, True)[0], l, i, c))


def test_a_via_of_the_own_net_is_cheaper(tmp_path, monkeypatch):
    monkeypatch.setattr(route, "OWN_COST", 0.2)
    r, one, two = _fork(tmp_path)
    P = one["path"].copy()
    P[20:, 0] = 1  # the track changes to the back layer in its cell 20
    one["path"] = np.insert(P, 20, [0, *P[20, 1:]], axis=0)
    r._refresh({one["net"]})
    r.sharing = True
    CV = r._costs([two], 0.5, False)[1]
    _, i, c = P[20]
    assert float(CV[0, i - two["win"][0], c - two["win"][2]]) == pytest.approx(0.2 * r.via_cost)


def test_the_net_takes_less_room_and_each_path_still_goes_from_pad_to_pad(tmp_path, monkeypatch):
    room = {}
    for cost in (1.0, 0.2):
        monkeypatch.setattr(route, "OWN_COST", cost)
        r, one, two = _fork(tmp_path)
        r.sharing = cost < 1
        r.route_batch([two], 0.5)
        r._refresh({two["net"]})
        room[cost] = len(r.foot[two["net"]][0])
        for j in (one, two):  # the shared cells are in both paths: ripping one does not open the other
            for end, pad in ((j["path"][0], j["src"]), (j["path"][-1], j["dst"])):
                assert (pad == end).all(1).any()
            assert np.abs(np.diff(j["path"], axis=0)).max() <= 1
        one["path"] = None
        r._refresh({one["net"]})
        assert _open_pieces(r, "A") == 2  # P1 with P3, and P2 alone
    assert room[0.2] < 0.85 * room[1.0]


def _open_pieces(r, net):
    segs, vias = r.items()
    li = {n: k for k, n in enumerate(r.b.copper)}
    return len(pieces(r.b, net, [(*s[:4], s[6], li[s[4]], s[5]) for s in segs],
                      [(x, y, r.b.rules.via(n, x, y)[0], n) for x, y, n in vias], {}))


CROWD = [(3, 2, "A"), (17, 2, "A"), (3, 10, "A"), (17, 10, "A"), (10, 6, "A"), (2, 6, "B"), (18, 6, "B"), (10, 1, "B"), (10, 11, "B"),
         (5, 4, "C"), (15, 8, "C"), (5, 8, "C"), (6, 2, "D"), (14, 10, "D"), (14, 2, "E"), (6, 10, "E")]


@pytest.mark.parametrize("layers", [2, 4])
def test_a_whole_run_leaves_no_net_open(tmp_path, monkeypatch, layers):
    monkeypatch.setattr(route, "OWN_COST", 0.2)
    seen = []
    monkeypatch.setattr(route, "TRACE", lambda _, r: seen.append(r.sharing))
    r = Router(_load(tmp_path / "c.kicad_pcb", _pads(*CROWD), layers=layers), 0.1, "cpu")
    rep = r.run(iters=30, budget_s=90, log=lambda *_: None)
    assert rep["unrouted"] == 0 and seen and all(seen) and not r.sharing and "step_failures" not in rep
    assert all(_open_pieces(r, n) == 1 for n in "ABCDE")  # read from the written tracks and vias, not from the paths
    assert not any(len(c) for c in r.all_conflicts())


@pytest.mark.parametrize("case", ["two pads", "plane", "pair"])
def test_nets_that_do_not_share_route_as_before(tmp_path, monkeypatch, case):
    body, more = _pads(*[p for p in CROWD if p[2] in "DE"], (2, 6, "B"), (18, 6, "B"), (10, 1, "C"), (10, 11, "C")), {}
    if case == "plane":  # A has four pads and a pour on an inner layer
        more = {"layers": 4}
        body += _pads(*[p for p in CROWD if p[2] == "A"], first=20) + (
            '(zone (net 1) (net_name "A") (layer "In1.Cu") (fill yes) (polygon (pts (xy 0.5 0.5) (xy 19.5 0.5) (xy 19.5 11.5) (xy 0.5 11.5))))')
    if case == "pair":  # both nets of a pair have three pads
        body += _pads((3, 3, "A"), (12, 3, "A"), (17, 4, "A"), first=20)
    got = []
    for cost in (1.0, 0.2):
        monkeypatch.setattr(route, "OWN_COST", cost)
        r = Router(_load(tmp_path / f"{case[0]}{cost}.kicad_pcb", body, **more), 0.1, "cpu")
        if case == "plane":
            assert r.g.net_id["A"] in r.g.plane_mask and len(r.by_net[r.g.net_id["A"]]) > 1
        if case == "pair":
            a, d = r.g.net_id["A"], r.g.net_id["D"]
            r.follow, r.partner = {a: d}, {a: d, d: a}
        r.run(iters=15, budget_s=60, log=lambda *_: None)
        got.append([j["path"] for j in r.jobs])
    assert len(got[0]) == len(got[1]) and all(np.array_equal(a, c) for a, c in zip(*got))
