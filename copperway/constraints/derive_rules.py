"""constraints.yaml (user intent) + board facts -> per-net RouteSpec + KiCad rules (§5).

Intent schema (all optional):
  fab: {profile: jlcpcb|pcbway|none (default jlcpcb: its minimums become board floors), temp_rise_c,
        outer_copper_mm, inner_copper_mm, dielectric_h_mm, er,
        voltage_clearance_table: [[V, mm], ...] (default IPC-2221B B2, constraints/standards.py)}
  nets: {<pattern>: {current_a, voltage_v, z0_ohm, role: power|aggressor|sensitive, width_mm}}
  diff_pairs: [{p, n, zdiff_ohm, gap_mm}]
  length_groups: [{name, nets: [...], max_skew_mm}]
  keepaway: [{a: <pattern>, b: <pattern>, min_mm}]
Patterns use KiCad-style wildcards (* and ? only). Inferred files add `confidence` (0-1) and `source` per entry.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from ..io import sexpr
from . import impedance, ipc2221, standards

DEFAULT_TEMP_RISE_C = 10.0
LOW_CONFIDENCE = 0.5


def wildcard(pattern: str) -> re.Pattern:
    return re.compile("^" + re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".") + "$")


def matches(pattern: str, name: str) -> bool:
    """KiCad matches a netclass pattern as an anchored wildcard or an anchored regular expression."""
    if wildcard(pattern).match(name):
        return True
    try:
        return re.fullmatch(pattern, name) is not None
    except re.error:  # "+3.3V" and the like are wildcards only
        return False


@dataclass
class RouteSpec:
    net: str
    width_mm: float | None = None          # None = keep the net's KiCad netclass value
    clearance_mm: float | None = None
    diff_partner: str | None = None
    diff_gap_mm: float | None = None
    z0_ohm: float | None = None            # impedance targets, kept for the SI checks
    zdiff_ohm: float | None = None
    length_group: str | None = None
    roles: list[str] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)


# --- board facts -----------------------------------------------------------------------------------
def board_facts(board: Path) -> dict:
    board = Path(board)
    root = sexpr.parse(board.read_text(encoding="utf-8"))
    table = [sexpr.unquote(n[2]) for n in root.children("net") if len(n) == 3]
    names: list[str] = table[:]
    if not table:  # KiCad 10: no net table, nets referenced by name

        def walk(n):
            for c in n[1:]:
                if isinstance(c, sexpr.Node):
                    if c.head == "net" and len(c) == 2 and c[1].startswith('"'):
                        names.append(sexpr.unquote(c[1]))
                    walk(c)
        walk(root)
    nets = sorted({n for n in names if n})
    pro_path = board.with_suffix(".kicad_pro")
    pro = json.loads(pro_path.read_text(encoding="utf-8")) if pro_path.exists() else {}
    copper = sum(1 for c in root.child("layers").children() if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
    return {"nets": nets, "stackup": _stackup(root), "pro": pro, "copper_layers": copper}


def _stackup(root) -> dict:
    """Outer copper thickness + first dielectric below F.Cu (h, er) from (setup (stackup ...))."""
    setup = root.child("setup")
    st = setup.child("stackup") if setup is not None else None
    if st is None:
        return {}
    layers = []
    for l in st.children("layer"):
        d = {c.head: sexpr.unquote(c[1]) for c in l.children() if len(c) > 1}
        d["name"] = sexpr.unquote(l[1])
        layers.append(d)
    cu = [i for i, l in enumerate(layers) if l.get("type") == "copper"]
    out = {"copper_layers": len(cu)}
    if cu:
        if "thickness" in layers[cu[0]]:
            out["outer_copper_mm"] = float(layers[cu[0]]["thickness"])
        diel = [l for l in layers[cu[0] + 1:(cu[1] if len(cu) > 1 else None)] if "thickness" in l]
        if diel:
            out["dielectric_h_mm"] = sum(float(l["thickness"]) for l in diel)
            ers = [float(l["epsilon_r"]) for l in diel if "epsilon_r" in l]
            if ers:
                out["er"] = sum(ers) / len(ers)
    return out


def ranked_classes(ns: dict) -> list[dict]:
    """The net classes of a project's `net_settings`, the one that wins first. As KiCad 10: the lowest priority number, then
    the name; a class without a priority counts as -1; Default comes last. A project from before format 4 has no
    priorities: KiCad takes the order of the file."""
    version = (ns.get("meta") or {}).get("version")
    old = isinstance(version, int) and version < 4
    first = lambda c: -1 if c.get("priority") is None else c["priority"]  # noqa: E731
    return [c for _, c in sorted(enumerate(ns.get("classes") or []), key=lambda ic: (
        ic[1].get("name") == "Default", ic[0] if old else first(ic[1]), ic[1].get("name") or ""))]


def class_value(ranked: list[dict], names, key: str):
    """What KiCad takes for `key` on a net in the classes `names`: the value of the first class of `ranked` that has one
    (each value on its own, so a net can take its width from one class and its clearance from another). None: no such class."""
    return next((c[key] for c in ranked if c.get("name") in names and c.get(key) is not None), None)


def base_netclass_value(pro: dict, net: str, key: str) -> float | None:
    """The net's effective KiCad netclass value for `key` (pattern/assignment resolution, Default fallback)."""
    ns = pro.get("net_settings", {})
    names = set((ns.get("netclass_assignments") or {}).get(net, []))
    names |= {p["netclass"] for p in ns.get("netclass_patterns") or [] if matches(p["pattern"], net)}
    return class_value(ranked_classes(ns), names | {"Default"}, key)


# --- derivation ------------------------------------------------------------------------------------
def derive(intent: dict, facts: dict) -> tuple[dict[str, RouteSpec], list[dict], list[dict]]:
    """Returns (specs by net, keepaway/length rules, report rows)."""
    fab = {**facts.get("stackup", {}), **(intent.get("fab") or {})}
    nets = facts["nets"]
    specs: dict[str, RouteSpec] = {}
    report: list[dict] = []

    def spec(n):
        return specs.setdefault(n, RouteSpec(net=n))

    def row(rule, target, value, source, confidence=1.0, flags=()):
        report.append({"rule": rule, "target": target, "value": value, "source": source,
                       "confidence": confidence, "flags": list(flags)})

    # every stated voltage, signed: opposite rails differ by the sum (+24 / -24 V are 48 V apart)
    volts = [w["voltage_v"] for pat, w in (intent.get("nets") or {}).items()
             if "voltage_v" in w and any(matches(pat, n) for n in nets)]

    for pat, want in (intent.get("nets") or {}).items():
        hit = [n for n in nets if matches(pat, n)]
        if not hit:
            row("net_pattern", pat, None, "constraints.yaml", flags=["matches no net"])
        conf = want.get("confidence", 1.0)
        src = want.get("source", "constraints.yaml")
        for n in hit:
            s = spec(n)
            if role := want.get("role"):
                s.roles.append(role)
            base_w = base_netclass_value(facts["pro"], n, "track_width")
            widths = {}
            if "width_mm" in want:
                widths["explicit"] = want["width_mm"]
            if "current_a" in want:
                cu = fab.get("outer_copper_mm")
                if cu is None:
                    s.flags.append("current given but no copper thickness (stackup or fab.outer_copper_mm)")
                else:
                    dt = fab.get("temp_rise_c", DEFAULT_TEMP_RISE_C)
                    widths["IPC-2221 current"] = ipc2221.width_mm(want["current_a"], dt, cu, external=True)
            if "z0_ohm" in want:
                s.z0_ohm = want["z0_ohm"]
                if not {"dielectric_h_mm", "er", "outer_copper_mm"} <= fab.keys():
                    s.flags.append("z0 given but stackup unknown (need dielectric_h_mm, er, outer_copper_mm)")
                else:
                    z = impedance.width_for_z0(want["z0_ohm"], "microstrip", fab["dielectric_h_mm"],
                                               fab["outer_copper_mm"], fab["er"])
                    widths["IPC-2141 Z0"] = z["width_mm"]
                    if not z["valid_range"]:
                        s.flags.append("Z0 width outside formula validity "
                                       f"(field solution differs {z['model_deviation']:.0%})")
            if widths:
                if "IPC-2141 Z0" in widths:  # impedance fixes the width; current can only warn
                    how, w = "IPC-2141 Z0", widths["IPC-2141 Z0"]
                    if widths.get("IPC-2221 current", 0) > w:
                        s.flags.append("current needs more width than the impedance allows")
                else:
                    how, w = max(widths.items(), key=lambda kv: kv[1])
                    if base_w and base_w > w:
                        how, w = "netclass (wider than derived)", base_w
                s.width_mm, s.sources["width"] = round(w, 4), f"{how} ({src})"
                row("width", n, s.width_mm, s.sources["width"], conf, s.flags)
            elif "current_a" not in want and "power" in s.roles and conf < 1.0:
                row("width", n, None, f"no current given: netclass width kept ({src})", conf, ["set current_a"])
            if "voltage_v" in want:
                # against ground, or an opposite rail no larger than this one: a pair's spacing is the larger net's, so
                # the smaller rail need not carry it. shortcut: one clearance per net, so it applies to every neighbour
                v = want["voltage_v"]
                dv = abs(v) + max((abs(o) for o in volts if o * v < 0 and abs(o) <= abs(v)), default=0)
                table = fab.get("voltage_clearance_table")
                if table:
                    c, how = next((mm for v, mm in sorted(table) if dv <= v), None), "voltage table"
                else:
                    c, how = standards.ipc2221b_b2(dv), "IPC-2221B B2 (external, uncoated)"
                base_c = base_netclass_value(facts["pro"], n, "clearance")
                if c is None:
                    s.flags.append(f"voltage difference {dv:g} V above table")
                elif base_c and base_c >= c:  # the netclass already gives at least this
                    row("clearance", n, base_c, f"netclass (>= {how} {c} mm) ({src})", conf)
                else:
                    s.clearance_mm, s.sources["clearance"] = c, f"{how} {dv:g} V ({src})"
                    row("clearance", n, c, s.sources["clearance"], conf)

    for dp in intent.get("diff_pairs") or []:
        p, n = dp["p"], dp["n"]
        if p not in nets or n not in nets:
            row("diff_pair", f"{p}/{n}", None, "constraints.yaml", flags=["net missing"])
            continue
        conf = dp.get("confidence", 1.0)
        gap = dp.get("gap_mm", base_netclass_value(facts["pro"], p, "diff_pair_gap") or 0.2)
        w = None
        if "zdiff_ohm" in dp and {"dielectric_h_mm", "er", "outer_copper_mm"} <= fab.keys():
            z = impedance.width_for_z0(dp["zdiff_ohm"], "microstrip_diff", fab["dielectric_h_mm"],
                                       fab["outer_copper_mm"], fab["er"], gap=gap)
            w = round(z["width_mm"], 4)
        for me, other in ((p, n), (n, p)):
            s = spec(me)
            s.diff_partner, s.diff_gap_mm = other, gap
            s.zdiff_ohm = dp.get("zdiff_ohm")
            if w:
                s.width_mm, s.sources["width"] = w, f"IPC-2141 diff Z {dp['zdiff_ohm']} ohm"
        flags = [] if w or "zdiff_ohm" not in dp else ["zdiff given but stackup unknown"]
        row("diff_pair", f"{p}/{n}", {"gap_mm": gap, "width_mm": w, "zdiff_ohm": dp.get("zdiff_ohm")},
            dp.get("source", "constraints.yaml"), conf, flags)

    rules: list[dict] = []
    for lg in intent.get("length_groups") or []:
        members = [n for pat in lg["nets"] for n in nets if matches(pat, n)]
        for n in members:
            spec(n).length_group = lg["name"]
        rules.append({"kind": "skew", "name": lg["name"], "nets": members, "max_mm": lg.get("max_skew_mm", 1.0)})
        row("length_group", lg["name"], {"nets": members, "max_skew_mm": lg.get("max_skew_mm", 1.0)},
            lg.get("source", "constraints.yaml"), lg.get("confidence", 1.0), [])
    for ka in intent.get("keepaway") or []:
        rules.append({"kind": "keepaway", "a": ka["a"], "b": ka["b"], "min_mm": ka["min_mm"]})
        row("keepaway", f"{ka['a']} <-> {ka['b']}", ka["min_mm"], ka.get("source", "constraints.yaml"),
            ka.get("confidence", 1.0))
    return specs, rules, report


def load_intent(path: Path | None) -> dict:
    if path is None:
        return {}
    return yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}


def specs_json(specs: dict[str, RouteSpec]) -> dict:
    return {n: asdict(s) for n, s in sorted(specs.items())}
