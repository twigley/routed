"""Legalisation, refinement and tidying honour the placement deadline and still leave a legal layout.

bitaxe-ultra: placement took 184 to 193 s against a cutoff of 120 s. The profile showed the time in `Problem.refine`
(no deadline check), not in the first legalisation pass.
"""
import time

from test_legalize_pinned import CASES, crowd, digest, mixed

from pcbroute.place import placer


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
