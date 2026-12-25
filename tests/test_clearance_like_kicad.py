"""The clearances that the router keeps are the ones that KiCad's design rule check asks for: a pad's own clearance, a net
class with less than Default, and a net in several classes. KiCad itself is the judge where kicad-cli is installed."""
import ctypes
import json
import re
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from copperway.constraints.derive_rules import base_netclass_value
from copperway.router import board as bmod
from copperway.router.grid import FREE, Grid, pad_dist
from copperway.router.route import Router
from copperway.verify import drc_kicad

CLASSES = [dict(name="Default", clearance=0.2, track_width=0.2, via_diameter=0.6, via_drill=0.3, priority=2147483647),
           dict(name="Big", clearance=0.4, priority=5), dict(name="Small", clearance=0.12, priority=6)]
PATTERNS = [("b*", "Big"), ("s*", "Small")]
RULE = '(rule "r" {} (constraint clearance (min {}mm)))'
PAD_TRACK = "(condition \"A.Type == 'Pad' && B.Type == 'Track'\")"
SMALL_BIG = "(condition \"A.NetClass == 'Small' && B.NetClass == 'Big'\")"

# (net of the pad, the pad's own clearance, its footprint's, net of the track): the clearance that KiCad 10.0.6 asks for
PADS = {
    "no own value": (("d1", None, None, "d2"), 0.2),
    "smaller": (("d1", 0.11, None, "d2"), 0.11),
    "larger": (("d1", 0.3, None, "d2"), 0.3),
    "smaller, the track in a larger class": (("d1", 0.11, None, "b2"), 0.11),
    "between the two classes": (("d1", 0.3, None, "b2"), 0.3),
    "smaller, the pad in a larger class": (("b1", 0.11, None, "d2"), 0.11),
    "below the board minimum": (("d1", 0.06, None, "d2"), 0.08),
    "of the footprint": (("d1", None, 0.11, "d2"), 0.11),
    "the pad's goes before the footprint's": (("d1", 0.11, 0.3, "d2"), 0.11),
    "a larger one of the pad too": (("d1", 0.3, 0.11, "d2"), 0.3),
    "0 on the pad hides the footprint's": (("d1", 0, 0.11, "d2"), 0.2),
    "a small class": (("s1", None, None, "s2"), 0.12),
    "a small class beside Default": (("s1", None, None, "d2"), 0.2),
    "Default beside a small class": (("d1", None, None, "s2"), 0.2),
    "a small class beside a large one": (("s1", None, None, "b2"), 0.4),
    "a pad with no net beside a small class": (("", None, None, "s2"), 0.2),
}
# the same with custom rules: name -> (.kicad_dru, {case: another value than above})
OWN = {k for k, ((_, p, f, _), _) in PADS.items() if p or p is None and f}
RULES = {
    "none": ("", {}),
    "for all nets, larger": (RULE.format("", 0.5), {k: 0.5 for k in PADS if k not in OWN}),
    "pad to track": (RULE.format(PAD_TRACK, 0.45), {k: 0.45 for k in PADS if k not in OWN}),
    "between two classes": (RULE.format(SMALL_BIG, 0.6), {"a small class beside a large one": 0.6}),
}


def _write(path, cases, dru="", classes=CLASSES, patterns=PATTERNS, version=20241229, meta=4, gap=0.02, tracks=True, more=""):
    """A board with one pad for each case, 6 mm apart, and a track `gap` mm from it, for KiCad to report."""
    names = sorted({n for pad, _, _, track in cases for n in (pad, track)} - {""})
    code = {n: i + 1 for i, n in enumerate(names)} | {"": 0}
    own = lambda v: "" if v is None else f"(clearance {v})"  # noqa: E731
    out = [f'(net {c} "{n}")' for n, c in code.items()]
    for i, (net, pad, fp, track) in enumerate(cases):
        y = 5 + 6 * i
        out.append(f'(footprint "R" (layer "F.Cu") (at 9.5 {y}) {own(fp)} (property "Reference" "P{i}" (at 0 0) (layer "F.SilkS")) '
                   f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code[net]} "{net}") {own(pad)}))')
        if tracks:
            out.append(f'(segment (start {10.1 + gap} {y - 1}) (end {10.1 + gap} {y + 1}) (width 0.2) (layer "F.Cu") (net {code[track]}))')
        out.append(f'(footprint "R" (layer "F.Cu") (at 20 {y}) (property "Reference" "Q{i}" (at 0 0) (layer "F.SilkS")) '
                   f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code[track]} "{track}")) '
                   f'(pad "2" smd rect (at 3 0) (size 1 1) (layers "F.Cu") (net {code[track]} "{track}")))')
    h = 6 * len(cases) + 4
    path.write_text(f'(kicad_pcb (version {version}) (generator "pcbnew") (general (thickness 1.6)) (paper "A2") (layers (0 "F.Cu" signal) '
                    f'(2 "B.Cu" signal) (5 "F.SilkS" user) (25 "Edge.Cuts" user)) {" ".join(out)} {more} (gr_rect (start 0 0) (end 30 {h}) '
                    '(stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts")))', encoding="utf-8")
    path.with_suffix(".kicad_pro").write_text(json.dumps({
        "board": {"design_settings": {"rules": {"min_clearance": 0.08, "min_hole_clearance": 0.25}}}, "meta": {"filename": path.name, "version": 3},
        "net_settings": {"meta": {"version": meta}, "classes": classes, "netclass_patterns": [
            {"pattern": p, "netclass": c} for p, c in patterns]}}), encoding="utf-8")
    if dru:
        path.with_suffix(".kicad_dru").write_text("(version 1)\n" + dru, encoding="utf-8")
    return path


def _kicad(path) -> dict:
    """What KiCad asks for: case number -> clearance, from its messages ('... clearance 0.1100 mm; actual ...')."""
    cli = drc_kicad.find_kicad_cli()
    if not cli or not (drc_kicad.kicad_cli_version(cli) or "").startswith("10."):
        pytest.skip("needs kicad-cli 10")
    found = {}
    for e in drc_kicad.run_drc(path).errors:
        if e["type"] == "clearance":
            found[round((e["items"][0]["pos"]["y"] - 5) / 6)] = float(re.search(r"([\d.]+) mm; actual", e["description"])[1])
    return found


def _kept(path) -> list[float]:
    """What the router keeps: for each pad, the smallest gap that its map leaves to a neck track of the other net."""
    b = bmod.load(path)
    g = Grid(b, 0.05)
    X, Y = g.x0 + np.arange(g.W)[None] * g.pitch, g.y0 + np.arange(g.H)[:, None] * g.pitch
    out = []
    for i in range(sum(p.ref.startswith("P") for p in b.pads)):
        p, q = (next(x for x in b.pads if x.ref == f"{r}{i}") for r in "PQ")
        own = g.owner_n[g.net_cls[g.net_id[q.net]], 0].numpy()
        free = ((own == FREE) | (own == g.net_id[q.net])) & (np.abs(Y - p.y) < 2) & (np.abs(X - p.x) < 2)
        out.append(float(np.where(free, pad_dist(p, *np.broadcast_arrays(X, Y)), 9).min()) - b.rules.neck / 2)
    return out


@pytest.mark.parametrize("rule", RULES)
def test_pads_and_small_classes(tmp_path, rule):
    dru, other = RULES[rule]
    path = _write(tmp_path / "b.kicad_pcb", [c for c, _ in PADS.values()], dru, tracks=False)
    for (name, (_, want)), got in zip(PADS.items(), _kept(path)):
        want = other.get(name, want)
        assert want - 1e-6 <= got < want + 0.07, (name, want, got)  # (at most the margin and a cell more)


@pytest.mark.parametrize("rule", RULES)
def test_kicad_asks_for_the_same(tmp_path, rule):
    dru, other = RULES[rule]
    got = _kicad(_write(tmp_path / "b.kicad_pcb", [c for c, _ in PADS.values()], dru))
    assert {n: got.get(i) for i, n in enumerate(PADS)} == {n: other.get(n, want) for n, (_, want) in PADS.items()}


def test_an_old_board_has_0_for_no_clearance(tmp_path):
    case = [("d1", 0, 0.11, "d2")]  # KiCad 8 and older: 0 on the pad is no value, so the footprint's counts
    old = _write(tmp_path / "old.kicad_pcb", case, version=20240108)
    assert bmod.load(old).pads[0].clearance == 0.11
    assert _kicad(old) == {0: 0.11}


def _in(*names):  # a class with only the values given
    return [CLASSES[0], *(dict(name=n, **kw) for n, kw in names)]


# classes of net x, the format of the project, what KiCad takes: clearance, track width, via size and drill
W = dict(track_width=0.5, via_diameter=0.9, via_drill=0.4)
SEVERAL = {
    "the lowest number wins": (_in(("Hi", dict(clearance=0.12, priority=0, **W)), ("Lo", dict(clearance=0.4, priority=5, track_width=0.8,
                                   via_diameter=1.2, via_drill=0.6))), 4, (0.12, 0.5, (0.9, 0.4))),
    "also with the larger value": (_in(("Hi", dict(clearance=0.4, priority=0)), ("Lo", dict(clearance=0.12, priority=5))), 4,
                                   (0.4, 0.2, (0.6, 0.3))),
    "the same number: by name": (_in(("Zed", dict(clearance=0.33, priority=3)), ("Abe", dict(clearance=0.13, priority=3))), 4,
                                 (0.13, 0.2, (0.6, 0.3))),
    "each value on its own": (_in(("Wide", dict(priority=1, track_width=0.8)), ("Via", dict(priority=2, via_diameter=1.1)),
                                  ("Lo", dict(clearance=0.4, priority=5, **W))), 4, (0.4, 0.8, (1.1, 0.4))),
    "no number goes first": (_in(("None", dict(clearance=0.15)), ("Hi", dict(clearance=0.4, priority=0))), 4, (0.15, 0.2, (0.6, 0.3))),
    "the value of Default, with priority": (_in(("Hi", dict(clearance=0.2, priority=1, track_width=0.2)), ("Lo", dict(
        clearance=0.4, priority=2, track_width=0.8))), 4, (0.2, 0.2, (0.6, 0.3))),
    "an old project: the order of the file": (_in(("Zed", dict(clearance=0.33)), ("Abe", dict(clearance=0.13))), 3, (0.33, 0.2, (0.6, 0.3))),
}


@pytest.mark.parametrize("case", SEVERAL)
def test_a_net_in_several_classes(tmp_path, case):
    classes, meta, (clr, width, via) = SEVERAL[case]
    path = _write(tmp_path / "b.kicad_pcb", [("x1", None, None, "x2")], classes=classes, meta=meta,
                  patterns=[("x*", c["name"]) for c in classes[1:]])
    r = bmod.load(path).rules
    assert (r.clr("x1"), r.net_width.get("x1", 0.2), r.via("x1")) == (clr, width, via)
    assert base_netclass_value(json.loads(path.with_suffix(".kicad_pro").read_text()), "x1", "clearance") == clr
    assert _kicad(path) == {0: clr}


def test_the_grid_stays_as_it_is(tmp_path):
    """The cell follows Default's clearance, and Default's nets do not keep farther from each other than without the class."""
    cases = [("d1", None, None, "d2"), ("s1", None, None, "s2")]
    with_, without = (bmod.load(_write(tmp_path / f"{n}.kicad_pcb", cases, patterns=p, tracks=False))
                      for n, p in (("a", PATTERNS), ("b", [])))
    assert with_.rules.clr("s1") == 0.12 and with_.rules.clearance == without.rules.clearance == 0.2
    assert with_.rules.pitch() == without.rules.pitch()
    r = Router(with_, with_.rules.pitch(), "cpu")
    assert r.grow[r.g.net_cls[r.g.net_id["d2"]]] == 0


def _gap(segs, one, two) -> float:
    best = 9.0
    for x1, y1, x2, y2, lay, net, w in segs:
        for u1, v1, u2, v2, l2, n2, w2 in segs:
            if net == one and n2 == two and lay == l2:
                t = np.linspace(0, 1, 400)
                P, Q = (np.stack([a + t * (c - a), b + t * (d - b)], 1) for a, b, c, d in ((x1, y1, x2, y2), (u1, v1, u2, v2)))
                best = min(best, float(np.hypot(*np.moveaxis(P[:, None] - Q[None], -1, 0)).min()) - (w + w2) / 2)
    return best


@pytest.mark.parametrize("other,least", [("s2", 0.12), ("d2", 0.2)])
def test_routed_tracks_of_a_small_class(tmp_path, other, least):
    """Two nets through a slot: with the clearance of the small class both fit, beside Default only one does."""
    wall = " ".join(f'(zone (net 0) (net_name "") (layers {lay}) (hatch edge 0.5) (keepout (tracks not_allowed) (vias not_allowed) '
                    f'(pads allowed) (copperpour allowed) (footprints allowed)) (polygon (pts (xy 8 {a}) (xy 12 {a}) (xy 12 {c}) (xy 8 {c}))))'
                    for lay, a, c in (('"F.Cu"', 0.2, 7.0), ('"F.Cu"', 7.68, 13.8), ('"B.Cu"', 0.2, 13.8)))
    # a slot of 0.68 mm on F.Cu: with the margins of the grid, room for two 0.2 mm tracks with 0.12 mm between them, not with 0.2 mm
    path = tmp_path / "slot.kicad_pcb"
    nets = {"s1": 1, other: 2}
    pads = " ".join(f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "R{n}{x}") (pad "1" smd rect (at 0 0) (size 0.4 0.4) '
                    f'(layers "F.Cu") (net {c} "{n}")))' for (n, c), y in zip(nets.items(), (6.8, 7.6)) for x in (6, 14))
    _write(path, [("s1", None, None, other)])
    text = path.read_text()
    path.write_text(text[:text.index("(net 0")] + '(net 0 "") ' + " ".join(f'(net {c} "{n}")' for n, c in nets.items()) + pads + wall
                    + " " + " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))' for a, b in (
                        ("0 0", "20 0"), ("20 0", "20 14"), ("20 14", "0 14"), ("0 14", "0 0"))) + ")")
    b = bmod.load(path)
    r = Router(b, 0.025, "cpu")
    assert r.run(15, 60)["unrouted"] == (other == "d2")
    assert _gap(r.items()[0], "s1", other) >= least - 1e-6


def test_a_pad_does_not_undo_a_rules_file(tmp_path):
    """A clearance from a rules file, or from a voltage in a net name, holds beside a pad with a smaller one of its own."""
    path = _write(tmp_path / "b.kicad_pcb", [("d1", 0.11, None, "d2"), ("d3", 0.11, None, "d4")], tracks=False)
    b = bmod.load(path, rules_file={"nets": {"d2": {"voltage_v": 100}}, "keepaway": [{"a": "d3", "b": "d4", "min_mm": 0.7}]})
    r, (p1, p3) = b.rules, (next(p for p in b.pads if p.ref == f"P{i}") for i in range(2))
    volts = r.clr("d2")
    assert volts > 0.5 and r.own(p1, r.firm("d2")) == volts and r.own(p1, r.firm("d4")) == 0.11
    assert r.own(p3, r.firm("d4")) == 0.7
    g = Grid(b, 0.05)
    cell = g.cell(10 + volts, 5)  # a track of d2 with its edge nearer than the voltage allows
    assert g.owner_n[g.net_cls[g.net_id["d2"]], 0][cell] != FREE


def test_a_global_rule_between_the_small_class_and_default(tmp_path):
    """0.15 mm for all nets: a relaxation for Default (ignored, stricter than KiCad), but more than the small class has."""
    path = _write(tmp_path / "b.kicad_pcb", [("s1", None, None, "s2"), ("d1", None, None, "d2")], RULE.format("", 0.15))
    r = bmod.load(path).rules
    assert r.clr("s1") == 0.15 and r.clr("d1") == 0.2
    assert _kicad(path) == {0: 0.15, 1: 0.15}


def test_the_core_reads_the_right_map_for_each_net(tmp_path, monkeypatch):
    """The kernel of the Rust core reads one map of footprints for a batch: a batch with nets of the small class and others is
    split, and each result goes back to its connection. (A stand-in for the core: no GPU needed.)"""
    cases = [("d1", None, None, "d2"), ("s1", None, None, "s2"), ("d3", None, None, "d4"), ("s3", None, None, "s4")]
    r = Router(bmod.load(_write(tmp_path / "b.kicad_pcb", cases, tracks=False)), 0.1, "cpu")
    calls = []

    class Core:
        @staticmethod
        def costs(jt, B, *a):
            rows = np.ctypeslib.as_array(ctypes.cast(jt, ctypes.POINTER(ctypes.c_int32)), (B, 10))
            occ_t, C, (L, _, _, Hb, Wb) = a[8], a[19], a[21:26]
            calls.append((occ_t, {int(n) for n in rows[:, 4]}))
            np.ctypeslib.as_array(ctypes.cast(C, ctypes.POINTER(ctypes.c_float)), (B, L, Hb, Wb))[:] = rows[:, 4, None, None, None]
    monkeypatch.setattr(torch.cuda, "current_stream", lambda: SimpleNamespace(cuda_stream=0))
    jobs = r.jobs
    C, CV = torch.zeros((len(jobs), r.g.L, 8, 8)), torch.zeros((len(jobs), 8, 8))
    C, CV = r._costs_core(Core, jobs, C, CV, 1.0, False)
    assert C[:, 0, 0, 0].tolist() == [j["net"] for j in jobs]
    small = {k for n, k in r.g.net_id.items() if n.startswith("s")}
    assert sorted((ptr == r.occ_t.data_ptr(), nets <= small, bool(nets & small)) for ptr, nets in calls) == [
        (False, False, False), (True, True, True)]
