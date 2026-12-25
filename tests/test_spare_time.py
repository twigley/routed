"""The end of a run with open connections: one more try for each (Router._last_try), and the time that is left for other
orders (Router._spare_time). The finished board stays unless a try connects more."""
import time

import pytest
import torch

from copperway.router import board as bmod
from copperway.router import route as rmod
from copperway.router import small_via
from copperway.router.route import Router

from test_open_reasons import _board, _crossing, _keep


def _run(path, budget=60.0, iters=12):
    r = Router(bmod.load(path), 0.1, "cpu")
    return r, r.run(iters, budget, log=lambda *_: None)


def _sound(r):
    """No conflicts, and the maps are what the paths ask for."""
    assert not any(len(c) for c in r.all_conflicts())
    t, v = r.occ_t.clone(), r.occ_v.clone()
    r.occ_t.zero_(), r.occ_v.zero_(), r.foot.clear()
    r._refresh(set(r.by_net))
    assert torch.equal(t, r.occ_t) and torch.equal(v, r.occ_v)


def test_the_last_try_stops_a_search_at_its_own_limit(tmp_path, monkeypatch):
    r, _ = _run(_crossing(tmp_path))
    seen, real = [], rmod.search

    def search(*a, **kw):
        seen.append(rmod.gridmod.DEADLINE - time.monotonic())
        return real(*a, **kw)
    monkeypatch.setattr(rmod, "search", search)
    monkeypatch.setattr(rmod.gridmod, "DEADLINE", time.monotonic() + 100)
    r._last_try(time.monotonic(), 100.0)
    assert seen and max(seen) <= rmod.LAST_TRY * 100 and rmod.gridmod.DEADLINE - time.monotonic() > 50


def test_a_kept_state_comes_back_with_its_connections_and_maps(tmp_path):
    r, _ = _run(_crossing(tmp_path))
    routed = next(j for j in r.jobs if j["path"] is not None)
    with_it = r._keep()
    r.jobs.remove(routed)  # (as before _repair_planes adds one)
    r.by_net[routed["net"]].remove(routed)
    r._refresh({routed["net"]})
    without, items = r._keep(), r.items()
    r._put_back(with_it)
    assert any(j is routed for j in r.jobs) and r.items() != items
    _sound(r)
    r._put_back(without)
    assert not any(j is routed for j in r.jobs) and r.items() == items
    _sound(r)


def _way_round(tmp_path, monkeypatch):
    """One layer. A runs from edge to edge between the pads of B, and it could go round them. The first legalisation ends with A on
    the straight way and B open, as after a bad order: B connects only if A moves."""
    path = _board(tmp_path, 20, 16, [("A1", 0.9, 8, "A"), ("A2", 19.1, 8, "A"), ("B1", 10, 5, "B"), ("B2", 10, 11, "B")])
    real, calls = Router._legalise, []

    def first_is_bad(self, queue, *a, **kw):
        calls.append(1)
        if len(calls) > 1:
            return real(self, queue, *a, **kw)
        a_, b_ = sorted(self.jobs, key=lambda j: self.b.nets[j["net"]])
        a_["path"] = b_["path"] = None
        self._refresh({a_["net"], b_["net"]})
        self.route_batch([a_], 0.0, hard=True)
        self._refresh({a_["net"]})
    monkeypatch.setattr(Router, "_legalise", first_is_bad)
    monkeypatch.setattr(rmod, "RETRY_BEFORE", 0.0)  # (no new negotiation: it would also solve this small case)
    return path


def test_a_way_that_a_late_pass_opened_is_used(tmp_path, monkeypatch):
    def lose(self, *a):  # the connection is open, and a way is there
        self.jobs[0]["path"] = None
        self._refresh({self.jobs[0]["net"]})
    monkeypatch.setattr(Router, "_tighten", lose)
    r, rep = _run(_board(tmp_path, 20, 10, [("A1", 5, 5, "A"), ("A2", 15, 5, "A")]))
    assert rep["unrouted"] == 0 and rep["last_try"] == 1 and "spare_time" not in rep
    _sound(r)


def test_the_last_try_looks_on_the_whole_board(tmp_path):
    # a wall 80 mm long between two near pads, open only at its far end: beyond both widenings of the window
    r, rep = _run(_board(tmp_path, 14, 90, [("A1", 5, 5, "A"), ("A2", 9, 5, "A")], _keep(6.7, -1, 7.3, 80)))
    assert rep["unrouted"] == 0 and rep["last_try"] == 1
    _sound(r)


def test_the_time_left_connects_what_another_order_can(tmp_path, monkeypatch):
    path = _way_round(tmp_path, monkeypatch)
    r, rep = _run(path)
    assert rep["unrouted"] == 0
    assert rep["spare_time"]["used"] and rep["spare_time"]["open_before"] == 1 and rep["spare_time"]["open_after"] == 0
    _sound(r)


def test_a_gain_in_the_middle_of_a_try_is_kept(tmp_path, monkeypatch):
    """A try that the time limit cuts leaves connections open that it had ripped. The best state on the way counts."""
    r, _ = _run(_way_round(tmp_path, monkeypatch), budget=0.0)
    monkeypatch.undo()
    real = Router._legalise

    def cut(self, queue, pres, wider, late, say, **kw):
        real(self, queue, pres, wider, late, say, **kw)
        say()
        for j in self.jobs:
            j["path"] = None
        self._refresh(set(self.by_net))
    a_, b_ = sorted(r.jobs, key=lambda j: r.b.nets[j["net"]])
    a_["path"] = b_["path"] = None
    r._refresh(set(r.by_net))
    r.route_batch([a_], 0.0, hard=True)
    r._refresh({a_["net"]})
    monkeypatch.setattr(Router, "_legalise", cut)
    out = r._spare_time(time.monotonic() + 30, 1000.0)
    assert out["open_before"] == 1 and out["open_after"] == 0 and not r._open()
    _sound(r)


def test_without_a_gain_the_finished_board_stays_as_it_was(tmp_path, monkeypatch):
    path = _crossing(tmp_path)  # (one of the two must stay open)
    with monkeypatch.context() as m:
        m.setattr(rmod, "SPARE", False)
        ref, ref_rep = _run(path)
    r, rep = _run(path)
    assert ref_rep["unrouted"] == rep["unrouted"] == 1 and "spare_time" not in ref_rep
    assert rep["spare_time"]["tries"] >= 1 and not rep["spare_time"]["used"]
    assert r.items() == ref.items() and torch.equal(r.hist, ref.hist)
    _sound(r)


@pytest.mark.parametrize("how", ["raises", "the clean-up loses it again", "the clean-up fails"])
def test_a_try_that_goes_wrong_keeps_the_finished_board(tmp_path, monkeypatch, how):
    path = _way_round(tmp_path, monkeypatch)
    real, widen, tried = Router._spare_time, Router._widen, []

    def spare(self, *a, **kw):
        tried.append([j["path"].copy() if j["path"] is not None else None for j in self.jobs])
        if how == "raises":
            for j in self.jobs:
                j["path"] = None
            raise RuntimeError("a bug")
        return real(self, *a, **kw)

    def after(self):
        if tried and how == "the clean-up loses it again":
            for j in self.jobs:
                j["path"] = None
            self._refresh(set(self.by_net))
        elif tried and how == "the clean-up fails":
            raise RuntimeError("a bug")
        return widen(self)
    monkeypatch.setattr(Router, "_spare_time", spare)
    monkeypatch.setattr(Router, "_widen", after)
    monkeypatch.setattr(small_via, "ON", False)  # (the step after this one can connect B too)
    r, rep = _run(path)
    assert tried and rep["unrouted"] == 1 and not rep["spare_time"]["used"]
    _sound(r)


def test_the_tries_end_at_the_time_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(rmod, "SPARE_MISSES", 10**9)
    monkeypatch.setattr(rmod, "RETRY_BEFORE", 0.0)
    path = _crossing(tmp_path)
    r = Router(bmod.load(path), 0.1, "cpu")
    t = time.monotonic()
    rep = r.run(12, 6.0, log=lambda *_: None)
    assert rep["spare_time"]["tries"] > 1 and time.monotonic() - t < 7.0


def test_a_complete_board_does_nothing_more(tmp_path, monkeypatch):
    def never(self, *a, **kw):
        raise AssertionError("called on a complete board")
    monkeypatch.setattr(Router, "_spare_time", never)
    monkeypatch.setattr(Router, "_last_try", never)
    _, rep = _run(_board(tmp_path, 20, 10, [("A1", 5, 5, "A"), ("A2", 15, 5, "A")]))
    assert rep["unrouted"] == 0 and not {"last_try", "spare_time", "step_failures"} & set(rep)
