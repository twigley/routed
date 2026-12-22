"""Time limits for schematic placement, retries and the GPU router."""
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcbroute import cli, router
from pcbroute.ui.__main__ import compute_result


@pytest.fixture
def job(monkeypatch, tmp_path):
    state = SimpleNamespace(now=0.0, placement_s=1.25, route_s=0, missing=[], unrouted=0, budgets=[], out=tmp_path / "out")
    monkeypatch.setattr(time, "monotonic", lambda: state.now)

    def place(args, out, *args_, **kwargs):
        state.now += state.placement_s
        return {"board": str(out / "b.kicad_pcb"), "outline_mm": [10, 20], "unplaced": state.missing,
                "kicad_check": {"status": "passed"}}

    def route(argv):
        state.budgets.append(float(argv[argv.index("--budget") + 1]))
        state.now += state.route_s
        out = Path(argv[1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "b.kicad_pcb").write_text("(kicad_pcb)")
        (out / "report.json").write_text(json.dumps({"unrouted": state.unrouted}))
        return 2 if state.unrouted else 0

    monkeypatch.setattr(cli, "_place", place)
    monkeypatch.setattr(router, "route", SimpleNamespace(main=route), raising=False)
    return state


def run(job, budget, expected):
    assert cli.main(["auto", "b.kicad_sch", "-o", str(job.out), "--budget", budget]) == expected
    return json.loads((job.out / "report.json").read_text())


@pytest.mark.parametrize("seconds", [10, 60, 90])
def test_short_budget_includes_placement(job, seconds):
    rep = run(job, f"{seconds}s", 0)
    assert job.budgets == [(seconds - job.placement_s) / len(cli.PLACE_UTILS)]
    assert Path(rep["output"]).is_file()


@pytest.mark.parametrize("budget, attempts", [("0s", 0), ("1s", 1)])
def test_expired_without_route(job, budget, attempts, capsys):
    rep = run(job, budget, 2)
    assert rep["best"] is None and len(rep["attempts"]) == attempts and not job.budgets
    assert "budget" in rep["reason"].lower()
    assert rep["reason"] in capsys.readouterr().out
    assert cli.main(["report", str(job.out)]) == 0
    assert rep["reason"] in capsys.readouterr().out
    assert compute_result(job.out, job.now)["headline"] == rep["reason"]


def test_expiry_keeps_completed_attempt(job):
    job.unrouted, job.route_s = 2, 10
    rep = run(job, "10s", 2)
    assert len(rep["attempts"]) == 1 and rep["best"]["unrouted"] == 2
    assert Path(rep["output"]).is_file()


def test_unplaced_and_old_empty_report(job, capsys):
    job.missing = ["C1"]
    rep = run(job, "10s", 2)
    assert rep["best"] is None and not job.budgets
    assert "fit" in rep.pop("reason")
    (job.out / "report.json").write_text(json.dumps(rep))
    capsys.readouterr()
    assert cli.main(["report", str(job.out)]) == 0
    assert "placed" in capsys.readouterr().out
    assert compute_result(job.out, job.now)["verdict"] == "FAILED"


@pytest.mark.parametrize("check, missing, code, reason", [
    ({"status": "failed", "blocking_error_counts": {"shorting_items": 1}}, [], 2, "shorting_items=1"),
    ({"status": "passed"}, ["H1"], 2, "H1"),
    ({"status": "error", "error": "invalid DRC JSON"}, [], 1, "invalid DRC JSON"),
    (None, [], 1, "no valid KiCad result"),
])
def test_illegal_placement_never_reaches_router(job, monkeypatch, capsys, check, missing, code, reason):
    log = dict(board="b.kicad_pcb", outline_mm=[10, 20], unplaced=[], no_footprint=missing,
               kicad_check=check, parts=2, bottom=[], hpwl_mm=8)
    monkeypatch.setattr(cli, "_place", lambda *a, **kw: log)
    assert cli.main(["place", "b.kicad_sch", "-o", str(job.out)]) == code
    assert reason in capsys.readouterr().out
    report = run(job, "20s", code)
    assert not job.budgets and report["best"] is None and reason in report["reason"]
    assert report["attempts"][0]["kicad_check"] == check
    assert reason in report["attempts"][0]["placement_error"]


def test_retry_after_short_only_routes_valid_placement(job, monkeypatch):
    original = cli._place
    def place(*args, **kwargs):
        log = original(*args, **kwargs)
        if job.now == job.placement_s:
            log["kicad_check"] = {"status": "failed", "blocking_error_counts": {"shorting_items": 1}}
        return log
    monkeypatch.setattr(cli, "_place", place)
    report = run(job, "20s", 0)
    assert len(job.budgets) == 1 and len(report["attempts"]) == 2
    assert report["best"]["kicad_check"]["status"] == "passed"
    assert "route_wall_s" not in report["attempts"][0]


def test_nonblocking_drc_is_reported_and_auto_routes(job, monkeypatch, capsys):
    counts = {"footprint_type_mismatch": 2, "starved_thermal": 2}
    check = dict(status="failed", error_counts=counts, blocking_error_counts={}, nonblocking_error_counts=counts)
    log = dict(board="b.kicad_pcb", outline_mm=[10, 20], unplaced=[], no_footprint=[],
               kicad_check=check, parts=2, bottom=[], hpwl_mm=8)
    monkeypatch.setattr(cli, "_place", lambda *a, **kw: log)
    assert cli.main(["place", "b.kicad_sch", "-o", str(job.out), "--json"]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["kicad_check"] == check and "starved_thermal=2" in output.err
    report = run(job, "20s", 0)
    assert len(job.budgets) == 1 and report["best"]["kicad_check"] == check
    assert "footprint_type_mismatch=2" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["auto", "place"])
def test_placement_help_describes_drc_and_class_rules(command, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main([command, "--help"])
    assert exc.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "do not block routing" in help_text and "net class clearance" in help_text


@pytest.mark.parametrize("left, limit", [(300, 120), (1800, 600), (5000, 600), (60, 24), (20, 8)])
def test_placement_cutoff_is_a_share_of_the_time_left(left, limit):
    # 40 % of the time left, at most 600 s, and a third (up to 30 s) is always kept for the route
    assert cli._placement_cutoff(100.0, 100.0 + left) == pytest.approx(100.0 + limit, abs=0.1)


def test_auto_passes_the_placement_cutoff_to_the_placer(job, monkeypatch):
    seen = []
    original = cli._place
    monkeypatch.setattr(cli, "_place", lambda *a, **kw: (seen.append(kw["deadline"]), original(*a, **kw))[1])
    run(job, "300s", 0)
    assert seen[0] == pytest.approx(120.0)


@pytest.mark.parametrize("placement_s,switch,budgets", [
    (20.0, "1", [280 / 3, 500 / 6, 190 / 3]),  # quick placement: three attempts, as without the switch
    (80.0, "1", [220.0]),                      # slow placement: one route gets all the time that is left
    (80.0, "0", [220 / 3, 100 / 3])])          # switch off: the second placement leaves its route 33 s
def test_one_route_after_a_slow_placement_is_an_option(job, monkeypatch, placement_s, switch, budgets):
    monkeypatch.setenv("PCBROUTE_PLACE_ONE_ROUTE", switch)
    job.placement_s, job.unrouted = placement_s, 1
    original = router.route.main

    def route(argv):  # the route uses its whole allowance
        job.route_s = float(argv[argv.index("--budget") + 1])
        return original(argv)
    monkeypatch.setattr(router.route, "main", route)
    report = run(job, "300s", 2)
    assert job.budgets == pytest.approx(budgets)
    assert [a.get("one_route", False) for a in report["attempts"]][:1] == [placement_s == 80.0 and switch == "1"]
