"""Headless Claude planner (§8): failures + renders + current guides -> validated guides patch.

Call: `claude -p --model <haiku> --output-format json --json-schema <guides schema> --tools Read --add-dir <run>
--system-prompt-file SKILL.md --setting-sources "" --strict-mcp-config --no-session-persistence --max-budget-usd X`.
Measured (claude 2.1.330): the default model + default system prompt + user CLAUDE.md cost $0.38 for a trivial
call; Haiku with a replaced system prompt and no settings/MCP cost $0.00025. `structured_output` holds the
schema-validated object. Never blocks a run: any failure returns {"ok": False, ...} and routing continues.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import guides

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".claude" / "skills" / "pcbroute-plan" / "SKILL.md"
DEFAULT_MODEL = "haiku"


def _skill_text() -> str:
    t = SKILL.read_text(encoding="utf-8")
    return t.split("---", 2)[2] if t.startswith("---") else t  # drop the skill front-matter


def claude_exe() -> str | None:
    """The claude CLI: PATH first, then the native installer's ~/.local/bin (not on PATH in non-interactive
    SSH sessions, e.g. a remote benchmark machine)."""
    local = Path.home() / ".local" / "bin" / ("claude.exe" if sys.platform == "win32" else "claude")
    return shutil.which("claude") or (str(local) if local.exists() else None)


def available() -> bool:
    return claude_exe() is not None


def ask(run_dir: Path, model: str = DEFAULT_MODEL, budget_usd: float = 0.25, timeout: float = 600,
        retries: int = 1) -> dict:
    """run_dir must already hold failures.json, board.json, guides.current.json and the PNG renders."""
    run_dir = Path(run_dir).resolve()
    if not available():
        return {"ok": False, "error": "claude CLI not on PATH", "cost_usd": 0.0}
    files = sorted(p.name for p in run_dir.iterdir() if p.suffix in (".json", ".png"))
    prompt = (f"Run directory: {run_dir}\nFiles: {', '.join(files)}\n"
              "Read failures.json, board.json, guides.current.json and the renders, then return a guides patch "
              "that makes the unrouted connections routable. Keep the patch small and specific.")
    cost, errors, last = 0.0, [], None
    for attempt in range(retries + 1):
        p = prompt if not errors else prompt + "\nYour previous patch was invalid:\n" + "\n".join(errors[:10])
        out = run_claude(p, guides.SCHEMA, _skill_text(), run_dir, model, max(0.01, budget_usd - cost), timeout)
        if "error" in out:
            return {"ok": False, "error": out["error"], "cost_usd": cost}
        cost += float(out.get("total_cost_usd") or 0.0)
        last = out
        patch = out.get("structured_output")
        if out.get("is_error") or patch is None:
            return {"ok": False, "error": out.get("subtype") or "no structured output", "cost_usd": cost, "raw": out}
        errors = guides.validate(patch)
        if not errors:
            return {"ok": True, "patch": patch, "cost_usd": cost, "attempts": attempt + 1,
                    "usage": out.get("usage"), "model": list((out.get("modelUsage") or {}).keys())}
        if cost >= budget_usd:
            break
    return {"ok": False, "error": "invalid patch", "errors": errors, "cost_usd": cost, "raw": last}


def run_claude(prompt: str, schema: dict, system: str, run_dir: Path, model: str = DEFAULT_MODEL,
               budget_usd: float = 0.1, timeout: float = 600) -> dict:
    """One headless call, read-only tools on run_dir; returns claude's JSON result or {"error": ...}."""
    cmd = [claude_exe() or "claude", "-p", "--model", model, "--output-format", "json", "--json-schema", json.dumps(schema),
           "--tools", "Read", "--add-dir", str(run_dir), "--system-prompt", system,
           "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
           "--max-budget-usd", str(max(0.01, budget_usd)), prompt]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=run_dir)
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "agent timeout"}
    except (json.JSONDecodeError, OSError) as e:
        return {"error": f"agent output unreadable: {e}"}
