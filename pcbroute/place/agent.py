"""Optional Claude pass over the netlist: functional blocks, edge corrections, keep-apart pairs (skill
.claude/skills/pcbroute-place). Never blocks placement: any failure leaves the rule-based roles as they are."""
from __future__ import annotations

import json
from pathlib import Path

from ..agent import planner_agent
from .function import Roles
from .netlist import Netlist

SKILL = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "pcbroute-place" / "SKILL.md"
W_BLOCK = 1.5
_REFS = {"type": "array", "items": {"type": "string"}}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["blocks"],
    "properties": {
        "blocks": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["name", "refs"],
                                              "properties": {"name": {"type": "string"}, "refs": _REFS}}},
        "edge": _REFS, "not_edge": _REFS, "escape_room": _REFS,
        "apart": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["a", "b", "min_mm"],
                                             "properties": {"a": {"type": "string"}, "b": {"type": "string"},
                                                            "min_mm": {"type": "number"}, "why": {"type": "string"}}}},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
}


def summary(nl: Netlist, roles: Roles, board: dict | None = None) -> dict:
    parts = [{"ref": r, "value": p.value, "footprint": p.footprint, "kind": roles.kind[r],
              **({"owner": "{}.{}".format(*roles.owner[r])} if r in roles.owner else {})} for r, p in sorted(nl.parts.items())]
    nets = {n: ([f"{r}.{p}" for r, p in nodes] if len(nodes) <= 24 else f"{len(nodes)} pins")
            for n, nodes in nl.nets.items() if len(nodes) >= 2}
    return {**({"board": board} if board else {}), "parts": parts, "nets": nets,
            "ground_nets": sorted(roles.ground), "power_nets": sorted(roles.power)}


def merge(ans: dict, nl: Netlist, roles: Roles) -> list[str]:
    """Apply a validated answer to roles; returns warnings for anything dropped."""
    warn, known = [], set(nl.parts)
    for b in ans.get("blocks", []):
        refs = [r for r in b["refs"] if r in known]
        warn += [f"block {b['name']}: unknown {r}" for r in b["refs"] if r not in known]
        if len(refs) < 2:
            continue
        roles.blocks[b["name"]] = refs
        hub = max(refs, key=lambda r: len(nl.parts[r].pins))  # members pull toward the block's biggest part
        roles.pairs += [(r, "", hub, "", W_BLOCK) for r in refs if r != hub and r not in roles.owner]
    for r in ans.get("edge", []):
        (roles.edge.add(r) if r in known else warn.append(f"edge: unknown {r}"))
    for r in ans.get("not_edge", []):
        roles.edge.discard(r)
    if "escape_room" in ans:  # which ICs fan out widely (vs. sit under what they drive): design intent
        roles.escape = {r for r in ans["escape_room"] if r in known and roles.kind.get(r) == "ic"}
        warn += [f"escape_room: {r} is not a known IC" for r in ans["escape_room"] if r not in roles.escape]
    for a in ans.get("apart", []):
        if a["a"] in known and a["b"] in known and 0.5 <= a["min_mm"] <= 100:
            roles.apart.append((a["a"], a["b"], float(a["min_mm"])))
        else:
            warn.append(f"apart dropped: {a}")
    roles.notes += [str(n) for n in ans.get("notes", [])][:5]
    return warn


def refine(nl: Netlist, roles: Roles, run_dir: Path, model: str = planner_agent.DEFAULT_MODEL,
           budget_usd: float = 0.1, board: dict | None = None) -> dict:
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    if not planner_agent.available():
        return {"ok": False, "error": "claude CLI not on PATH", "cost_usd": 0.0}
    (run_dir / "netlist.json").write_text(json.dumps(summary(nl, roles, board), indent=1))
    t = SKILL.read_text(encoding="utf-8")
    system = t.split("---", 2)[2] if t.startswith("---") else t
    out = planner_agent.run_claude(f"Run directory: {run_dir}\nRead netlist.json and return the placement intent.",
                                   SCHEMA, system, run_dir, model, budget_usd)
    if "error" in out:
        return {"ok": False, "error": out["error"], "cost_usd": 0.0}
    cost = float(out.get("total_cost_usd") or 0.0)
    ans = out.get("structured_output")
    if out.get("is_error") or ans is None:
        return {"ok": False, "error": out.get("subtype") or "no structured output", "cost_usd": cost}
    (run_dir / "answer.json").write_text(json.dumps(ans, indent=1))
    return {"ok": True, "cost_usd": cost, "warnings": merge(ans, nl, roles)}
