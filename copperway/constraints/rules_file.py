"""The rules file (`-c rules.yaml`) for our GPU router.

The file has the schema of `constraints/derive_rules.py`. This module checks the file,
applies it to the router's rules (`router/board.py` calls `apply`), writes the rules into the output project, and
checks the routed board. Each key is used, mapped to a router mechanism, or refused with a message that names it:

  fab.profile                 the fab, if `--fab` is not given
  fab.temp_rise_c, outer_copper_mm, inner_copper_mm, dielectric_h_mm, er, voltage_clearance_table
                              inputs of the widths and clearances below
  nets.<pattern>.width_mm     the net's track width (a wider KiCad net class wins)
  nets.<pattern>.current_a    a width from IPC-2221: outer layers, and inner layers if the board has them
  nets.<pattern>.voltage_v    a clearance from IPC-2221B table B2, or from fab.voltage_clearance_table
  nets.<pattern>.z0_ohm       a width from the impedance formulas (outer layer)
  nets.<pattern>.role         recorded only: it changes no routing
  diff_pairs (p, n, gap_mm, zdiff_ohm)
                              the two nets route as a pair; gap_mm sets the gap, zdiff_ohm the width
  length_groups (name, nets, max_skew_mm)
                              shorter nets of a group get bumps after routing; checked, and written as a KiCad skew rule
  keepaway (a, b, min_mm)     a clearance of min_mm between the nets of a and the nets of b (tracks, vias and pads),
                              and a KiCad rule in the output checks it
  via_necks (net, min_mm, across, weights, probe_mm, window)
                              a via of another net may hole the net's pour only where min_mm of it is left across
                              the bus (router/necks.py); checked after routing. KiCad has no such rule
  confidence, source          entries of an inferred file: recorded only
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from . import derive_rules, ipc2221

PREFIX = "prt_"
FAB_KEYS = {"profile", "temp_rise_c", "outer_copper_mm", "inner_copper_mm", "dielectric_h_mm", "er",
            "voltage_clearance_table"}
META = {"confidence", "source"}
NET_KEYS = {"current_a", "voltage_v", "z0_ohm", "role", "width_mm"} | META
PAIR_KEYS = {"p", "n", "zdiff_ohm", "gap_mm"} | META
GROUP_KEYS = {"name", "nets", "max_skew_mm"} | META
KEEPAWAY_KEYS = {"a", "b", "min_mm"} | META
NECK_KEYS = {"net", "min_mm", "across", "weights", "probe_mm", "window"} | META
TOP_KEYS = {"fab", "nets", "diff_pairs", "length_groups", "keepaway", "via_necks"}
ROLES = {"power", "aggressor", "sensitive"}
FABS = {"jlcpcb", "pcbway", "none"}


class RulesFileError(ValueError):
    """The rules file cannot be used. str() lists every problem, one a line."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


# --- the file alone ---------------------------------------------------------------------------------
def _number(v, positive: bool = True) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and (v > 0 or not positive)


def problems(intent, name: str = "rules file") -> list[str]:
    """Problems that the file has without a board: unknown keys and wrong types. An empty list means that the GPU router can use the file."""
    if not isinstance(intent, dict):
        return [f"{name}: expected a mapping of keys (fab, nets, diff_pairs, length_groups, keepaway, via_necks)"]
    out = []
    for k in intent:
        if k not in TOP_KEYS:
            out.append(f"{name}: {k}: unknown key. Known keys: {', '.join(sorted(TOP_KEYS))}.")

    def keys(where, d, known):
        if not isinstance(d, dict):
            out.append(f"{name}: {where}: expected a mapping")
            return False
        out.extend(f"{name}: {where}.{k}: unknown key. Known keys: {', '.join(sorted(known))}." for k in d if k not in known)
        return True

    def num(where, v, positive=True):
        if not _number(v, positive):
            out.append(f"{name}: {where}: expected a number{' above 0' if positive else ''}, not {v!r}")

    fab = intent.get("fab")
    if fab is not None and keys("fab", fab, FAB_KEYS):
        if "profile" in fab and str(fab["profile"]).lower() not in FABS:
            out.append(f"{name}: fab.profile: {fab['profile']!r} is not one of {', '.join(sorted(FABS))}")
        for k in FAB_KEYS - {"profile", "voltage_clearance_table"}:
            if k in fab:
                num(f"fab.{k}", fab[k])
        table = fab.get("voltage_clearance_table")
        if table is not None and not (isinstance(table, list) and table and all(
                isinstance(r, list) and len(r) == 2 and _number(r[0]) and _number(r[1]) for r in table)):
            out.append(f"{name}: fab.voltage_clearance_table: expected a list of [volts, mm] pairs")
    nets = intent.get("nets")
    if nets is not None and not isinstance(nets, dict):
        out.append(f"{name}: nets: expected a mapping of net names or patterns")
    elif nets is not None:
        for pat, want in nets.items():
            where = f'nets."{pat}"'
            if not keys(where, want, NET_KEYS):
                continue
            for k in ("current_a", "z0_ohm", "width_mm"):
                if k in want:
                    num(f"{where}.{k}", want[k])
            if "voltage_v" in want:
                num(f"{where}.voltage_v", want["voltage_v"], positive=False)
            if "role" in want and want["role"] not in ROLES:
                out.append(f"{name}: {where}.role: {want['role']!r} is not one of {', '.join(sorted(ROLES))}")
    for list_key, known, need in (("diff_pairs", PAIR_KEYS, ("p", "n")), ("length_groups", GROUP_KEYS, ("name", "nets")),
                                  ("keepaway", KEEPAWAY_KEYS, ("a", "b", "min_mm"))):
        items = intent.get(list_key)
        if items is None:
            continue
        if not isinstance(items, list):
            out.append(f"{name}: {list_key}: expected a list")
            continue
        for i, it in enumerate(items):
            where = f"{list_key}[{i}]"
            if not keys(where, it, known):
                continue
            out.extend(f"{name}: {where}.{k}: required key is missing" for k in need if k not in it)
            for k in ("zdiff_ohm", "gap_mm", "max_skew_mm", "min_mm"):
                if k in it:
                    num(f"{where}.{k}", it[k])
            if list_key == "length_groups" and "nets" in it and not (isinstance(it["nets"], list) and it["nets"]):
                out.append(f"{name}: {where}.nets: expected a list of net names or patterns")
    necks = intent.get("via_necks")
    if necks is not None and not isinstance(necks, list):
        out.append(f"{name}: via_necks: expected a list")
    for i, it in enumerate(necks if isinstance(necks, list) else []):
        where = f"via_necks[{i}]"
        if not keys(where, it, NECK_KEYS):
            continue
        out.extend(f"{name}: {where}.{k}: required key is missing" for k in ("net", "min_mm") if k not in it)
        if "net" in it and not isinstance(it["net"], str):
            out.append(f"{name}: {where}.net: expected a net name")
        for k in ("min_mm", "probe_mm"):
            if k in it:
                num(f"{where}.{k}", it[k])
        if "across" in it and it["across"] not in ("x", "y"):
            out.append(f"{name}: {where}.across: expected x or y, not {it['across']!r}")
        w = it.get("weights")
        if w is not None and not (isinstance(w, dict) and w and all(
                isinstance(l, str) and l.endswith(".Cu") and _number(v) for l, v in w.items())):
            out.append(f"{name}: {where}.weights: expected a mapping of copper layers to numbers above 0")
        win = it.get("window")
        if win is not None and not (isinstance(win, list) and len(win) == 4 and all(_number(v, False) for v in win)
                                    and win[0] < win[2] and win[1] < win[3]):
            out.append(f"{name}: {where}.window: expected [x0, y0, x1, y1] in mm, with x0 < x1 and y0 < y1")
    return out


def load(path: Path) -> dict:
    """Read and check the file. Raises RulesFileError with every problem."""
    path = Path(path)
    try:
        intent = derive_rules.load_intent(path)
    except OSError as e:
        raise RulesFileError([f"{path.name}: cannot read the file: {e}"]) from e
    except Exception as e:  # noqa: BLE001: yaml's own errors
        raise RulesFileError([f"{path.name}: not valid YAML: {e}"]) from e
    bad = problems(intent, path.name)
    if bad:
        raise RulesFileError(bad)
    return intent


INFERRED = "net names (inferred)"
# A voltage read from a net name counts only above this. Up to 30 V, IPC-2221B asks 0.05 mm for inner layers (B1) and
# for tracks under solder mask (B4), less than a fab can make. Only bare outer copper (B2) needs 0.1 mm. So the guess
# would only overrule a designer who chose a finer clearance for a dense board. A voltage in a rules file always counts
GUESS_ABOVE_V = 30.0


def inferred(board: Path) -> dict | None:
    """The rules that the GPU router takes from net names when no -c is given: a clearance from IPC-2221B for each net
    whose name states more than GUESS_ABOVE_V (+48V, -48V), where that clearance is larger than its KiCad net class gives. The other
    guesses of `infer-constraints` are not used (see docs/design/LEGACY_AND_RULES.md). None: no such net."""
    from . import infer
    facts = derive_rules.board_facts(Path(board))
    nets = {n: {"voltage_v": v["voltage_v"], "source": "the net name"}
            for n, v in infer.infer(facts).get("nets", {}).items() if abs(v.get("voltage_v", 0)) > GUESS_ABOVE_V}
    if not nets:
        return None
    specs, _, _ = derive_rules.derive({"nets": nets}, facts)
    nets = {n: want for n, want in nets.items() if specs.get(n) is not None and specs[n].clearance_mm is not None}
    return {"nets": nets} if nets else None


def fab_profile(intent: dict) -> str | None:
    p = (intent.get("fab") or {}).get("profile")
    return str(p).lower() if p else None


# --- the file against a board -------------------------------------------------------------------------
def derive(intent: dict, board: Path, name: str = "rules file") -> dict:
    """The file's rules for each net of the board, from `derive_rules.derive`,
    plus inner-layer widths for currents. Raises RulesFileError if a rule cannot be applied.
    Returns {"specs": {net: RouteSpec}, "rules": [...], "report": [...], "warnings": [...], "facts": {...}}."""
    facts = derive_rules.board_facts(Path(board))
    specs, rules, report = derive_rules.derive(intent, facts)
    errors, warnings = [], []
    stop = ("matches no net", "no copper thickness", "stackup unknown", "above table", "net missing")
    for row in report:
        for f in row["flags"]:
            text = f"{name}: {row['rule']} {row['target']}: {f}"
            (errors if any(s in f for s in stop) else warnings).append(text)
    for n, spec in sorted(specs.items()):  # (a flag without a derived value has no report row)
        for f in spec.flags:
            text = f"{name}: net {n!r}: {f}"
            (errors if any(s in f for s in stop) else warnings).append(text)
    errors, warnings = list(dict.fromkeys(errors)), list(dict.fromkeys(warnings))
    for lg in intent.get("length_groups") or []:
        if not any(r["kind"] == "skew" and r["name"] == lg["name"] and r["nets"] for r in rules):
            errors.append(f"{name}: length_groups {lg['name']}: matches no net")
    for ka in intent.get("keepaway") or []:
        for side in ("a", "b"):
            if not any(derive_rules.matches(ka[side], n) for n in facts["nets"]):
                errors.append(f"{name}: keepaway {ka['a']} <-> {ka['b']}: {side} {ka[side]!r} matches no net")
    for i, nk in enumerate(intent.get("via_necks") or []):
        e, w = neck_problems(nk, Path(board), f"{name}: via_necks[{i}] ({nk['net']})")
        errors += e
        warnings += w
    # one width serves every layer in our router: a current on a board with inner layers is sized for an inner layer
    fab = {**facts.get("stackup", {}), **(intent.get("fab") or {})}
    if facts["copper_layers"] > 2:
        for pat, want in (intent.get("nets") or {}).items():
            if "current_a" not in want or "outer_copper_mm" not in fab:
                continue
            cu = fab.get("inner_copper_mm", fab["outer_copper_mm"])
            w = ipc2221.width_mm(want["current_a"], fab.get("temp_rise_c", derive_rules.DEFAULT_TEMP_RISE_C), cu, external=False)
            if "inner_copper_mm" not in fab:
                warnings.append(f"{name}: nets.\"{pat}\".current_a: fab.inner_copper_mm is not set; the inner-layer "
                                f"width uses the outer copper thickness {cu:g} mm")
            for n in facts["nets"]:
                s = specs.get(n)
                if derive_rules.matches(pat, n) and s is not None and s.width_mm is not None and w > s.width_mm \
                        and "Z0" not in s.sources.get("width", ""):
                    s.width_mm, s.sources["width"] = round(w, 4), f"IPC-2221 current, inner layer ({name})"
    if errors:
        raise RulesFileError(errors)
    return {"specs": specs, "rules": rules, "report": report, "warnings": warnings, "facts": facts}


def apply(intent: dict, board: Path, r, member: dict, mins_track: float, name: str = "rules file") -> dict:
    """Put the file's rules into the router's Rules r (router/board.py), before the board's base track width is
    set. member: net -> its KiCad net classes. Returns the audit section `rules_file`."""
    from ..router.board import Apart  # (that module calls this function)
    d = derive(intent, board, name)
    errors, rows = [], []
    for n, s in sorted(d["specs"].items()):
        if s.width_mm is not None:
            if s.width_mm < mins_track - 1e-9:
                errors.append(f"{name}: net {n!r}: width {s.width_mm:g} mm is below the minimum track width "
                              f"{mins_track:g} mm of the board and the fab")
            r.net_width[n] = s.width_mm
            rows.append({"net": n, "rule": "width", "mm": s.width_mm, "source": s.sources.get("width"), "status": "enforced"})
        if s.clearance_mm is not None:
            r.file_clr[n] = s.clearance_mm
            if s.clearance_mm > r.clr(n):
                r.net_clr[n] = s.clearance_mm
            if n in r.net_pad_clr:
                r.net_pad_clr[n] = max(r.net_pad_clr[n], s.clearance_mm)
            rows.append({"net": n, "rule": "clearance", "mm": s.clearance_mm, "source": s.sources.get("clearance"),
                         "status": "enforced"})
        if s.roles:
            rows.append({"net": n, "rule": "role", "value": s.roles, "status": "recorded",
                         "note": "a role changes no routing"})
    pairs = []
    for dp in intent.get("diff_pairs") or []:
        p, q = dp["p"], dp["n"]
        pairs.append((p, q))
        if "gap_mm" in dp:
            r.pair_gap[p] = r.pair_gap[q] = dp["gap_mm"]
        rows.append({"net": f"{p}/{q}", "rule": "diff_pair", "gap_mm": dp.get("gap_mm"), "status": "enforced"})
    r.extra_pairs = pairs
    nets = sorted(member)
    for ka in intent.get("keepaway") or []:
        A = [n for n in nets if derive_rules.matches(ka["a"], n)]
        B = [n for n in nets if derive_rules.matches(ka["b"], n)]
        if ka["min_mm"] > r.least():
            r.apart.append(Apart(frozenset(A), frozenset(B), float(ka["min_mm"])))
            r.file_apart.append(r.apart[-1])
        rows.append({"net": f"{ka['a']} <-> {ka['b']}", "rule": "keepaway", "mm": ka["min_mm"], "nets": sorted({*A, *B}),
                     "status": "enforced", "note": "between the nets of a and the nets of b only, to pads too; "
                     "a KiCad rule in the output checks it"})
    for lg in (x for x in d["rules"] if x["kind"] == "skew"):
        rows.append({"net": ", ".join(lg["nets"]), "rule": "length_group", "name": lg["name"], "mm": lg["max_mm"],
                     "status": "enforced", "note": "after routing, shorter nets get bumps; checked after "
                     "routing and by a KiCad skew rule in the output"})
    for nk in intent.get("via_necks") or []:
        rows.append({"net": nk["net"], "rule": "via_necks", "mm": nk["min_mm"], "status": "enforced",
                     "note": "the router puts no via of another net where less copper is left across the bus; "
                     "checked after routing. KiCad does not check it"})
    if errors:
        raise RulesFileError(errors)
    return {"via_necks": list(intent.get("via_necks") or []), "board": str(board),
            "specs": d["specs"], "rules": d["rules"], "stackup": {**d["facts"].get("stackup", {}), **(intent.get("fab") or {})},
            "copper_layers": d["facts"]["copper_layers"], "applied": rows, "warnings": d["warnings"]}


# --- the output project -----------------------------------------------------------------------------
def _quote(name: str) -> str:
    # shortcut: names containing ' are not escaped (KiCad's expression escaping is undocumented); flagged upstream
    return f"'{name}'"


def netclasses_for(specs: dict, priority: int) -> tuple[list[dict], list[dict]]:
    """One `prt_*` KiCad net class for each set of derived values (only those fields set), assigned by exact name."""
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


def dru_rules(rules: list[dict]) -> str:
    """KiCad custom rules for the keep-aways (clearance between two nets) and length groups (skew)."""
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


def write_project(board: Path, applied: dict) -> dict:
    """Add the file's rules to the project next to `board` (a copy that we own, never the input): a net class for
    each set of values, and custom rules in a marked block of the .kicad_dru. Returns what it wrote."""
    board = Path(board)
    pro_path, dru_path = board.with_suffix(".kicad_pro"), board.with_suffix(".kicad_dru")
    pro = json.loads(pro_path.read_text(encoding="utf-8")) if pro_path.exists() else \
        {"meta": {"filename": pro_path.name, "version": 3}, "net_settings": {"classes": [], "meta": {"version": 4}}}
    ns = pro.setdefault("net_settings", {})
    ns["classes"] = [c for c in ns.get("classes", []) if not c["name"].startswith(PREFIX)]
    ns["netclass_patterns"] = [p for p in ns.get("netclass_patterns") or [] if not p["netclass"].startswith(PREFIX)]
    user = [c.get("priority", 0) for c in ns["classes"] if c["name"] != "Default"]
    classes, patterns = netclasses_for(applied["specs"], min(user, default=0) - 1)  # a lower number wins
    if not any(c["name"] == "Default" for c in ns["classes"]):
        ns["classes"].insert(0, {"name": "Default", "priority": 2147483647})
    ns["classes"] += classes
    ns["netclass_patterns"] += patterns
    pro_path.write_text(json.dumps(pro, indent=2), encoding="utf-8")
    ours = dru_rules(applied["rules"])
    if ours:
        text = dru_path.read_text(encoding="utf-8") if dru_path.exists() else "(version 1)\n"
        dru_path.write_text(text.rstrip() + "\n\n# --- copperway rules file ---\n" + ours + "\n", encoding="utf-8")
    return {"netclasses": [c["name"] for c in classes], "custom_rules": ours.count("(rule ")}


def check_routed(board: Path, applied: dict) -> dict:
    """The SI checks (verify/si_rules.py) on the routed board, read from the file."""
    from ..verify import si_rules
    specs = derive_rules.specs_json(applied["specs"])
    tracks, vias, layers = si_rules.board_copper(Path(board))
    out = si_rules.run_checks(tracks, vias, Path(board), specs, applied["rules"], applied["stackup"], layers)
    if any(s.get("width_mm") for s in specs.values()):
        from ..router import board as bmod
        out["widths"] = si_rules.check_widths(tracks, specs, bmod.load(Path(board)).pads)
        out["ok"] &= out["widths"]["ok"]
    if applied.get("via_necks"):
        out["via_necks"] = check_necks(board, applied)
        out["ok"] &= out["via_necks"]["ok"]
    return out


def check_board(board: Path, path: Path, source: Path | None = None) -> dict:
    """The checks of the rules file `path` on a routed board, without a run: check_routed's result and "not_met".
    source: the board before routing, for the via_necks rules (None: they are not checked). Raises RulesFileError if
    the file or a rule in it cannot be used."""
    from ..verify import si_rules
    intent = load(path)
    d = derive(intent, board, Path(path).name)
    checks = check_routed(board, {
        "specs": d["specs"], "rules": d["rules"], "stackup": {**d["facts"].get("stackup", {}), **(intent.get("fab") or {})},
        "via_necks": list(intent.get("via_necks") or []) if source else [], "board": str(source or board)})
    return {"file": str(path), "checks": checks, "not_met": si_rules.unmet(checks)}


def neck_problems(rule: dict, board: Path, where: str) -> tuple[list[str], list[str]]:
    """(errors, warnings) of one via_necks entry against the board: the net needs a pour on the rule's layers."""
    from ..router import necks
    fills, outlines, _ = necks.zone_fills(board, rule["net"])
    if not fills and not outlines:
        return [f"{where}: the board has no pour of this net"], []
    layers = list(rule.get("weights") or [next(iter(fills or outlines))])
    errors = [f"{where}: weights: the net has no pour on {l}" for l in layers if l not in fills and l not in outlines]
    if errors:
        return errors, []
    warnings = [f"{where}: the pour on {l} is not filled; the rule measures its outline. Fill the pours in KiCad "
                "(B) first for an exact measure" for l in layers if l not in fills]
    return [], warnings


def check_necks(board: Path, applied: dict) -> dict:
    """The via_necks rules on the routed board, measured on the input board's pours. Vias that the input already
    had are not counted (their problems are the input's)."""
    from ..router import necks
    from ..verify import si_rules
    rule = necks.ViaNecks(Path(applied["board"]), applied["via_necks"])
    _, old, _ = si_rules.board_copper(Path(applied["board"]))
    _, vias, _ = si_rules.board_copper(Path(board))
    bad = [{"bus": net, "via_net": vn, "x": x, "y": y, "left_mm": left} for net, vn, x, y, left in rule.violations(vias)]
    bad = [b for b in bad if not any(abs(b["x"] - v.x_mm) < 0.01 and abs(b["y"] - v.y_mm) < 0.01 for v in old)]
    return {"ok": not bad, "violations": bad, "rules": len(applied["via_necks"])}
