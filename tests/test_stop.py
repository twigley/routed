"""The user stops a run: it keeps the finished tracks, says how much is open, and never leaves half a result."""
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperway import cli, progress, router, stop


@pytest.fixture(autouse=True)
def fresh():
    stop._S.__dict__.clear()
    yield
    stop._S.__dict__.clear()


def _crossing(path, n=6):
    """n nets that all cross each other on one layer: at most one of them can be routed."""
    pad = lambda ref, x, y, k: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net {k} "N{k}")))')
    pads = " ".join(pad(f"A{k}", 2, 2 + 2 * k, k) + pad(f"B{k}", 28, 2 + 2 * (n + 1 - k), k) for k in range(1, n + 1))
    path.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (25 "Edge.Cuts" user)) (net 0 "") '
                    + " ".join(f'(net {k} "N{k}")' for k in range(1, n + 1))
                    + f' (gr_rect (start 0 0) (end 30 {2 * n + 6}) (layer "Edge.Cuts")) {pads})')
    path.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                              "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return path


# the real command and the real router; KiCad's check finds what the router left open. `hook` runs after round 0
RUN = r'''
import os, signal, sys, time
from pathlib import Path
from copperway import cli
from copperway.router import route as R
from copperway.verify import drc_kicad as d
R.mps_env.default_device = lambda: "cpu"
run = R.Router.run
def spy(self, *a, **k):
    global rep
    rep = run(self, *a, **k)
    return rep
R.Router.run = spy
d.run_drc = lambda *a, **k: d.parse_drc_json({"unconnected_items": [{"items": []}] * rep["unrouted"]})
def hook(stage, r):
    R.TRACE = None
    HOOK
R.TRACE = hook
sys.exit(cli.main(sys.argv[1:]))
'''


def _auto(tmp_path, hook="pass", flags=(), **env):
    board = _crossing(tmp_path / "b.kicad_pcb")
    before, t = board.read_bytes(), time.monotonic()
    run = subprocess.run([sys.executable, "-c", RUN.replace("HOOK", hook), "auto", str(board), "-o", str(tmp_path / "out"),
                          "--budget", "600s", "--fab", "none", *flags], capture_output=True, text=True, timeout=300,
                         env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1]), **env})
    assert board.read_bytes() == before
    return run, tmp_path / "out", time.monotonic() - t


def _leftovers(out):
    return [p.name for p in out.rglob(".*")] if out.exists() else []


@pytest.mark.parametrize("how", ["file", "signal"])
def test_a_stop_during_the_search_keeps_the_finished_tracks(tmp_path, how):
    flag = tmp_path / "stop"
    hook = f"Path({str(flag)!r}).touch(); time.sleep(1)" if how == "file" else "signal.raise_signal(signal.SIGINT)"
    run, out, took = _auto(tmp_path, hook, **({stop.ENV: str(flag)} if how == "file" else {}))
    assert run.returncode == 2, run.stderr
    rep, inner = (json.loads((out / p).read_text()) for p in ("report.json", "best/report.json"))
    n = rep["unrouted"]
    assert 0 < n < 6 and "(segment" in (out / "best" / "b.kicad_pcb").read_text() and not _leftovers(out)
    assert len([r for r in inner["rounds"] if "iter" in r]) == 1 and took < 120  # the search ended there
    assert rep["stopped"]["stage"] in ("routing", "resolving") and rep["stopped"] == inner["stopped"]
    assert not rep["connected"] and not rep["router_clean"] and not rep["result"]["ok"]
    assert f"{n} connection(s) are open." in rep["result"]["message"] and rep["result"]["message"].startswith("You stopped the run")
    assert f"{n} connection(s) are open." in run.stdout and "INCOMPLETE" in run.stdout and "Stopping. If there are" in run.stdout
    said = subprocess.run([sys.executable, "-m", "copperway.cli", "report", str(out)], capture_output=True, text=True).stdout
    assert said.startswith("stopped: You stopped the run")


def test_json_output_stays_clean_after_a_stop(tmp_path):
    run, *_ = _auto(tmp_path, "signal.raise_signal(signal.SIGINT)", ["--json"])
    assert json.loads(run.stdout)["stopped"] and "You stopped the run" in run.stderr


def test_a_stop_before_any_result_says_so(tmp_path):
    flag = tmp_path / "stop"
    flag.touch()
    run, out, _ = _auto(tmp_path, **{stop.ENV: str(flag)})
    assert run.returncode == stop.EXIT and not out.exists()
    assert "copperway: You stopped the run" in run.stderr and "There is no routed board yet" in run.stderr
    assert "Traceback" not in run.stderr


def test_a_second_ctrl_c_ends_at_once(tmp_path):
    run, out, _ = _auto(tmp_path, "signal.raise_signal(signal.SIGINT); signal.raise_signal(signal.SIGINT); time.sleep(100)")
    assert run.returncode == stop.EXIT and "ended at once" in run.stderr and "Traceback" not in run.stderr
    assert not out.exists()


def test_a_run_without_a_stop_has_no_word_of_it(tmp_path):
    from copperway.router import board as bmod
    from copperway.router.route import Router, outcome
    r = Router(bmod.load(_crossing(tmp_path / "b.kicad_pcb", 2)), 0.1, "cpu")
    rep = r.run(iters=3, budget_s=60, log=lambda *_: None)
    assert "stopped" not in outcome(rep)["message"] and stop.info() is None


def test_the_router_ends_legal_and_early_after_a_stop(tmp_path):
    from copperway.router import board as bmod
    from copperway.router import grid
    from copperway.router.route import Router, outcome
    r, rounds = Router(bmod.load(_crossing(tmp_path / "b.kicad_pcb")), 0.1, "cpu"), []

    def log(row):
        rounds.append(row)
        if len(rounds) == 3:
            stop.request()
            assert grid.DEADLINE < time.monotonic() + stop.GRACE_S + 1  # not the 600 s of the budget
    rep = r.run(iters=2000, budget_s=600, log=log)
    assert len(rounds) == 3 and not any(len(c) for c in r.all_conflicts()) and 0 < rep["unrouted"] < 6
    assert grid.DEADLINE is None and stop._S.hurry is None
    done = outcome({"unrouted": 0, "stopped": {"stage": "checking", "after_s": 1}, "kicad_drc": {
        "unconnected": 0, "routing_errors": 0, "errors": 0}})
    assert done["ok"] and done["message"].startswith("You stopped the run while it was checking. No connection is open. All ")


# --- kicad-cli
SLEEP = [sys.executable, "-c", "import time; print('up', flush=True); time.sleep(DELAY); print('done')"]


def _sleep(s):
    return [x.replace("DELAY", str(s)) for x in SLEEP]


def _later(call, s=1.0):
    threading.Timer(s, call).start()


def test_a_stop_leaves_a_kicad_call_only_when_there_is_nothing_to_keep(capsys):
    def command(block):
        def inner():
            _later(lambda: signal.raise_signal(signal.SIGINT))
            with block():
                got = stop.run_child(_sleep(3), text=True, timeout=60)
            assert got.stdout.split() == ["up", "done"] and got.returncode == 0  # the final check goes on
            return 7
        return inner
    from contextlib import nullcontext
    t = time.monotonic()
    assert stop.guard(command(stop.interruptible)) == stop.EXIT and time.monotonic() - t < 2.9
    assert "There is no routed board yet" in capsys.readouterr().err
    assert stop.guard(command(nullcontext)) == 7
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler and not stop.requested()


def test_a_kicad_call_keeps_its_time_limit():
    def command():
        with pytest.raises(subprocess.TimeoutExpired) as e:
            stop.run_child(_sleep(60), text=True, timeout=1)
        assert e.value.timeout == 1
        return 0
    assert stop.guard(command) == 0


# --- schematic: attempts of placement and route
@pytest.fixture
def job(monkeypatch, tmp_path):
    state = SimpleNamespace(places=0, stop_at=None, out=tmp_path / "out", in_route=False)

    def place(args, out, *_, **__):
        state.places += 1
        out.mkdir(parents=True)
        if state.places == state.stop_at:
            signal.raise_signal(signal.SIGINT)
            time.sleep(5)
        (out / "b.kicad_pcb").write_text("(kicad_pcb)")
        return {"board": str(out / "b.kicad_pcb"), "outline_mm": [10, 20], "unplaced": [], "kicad_check": {"status": "passed"}}

    def route(argv):
        out = Path(argv[1])
        if state.in_route:
            signal.raise_signal(signal.SIGINT)
        out.mkdir(parents=True)
        (out / "b.kicad_pcb").write_text("(kicad_pcb)")
        (out / "report.json").write_text(json.dumps({"unrouted": 3, **({"stopped": stop.info()} if stop.requested() else {})}))
        return 2
    monkeypatch.setattr(cli, "_input_problem", lambda board: None)
    monkeypatch.setattr(cli, "_place", place)
    monkeypatch.setattr(router, "route", SimpleNamespace(main=route), raising=False)
    return state


def _schematic(job):
    code = cli.main(["auto", "b.kicad_sch", "-o", str(job.out), "--budget", "60s"])
    return code, json.loads((job.out / "report.json").read_text())


def test_a_stop_in_the_first_placement_has_no_result(job, capsys):
    job.stop_at = 1
    code, rep = _schematic(job)
    assert code == stop.EXIT and rep["best"] is None and rep["stopped"]["stage"] == "placing"
    assert rep["reason"] == "You stopped the run while it was placing the parts. There is no routed board yet."
    assert rep["reason"] in capsys.readouterr().out and [p.name for p in job.out.iterdir()] == ["report.json"]
    from copperway.ui.__main__ import compute_result
    page = compute_result(job.out, 1.0)
    assert page["verdict"] == "FAILED" and page["board"] is None and page["stopped"]


def test_a_stop_in_the_second_placement_keeps_the_first_route(job, capsys):
    job.stop_at = 2
    code, rep = _schematic(job)
    assert code == 2 and rep["unrouted"] == 3 and rep["stopped"] and Path(rep["output"]).is_file() and job.places == 2
    assert "3 connection(s) are open." in capsys.readouterr().out and not (job.out / "u55").exists()


def test_no_new_placement_starts_after_a_stop_in_the_route(job):
    job.in_route = True
    code, rep = _schematic(job)
    assert code == 2 and job.places == 1 and rep["stopped"] and not rep["clean"]


def test_a_report_line_only_while_the_run_goes_on(capsys):
    def command():
        with progress.run(60) as p:
            p.stage("routing", "x")
            stop.request()
            time.sleep(4 * stop.TICK_S)
        return 0
    assert stop.guard(command) == 0
    assert capsys.readouterr().out.count("Routing: Stopping. If there are finished tracks, Copperway keeps them") == 1
