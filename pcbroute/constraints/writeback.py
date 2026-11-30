"""Write derived rules into a working copy of the project so PNS and DRC enforce them natively (§5.4).

work/<stem>.kicad_pcb  KiCad 9 copy for the engine (down-converted if the input is KiCad 10)
work/<stem>.kicad_pro  + one `prt_*` netclass per distinct derived rule set (only derived fields set,
                       so everything else falls through to the user's classes), assigned by exact-name pattern
work/<stem>.kicad_dru  user's rules + keep-away (clearance) and length-group (skew) rules
The engine was patched to load <project>.kicad_dru for routing (third_party/patches), so both files bind PNS.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..io.downconvert import downconvert_file
from .engine import RouteSpec

PREFIX = "prt_"


def _quote(name: str) -> str:
    # shortcut: names containing ' are not escaped (KiCad's expression escaping is undocumented); flagged upstream
    return f"'{name}'"


def netclasses_for(specs: dict[str, RouteSpec], priority: int) -> tuple[list[dict], list[dict]]:
    groups: dict[tuple, list[str]] = {}
    for n, s in sorted(specs.items()):
        key = (s.width_mm, s.clearance_mm, s.diff_gap_mm if s.diff_partner else None)
        if any(v is not None for v in key):
            groups.setdefault(key, []).append(n)
    classes, patterns = [], []
    for i, ((w, c, gap), members) in enumerate(groups.items()):
        nc = {"name": f"{PREFIX}{i}_" + re.sub(r"[^A-Za-z0-9_+-]", "_", members[0].strip("/"))[:24], "priority": priority}
        if w is not None:
            nc["track_width"] = w
        if c is not None:
            nc["clearance"] = c
        if gap is not None:
            nc["diff_pair_gap"] = gap
            if w is not None:
                nc["diff_pair_width"] = w
        classes.append(nc)
        patterns += [{"netclass": nc["name"], "pattern": m} for m in members]
    return classes, patterns


def drop_rules(dru: str, token: str) -> str:
    """The user's rules minus every (rule ...) containing token: the 9.0.8 engine rejects newer layer names such as
    "?.Silkscreen" (JLCPCB's template) and then loads no rules at all. Those are silkscreen / text rules."""
    out, i = [], 0
    for m in re.finditer(r"\(rule\b", dru):
        if m.start() < i:
            continue
        depth, q, j = 0, False, m.start()
        for j in range(m.start(), len(dru)):  # matching paren, ignoring parens inside "strings"
            ch = dru[j]
            q = (not q) if ch == '"' else q
            depth += (ch == "(") - (ch == ")") if not q else 0
            if depth == 0:
                break
        if token in dru[m.start():j + 1]:
            out.append(dru[i:m.start()])
            i = j + 1
    return "".join(out) + dru[i:]


def dru_rules(rules: list[dict]) -> str:
    out = []
    for r in rules:
        if r["kind"] == "keepaway":
            a, b = _quote(r["a"]), _quote(r["b"])
            cond = f"(A.NetName == {a} && B.NetName == {b}) || (A.NetName == {b} && B.NetName == {a})"
            out.append(f'(rule "{PREFIX}keepaway_{len(out)}"\n\t(condition "{cond}")\n'
                       f'\t(constraint clearance (min {r["min_mm"]}mm)))')
        elif r["kind"] == "skew" and r["nets"]:
            cond = " || ".join(f"A.NetName == {_quote(n)}" for n in r["nets"])
            out.append(f'(rule "{PREFIX}skew_{r["name"]}"\n\t(condition "{cond}")\n'
                       f'\t(constraint skew (max {r["max_mm"]}mm)))')
    return "\n".join(out)


def write_working_copy(board: Path, specs: dict[str, RouteSpec], rules: list[dict], out_dir: Path,
                       floors: dict | None = None) -> dict:
    """floors: board-setup minimums (fab profile); each only ever raises the board's own value."""
    board = Path(board)
    work = Path(out_dir) / "work"
    work.mkdir(parents=True, exist_ok=True)
    wb = work / board.name
    if downconvert_file(board, wb)["converted"] is False:
        shutil.copy(board, wb)  # already KiCad 9: byte copy, no reformatting

    pro_src = board.with_suffix(".kicad_pro")
    pro = json.loads(pro_src.read_text(encoding="utf-8")) if pro_src.exists() else \
        {"meta": {"version": 3}, "net_settings": {"classes": [], "meta": {"version": 4}}}
    pro.setdefault("meta", {})["filename"] = wb.with_suffix(".kicad_pro").name
    ns = pro.setdefault("net_settings", {})
    ns["classes"] = [c for c in ns.get("classes", []) if not c["name"].startswith(PREFIX)]
    ns["netclass_patterns"] = [p for p in ns.get("netclass_patterns") or [] if not p["netclass"].startswith(PREFIX)]
    user_prios = [c.get("priority", 0) for c in ns["classes"] if c["name"] != "Default"]
    classes, patterns = netclasses_for(specs, min(user_prios, default=0) - 1)  # lower number wins
    if not any(c["name"] == "Default" for c in ns["classes"]):
        ns["classes"].insert(0, {"name": "Default", "priority": 2147483647})
    ns["classes"] += classes
    ns["netclass_patterns"] += patterns
    mins = pro.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    raised = {k: [mins.get(k), v] for k, v in (floors or {}).items() if (mins.get(k) or 0) < v}
    mins.update({k: v for k, (_, v) in raised.items()})
    wb.with_suffix(".kicad_pro").write_text(json.dumps(pro, indent=2), encoding="utf-8")

    dru_src = board.with_suffix(".kicad_dru")
    user_dru = drop_rules(dru_src.read_text(encoding="utf-8"), "?.") if dru_src.exists() else "(version 1)\n"
    ours = dru_rules(rules)
    (work / wb.with_suffix(".kicad_dru").name).write_text(
        user_dru.rstrip() + ("\n\n# --- pcbroute derived rules ---\n" + ours + "\n" if ours else "\n"),
        encoding="utf-8")
    return {"board": wb, "pro": wb.with_suffix(".kicad_pro"), "dru": wb.with_suffix(".kicad_dru"),
            "netclasses": classes, "dru_rules": ours.count("(rule "), "floors_raised": raised}
