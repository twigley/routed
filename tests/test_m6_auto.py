"""M6: `auto` runs unattended; agent escalation is optional and never blocks (fake agent, no API cost)."""
import json
import shutil
from pathlib import Path

import pytest

from pcbroute import auto
from pcbroute.agent import planner_agent
from pcbroute.executor.engine_client import engine_paths

FIX = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(),
                                reason="engine not built")


def _blocked_board(tmp_path) -> Path:
    """Channel board: net A cannot pass on F.Cu under a 1.0 mm keep-away (see test_m1)."""
    text = (FIX / "clearance/clearance.kicad_pcb").read_text() \
        .replace('(at 110 101.5)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 103.85)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace('(at 110 106)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 96.15)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace("(start 90 90) (end 130 110)", "(start 90 92) (end 130 108)")
    b = tmp_path / "in" / "ch.kicad_pcb"
    b.parent.mkdir(parents=True)
    b.write_text(text)
    shutil.copy(FIX / "clearance/clearance.kicad_pro", b.with_suffix(".kicad_pro"))
    (tmp_path / "c.yaml").write_text("keepaway: [{a: A, b: B, min_mm: 1.0}]\n")
    return b


def test_auto_without_agent_completes(tmp_path):
    b = _blocked_board(tmp_path)
    rep = auto.run_auto(b, tmp_path / "out", constraints=str(tmp_path / "c.yaml"), budget_s=120, workers=2, k=2,
                        agent=False, verify=False)
    assert not rep["clean_pass"] and Path(rep["output"]).exists() and rep["agent_cost_usd"] == 0
    assert (tmp_path / "out/report.json").exists() and rep["failures"]
    assert b.read_text() == _blocked_board(tmp_path / "again").read_text()  # original untouched


def test_auto_agent_failure_never_blocks(tmp_path, monkeypatch):
    b = _blocked_board(tmp_path)
    calls = []
    monkeypatch.setattr(planner_agent, "available", lambda: True)
    monkeypatch.setattr(planner_agent, "ask", lambda rd, **kw: calls.append(rd) or {"ok": False, "error": "boom", "cost_usd": 0.01})
    rep = auto.run_auto(b, tmp_path / "out", constraints=str(tmp_path / "c.yaml"), budget_s=180, workers=2, k=2,
                        agent_rounds=2, verify=False)
    assert len(calls) == 2 and rep["agent_cost_usd"] == pytest.approx(0.02)
    rd = calls[0]
    assert {"failures.json", "board.json", "guides.current.json", "connectivity.png"} <= {p.name for p in Path(rd).iterdir()}
    assert json.loads((Path(rd) / "failures.json").read_text())[0]["net_name"] == "A"


def test_auto_applies_valid_agent_patch(tmp_path, monkeypatch):
    b = _blocked_board(tmp_path)
    patch = {"version": 1, "notes": "try shove first", "nets": {"A": {"order": 1, "mode_pref": "shove"}}}
    monkeypatch.setattr(planner_agent, "available", lambda: True)
    monkeypatch.setattr(planner_agent, "ask", lambda rd, **kw: {"ok": True, "patch": patch, "cost_usd": 0.003})
    rep = auto.run_auto(b, tmp_path / "out", constraints=str(tmp_path / "c.yaml"), budget_s=180, workers=2, k=2,
                        agent_rounds=1, verify=False)
    agent_phase = [p for p in rep["phases"] if p["phase"] == "agent"]
    assert agent_phase and agent_phase[0]["ok"] and agent_phase[0]["notes"] == "try shove first"
    assert json.loads((tmp_path / "out/guides.final.json").read_text())["nets"]["A"]["mode_pref"] == "shove"
