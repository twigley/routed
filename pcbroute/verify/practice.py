"""Good-practice checks on a placed or routed board, from the board file alone (parts, pad nets and positions).

must:   the chosen fab cannot build it (tracks / vias below its minimums; constraints/standards.py)
cost:   buildable, but the fab charges extra (small vias)
should: layout guidance from regulator / MCU / current-sense app notes. The parts' roles come from the same
        rules the placer uses (place/function.py); the distance limits are pcbroute's (app notes only say "as
        close as possible"), set so the dual_smd designer's board passes.
Distances are pad centre to pad centre in mm.
"""
from __future__ import annotations

import math
from pathlib import Path

from ..constraints import standards
from ..io import sexpr
from ..place import function
from ..place.netlist import Netlist, Part
from ..place.placer import local_to_board

# dual_smd designer's worst: decoupling 4.4 (LDO output cap), bulk 8.4, shunt sense 2.6, buck inductor 1.7,
# input cap 2.7, feedback divider 5.3 (no crystal)
LIMIT = {"decoupling": 4.5, "bulk": 10.0, "crystal": 5.0, "crystal_load": 3.0, "shunt_sense": 4.0,
         "buck_input_cap": 3.0, "buck_inductor": 4.0, "buck_feedback": 6.0}


def board_netlist(root) -> tuple[Netlist, dict[tuple[str, str], list[tuple[float, float]]]]:
    """Parts and nets from the board's pads, with each pad's board position."""
    parts, nets, pads = {}, {}, {}
    for f in root.children("footprint"):
        props = {sexpr.unquote(p[1]): sexpr.unquote(p[2]) for p in f.children("property")}
        ref = props.get("Reference", "")
        at = f.child("at")
        fx, fy, rot = float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0
        pins = {}
        for p in f.children("pad"):
            n = p.child("net")
            name, net = sexpr.unquote(p[1]), sexpr.unquote(n[-1]) if n is not None else ""
            if not name or not net:
                continue
            pa = p.child("at")  # footprint-local; bottom footprints are stored mirrored already
            dx, dy = local_to_board(float(pa[1]), float(pa[2]), rot, False)
            pads.setdefault((ref, name), []).append((fx + dx, fy + dy))
            t, fn = p.child("pintype"), p.child("pinfunction")
            pins.setdefault(name, (net, sexpr.unquote(t[1]) if t is not None else "",
                                   sexpr.unquote(fn[1]) if fn is not None else ""))
        parts[ref] = Part(ref, props.get("Value", ""), sexpr.unquote(f[1]), "", pins=pins)
        for name, (net, _, _) in pins.items():
            nets.setdefault(net, []).append((ref, name))
    return Netlist(parts, nets), pads


def check(board: Path, fab: str | None = "jlcpcb") -> dict:
    root = sexpr.parse(Path(board).read_text(encoding="utf-8"))
    nl, pads = board_netlist(root)
    r = function.derive(nl)
    must, cost, should = [], [], []

    def dist(a, b):
        return min((math.dist(p, q) for p in pads.get(a, []) for q in pads.get(b, [])), default=math.inf)

    def near(rule, part, pin, others, limit=None):
        """part.pin should be within the limit of the closest of others [(ref, pin)]."""
        if not others:
            return
        d, o = min((dist((part, pin), o), o) for o in others)
        lim = limit or LIMIT[rule]
        if d > lim:
            should.append({"rule": rule, "refs": [f"{part}.{pin}", f"{o[0]}.{o[1]}"], "mm": round(d, 2), "limit": lim})

    ics = {ref for ref, k in r.kind.items() if k == "ic"}
    switches = {ref for ref in nl.parts if function._prefix(ref) == "Q"}
    sig = lambda n: n not in r.ground and n not in r.power  # noqa: E731
    two = lambda ref, pfx: function._prefix(ref) == pfx and len(nl.parts[ref].pins) == 2  # noqa: E731
    on = lambda net, refs: [(a, b) for a, b in nl.nets.get(net, []) if a in refs]  # noqa: E731

    for ref, p in nl.parts.items():
        nets = {k: v[0] for k, v in p.pins.items()}
        if two(ref, "C") and any(n in r.ground for n in nets.values()):  # decoupling: at an IC pin on its rail
            for pin, n in nets.items():
                if n not in r.ground and (n in r.power or any(nl.parts[a].pins[b][1] == "power_in" for a, b in on(n, ics))):
                    bulk = "CP_" in p.footprint or function._farads(p.value) >= 10e-6
                    near("bulk" if bulk else "decoupling", ref, pin, on(n, ics))
        if r.kind[ref] == "crystal":
            for pin, n in nets.items():
                near("crystal", ref, pin, on(n, ics - switches))
                for c, cpin in on(n, {x for x in nl.parts if two(x, "C")}):
                    near("crystal_load", c, cpin, [(ref, pin)])
        if two(ref, "R") and 0 < function._ohms(p.value) < 0.1:  # Kelvin: the sense pins at the shunt's pads
            for pin, n in nets.items():
                if sig(n):
                    for ic, icpin in on(n, ics - switches):
                        near("shunt_sense", ic, icpin, [(ref, pin)])

    for ic in ics - switches:  # buck: an IC pin whose small net carries an inductor is its switch node
        pins = {k: v[0] for k, v in nl.parts[ic].pins.items()}
        sw = [(k, n) for k, n in pins.items() if sig(n) and len(nl.nets[n]) <= 4
              and on(n, {x for x in nl.parts if two(x, "L")})]
        if not sw:
            continue
        for k, n in sw:
            near("buck_inductor", ic, k, on(n, {x for x in nl.parts if two(x, "L")}))
        caps = {x for x in nl.parts if two(x, "C") and any(v[0] in r.ground for v in nl.parts[x].pins.values())}
        for k, n in pins.items():
            if n in r.power:  # input (hot loop): the closest rail-to-ground cap at the pin
                near("buck_input_cap", ic, k, on(n, caps))
            res = on(n, {x for x in nl.parts if two(x, "R")}) if sig(n) and len(nl.nets[n]) <= 4 else []
            if len(res) >= 2 and any(v[0] in r.ground for x, _ in res for v in nl.parts[x].pins.values()):
                for x, xp in res:  # feedback divider at the FB pin
                    near("buck_feedback", x, xp, [(ic, k)])

    if fab and fab != "none":
        fl = standards.fab_floors(fab, sum(1 for c in root.child("layers").children()
                                           if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu")))
        widths = [float(s.child("width")[1]) for h in ("segment", "arc") for s in root.children(h)]
        thin = [w for w in widths if w < fl["min_track_width"] - 1e-6]
        if thin:
            must.append({"rule": f"{fab} track width", "count": len(thin), "mm": min(thin), "limit": fl["min_track_width"]})
        vias = [(float(v.child("drill")[1]), float(v.child("size")[1])) for v in root.children("via")]
        for rule, bad, lim in (("via drill", [d for d, _ in vias if d < fl["min_through_hole_diameter"] - 1e-6],
                                fl["min_through_hole_diameter"]),
                               ("via pad", [s for _, s in vias if s < fl["min_via_diameter"] - 1e-6], fl["min_via_diameter"]),
                               ("via ring", [(s - d) / 2 for d, s in vias if (s - d) / 2 < fl["min_via_annular_width"] - 1e-6],
                                fl["min_via_annular_width"])):
            if bad:
                must.append({"rule": f"{fab} {rule}", "count": len(bad), "mm": round(min(bad), 3), "limit": lim})
        extra = [v for v in vias if standards.via_costs_extra(fab, *v)]
        if extra:
            cost.append({"rule": f"{fab} small vias cost extra", "count": len(extra), "drill_pad": sorted(set(extra))})
    return {"fab": fab, "counts": {"must": sum(m["count"] for m in must), "cost": sum(c["count"] for c in cost),
                                   "should": len(should)}, "must": must, "cost": cost, "should": should}
