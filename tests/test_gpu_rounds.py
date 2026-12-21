"""Claude routing rounds, `revise` and `plan` with the GPU router (pcbroute/router/rounds.py). Claude is never called:
planner_agent.run_claude and available are mocked. On CPU, no engine."""
import json
from pathlib import Path

import pytest

from pcbroute import cli
from pcbroute.agent import planner_agent
from pcbroute.router import guides as gmod
from pcbroute.router import rounds
from tests.test_via_neck import bus_board

PATCH = {"version": 1, "notes": "A first", "nets": {"A": {"order": 1, "via_regions": [{"center": [12, 4], "radius": 1}]}}}


@pytest.fixture
def claude(monkeypatch):
    """A fake claude CLI: answers with the patches in `answers`, in turn, and records each call."""
    state = {"answers": [], "calls": []}

    def run(prompt, schema, system, run_dir, model, budget, timeout):
        state["calls"].append({"prompt": prompt, "schema": schema, "files": sorted(p.name for p in Path(run_dir).iterdir())})
        return {"structured_output": state["answers"].pop(0) if state["answers"] else PATCH, "total_cost_usd": 0.01}
    monkeypatch.setattr(planner_agent, "run_claude", run)
    monkeypatch.setattr(planner_agent, "available", lambda: True)
    return state


@pytest.fixture
def no_claude(monkeypatch):
    monkeypatch.setattr(planner_agent, "available", lambda: False)
    monkeypatch.setattr(planner_agent, "run_claude", lambda *a, **k: pytest.fail("Claude was called"))


def test_the_planner_schema_has_no_key_that_the_router_refuses():
    fields = gmod.SCHEMA["properties"]["nets"]["additionalProperties"]["properties"]
    assert set(fields) == gmod.NET_KEYS and not set(fields) & set(gmod.REFUSED)
    assert gmod.problems(PATCH) == []
    assert gmod.merge({"version": 1, "nets": {"A": {"order": 3}, "B": {"order": 2}}}, PATCH)["nets"] == \
        {"A": {"order": 1, "via_regions": [{"center": [12, 4], "radius": 1}]}, "B": {"order": 2}}


def test_ask_checks_the_patch_and_asks_again(tmp_path, claude):
    (tmp_path / "failures.json").write_text("[]")
    claude["answers"] = [{"version": 1, "nets": {"A": {"mode_pref": "shove"}, "Z": {"order": 1}}}, PATCH]
    ans = rounds.ask(tmp_path, ["A", "B"])
    assert ans["ok"] and ans["patch"] == PATCH and ans["attempts"] == 2 and ans["cost_usd"] == pytest.approx(0.02)
    again = claude["calls"][1]["prompt"]
    assert "mode_pref" in again and 'nets."Z": no such net' in again
    assert claude["calls"][0]["schema"] is gmod.SCHEMA


def test_ask_without_claude(tmp_path, no_claude):
    assert rounds.ask(tmp_path, ["A"]) == {"ok": False, "error": rounds.NO_CLAUDE, "cost_usd": 0.0}


def test_strip_nets_keeps_locked_copper_and_other_nets(tmp_path):
    p = bus_board(tmp_path)
    text = p.read_text()
    p.write_text(text[:-1] + ' (segment (start 9 4) (end 12 4) (width 0.25) (layer "F.Cu") (net 1) (uuid "a"))'
                 ' (segment (locked yes) (start 9 8) (end 12 8) (width 0.25) (layer "F.Cu") (net 1) (uuid "b"))'
                 ' (via (at 12 4) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "c"))'
                 ' (segment (start 9 8) (end 12 8) (width 0.25) (layer "F.Cu") (net 2) (uuid "d")))')
    assert rounds.strip_nets(p, tmp_path / "s" / p.name, {"A"}) == 2
    out = (tmp_path / "s" / p.name).read_text()
    assert '"a"' not in out and '"c"' not in out and '"b"' in out and '"d"' in out
    assert (tmp_path / "s" / p.with_suffix(".kicad_pro").name).exists()


def test_the_run_folder_needs_no_engine(tmp_path):
    p = bus_board(tmp_path)
    rep = {"open_connections": [{"net": "A", "ends": [
        {"kind": "pad", "x": 10, "y": 4, "layer": "F.Cu", "description": "Pad 1 [A] of A1 on F.Cu"},
        {"kind": "pad", "x": 14, "y": 4, "layer": "B.Cu", "description": "Pad 1 [A] of A2 on B.Cu"}]}]}
    f = rounds.failures(rep, p)
    assert f == [{"net_name": "A", "from": [10, 4, "F.Cu"], "to": [14, 4, "B.Cu"],
                  "what": ["Pad 1 [A] of A1 on F.Cu", "Pad 1 [A] of A2 on B.Cu"], "length_mm": 4.0,
                  "corridor": [9, 3, 15, 5], "blocking_nets": []}]
    bj = rounds.board_json(p)
    assert bj["copper_layers"] == ["F.Cu", "B.Cu"] and bj["bbox_mm"] == [0, 0, 20, 12]
    assert bj["nets"]["A"]["pads"][0] == [10.0, 4.0, "F.Cu", "A1.1"]
    names = sorted(x.name for x in rounds.render(p, tmp_path / "r", f))
    assert names == ["connectivity.png", "layer_B_Cu.png", "layer_F_Cu.png"]


def _rep(path, unrouted, drv=0):
    return {"clean_pass": unrouted == 0 and not drv, "unrouted": unrouted, "drv": drv, "output": str(path),
            "report": {"open_connections": [{"net": "A", "ends": [{"x": 10, "y": 4, "layer": "F.Cu"},
                                                                  {"x": 14, "y": 4, "layer": "B.Cu"}]}] * unrouted}}


@pytest.mark.parametrize("after, kept", [(0, True), (3, False)], ids=["better", "worse"])
def test_a_round_keeps_only_a_better_result(tmp_path, claude, after, kept):
    p = bus_board(tmp_path)
    seen = []

    def route(board, out, seconds, gfile):
        seen.append((board, json.loads(Path(gfile).read_text())))
        return _rep(out / board.name, after)
    res = rounds.run_rounds(_rep(p, 1), tmp_path / "work", route, 600, rounds=1, say=lambda m: None)
    assert (res["best"]["unrouted"] == 0) == kept and res["rounds"][0]["better"] == kept
    (board, g), = seen
    assert board == tmp_path / "work" / "agent0" / "input" / p.name and g["nets"] == PATCH["nets"]
    rd = tmp_path / "work" / "agent0"
    assert {"failures.json", "board.json", "guides.current.json", "patch.json", "layer_F_Cu.png"} <= \
        {x.name for x in rd.iterdir()}
    assert {"failures.json", "board.json", "connectivity.png"} <= set(claude["calls"][0]["files"])


def test_rounds_stop_when_clean_and_skip_without_claude(tmp_path, claude, monkeypatch):
    p = bus_board(tmp_path)
    route = lambda *a: pytest.fail("routed again")  # noqa: E731
    assert rounds.run_rounds(_rep(p, 0), tmp_path, route, 600)["rounds"] == []
    monkeypatch.setattr(planner_agent, "available", lambda: False)
    said = []
    res = rounds.run_rounds(_rep(p, 2), tmp_path, route, 600, say=said.append)
    assert res["rounds"] == [{"skipped": rounds.NO_CLAUDE}] and "Claude routing rounds are skipped" in said[0]


# --- the commands
@pytest.fixture
def gpu_stub(monkeypatch):
    calls = []

    def gpu(b, out, budget, fab="jlcpcb", keep="locked", constraints=None, guides=None):
        calls.append({"board": Path(b), "budget": budget, "keep": keep, "guides": guides, "constraints": constraints})
        out.mkdir(parents=True, exist_ok=True)
        (out / Path(b).name).write_bytes(Path(b).read_bytes())
        return _rep(out / Path(b).name, 1 if len(calls) == 1 else 0)
    monkeypatch.setattr(cli, "_route_gpu", gpu)
    return calls


def test_auto_agent_without_claude_routes_once_with_the_whole_budget(tmp_path, gpu_stub, no_claude, capsys):
    p = bus_board(tmp_path)
    rc = cli.main(["auto", str(p), "-o", str(tmp_path / "out"), "-c", "none", "--agent", "--budget", "10m"])
    assert rc == 2 and len(gpu_stub) == 1 and gpu_stub[0]["budget"] == 600
    assert "Claude routing rounds are skipped" in capsys.readouterr().err
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["agent"]["rounds"] == [{"skipped": rounds.NO_CLAUDE}] and "report" not in rep


def test_auto_without_agent_never_asks_claude(tmp_path, gpu_stub, claude):
    p = bus_board(tmp_path)
    cli.main(["auto", str(p), "-o", str(tmp_path / "out"), "-c", "none"])
    assert len(gpu_stub) == 1 and claude["calls"] == []


def test_auto_agent_routes_a_round_and_publishes_the_better_board(tmp_path, gpu_stub, claude):
    p = bus_board(tmp_path)
    rc = cli.main(["auto", str(p), "-o", str(tmp_path / "out"), "-c", "none", "--agent", "--agent-rounds", "2",
                   "--budget", "10m"])
    assert rc == 0 and len(gpu_stub) == 2 and len(claude["calls"]) == 1
    first, again = gpu_stub
    assert first["budget"] == 300 and again["keep"] == "all" and again["guides"].endswith("guides.yaml")
    assert again["board"].parent.name == "input"
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["unrouted"] == 0 and rep["agent"]["rounds"][0]["better"]
    assert (tmp_path / "out" / "best" / p.name).exists()


def test_revise_routes_a_gpu_run_again_without_the_engine(tmp_path, gpu_stub, no_claude, capsys):
    p = bus_board(tmp_path)
    cli.main(["auto", str(p), "-o", str(tmp_path / "out"), "-c", "none"])
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {A: {order: 1}}\n")
    assert cli.main(["revise", str(tmp_path / "out"), "--guides", str(tmp_path / "g.yaml")]) == 0
    again = gpu_stub[-1]
    assert again["keep"] == "all" and again["board"] == tmp_path / "out" / "revise-0" / "input" / p.name
    assert "was 1" in capsys.readouterr().out
    (tmp_path / "bad.yaml").write_text("version: 1\nnets: {A: {mode_pref: shove}}\n")
    assert cli.main(["revise", str(tmp_path / "out"), "--guides", str(tmp_path / "bad.yaml")]) == 1


def test_plan_without_claude_writes_board_json_and_says_why(tmp_path, no_claude, capsys):
    p = bus_board(tmp_path)
    assert cli.main(["plan", str(p), "-o", str(tmp_path / "plan")]) == 1
    assert "A" in json.loads((tmp_path / "plan" / "board.json").read_text())["nets"]
    assert "the Claude CLI (claude) was not found" in capsys.readouterr().err
