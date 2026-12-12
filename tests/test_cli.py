"""CLI contract (docs/design/V5_DECISION.md, project review finding 1): router selection honoured, unsupported options
refused, one set of result words for every backend. Backends are stubbed: these test dispatch, not routing."""
import json

import pytest

from pcbroute import cli

BOARD = '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {copper})'
TRACK = '(segment (start 0 0) (end 1 0) (width 0.2) (layer "F.Cu") (net 1))'


def _gpu_rep(unrouted=0, errors=0, routing_errors=0):
    return {"clean_pass": unrouted == 0 and not routing_errors, "unrouted": unrouted, "drv": routing_errors,
            "output": "x", "kicad_cli": {"unconnected": unrouted, "errors": errors, "routing_errors": routing_errors}}


@pytest.fixture
def board(tmp_path):
    def make(copper=""):
        b = tmp_path / "b.kicad_pcb"
        b.write_text(BOARD.format(copper=copper))
        return b
    return make


@pytest.fixture
def stubs(monkeypatch):
    calls = {"gpu": [], "portfolio": []}

    def gpu(b, out, budget, fab="jlcpcb"):
        calls["gpu"].append(b)
        out.mkdir(parents=True, exist_ok=True)
        (out / b.name).write_bytes(b.read_bytes())
        return _gpu_rep(errors=3)

    def portfolio(b, out, **kw):
        calls["portfolio"].append(b)
        return {"clean_pass": True, "unrouted": 0, "drv": 0, "output": "x", "vias": 0, "agent_cost_usd": 0,
                "seconds": 1, "kicad_cli": {"unconnected": 0, "errors": 0, "clean": True}}
    monkeypatch.setattr(cli, "_route_gpu", gpu)
    monkeypatch.setattr("pcbroute.auto.run_auto", portfolio)
    monkeypatch.setattr("pcbroute.executor.engine_client.engine_installed", lambda: True)  # the stub stands in for it
    return calls


def test_board_input_honours_router_gpu(board, stubs, tmp_path, capsys):
    rc = cli.main(["auto", str(board()), "-o", str(tmp_path / "out"), "--router", "gpu", "-c", "none"])
    assert stubs["gpu"] and not stubs["portfolio"]  # was silently ignored: portfolio ran
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["router"] == "gpu" and rep["router_clean"] and rep["board_clean"] is False  # 3 non-router DRC errors
    assert rc == 0 and "ROUTER CLEAN (board DRC has errors)" in capsys.readouterr().out


def test_board_input_defaults_to_gpu(board, stubs, tmp_path):
    assert cli.main(["auto", str(board()), "-o", str(tmp_path / "out"), "-c", "none", "--no-agent"]) == 0
    assert stubs["gpu"] and not stubs["portfolio"]


def test_rules_file_without_router_choice_falls_back_to_portfolio(board, stubs, tmp_path, capsys):
    assert cli.main(["auto", str(board()), "-o", str(tmp_path / "out"), "-c", "rules.yaml", "--no-agent"]) == 0
    assert stubs["portfolio"] and not stubs["gpu"] and "older (KiCad engine) router" in capsys.readouterr().err


@pytest.mark.parametrize("extra, copper, why", [
    (["--rip-existing"], TRACK, None),
    ([], TRACK, "existing tracks"),
    (["-c", "rules.yaml", "--rip-existing"], "", "--constraints"),
    (["--guides", "g.yaml", "--rip-existing"], "", "--guides"),
])
def test_gpu_refuses_what_it_cannot_honour(board, stubs, tmp_path, capsys, extra, copper, why):
    rc = cli.main(["auto", str(board(copper)), "-o", str(tmp_path / "out"), "--router", "gpu"] + extra)
    if why is None:
        assert rc == 0 and stubs["gpu"]
    else:
        assert rc == 1 and not stubs["gpu"] and why in capsys.readouterr().err


def test_result_words():
    assert cli.labels(_gpu_rep()) == {"connected": True, "router_clean": True, "board_clean": True, "fab_ok": True}
    assert cli.labels(_gpu_rep(errors=2)) == {"connected": True, "router_clean": True, "board_clean": False, "fab_ok": True}
    assert cli.labels(_gpu_rep(routing_errors=1, errors=1))["router_clean"] is False
    assert cli.labels(_gpu_rep(unrouted=3)) == {"connected": False, "router_clean": False, "board_clean": False, "fab_ok": True}
    assert cli.labels({"unrouted": 0, "drv": 0})["board_clean"] is None  # kicad-cli did not run


def test_revise_refuses_a_run_it_cannot_use(tmp_path, capsys):
    (tmp_path / "report.json").write_text(json.dumps({"router": "gpu", "output": "x"}))
    assert cli.main(["revise", str(tmp_path), "--guides", "g.yaml"]) == 1
    assert "revise needs" in capsys.readouterr().err


def test_report_reads_every_backend_the_same_way(tmp_path, capsys):
    (tmp_path / "report.json").write_text(json.dumps({"router": "gpu", "output": "x", **_gpu_rep(errors=0)}))
    assert cli.main(["report", str(tmp_path)]) == 0
    assert "BOARD CLEAN" in capsys.readouterr().out


@pytest.mark.parametrize("flags,agent", [([], False), (["--agent"], True), (["--no-agent"], False)])
@pytest.mark.parametrize("cmd", ["auto", "place"])
def test_claude_is_opt_in(monkeypatch, cmd, flags, agent):
    seen = []
    monkeypatch.setattr(cli, f"_cmd_{cmd}", lambda args: seen.append(args.agent) or 0)
    assert cli.main([cmd, "x.kicad_sch", *flags]) == 0
    assert seen == [agent]
