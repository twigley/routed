"""A late failure keeps the routed board: a clean-up pass that raises goes back to the last good state, and a search
that runs out of memory ends with the legal connections."""
import json

import pytest
import torch

from copperway import stop
from copperway.router import route
from copperway.router.route import Router

from test_late_tuning import _board

PASSES = ["_straighten", "_couple", "_tune_pairs", "_improve", "_unvia", "_fatten", "_pull", "_tighten",
          "_repair_planes", "_share_vias", "_tune_groups", "_widen"]


def _legal(r):
    return not any(len(c) for c in r.all_conflicts())


def _spoil(monkeypatch, name, error):
    """The pass wipes every path, then fails: what is left of the state must come from the last good copy."""
    def broken(self, *args, **kw):
        for j in self.jobs:
            j["path"] = None
        self._refresh(set(self.by_net))
        raise error
    monkeypatch.setattr(Router, name, broken)


def _run(tmp_path):
    tmp_path.mkdir(exist_ok=True)
    r = Router(_board(tmp_path / "b.kicad_pcb"), 0.1, "cpu")
    return r, r.run(iters=10, budget_s=100, log=lambda *_: None)


def test_the_reference_run_has_no_failure(tmp_path):
    r, rep = _run(tmp_path)
    assert rep["unrouted"] == 0 and "step_failures" not in rep and _legal(r)


@pytest.mark.parametrize("name", PASSES)
def test_a_pass_that_fails_goes_back_to_the_last_good_state(tmp_path, monkeypatch, capsys, name):
    _, ref_rep = _run(tmp_path / "ref")
    _spoil(monkeypatch, name, torch.OutOfMemoryError("CUDA out of memory"))
    r, rep = _run(tmp_path)
    assert [f["step"] for f in rep["step_failures"]] and "OutOfMemoryError" in rep["step_failures"][0]["error"]
    assert rep["unrouted"] == ref_rep["unrouted"] == 0 and _legal(r)
    segs, vias = r.items()
    assert segs and vias is not None
    out = capsys.readouterr().out
    assert out.count("warning: the step") == len(rep["step_failures"]) and rep["step_failures"][0]["step"] in out


def test_the_restored_board_is_the_one_before_the_failing_pass(tmp_path, monkeypatch):
    ref, _ = _run(tmp_path / "ref")
    _spoil(monkeypatch, "_widen", RuntimeError("a bug"))  # the last pass: every earlier result stays
    r, rep = _run(tmp_path)
    assert r.items() == ref.items() and rep["step_failures"][0]["error"] == "RuntimeError: a bug"


@pytest.mark.parametrize("error", [stop.Stopped(), KeyboardInterrupt()])
def test_a_stop_is_not_hidden(tmp_path, monkeypatch, error):
    _spoil(monkeypatch, "_improve", error)
    with pytest.raises(KeyboardInterrupt):
        _run(tmp_path)


FULL = [torch.OutOfMemoryError("CUDA out of memory"),
        torch.AcceleratorError("CUDA error: out of memory\nReturning 2 (CUDA_ERROR_OUT_OF_MEMORY) from cuMemFree_v2")]


def _search_fails(monkeypatch, fails, error=FULL[0]):
    real, calls = route.search, [0]

    def search(g, jobs, *a, **kw):
        calls[0] += 1
        if fails(len(jobs), calls[0]):
            raise error
        return real(g, jobs, *a, **kw)
    monkeypatch.setattr(route, "search", search)
    return calls


@pytest.mark.parametrize("error", FULL, ids=lambda e: type(e).__name__)
def test_a_batch_that_does_not_fit_is_searched_in_halves(tmp_path, monkeypatch, error):
    _search_fails(monkeypatch, lambda n, call: n > 1, error)
    r, rep = _run(tmp_path)
    assert rep["unrouted"] == 0 and "step_failures" not in rep and _legal(r) and not r.oom


def test_another_error_in_the_search_is_not_taken_for_a_full_memory(tmp_path, monkeypatch):
    _search_fails(monkeypatch, lambda n, call: True, RuntimeError("a bug"))
    with pytest.raises(RuntimeError, match="a bug"):
        _run(tmp_path)


@pytest.mark.parametrize("cells", [None, 1000], ids=["window", "corridor"])
@pytest.mark.parametrize("error", FULL, ids=lambda e: type(e).__name__)
def test_a_search_that_never_fits_ends_with_the_legal_connections(tmp_path, monkeypatch, capsys, error, cells):
    if cells:  # (every window counts as board-sized: searched in pieces)
        monkeypatch.setattr(route, "CORRIDOR_CELLS", cells)
    _search_fails(monkeypatch, lambda n, call: call > 3, error)
    r, rep = _run(tmp_path)
    assert r.oom and rep["step_failures"][0]["step"] == "search" and 0 < rep["unrouted"] <= rep["connections"]
    assert _legal(r)
    segs, vias = r.items()
    assert segs and "graphics memory is full" in capsys.readouterr().out


def test_the_board_is_written_and_checked_after_a_failure(tmp_path, monkeypatch):
    _spoil(monkeypatch, "_straighten", torch.OutOfMemoryError("CUDA out of memory"))
    src = tmp_path / "in"
    src.mkdir()
    _board(src / "b.kicad_pcb")
    out = tmp_path / "out"
    assert route.main([str(src / "b.kicad_pcb"), str(out), "--device", "cpu", "--budget", "60", "--no-drc",
                       "--plain", "-c", "none"]) == 0
    rep = json.loads((out / "report.json").read_text())
    assert (out / "b.kicad_pcb").read_text().count("(segment") > 0
    assert rep["step_failures"][0]["step"] and rep["fab"]["profile"] and rep["unrouted"] == 0


def test_a_board_that_does_not_fit_gives_a_plain_message(tmp_path, monkeypatch, capsys):
    def no_room(*a, **kw):
        raise torch.OutOfMemoryError("CUDA out of memory")
    monkeypatch.setattr(route, "Router", no_room)
    src = tmp_path / "in"
    src.mkdir()
    _board(src / "b.kicad_pcb")
    assert route.main([str(src / "b.kicad_pcb"), str(tmp_path / "out"), "--device", "cpu", "--no-drc", "--plain",
                       "-c", "none"]) == 1
    err = capsys.readouterr().err
    assert "more memory" in err and "COPPERWAY_DEVICE=cpu" in err and "Traceback" not in err


@pytest.mark.parametrize("device,free_gb,held_gb,want", [("cuda", 7, 0, 6.25 / 8), ("cuda:0", 5, 2, 6.25 / 8), ("cuda", 1, 0, 0.25)])
def test_torch_leaves_room_on_the_card_for_the_driver(monkeypatch, device, free_gb, held_gb, want):
    got = []
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "current_device", lambda: 0)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda n: (free_gb << 30, 8 << 30))
    monkeypatch.setattr(torch.cuda, "memory_reserved", lambda n: held_gb << 30)
    monkeypatch.setattr(torch.cuda, "set_per_process_memory_fraction", lambda f, n: got.append((f, n)))
    route.leave_gpu_room(device)
    route.leave_gpu_room("cpu")  # (nothing to limit)
    assert got == [(pytest.approx(want), 0)] and type(got[0][1]) is int  # torch refuses "cuda" without a number
