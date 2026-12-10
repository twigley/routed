"""constraints (given or inferred) -> working copy + constraints_report.json (shared by constraints/route/auto)."""
from __future__ import annotations

import json
from pathlib import Path


def prepare(board: Path, constraints: str | None, out: Path, fab: str | None = None) -> tuple[dict, dict]:
    """constraints (given or inferred) -> working copy + constraints_report.json"""
    from . import engine, infer, standards, writeback
    facts = engine.board_facts(board)
    if constraints == "none":  # benchmarks: the board's own rules only, nothing inferred
        intent, origin = {}, "none"
    elif constraints:
        intent, origin = engine.load_intent(Path(constraints)), str(constraints)
    else:
        intent, origin = infer.infer(facts), "inferred (no -c given)"
    specs, rules, report = engine.derive(intent, facts)
    profile = str(fab or (intent.get("fab") or {}).get("profile", "none" if constraints == "none" else "jlcpcb")).lower()
    floors = {} if profile == "none" else \
        standards.fab_floors(profile, facts["copper_layers"], facts["stackup"].get("outer_copper_mm"))
    for c in facts["pro"].get("net_settings", {}).get("classes", []):  # the router uses these sizes as given
        low = [f"{k} {c[k]} < {profile} {floors[m]}" for k, m in (("track_width", "min_track_width"),
               ("clearance", "min_clearance"), ("via_diameter", "min_via_diameter"),
               ("via_drill", "min_through_hole_diameter")) if m in floors and (c.get(k) or 1e9) < floors[m] - 1e-9]
        if low:
            report.append({"rule": "fab", "target": f"netclass {c['name']}", "value": None, "source": profile,
                           "confidence": 1.0, "flags": low})
    w = writeback.write_working_copy(board, specs, rules, out, floors)
    rep = {"board": str(board), "constraints": origin, "stackup": {**facts.get("stackup", {}), **(intent.get("fab") or {})}, "work": {k: str(v) for k, v in w.items() if k in ("board", "pro", "dru")},
           "netclasses": w["netclasses"], "rules": report, "route_specs": engine.specs_json(specs),
           "via_necks": intent.get("via_necks", []),  # executor/via_neck.py
           "fab": {"profile": profile, "floors_raised": w["floors_raised"]},
           "low_confidence": [r for r in report if r["confidence"] < engine.LOW_CONFIDENCE or r["flags"]]}
    (out / "constraints_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    return w, rep
