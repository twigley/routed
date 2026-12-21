"""Fab violations affect auto success and attempt selection on both backends."""
import json
from pathlib import Path

import pytest

from pcbroute import cli
from pcbroute.ui.__main__ import compute_result


@pytest.fixture(params=["gpu", "portfolio"])
def run_auto(request, tmp_path, monkeypatch):
    router = request.param
    monkeypatch.setattr("pcbroute.executor.engine_client.engine_installed", lambda: True)
    monkeypatch.setattr("pcbroute.ui.__main__.win_path", str)
    calls = []

    def place(args, folder, *args_, **kwargs):
        folder.mkdir(parents=True, exist_ok=True)
        board = folder / "board.kicad_pcb"
        board.write_text("(kicad_pcb)")
        return {"board": str(board), "outline_mm": [10 + len(calls), 10], "unplaced": [],
                "kicad_check": {"status": "passed"}}

    def run(ext, fab, failures):
        def route(board, folder, profile):
            assert profile == fab
            calls.append(board)
            folder.mkdir(parents=True, exist_ok=True)
            dst = folder / board.name
            dst.write_text(f"attempt {len(calls)}")
            bad = len(calls) <= failures and fab != "none"
            rep = dict(output=str(dst), clean_pass=True, unrouted=0, drv=0, vias=0,
                       seconds=1, agent_cost_usd=0, kicad_cli={"unconnected": 0, "errors": 1, "clean": False})
            if bad:
                rep["fab"] = {"profile": fab, "violations": [
                    {"source": "input", "rule": "drill", "mm": 0.1, "limit": 0.2, "count": 1}]}
                if router == "gpu":
                    rep["result"] = {"ok": False, "message": "NOT READY TO ORDER"}
            if router == "portfolio":
                (folder.parent / "report.json").write_text(json.dumps(rep))
            return rep

        monkeypatch.setattr(cli, "_place", place)
        monkeypatch.setattr(cli, "_route_gpu", lambda b, out, budget, fab, *_, **__: route(b, out, fab))
        monkeypatch.setattr("pcbroute.auto.run_auto", lambda b, out, **kw: route(b, out / "best", kw["fab"]))
        src = tmp_path / f"board.kicad_{ext}"
        src.write_text("(kicad_pcb)")
        out = tmp_path / "out"
        rc = cli.main(["auto", str(src), "-o", str(out), "--router", router, "--fab", fab])
        rep = json.loads((out / "report.json").read_text())
        return rc, rep, compute_result(out, 1), len(calls)

    return run


@pytest.mark.parametrize("ext", ["pcb", "sch"])
@pytest.mark.parametrize("fab,expected", [("jlcpcb", 2), ("none", 0)])
def test_input_fab_violation(run_auto, ext, fab, expected, capsys):
    rc, rep, ui, _ = run_auto(ext, fab, failures=10)
    assert rc == expected
    assert cli.labels(rep) == dict(connected=True, router_clean=True, board_clean=False, fab_ok=expected == 0)
    if ext == "sch":
        assert rep["clean"] == rep["best"]["clean"] == (expected == 0)
    assert ui["fab_ok"] == (expected == 0)
    assert ("NOT READY TO ORDER" in ui["headline"]) == (expected == 2)
    assert ("NOT READY TO ORDER" in capsys.readouterr().out) == (expected == 2)


def test_larger_fab_clean_board_wins_and_stops_retries(run_auto):
    rc, rep, ui, count = run_auto("sch", "jlcpcb", failures=1)
    assert rc == 0 and count == 2
    assert [a["clean"] for a in rep["attempts"]] == [False, True]
    assert rep["best"] == rep["attempts"][1]
    assert rep["fab_ok"] and ui["fab_ok"]
    assert Path(rep["output"]).read_text() == "attempt 2"
