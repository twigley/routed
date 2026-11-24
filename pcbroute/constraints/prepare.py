"""constraints (given or inferred) -> working copy + constraints_report.json (shared by constraints/route/auto)."""
from __future__ import annotations

import json
from pathlib import Path


def prepare(board: Path, constraints: str | None, out: Path) -> tuple[dict, dict]:
    """constraints (given or inferred) -> working copy + constraints_report.json"""
    from . import engine, infer, writeback
    facts = engine.board_facts(board)
    if constraints == "none":  # benchmarks: the board's own rules only, nothing inferred
        intent, origin = {}, "none"
    elif constraints:
        intent, origin = engine.load_intent(Path(constraints)), str(constraints)
    else:
        intent, origin = infer.infer(facts), "inferred (no -c given)"
    specs, rules, report = engine.derive(intent, facts)
    w = writeback.write_working_copy(board, specs, rules, out)
    rep = {"board": str(board), "constraints": origin, "stackup": {**facts.get("stackup", {}), **(intent.get("fab") or {})}, "work": {k: str(v) for k, v in w.items() if k in ("board", "pro", "dru")},
           "netclasses": w["netclasses"], "rules": report, "route_specs": engine.specs_json(specs),
           "via_necks": intent.get("via_necks", []),  # executor/via_neck.py
           "low_confidence": [r for r in report if r["confidence"] < engine.LOW_CONFIDENCE or r["flags"]]}
    (out / "constraints_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    return w, rep
