"""Progress of a run in plain words: the text, the events for the web page, and what the router reports."""
import json
import subprocess
import sys

import pytest

from pcbroute import progress


@pytest.fixture
def clock(monkeypatch):
    t = {"now": 100.0}
    monkeypatch.setattr(progress.time, "monotonic", lambda: t["now"])
    monkeypatch.delenv(progress.ENV, raising=False)
    return t


def test_a_connection_in_conflict_is_not_settled():
    assert progress.counts_text(112, 125, 13, 0) == "112 of 125 connections settled, 13 still competing for space"
    assert progress.counts_text(110, 125, 13, 2).endswith("13 still competing for space, 2 without a path")
    assert progress.counts_text(125, 125, 0, 0) == "all 125 connections settled"


def test_text_says_stage_time_and_next_step(clock, capsys):
    p = progress.Progress(600)
    clock["now"] += 65
    p.stage("routing", "finding a first path for each of 125 connections")
    clock["now"] += 600
    p.stage("checking", "running KiCad's DRC")
    assert capsys.readouterr().out.splitlines() == [
        "[1:05 of 10:00] Routing: finding a first path for each of 125 connections. "
        "Next: move the tracks that compete for the same space.",
        "[11:05 past the 10:00 limit] Checking: running KiCad's DRC. Next: the result."]
    assert progress.clock(3725) == "1:02:05"


def test_rounds_do_not_flood_the_output(clock, capsys):
    p, calls = progress.Progress(600), []
    for k in range(1000):  # 100 rounds a second
        p.counts("resolving", lambda: calls.append(k) or (k % 7, 10, 10 - k % 7, 0))
        clock["now"] += 0.01
    assert len(calls) <= 21 and 1 <= len(capsys.readouterr().out.splitlines()) <= 3


def test_events_only_on_request(clock, capsys, monkeypatch):
    p = progress.Progress(60)
    p.stage("reading", "loading x")
    assert progress.PREFIX not in capsys.readouterr().out
    monkeypatch.setenv(progress.ENV, "json")
    p.counts("resolving", (8, 10, 1, 1))
    text, line = capsys.readouterr().out.splitlines()
    e = progress.parse(line)
    assert progress.parse(text) is None and progress.parse(progress.PREFIX + "{bro") is None
    assert (e["stage"], e["settled"], e["competing"], e["no_path"], e["total"], e["budget_s"]) == ("resolving", 8, 1, 1, 10, 60)


def test_one_progress_for_the_whole_command():
    assert progress.current() is None
    with progress.run(600) as outer, progress.run(100) as inner:
        assert inner is outer and inner.budget_s == 600  # the router's share does not replace the user's limit
    assert progress.current() is None


class Spy:
    attempts = 1

    def __init__(self):
        self.seen = []

    def stage(self, stage, message, counts=None, next=None):
        self.seen.append((stage, counts))

    def counts(self, stage, get):
        self.seen.append((stage, get() if callable(get) else get))


def test_router_reports_stages_and_keeps_its_log(tmp_path):
    from pcbroute.router import board as bmod
    from pcbroute.router.route import Router
    from test_router import _board
    spy, log = Spy(), []
    r = Router(bmod.load(_board(tmp_path)), 0.1, "cpu")
    rep = r.run(iters=10, budget_s=60, log=log.append, progress=spy)
    stages = [s for s, _ in spy.seen]
    assert stages[0] == "routing" and stages[-1] == "finishing" and stages.index("finishing") == len(stages) - 1
    assert [x for x in log if "iter" in x] == rep["rounds"]
    assert set(rep["rounds"][0]) == {"iter", "routed", "of", "conflicted", "failed", "s"}
    for _, c in spy.seen:
        assert c is None or c[0] + c[2] + c[3] == c[1]
    assert spy.seen[-1][1] == (rep["connections"] - rep["unrouted"], rep["connections"], 0, rep["unrouted"])


@pytest.mark.parametrize("flags", [[], ["--json"]])
def test_auto_output_is_words_and_json_stdout_is_clean(tmp_path, flags):
    """The real command with the real router on a small board, KiCad's DRC replaced by an empty result."""
    from test_router import _board
    board = _board(tmp_path)
    code = ("import sys; from pcbroute import cli; from pcbroute.verify import drc_kicad as d; "
            "d.run_drc = lambda *a, **k: d.parse_drc_json({}); sys.exit(cli.main(sys.argv[1:]))")
    run = subprocess.run([sys.executable, "-c", code, "auto", str(board), "-o", str(tmp_path / "out"), "--router", "gpu",
                          "--rip-existing", "--budget", "60s", *flags], capture_output=True, text=True, timeout=300)
    text = run.stderr if flags else run.stdout
    assert "] Reading the board: " in text, run.stderr
    assert text.index("Reading the board") < text.index("] Routing: ") < text.index("] Finishing: ") < text.index("] Checking: ")
    assert "{'iter'" not in text and "Rules(" not in text and '{"connections"' not in text and progress.PREFIX not in text
    if flags:
        assert json.loads(run.stdout)["router"] == "gpu"
    assert json.loads((tmp_path / "out" / "best" / "report.json").read_text())["rounds"]
