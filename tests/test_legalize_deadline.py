"""Legalisation, refinement and tidying honour the placement deadline and still leave a legal layout.

bitaxe-ultra: placement took 184 to 193 s against a cutoff of 120 s. The profile showed the time in `Problem.refine`
(no deadline check), not in the first legalisation pass.
"""
import time

import pytest

from test_legalize_pinned import CASES, crowd, digest, mixed

from copperway.place import placer, run


def _legal(problem, failed):
    """No two placed parts clash (the parts in `failed` stay where they were and are reported)."""
    placed = [it for it in problem.items if it.ref not in failed]
    for it in placed:
        others = [placer._occ(q) for q in placed if q is not it]
        assert problem._free(it, it.x, it.y, others), it.ref


def test_far_deadline_keeps_the_pinned_result():
    build, n_failed, want = CASES["crowded-with-failures"]
    problem = build()
    failed = problem.legalize(deadline=time.monotonic() + 3600)
    assert len(failed) == n_failed and digest(problem, failed).startswith(want)


def test_expired_deadline_stops_after_the_first_pass_and_stays_legal():
    problem = mixed(70, 40, 30, 1)
    start = time.monotonic()
    failed = problem.legalize(deadline=start - 1)
    assert failed  # the first pass alone leaves parts out
    _legal(problem, failed)
    full = mixed(70, 40, 30, 1)
    assert len(failed) >= len(full.legalize())  # the repeat passes put the boxed-in parts first and fail fewer


def test_expired_deadline_changes_nothing_when_the_first_pass_succeeds():
    a, b = crowd(120, 150, 110, 3), crowd(120, 150, 110, 3)
    assert not a.legalize() and not b.legalize(deadline=time.monotonic() - 1)
    assert digest(a, []) == digest(b, [])


def test_refine_and_tidy_stop_at_the_deadline_and_keep_the_layout():
    problem = crowd(120, 150, 110, 3)
    assert not problem.legalize()
    before = digest(problem, [])
    assert problem.refine(deadline=time.monotonic() - 1) == 0.0
    assert problem.tidy(deadline=time.monotonic() - 1) == 0
    assert digest(problem, []) == before


def test_the_hard_limit_ends_the_first_pass():
    problem = mixed(70, 40, 30, 1)
    problem.stop = time.monotonic() - 1
    with pytest.raises(placer.PlacementTimeout):
        problem.legalize()
    a, b = crowd(120, 150, 110, 3), crowd(120, 150, 110, 3)
    b.stop = time.monotonic() + 3600  # a limit that is far away changes nothing
    assert not a.legalize() and not b.legalize() and digest(a, []) == digest(b, [])


def _place(p, **kw):
    return placer.place(p.items, p.nl, p.roles, p.outline, seed=0, iters=30, **kw)


def test_a_later_seed_does_not_lose_the_layout_of_the_first(monkeypatch):
    """After the first legal layout, the limit of the next attempts is the soft one."""
    real, passes = placer.Problem.legalize, []

    def legalize(self, *a, **kw):
        passes.append(self.stop)
        if len({s for s in passes}) > 1:  # the second seed
            raise placer.PlacementTimeout
        return real(self, *a, **kw)

    monkeypatch.setattr(placer.Problem, "legalize", legalize)
    p, now = crowd(120, 150, 110, 3), time.monotonic()
    res = _place(p, restarts=4, deadline=now + 1000, stop=now + 2000)
    assert res["failed"] == [] and set(passes) == {now + 2000, now + 1000} and passes[-1] == now + 1000
    assert sum(s == now + 1000 for s in passes) == 1  # no third seed
    _legal(p, [])


def test_the_message_of_a_stopped_placement_names_the_open_edge():
    p = crowd(120, 150, 110, 3)
    args = (p.items, p.nl, p.roles, p.outline)
    with pytest.raises(RuntimeError, match="end of the time budget.*--budget"):
        run._within_limit(0, *args, stop=time.monotonic() - 1, iters=30)
    with pytest.raises(RuntimeError, match="could not read 37 pieces of the board edge .* correct the edge"):
        run._within_limit(37, *args, stop=time.monotonic() - 1, iters=30)
