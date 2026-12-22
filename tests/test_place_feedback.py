"""Feedback from a route that left connections open into the next placement (placer.place(feedback=...))."""
import math

from pcbroute.io import sexpr
from pcbroute.place import footprints, function, placer
from pcbroute.place.netlist import Netlist, Part

FP = footprints.info("demo", sexpr.parse(
    '(footprint "demo" (layer "F.Cu") (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")))'))


def _netlist(nets):
    parts = {}
    for net, nodes in nets.items():
        for ref, pin in nodes:
            parts.setdefault(ref, Part(ref, "", "demo", "/" + ref)).pins[pin] = (net, "passive", "")
    return Netlist(parts, nets)


def test_open_connections_become_counts_for_nets_and_parts():
    opens = [{"net": "A", "ends": [{"kind": "pad", "part": "U1", "pad": "3"}, {"kind": "pad", "part": "R1", "pad": "1"}]},
             {"net": "A", "ends": [{"kind": "pad", "part": "U1", "pad": "4"}, {"kind": "track", "part": None}]},
             {"net": None, "ends": [{"kind": "other", "part": None}]}]
    assert placer.feedback_from_opens(opens) == {"nets": {"A": 2}, "parts": {"U1": 2, "R1": 1}}
    assert placer.feedback_from_opens([]) is None and placer.feedback_from_opens(None) is None


def test_feedback_leaves_out_plane_nets_unknown_nets_and_parts_that_are_no_ic():
    gnd = [(f"C{i}", "2") for i in range(8)]
    nl = _netlist({"SIG": [("U1", "1"), ("R1", "1")], "GND": gnd, "GND_s": [("C1", "1"), ("R1", "2")]})
    roles = function.Roles(ground={"GND", "GND_s"})
    items = [placer.Item("U1", FP, "ic"), placer.Item("U2", FP, "ic"), placer.Item("R1", FP, "passive")]
    fb = {"nets": {"SIG": 1, "GND": 3, "GND_s": 1, "not on the board": 1}, "parts": {"U1": 2, "U2": 1, "R1": 5}}
    boost, crowded = placer.feedback_terms(fb, nl, roles, items)
    assert boost == {"SIG": placer.FEEDBACK_NET, "GND_s": placer.FEEDBACK_NET}  # GND has a pour: not a matter of distance
    assert crowded == {"U1": placer.FEEDBACK_ESCAPE}                             # U2 has one open pad, R1 is no IC
    assert placer.feedback_terms(None, nl, roles, items) == ({}, {})


def test_an_open_net_weighs_more_and_never_less_than_a_signal():
    nl = _netlist({"SIG": [("U1", "1"), ("R1", "1")], "GND_s": [("U1", "2"), ("R2", "1")], "B": [("R1", "2"), ("R2", "2")]})
    items = [placer.Item(r, FP, "passive") for r in ("U1", "R1", "R2")]
    roles = function.Roles(ground={"GND_s"})
    plain = dict(zip(placer.Problem(items, nl, roles, (0, 0, 10, 10))._net_names,
                     (w for w, _ in placer.Problem(items, nl, roles, (0, 0, 10, 10)).nets)))
    p = placer.Problem(items, nl, roles, (0, 0, 10, 10), net_boost={"SIG": 2.0, "GND_s": 2.0})
    got = dict(zip(p._net_names, (w for w, _ in p.nets)))
    assert plain == {"SIG": 1.0, "GND_s": 0.3, "B": 1.0}
    assert got == {"SIG": 2.0, "GND_s": 2.0, "B": 1.0}


def test_an_ic_with_open_pins_gets_more_room_and_other_parts_do_not():
    fine = footprints.info("qfn", sexpr.parse('(footprint "qfn" (layer "F.Cu") ' + " ".join(
        f'(pad "{i}" smd rect (at {0.4 * i} 0) (size 0.2 0.6) (layers "F.Cu"))' for i in range(1, 11)) + ")"))
    items = [placer.Item("U1", fine, "ic"), placer.Item("U2", fine, "ic"), placer.Item("R1", FP, "passive")]
    placer.set_escape(items, 0.8, True)
    assert [it.escape for it in items] == [0.8, 0.8, 0.0]
    placer.set_escape(items, 0.8, True, more={"U1": 1.6, "R1": 1.6})
    assert [it.escape for it in items] == [1.28, 0.8, 0.0]
    coarse = [placer.Item("U1", FP, "ic"), placer.Item("U2", FP, "ic")]  # no fine pitch: no margin of its own
    placer.set_escape(coarse, 0.8, True, more={"U1": 1.6})
    assert coarse[0].escape == 1.28 and coarse[1].escape == 0.0


def _place(feedback):
    # U1 and U2 are fixed, 30 mm apart. R1 joins U1 on a signal net and U2 on a small local ground net, which
    # weighs 0.3: R1 sits at U1. The route then leaves the ground net open.
    nl = _netlist({"SIG": [("U1", "1"), ("R1", "1")], "GND_s": [("U2", "1"), ("R1", "1")]})
    roles = function.Roles(ground={"GND_s"})
    roles.kind = {"U1": "ic", "U2": "ic", "R1": "passive"}
    items = [placer.Item("U1", FP, "ic", 5, 10, fixed=True), placer.Item("U2", FP, "ic", 35, 10, fixed=True),
             placer.Item("R1", FP, "passive")]
    res = placer.place(items, nl, roles, (0, 0, 40, 20), iters=300, restarts=1, feedback=feedback)
    assert not res["failed"]
    return res, items[2]


def test_feedback_moves_a_part_toward_the_net_that_stayed_open():
    res, r1 = _place(None)
    assert res["feedback"] is None and math.hypot(r1.x - 5, r1.y - 10) < 5
    res, r1 = _place({"nets": {"GND_s": 1}, "parts": {"U2": 1, "R1": 1}})
    assert res["feedback"] == {"nets": ["GND_s"], "parts": []}
    assert math.hypot(r1.x - 35, r1.y - 10) < 5


OPENS = [{"net": "A", "ends": [{"kind": "pad", "part": "U1", "pad": "3"}, {"kind": "pad", "part": "R1", "pad": "1"}]}]


def _auto(monkeypatch, tmp_path):
    """`pcbroute auto` on a schematic with a placer and a router that do nothing: the feedback each placement got."""
    import json
    import time
    from pathlib import Path
    from types import SimpleNamespace

    from pcbroute import cli, router
    now, seen = [0.0], []
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    def place(args, out, *a, **kw):
        seen.append(kw.get("feedback"))
        now[0] += 1.0
        return {"board": str(out / "b.kicad_pcb"), "outline_mm": [10, 20], "unplaced": [], "kicad_check": {"status": "passed"},
                **({"feedback": {"nets": ["A"], "parts": []}} if kw.get("feedback") else {})}

    def route(argv):
        now[0] += 1.0
        out = Path(argv[1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "b.kicad_pcb").write_text("(kicad_pcb)")
        (out / "report.json").write_text(json.dumps({"unrouted": 1, "open_connections": OPENS}))
        return 2

    monkeypatch.setattr(cli, "_place", place)
    monkeypatch.setattr(router, "route", SimpleNamespace(main=route), raising=False)
    cli.main(["auto", "b.kicad_sch", "-o", str(tmp_path / "out"), "--budget", "300s"])
    return seen, json.loads((tmp_path / "out" / "report.json").read_text())


def test_auto_gives_no_feedback_unless_the_switch_is_on(monkeypatch, tmp_path):
    monkeypatch.delenv("PCBROUTE_PLACE_FEEDBACK", raising=False)
    seen, report = _auto(monkeypatch, tmp_path)
    assert len(seen) == 3 and seen == [None, None, None]
    assert all("feedback" not in a for a in report["attempts"])


def test_auto_gives_the_open_connections_of_the_best_route_to_the_next_placement(monkeypatch, tmp_path):
    monkeypatch.setenv("PCBROUTE_PLACE_FEEDBACK", "1")
    seen, report = _auto(monkeypatch, tmp_path)
    assert seen[0] is None
    assert seen[1] == seen[2] == {"nets": {"A": 1}, "parts": {"U1": 1, "R1": 1}}
    assert "feedback" not in report["attempts"][0] and report["attempts"][1]["feedback"] == {"nets": ["A"], "parts": []}


def test_auto_can_give_the_room_without_the_net_weights(monkeypatch, tmp_path):
    monkeypatch.setenv("PCBROUTE_PLACE_FEEDBACK", "room")
    seen, _ = _auto(monkeypatch, tmp_path)
    assert seen[0] is None and seen[1] == {"nets": {}, "parts": {"U1": 1, "R1": 1}}


def test_feedback_room_is_dropped_when_the_parts_do_not_fit_with_it():
    # A fixed IC fills most of a small board. With 1.6 times its fan-out margin, R1 fits nowhere: the placer drops
    # the extra room, not the part.
    big = footprints.info("big", sexpr.parse(
        '(footprint "big" (layer "F.Cu") (fp_rect (start -4 -4) (end 4 4) (layer "F.CrtYd")) '
        + " ".join(f'(pad "{i}" smd rect (at {-3.6 + 0.4 * i} -3.6) (size 0.2 0.6) (layers "F.Cu"))' for i in range(1, 11)) + ")"))
    nl = _netlist({"SIG": [("U1", "1"), ("R1", "1")], "B": [("U1", "2"), ("R1", "1")]})
    roles = function.Roles()
    roles.kind = {"U1": "ic", "R1": "passive"}

    def run(feedback):
        items = [placer.Item("U1", big, "ic", 6, 6, fixed=True), placer.Item("R1", FP, "passive")]
        return placer.place(items, nl, roles, (0, 0, 13.4, 12), iters=60, restarts=1, escape=1.0, feedback=feedback)
    assert run(None)["failed"] == [] and run(None)["dropped_to_fit"] == []
    res = run({"nets": {"SIG": 1, "B": 1}, "parts": {"U1": 2}})
    assert res["failed"] == [] and res["dropped_to_fit"] == ["feedback room"]
