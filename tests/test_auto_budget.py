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
        return {"board": str(out / "b.kicad_pcb"), "outline_mm": [10, 20], "unplaced": state.missing}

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
