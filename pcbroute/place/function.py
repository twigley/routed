"""What each part is for, from the netlist alone (rules).

Roles drive placement: decoupling caps sit at the IC power pin they serve, pull-ups / series parts at their IC
pin, crystals (and their load caps) at the MCU's oscillator pins, connectors on the board edge, mounting holes in
the corners. High-fanout ground / power nets are left to pours and planes and barely pull.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .netlist import Netlist

GROUND = re.compile(r"^(?:\w+_)?(?:[ADP]?GND\w*|GND_?\w*|VSS\w*|0V|EARTH|CHASSIS)$", re.I)  # (mushak: POW_GND)
POWER = re.compile(r"^(?:[+-]\d+(?:[.,V]\d*)?V?\w*|\d+V\d*\w*|V(?:CC|DD|BAT|IN|BUS|SYS|MOT\w*|BB|PP|IO)\w*|\+\w+)$", re.I)
# affinity-pair weights (per mm, a signal net's wirelength counts 1): 0.3x the dual_smd-tuned 12 / 6 / 10 / 6. On
# corpus boards the old ones traded ~1.3x the designer's signal wiring for caps hugging pins; unconnected after the
# same 300 s route, 1x / 0.3x / 0.1x: mushak 34 / 30 / 47, am32 18 / 7 / 15, buspirate 114 / 100 / 112
W_DECOUPLE, W_SATELLITE, W_CRYSTAL = 3.6, 1.8, 3.0
DISCRETE = ("Q", "D", "LED", "F", "SW", "TP", "BT", "K", "T")
W_STACK = 1.8  # power-stage driver -> each of its switches


@dataclass
class Roles:
    kind: dict[str, str] = field(default_factory=dict)        # ic connector mount crystal passive discrete other
    owner: dict[str, tuple[str, str]] = field(default_factory=dict)  # satellite ref -> (owner ref, owner pin)
    pairs: list[tuple[str, str, str, str, float]] = field(default_factory=list)  # (a, pin, b, pin, weight)
    edge: set[str] = field(default_factory=set)
    corner: set[str] = field(default_factory=set)
    blocks: dict[str, list[str]] = field(default_factory=dict)          # functional groups (schematic sheets)
    caps: dict[str, tuple[str, str, bool]] = field(default_factory=dict)  # decoupling cap -> (supply pin, net, bulk)
    series: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)  # satellite with equal choices ->
    # [(its pin, owner ref, owner pin)]
    bucks: set[str] = field(default_factory=set)  # step-down converters: their caps and coils sit tight
    stack: dict[str, list[str]] = field(default_factory=dict)  # driver IC -> the switches it drives
    ground: set[str] = field(default_factory=set)
    power: set[str] = field(default_factory=set)


def _prefix(ref: str) -> str:
    return re.match(r"[A-Za-z_#]*", ref).group(0).upper()


def classify(ref: str, footprint: str, npins: int) -> str:
    p, lib = _prefix(ref), footprint.split(":")[0].lower()
    name = footprint.lower()
    if lib == "mountinghole" or name.split(":")[-1].startswith("mountinghole") or \
            (npins == 0 and (p in ("H", "MH", "MK", "HOLE") or "hole" in name)):
        return "mount"
    if p in DISCRETE and npins <= 8:  # a diode / FET / switch in an IC-style package (SOT-23, a 6-pin DPDT switch)
        return "discrete"
    if lib.startswith("package_") or "socket" in lib.lower() and npins > 20:
        return "ic"  # IC sockets carry connector-ish refs (P2 / J3) but belong with the circuit
    conn_fp = lib.startswith("connector") or lib.startswith("terminalblock") or \
        any(k in name for k in ("pinheader", "pinsocket", "terminalblock", "barreljack", "usb", "dsub", "jst"))
    if conn_fp or (p in ("J", "P", "CN", "CON", "USB", "XS", "XP") and npins <= 20):
        return "connector"
    if p == "Y" or (p == "X" and ("crystal" in lib or "oscillator" in lib)) or lib.startswith("crystal"):
        return "crystal"
    if p in ("R", "C", "L", "FB", "RV") and npins <= 3:
        return "passive"
    if p in ("U", "IC") or npins >= 6:
        return "ic"
    if p in DISCRETE:
        return "discrete"
    return "other"


def derive(nl: Netlist) -> Roles:
    r = Roles()
    for net, nodes in nl.nets.items():
        types = {nl.parts[ref].pins[pin][1] for ref, pin in nodes if ref in nl.parts and pin in nl.parts[ref].pins}
        leaf = net.rsplit("/", 1)[-1]  # a sheet path ("/GND", "/power/+3V3") is not part of the name
        if GROUND.match(leaf):
            r.ground.add(net)
        elif POWER.match(leaf) or ("power_out" in types and len(nodes) >= 3) or ("power_in" in types and len(nodes) >= 4):
            r.power.add(net)
    for ref, p in nl.parts.items():
        r.kind[ref] = classify(ref, p.footprint, len(p.pins))
        if r.kind[ref] == "connector":
            r.edge.add(ref)
        elif r.kind[ref] == "mount":
            r.corner.add(ref)

    ics = [ref for ref, k in r.kind.items() if k == "ic"]
    load = {ic: 0 for ic in ics}  # caps already given to an IC, for balancing
    pin_load: dict[tuple[str, str], int] = {}

    def ic_pins_on(net: str, among=None) -> list[tuple[str, str]]:
        return [(ref, pin) for ref, pin in nl.nets.get(net, []) if ref in (among or ics)]

    # decoupling: a 2-pin cap between a power net and ground -> the least-served IC power pin on that net
    for ref, p in nl.parts.items():
        if r.kind[ref] != "passive" or _prefix(ref) != "C" or len(p.pins) != 2:
            continue
        nets = [p.pins[k][0] for k in sorted(p.pins)]
        pw = [n for n in nets if n in r.power or (n not in r.ground and any(nl.parts[a].pins[b][1] == "power_in"
                                                                             for a, b in ic_pins_on(n)))]
        if len(pw) != 1 or not any(n in r.ground for n in nets):
            continue
        cands = ic_pins_on(pw[0])
        if not cands:
            continue
        ic, pin = min(cands, key=lambda c: (pin_load.get(c, 0), load[c[0]], c))
        pin_load[(ic, pin)] = pin_load.get((ic, pin), 0) + 1
        load[ic] += 1
        mine = next(k for k in p.pins if p.pins[k][0] == pw[0])
        bulk = "CP_" in p.footprint or _farads(p.value) >= 10e-6
        r.caps[ref] = (mine, pw[0], bulk)
        r.owner[ref] = (ic, pin)
        r.pairs.append((ref, mine, ic, pin, cap_weight(bulk, False)))

    # crystals: to the IC on their pins; their load caps to the crystal
    for ref, p in nl.parts.items():
        if r.kind[ref] != "crystal":
            continue
        for pin, (net, _, _) in p.pins.items():
            if net in r.ground or net in r.power or len(nl.nets.get(net, [])) > 4:
                continue  # a case pin on ground, not an oscillator line (mushak's Y1 pulled to every GND pin)
            for ic, icpin in ic_pins_on(net):
                r.pairs.append((ref, pin, ic, icpin, W_CRYSTAL))
                r.owner.setdefault(ref, (ic, icpin))
            for other, opin in nl.nets.get(net, []):
                if other != ref and r.kind.get(other) == "passive" and other not in r.owner:
                    r.owner[other] = (ref, pin)
                    r.pairs.append((other, opin, ref, pin, W_CRYSTAL / 2))

    # power stage: an IC whose small signal nets reach >= 2 transistors directly or through one 2-pin passive
    # (driver -> gate resistor -> FET gate) sits right at them; on a two-sided board under them (dual_smd's
    # designer put each DRV8300 2 mm from its FET row's centre, the placer had drifted it 11 mm to the MCU)
    small = lambda n: n not in r.ground and n not in r.power and len(nl.nets.get(n, [])) <= 4  # noqa: E731
    switches = {ref for ref in nl.parts if _prefix(ref) == "Q"}
    # a bipolar pin (B / C / E) is no gate: esp32_canbus's USB-UART drives the auto-reset pair through bases and
    # emitters, and as a "driver" it lost its fan-out room (C9, C15 sealed two pins in)
    driven = lambda q, pin: q in switches and not re.match(r"[BCE](_|$)", nl.parts[q].pins[pin][2])  # noqa: E731
    for ic in ics:
        found = set()
        for net, _, _ in nl.parts[ic].pins.values():
            if not small(net):
                continue
            for ref, pin in nl.nets[net]:
                if ref in switches:
                    found |= {ref} if driven(ref, pin) else set()
                elif r.kind.get(ref) == "passive" and len(nl.parts[ref].pins) == 2:
                    other = next((n for n, _, _ in nl.parts[ref].pins.values() if n != net), None)
                    if other and small(other):
                        found |= {q for q, qp in nl.nets[other] if driven(q, qp)}
        if len(found) >= 2:
            r.stack[ic] = sorted(found)
            r.pairs += [(ic, "", q, "", W_STACK) for q in sorted(found)]

    # sense amps: an IC pin on a current shunt's net (a resistor under 0.1 ohm) sits at the shunt, Kelvin sensing
    # (dual_smd's designer has both INA186s 1.7 mm from their shunts; one had drifted 24 mm to the MCU)
    for ref, p in nl.parts.items():
        if r.kind[ref] == "passive" and _prefix(ref) == "R" and len(p.pins) == 2 and 0 < _ohms(p.value) < 0.1:
            for pin, (net, _, _) in p.pins.items():
                if net not in r.ground and net not in r.power:
                    r.pairs += [(ic, icpin, ref, pin, W_DECOUPLE) for ic, icpin in ic_pins_on(net) if ic not in switches]

    # satellites: a 2-pin passive with one pin on a small signal net that reaches exactly one IC, transistor or LED
    # pin; a transistor pin wins (gate resistor at the gate: dual_smd's designer has all 12 at 1.3 mm, same side), then
    # an LED (its current-limiting resistor beside it: werkzeug's R14 / R15), then an IC
    leds = {ref for ref, p in nl.parts.items() if r.kind[ref] != "passive" and len(p.pins) <= 4
            and ("led" in p.footprint.split(":")[0].lower() or p.footprint.split(":")[-1].upper().startswith("LED")
                 or p.value.upper().startswith("LED"))}
    rank = lambda a: 0 if a in switches else 1 if a in leds else 2  # noqa: E731
    for ref, p in nl.parts.items():
        if r.kind[ref] != "passive" or ref in r.owner or len(p.pins) > 3:
            continue
        best, choices = None, []
        for pin, (net, _, _) in p.pins.items():
            if net in r.ground or net in r.power:
                continue
            hits = [(a, b) for a, b in nl.nets[net] if a in switches or a in ics or a in leds]  # (FETs in Package_ libs are ICs)
            if len(hits) == 1 and len(nl.nets[net]) <= 4:
                cand = (rank(hits[0][0]), len(nl.nets[net]), pin, hits[0])
                best = min(best, cand) if best else cand
                choices.append(cand)
        if best:
            _, _, pin, (ic, icpin) = best
            r.owner[ref] = (ic, icpin)
            r.pairs.append((ref, pin, ic, icpin, W_SATELLITE))
            equal = [(c[2], *c[3]) for c in choices if c[0] == best[0]]
            if len(equal) > 1:  # a series part between two ICs: the netlist does not say which one it sits at
                r.series[ref] = equal

    # step-down converters (an IC pin whose small net carries an inductor): its input caps (the hot loop) and the
    # inductor (switch node) sit tight whatever their size (regulator layout notes; dual_smd's inductor had sat
    # 4.4 mm from its pin, the designer's 1.7)
    coils = {ref for ref, p in nl.parts.items() if _prefix(ref) == "L" and len(p.pins) == 2}
    bucks = {ic for ic in ics if ic not in switches and any(
        small(n) and any(a in coils for a, _ in nl.nets[n]) for n, _, _ in nl.parts[ic].pins.values())}
    r.bucks = bucks
    r.pairs = [(a, ap, b, bp, max(w, W_DECOUPLE)) if b in bucks and (a in coils or _prefix(a) == "C") else (a, ap, b, bp, w)
               for a, ap, b, bp, w in r.pairs]
    return r


def cap_weight(bulk: bool, buck: bool) -> float:
    """Pair weight of a decoupling capacitor: a bulk one may sit farther off, except at a step-down converter."""
    return W_DECOUPLE if buck or not bulk else W_DECOUPLE / 4


def _ohms(v: str) -> float:
    """0R0005, R005, 4k7, 0.5m, 10R, 1M -> ohms; 0 when unreadable."""
    m = re.match(r"\s*(\d*)(?:[.,](\d+))?\s*([RkKmMuµ]?)(\d*)", v or "")
    if not (m.group(1) or m.group(2) or m.group(4)):
        return 0.0
    x = float(f"{m.group(1) or 0}.{m.group(2) or m.group(4) or 0}")
    return x * {"R": 1.0, "": 1.0, "k": 1e3, "K": 1e3, "m": 1e-3, "M": 1e6, "u": 1e-6, "µ": 1e-6}[m.group(3)]


def _farads(v: str) -> float:
    m = re.match(r"\s*([\d.]+)\s*([pnuµm]?)", v or "")
    if not m:
        return 0.0
    try:
        x = float(m.group(1))
    except ValueError:
        return 0.0
    return round(x * {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0}[m.group(2)], 15)  # 10 * 1e-6 < 10e-6


def sheet_blocks(nl: Netlist, least: int = 3) -> dict[str, list[str]]:
    """Each schematic sheet below the root with `least` parts or more: designers keep a sheet's parts together (cm4:
    median 11.7 mm from the sheet's centre by hand, 17.3 mm by our placement without blocks)."""
    out: dict[str, list[str]] = {}
    for ref, p in nl.parts.items():
        if p.sheetname not in ("", "/"):
            out.setdefault(p.sheetname, []).append(ref)
    return {k: sorted(v) for k, v in out.items() if len(v) >= least}
