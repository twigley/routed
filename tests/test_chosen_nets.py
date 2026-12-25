"""Route only chosen nets (--only-nets, --skip-nets; copperway/router/chosen.py): which nets they are, that the copper of
the other nets stays as it is, and that the result keeps "the chosen nets" and "the whole board" apart."""
import json
import re
import shutil
from pathlib import Path

import pytest

from copperway import cli
from copperway.io import sexpr
from copperway.router import board as bmod
from copperway.router import chosen, route
from copperway.router.route import Router
from tests.test_keep_tracks import DETOUR, FIX, _add, _pair_board, _spans

NETS = ["/usb/D+", "/usb/D-", "CLK_N", "CLK_P", "Net-(U1-A{slash}B)", "SDA", "VBUS"]
MEMBER = {n: {"Default"} for n in NETS} | {"VBUS": {"Power"}, "SDA": {"Bus"}}
PAIRS = [("CLK_P", "CLK_N"), ("/usb/D+", "/usb/D-")]


def _choose(only=(), skip=()):
    return chosen.choose(only, skip, NETS, {*NETS, "ONE_PAD"}, MEMBER, PAIRS)


def test_names_wildcards_and_classes():
    assert _choose(["SDA"]).routed == ["SDA"]
    assert _choose(["CLK_*", "VBU?"]).routed == ["CLK_N", "CLK_P", "VBUS"]
    assert _choose(["class:Pow*"]).routed == ["VBUS"]
    assert _choose(["Net-(U1-A/B)"]).routed == ["Net-(U1-A{slash}B)"]  # as KiCad shows the name
    c = _choose(skip=["/usb/*", "class:Bus"])
    assert c.routed == ["CLK_N", "CLK_P", "Net-(U1-A{slash}B)", "VBUS"] and c.left_out == ["/usb/D+", "/usb/D-", "SDA"]
    assert "ONE_PAD" in c.others and not c.added
    assert _choose(["CLK_*", "SDA"], ["SDA"]).routed == ["CLK_N", "CLK_P"]


@pytest.mark.parametrize("only, skip, words", [
    (["sda"], [], ['--only-nets "sda"', "Did you mean SDA?"]),
    (["D+"], [], ["Did you mean /usb/D+?"]),  # the sheet path is missing
    ([], ["XYZ"], ['--skip-nets "XYZ"', "The board has 7 such nets"]),
    (["SDA,VBUS"], [], ["Give the option once for each pattern"]),
    (["class:Fast"], [], ["net class", "Bus, Default, Power"]),
    (["ONE_*"], [], ["ONE_PAD has fewer than two pads"]),
    (["SDA"], ["*"], ["leave no net to route"]),
    (["SDA", "typo*"], [], ['"typo*"']),  # one good pattern does not hide a bad one
])
def test_a_pattern_that_does_not_fit_is_an_error(only, skip, words):
    with pytest.raises(chosen.NetsError) as e:
        _choose(only, skip)
    assert all(w in str(e.value) for w in words), str(e.value)


def test_a_chosen_half_of_a_pair_brings_the_other_and_a_left_out_half_stops():
    c = _choose(["CLK_P"])
    assert c.routed == ["CLK_N", "CLK_P"] and c.added == ["CLK_N"]
    for only, skip in (([], ["CLK_N"]), (["CLK_P"], ["CLK_N"])):
        with pytest.raises(chosen.NetsError, match="CLK_P and CLK_N are a differential pair.*leaves out only CLK_N"):
            _choose(only, skip)


def test_the_kept_half_of_a_pair_leads_the_chosen_half(tmp_path):
    p = _pair_board(tmp_path, DETOUR)
    b = bmod.load(p, keep="locked", only=["CLK_N"])  # CLK_P has unlocked tracks. The user did not name it
    assert b.nets == ["CLK_N", "CLK_P"] and len(b.kept) == len(DETOUR) - 1
    r = Router(b, 0.05, "cpu")
    assert {b.nets[j["net"]] for j in r.jobs} == {"CLK_N"} and set(r.kept_tracks) == {r.g.net_id["CLK_P"]}


def _three(tmp_path: Path, copper: str = "") -> Path:
    """Nets A, B and C, two pads each, in three rows. C can go straight or around."""
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    pads = " ".join(pad(f"{n}{i}", x, y, n, k) for k, (n, y) in enumerate((("A", 3), ("B", 6), ("C", 9)), 1)
                    for i, x in ((1, 3), (2, 17)))
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    p = tmp_path / "t.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'(net 2 "B") (net 3 "C") {pads} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return _add(p, copper) if copper else p


SEG = '(segment (start {}) (end {}) (width 0.25) (layer "{}") (net {}) (uuid "{}"))'
OLD_A = SEG.format("3 3", "8 4", "F.Cu", 1, "a1")
OLD_B = SEG.format("3 6", "9 7.3", "F.Cu", 2, "b1") + '(via (at 9 7.3) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 2) (uuid "b2"))'
OLD_NONE = SEG.format("10 10.8", "12 10.8", "B.Cu", 0, "n1")


def _route(p: Path, out: Path, *argv) -> tuple[int, dict, str]:
    rc = route.main([str(p), str(out), "--device", "cpu", "--budget", "60", "--plain", "--fab", "none", "--no-drc", *argv])
    if not (out / "report.json").exists():
        return rc, {}, ""
    return rc, json.loads((out / "report.json").read_text()), (out / p.name).read_text(encoding="utf-8")


def _net_items(text: str, code: int) -> list[str]:
    return [s for s in _spans(text) if re.search(rf"\(net {code}\b", s)]


@pytest.mark.parametrize("argv", [["--only-nets", "A"], ["--skip-nets", "B", "--skip-nets", "C"]])
def test_only_the_chosen_net_gets_copper_and_the_rest_stays_byte_for_byte(tmp_path, argv):
    p = _three(tmp_path, OLD_A + OLD_B + OLD_NONE)
    rc, rep, text = _route(p, tmp_path / "out", *argv)
    before = p.read_text()
    for code in (0, 2, 3):
        assert _net_items(text, code) == _net_items(before, code)
    assert OLD_A in text and len(_net_items(text, 1)) > 1  # its own track stays, and the rest of the net is new
    c = rep["chosen_nets"]
    assert c["routed"] == ["A"] and c["left_out"] == ["B", "C"] and c["connected"] and rep["connections"] == 1
    assert rc == chosen.EXIT and rep["result"]["ok"] is False and rep["result"]["chosen_ok"] is True
    assert "All connections of the chosen nets routed" in rep["result"]["message"]
    assert "NOT READY TO ORDER: 2 net(s) were left out" in rep["result"]["message"]


def test_with_keep_locked_only_the_chosen_net_loses_its_tracks(tmp_path):
    p = _three(tmp_path, OLD_A + OLD_B + OLD_NONE)
    b = bmod.load(p, keep="locked", only=["A"])
    assert sorted(k.uid for k in b.kept) == ["b1", "b2", "n1"]
    _, _, text = _route(p, tmp_path / "out", "--only-nets", "A", "--keep-tracks", "locked")
    assert OLD_A not in text and _net_items(text, 2) == _net_items(p.read_text(), 2)


def test_two_runs_connect_the_board(tmp_path):
    p = _three(tmp_path)
    rc, first, text = _route(p, tmp_path / "one", "--only-nets", "A")
    assert rc == chosen.EXIT and not _net_items(text, 2)
    one = _net_items(text, 1)
    rc, second, text = _route(tmp_path / "one" / p.name, tmp_path / "two", "--keep-tracks", "all")
    assert rc == 0 and second["unrouted"] == 0 and "chosen_nets" not in second and second["result"]["ok"]
    assert _net_items(text, 1) == one and _net_items(text, 2) and _net_items(text, 3)


def test_an_unknown_name_stops_before_anything_is_written(tmp_path, capsys):
    rc, rep, _ = _route(_three(tmp_path), tmp_path / "out", "--only-nets", "Q*")
    assert rc == 1 and not rep and not (tmp_path / "out").exists()
    assert 'copperway: --only-nets "Q*": no net with two or more pads matches.' in capsys.readouterr().err


def test_no_pass_touches_a_plane_that_is_left_out(tmp_path):
    """Four layers with a B plane: without a choice, B's pads get vias to it. With only A chosen, the router knows no plane
    to repair or to join, but it still routes A around B's pads."""
    p = _three(tmp_path)
    zone = ('(zone (net 2) (net_name "B") (layer "In1.Cu") (min_thickness 0.2) (fill yes) (polygon (pts (xy 0.5 0.5) '
            '(xy 19.5 0.5) (xy 19.5 11.5) (xy 0.5 11.5))))')
    p.write_text(p.read_text().replace('(31 "B.Cu" signal)', '(1 "In1.Cu" signal) (2 "In2.Cu" signal) (31 "B.Cu" signal)'))
    _add(p, zone)
    every = Router(bmod.load(p, keep="all"), 0.1, "cpu")
    assert every.g.plane_mask and any(j.get("via_end") for j in every.jobs)
    r = Router(bmod.load(p, keep="all", only=["A"]), 0.1, "cpu")
    assert not r.g.plane_mask and not r.g.plane_layers and len(r.jobs) == 1
    assert r.g.layer_cost.tolist() == every.g.layer_cost.tolist()  # a track on the plane's layer still costs more


# --- the result words
def _rep(mine=0, others=0, routing_errors=0, checked=True, **more):
    rows = [{"net": "A", "ends": []}] * mine + [{"net": "B", "ends": []}] * others
    c = chosen.Chosen(["A"], [], ["A"], ["B"], [], {"B"})
    rep = {"unrouted": mine, "output": "x", "drv": routing_errors, **more}
    if checked:
        rep["kicad_drc"] = {"unconnected": mine + others, "unconnected_capped": False, "errors": routing_errors,
                            "routing_errors": routing_errors}
        rep["open_connections"] = rows
    rep["chosen_nets"] = chosen.summary(c, rep, [{"net": "B", "ends": []}])
    rep["result"] = route.outcome(rep)
    return rep


@pytest.mark.parametrize("rep, ok, words, status", [
    (_rep(0, 1), True, ["All connections of the chosen nets routed", "NOT READY TO ORDER: 1 connection(s) are open in nets that were left out"],
     "CHOSEN NETS CONNECTED; WHOLE BOARD NOT CONNECTED (1 open in nets left out)"),
    (_rep(0, 0), True, ["the whole board connected, but this run did not route the 1 net(s)", "copperway verify --strict"],
     "CHOSEN NETS CONNECTED; WHOLE BOARD CONNECTED (1 net(s) left out: run copperway verify)"),
    (_rep(2, 1), False, ["2 connection(s) of the chosen nets are missing", "1 connection(s) are open in nets"],
     "CHOSEN NETS INCOMPLETE; WHOLE BOARD NOT CONNECTED (1 open in nets left out)"),
    (_rep(2, 0), False, ["2 connection(s) of the chosen nets are missing"], "CHOSEN NETS INCOMPLETE; WHOLE BOARD NOT CONNECTED"),
    (_rep(0, 1, 1), False, ["1 design-rule error(s) from the routing"], "CHOSEN NETS CONNECTED, router DRC errors; WHOLE"),
    (_rep(0, 0, checked=False), True, ["KiCad did not check the whole board"], "CHOSEN NETS CONNECTED; WHOLE BOARD NOT CHECKED"),
    (_rep(0, 3), True, ["2 of them were joined before this run (B)"], "CHOSEN NETS CONNECTED; WHOLE BOARD NOT CONNECTED (3"),
])
def test_the_result_never_calls_the_board_ready(rep, ok, words, status):
    res = rep["result"]
    assert res["ok"] is False and res["chosen_ok"] is ok and all(w in res["message"] for w in words), res["message"]
    lab = {**cli.labels({**rep, "kicad_cli": rep.get("kicad_drc")}), "checks": {"fab": "passed"}}
    assert cli._status(lab).startswith(status) and "CLEAN" not in cli._status(lab)


def test_a_stopped_run_speaks_of_the_chosen_nets():
    rep = _rep(1, 4, stopped={"stage": "resolving", "after_s": 3})
    assert "1 connection(s) of the chosen nets are open." in rep["result"]["message"]


def test_kicad_list_at_its_limit_uses_the_count_of_the_router():
    rep = _rep(0, 499)
    rep["kicad_drc"]["unconnected_capped"] = True
    rep["unrouted"] = 3
    c = chosen.Chosen(["A"], [], ["A"], ["B"], [], {"B"})
    got = chosen.summary(c, rep, None)
    assert got["open"] == 3 and not got["connected"] and got["opened_in_others"] is None
    assert "at least 499" in route.outcome({**rep, "chosen_nets": got})["message"]


def test_a_net_that_nobody_knows_counts_for_the_chosen_nets():
    c = chosen.Chosen(["A"], [], ["A"], [], [], {"X{slash}Y"})
    mine, rest = chosen.split(c, [{"net": "X/Y"}, {"net": None}, {"net": "new"}, {"net": "A"}])
    assert [r["net"] for r in rest] == ["X/Y"] and [r["net"] for r in mine] == [None, "new", "A"]


# --- the command
@pytest.fixture
def stub(monkeypatch):
    calls = []

    def gpu(b, out, budget, fab="jlcpcb", keep="locked", constraints=None, guides=None, copper_rules="auto", **nets):
        calls.append({"keep": keep, **nets})
        out.mkdir(parents=True, exist_ok=True)
        (out / Path(b).name).write_bytes(Path(b).read_bytes())
        rep = _rep(0, 1)
        return {**rep, "kicad_cli": rep["kicad_drc"], "clean_pass": False, "unrouted": 1, "output": str(out / Path(b).name)}
    monkeypatch.setattr(cli, "_route_gpu", gpu)
    return calls


def test_without_a_kicad_check_nobody_calls_the_whole_board_connected(tmp_path, monkeypatch, capsys):
    p, out = _three(tmp_path), tmp_path / "out"

    def main(argv):
        d = Path(argv[1])
        d.mkdir(parents=True, exist_ok=True)
        (d / p.name).write_bytes(p.read_bytes())
        (d / "report.json").write_text(json.dumps(_rep(0, 0, checked=False, drc_error="late")))
        return 2
    monkeypatch.setattr(route, "main", main)
    assert cli.main(["auto", str(p), "-o", str(out), "--only-nets", "A"]) == 2
    rep = json.loads((out / "report.json").read_text())
    assert rep["connected"] is False and rep["unrouted"] is None and rep["chosen_nets"]["connected"] is True
    said = capsys.readouterr().out
    assert "WHOLE BOARD NOT CHECKED" in said and "unconnected unknown" in said


def test_auto_passes_the_nets_on_and_exits_with_3(tmp_path, stub, capsys):
    p, out = _three(tmp_path), tmp_path / "out"
    assert cli.main(["auto", str(p), "-o", str(out), "--only-nets", "A", "--only-nets=-5V", "--skip-nets", "B"]) == 3
    assert stub == [{"keep": "all", "only": ["A", "-5V"], "skip": ["B"]}]
    assert "CHOSEN NETS CONNECTED; WHOLE BOARD NOT CONNECTED (1 open in nets left out)" in capsys.readouterr().out
    assert cli.main(["report", str(out)]) == 0
    said = capsys.readouterr().out
    assert "CHOSEN NETS CONNECTED" in said and "CLEAN" not in said
    # revise keeps the choice, and never removes the tracks of a net that it would not route again
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {A: {order: 1}}\n")
    assert cli.main(["revise", str(out), "--guides", str(tmp_path / "g.yaml")]) == 3
    assert stub[-1] == {"keep": "all", "only": ["A"]}
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {B: {order: 1}}\n")
    assert cli.main(["revise", str(out), "--guides", str(tmp_path / "g.yaml")]) == 1 and len(stub) == 2
    assert "the run left out B" in capsys.readouterr().err


def test_a_schematic_is_refused(tmp_path, stub, capsys):
    (tmp_path / "s.kicad_sch").write_text("(kicad_sch)")
    assert cli.main(["auto", str(tmp_path / "s.kicad_sch"), "-o", str(tmp_path / "out"), "--skip-nets", "A"]) == 1
    assert "need a placed board" in capsys.readouterr().err and not stub and not (tmp_path / "out").exists()


def test_critical_nets_by_hand_then_the_rest_on_a_real_board(tmp_path):
    """The designer's tracks of two nets of the ecc83 board stay. Run 1 routes some of the other nets, run 2 the rest."""
    from copperway.verify import drc_kicad
    if not drc_kicad.find_kicad_cli():
        pytest.skip("kicad-cli not found")
    hand = {"Net-(P1-PM)", "Net-(U1A-G)"}
    text, out, last = (FIX / "ecc83-pp.kicad_pcb").read_text(encoding="utf-8"), [], 0
    for head, a, c in sexpr.top_level_spans(text):
        if head in ("segment", "arc", "via") and not any(f'"{n}"' in text[a:c] for n in hand):
            out.append(text[last:a])
            last = c
    p = tmp_path / "ecc83-pp.kicad_pcb"
    p.write_text("".join(out) + text[last:], encoding="utf-8", newline="\n")
    shutil.copy(FIX / "ecc83-pp.kicad_pro", tmp_path)
    kept = _spans(p.read_text(encoding="utf-8"))
    assert len(kept) == 26
    base = ["--device", "cpu", "--budget", "120", "--plain"]
    rc = route.main([str(p), str(tmp_path / "one"), *base, "--only-nets", "Net-(P*"])
    rep, one = json.loads((tmp_path / "one" / "report.json").read_text()), (tmp_path / "one" / p.name).read_text(encoding="utf-8")
    c = rep["chosen_nets"]
    assert rc == chosen.EXIT and c["connected"] and c["open_in_others"] > 0 and rep["result"]["chosen_ok"], rep["result"]
    assert all(s in one for s in kept) and rep["kept_copper"]["changed"] == []
    assert {o["reason"]["category"] for o in rep["open_connections"]} == {"left_out"}
    rc = route.main([str(tmp_path / "one" / p.name), str(tmp_path / "two"), *base, "--keep-tracks", "all"])
    rep, two = json.loads((tmp_path / "two" / "report.json").read_text()), (tmp_path / "two" / p.name).read_text(encoding="utf-8")
    assert rc == 0 and rep["result"]["ok"] and rep["kicad_drc"]["unconnected"] == 0, rep["result"]
    assert all(s in two for s in _spans(one))
