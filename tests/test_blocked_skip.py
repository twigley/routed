"""A connection that a soft search proved has no way is not searched again with the same window, via raster,
terminals and nearby same-net vias (route.Router._known_blocked). See docs/design/DENSE_BOARD_SPEED.md."""
import json

import numpy as np
import pytest
import torch

from copperway.router import board as bmod
from copperway.router import grid
from copperway.router import route as rmod
from copperway.router.route import Router

DEVICES = ["cpu", pytest.param("cuda", marks=pytest.mark.skipif(not torch.cuda.is_available(), reason="no CUDA"))]


def _walled(tmp_path):
    """One copper layer. Pad A1 sits inside a closed ring of keep-outs, so A1 to A2 has no way at all; B1 to B2 runs
    free below the ring."""
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    keep = lambda x0, y0, x1, y1: ('(zone (net 0) (net_name "") (layer "F.Cu") (keepout (tracks not_allowed) (vias not_allowed)) '  # noqa: E731
                                   f'(polygon (pts (xy {x0} {y0}) (xy {x1} {y0}) (xy {x1} {y1}) (xy {x0} {y1}))))')
    ring = keep(3, 3, 7, 3.6) + keep(3, 6.4, 7, 7) + keep(3, 3, 3.6, 7) + keep(6.4, 3, 7, 7)
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "w.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal)) (net 0 "") (net 1 "A") (net 2 "B") '
                 f'{pad("A1", 5, 5, "A", 1)} {pad("A2", 15, 5, "A", 1)} {pad("B1", 2, 8.5, "B", 2)} '
                 f'{pad("B2", 18, 8.5, "B", 2)} {ring} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


def _counted(monkeypatch):
    """Count the connections that route.search gets."""
    seen = []
    real = rmod.search

    def counting(g, jobs, *a, **k):
        if hasattr(g, "H"):  # (not the corridor's coarse grid)
            seen.extend(jobs)
        return real(g, jobs, *a, **k)
    monkeypatch.setattr(rmod, "search", counting)
    return seen


@pytest.mark.parametrize("dev", DEVICES)
def test_search_marks_a_job_unreachable_only_at_a_fixed_point(tmp_path, dev):
    g = Router(bmod.load(_walled(tmp_path)), 0.1, dev).g
    job = {"net": 0, "win": (0, 20, 0, 20), "src": np.array([[0, 5, 5]]), "dst": np.array([[0, 5, 15]])}
    C, CV = torch.ones((1, g.L, 20, 20), device=dev), torch.full((1, 20, 20), 50.0, device=dev)
    assert grid.search(g, [job], C, CV)[0] is not None and job["unreachable"] is False
    C[0, :, :, 10] = float("inf")  # a wall across the window on every layer, and no via can pass it
    assert grid.search(g, [job], C, CV)[0] is None and job["unreachable"] is True
    # stopped at the round cap before a fixed point: not proved, so not marked
    assert grid.search(g, [job], C, CV, max_iter=1)[0] is None and job["unreachable"] is False


@pytest.mark.parametrize("dev", DEVICES)
def test_a_connection_with_no_way_is_not_searched_again(tmp_path, dev, monkeypatch):
    r = Router(bmod.load(_walled(tmp_path)), 0.1, dev)
    a = next(j for j in r.jobs if r.b.nets[j["net"]] == "A")
    seen = _counted(monkeypatch)
    r.route_batch(r.jobs, 0.5)
    assert a["path"] is None and a["unreachable"] and "blocked" in a
    assert sum(o is a for o in seen) == 1
    for hard in (False, True):  # the same key: no search, soft or hard
        r.route_batch([a], 2.0, hard=hard, apart=True)
        assert a["path"] is None and sum(o is a for o in seen) == 1
    assert r.prof["blocked_skips"] == 2
    assert r._grow(a)  # a wider window can hold a way: search again
    r.route_batch([a], 2.0, apart=True)
    assert a["path"] is None and sum(o is a for o in seen) == 2


@pytest.mark.parametrize("dev", DEVICES)
def test_a_failed_hard_search_proves_nothing(tmp_path, dev, monkeypatch):
    # B's way runs through another net's footprint here; with hard=True that blocks it, but it is not "no way"
    r = Router(bmod.load(_walled(tmp_path)), 0.1, dev)
    b = next(j for j in r.jobs if r.b.nets[j["net"]] == "B")
    i0, i1, j0, j1 = b["win"]
    r.occ_t.view(r.g.L, r.g.H, r.g.W)[:, i0:i1, (j0 + j1) // 2] += 1  # another net across B's whole window
    r.route_batch([b], 1.0, hard=True)
    assert b["path"] is None and "blocked" not in b
    seen = _counted(monkeypatch)
    r.route_batch([b], 1.0)  # soft: it crosses the footprint at a cost
    assert b["path"] is not None and seen == [b]


@pytest.mark.parametrize("dev", DEVICES)
def test_the_rest_of_a_batch_routes_as_with_the_skipped_job_in_it(tmp_path, dev, monkeypatch):
    # the failing job held its batch's relaxation to the fixed point and sized its tensor: a skip keeps both
    r = Router(bmod.load(_walled(tmp_path)), 0.1, dev)
    a, b = (next(j for j in r.jobs if r.b.nets[j["net"]] == n) for n in "AB")
    r.route_batch([a, b], 0.5)
    first = b["path"].copy()
    calls = []
    real = rmod.search

    def spy(g, jobs, C, CV, *x, **k):
        calls.append((list(jobs), tuple(C.shape[-2:]), k.get("settle")))
        return real(g, jobs, C, CV, *x, **k)
    monkeypatch.setattr(rmod, "search", spy)
    r.route_batch([a, b], 0.5)
    size = (max(j["win"][1] - j["win"][0] for j in (a, b)), max(j["win"][3] - j["win"][2] for j in (a, b)))
    assert len(calls) == 1 and calls[0][0] == [b] and calls[0][1] == size and calls[0][2] is True
    assert np.array_equal(b["path"], first)


def test_skipping_gives_the_same_routes(tmp_path, monkeypatch):
    out = {}
    for skip in (False, True):
        monkeypatch.setattr(rmod, "SKIP_BLOCKED", skip)
        r = Router(bmod.load(_walled(tmp_path)), 0.1, "cpu")
        rep = r.run(iters=10, budget_s=60, log=lambda *_: None)
        out[skip] = (rep["unrouted"], [None if j["path"] is None else j["path"].tolist() for j in r.jobs],
                     rep["profile"]["blocked_skips"])
    assert out[False][:2] == out[True][:2] and out[False][0] == 1
    assert out[False][2] == 0 and out[True][2] > 0
