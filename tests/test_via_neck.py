from collections import namedtuple

import pytest

import torch

from copperway.router.necks import ViaNecks

Via = namedtuple("Via", "x_mm y_mm diameter_mm net_name")
BOARD = """(kicad_pcb (version 20241229)
 (zone (net 1) (net_name "LS") (layer "F.Cu") (connect_pads yes (clearance 0.2))
  (filled_polygon (layer "F.Cu") (pts (xy 0 0) (xy 10 0) (xy 10 2.2) (xy 0 2.2)))))"""


@pytest.fixture
def necks(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    b.write_text(BOARD)
    return ViaNecks(b, [{"net": "LS", "min_mm": 1.4, "across": "y"}])


def test_one_via_leaves_bus_minus_antipad(necks):
    left = necks.left_at(necks.rules[0], 5.0, 1.1, [Via(5.0, 1.1, 0.35, "SIG")])
    assert left == pytest.approx(2.2 - 2 * (0.175 + 0.2), abs=0.05)
    assert necks.violations([Via(5.0, 1.1, 0.35, "SIG")]) == []


def test_two_vias_across_violate_own_net_and_off_bus_ignored(necks):
    two = [Via(5.0, 0.5, 0.35, "A"), Via(5.0, 1.7, 0.35, "B")]
    assert {v[1] for v in necks.violations(two)} == {"A", "B"}
    assert necks.violations([Via(5.0, 1.1, 0.35, "LS"), Via(5.0, 5.0, 0.35, "X")]) == []


# --- the GPU router (router/necks.py, route.Router): on CPU
import json  # noqa: E402
from pathlib import Path  # noqa: E402

from copperway.constraints import rules_file as rf  # noqa: E402
from copperway.router import board as bmod  # noqa: E402
from copperway.router.necks import V  # noqa: E402


@pytest.mark.parametrize("across", ["y", "x"])
def test_the_ban_never_allows_what_the_check_refuses(tmp_path, across):
    """router.necks.ban (the cells the router keeps a via out of) agrees with the exact measure: no cell that the
    check refuses is allowed. One foreign via is there already."""
    board = BOARD if across == "y" else BOARD.replace("(xy 10 0) (xy 10 2.2) (xy 0 2.2)", "(xy 2.2 0) (xy 2.2 10) (xy 0 10)")
    (tmp_path / "b.kicad_pcb").write_text(board)
    n = ViaNecks(tmp_path / "b.kicad_pcb", [{"net": "LS", "min_mm": 1.4, "across": across}])
    there = [V(5.0, 0.5, 0.35, "A")] if across == "y" else [V(0.5, 5.0, 0.35, "A")]
    p = 0.05
    ban = n.ban(n.rules[0], -1, -1, p, int(13 / p), int(13 / p), there, 0.35)
    assert ban.any() and not ban.all()
    for i in range(0, ban.shape[0], 4):
        for j in range(0, ban.shape[1], 4):
            x, y = -1 + j * p, -1 + i * p
            new = there + [V(x, y, 0.35, "B")]
            if any(v[1] == "B" for v in n.violations(new)):
                assert ban[i, j], (x, y)


def bus_board(d: Path, with_rule: bool = True) -> Path:
    """An 8 mm wide bus pour LS on F.Cu (y 2 to 10), and two nets A and B. Each has an F.Cu pad and a B.Cu pad at the
    same place inside the bus, so each needs one via there; both lie on x = 10."""
    pad = lambda ref, x, y, net, code, lay: (f'(footprint "R" (layer "{lay}") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                             f'(pad "1" smd rect (at 0 0) (size 0.6 0.6) (layers "{lay}") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 12"), ("20 12", "0 12"), ("0 12", "0 0")])
    zone = ('(zone (net 3) (net_name "LS") (layer "F.Cu") (uuid "z1") (connect_pads yes (clearance 0.2)) '
            '(min_thickness 0.2) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.5)) '
            '(polygon (pts (xy 1 2) (xy 19 2) (xy 19 10) (xy 1 10))) '
            '(filled_polygon (layer "F.Cu") (pts (xy 1 2) (xy 19 2) (xy 19 10) (xy 1 10))))')
    p = d / "bus.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 '(net 2 "B") (net 3 "LS") '
                 f'{pad("A1", 10, 4, "A", 1, "F.Cu")} {pad("A2", 10, 4, "A", 1, "B.Cu")} '
                 f'{pad("B1", 10, 8, "B", 2, "F.Cu")} {pad("B2", 10, 8, "B", 2, "B.Cu")} '
                 f'{pad("L1", 2, 6, "LS", 3, "F.Cu")} {pad("L2", 18, 6, "LS", 3, "F.Cu")} {edge} {zone})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{
        "name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


RULE = {"net": "LS", "min_mm": 6.5, "across": "y"}  # one via (antipad 1.0 mm) leaves 7 mm; two across leave 6 mm


@pytest.mark.parametrize("rule", [False, True], ids=["without", "with"])
def test_the_gpu_router_keeps_two_vias_out_of_one_bus_column(tmp_path, rule):
    """Without the rule the two vias stand in one column of the bus (the test bites); with it, the router routes one
    connection again, and no via breaks the rule. Both connections are routed."""
    from copperway.router.route import Router
    p = bus_board(tmp_path)
    b = bmod.load(p, "jlcpcb", rules_file={"via_necks": [RULE]} if rule else None, rules_name="r.yaml")
    r = Router(b, 0.05, "cpu")
    rep = r.run(iters=50, budget_s=60, log=lambda *_: None)
    assert rep["unrouted"] == 0
    _, vias = r.items()
    bad = ViaNecks(p, [RULE]).violations([(x, y, 0.6, net) for x, y, net in vias])
    if rule:
        assert bad == [] and rep["via_necks"]["left_open"] == 0
        assert b.rules.audit["rules_file"]["rules"][0]["rule"] == "via_necks"
    else:
        assert bad and "via_necks" not in rep


def test_a_via_where_one_alone_breaks_the_rule_is_banned(tmp_path):
    """min 7.2 mm: even one via in the bus leaves too little. The bus net's own vias are free; another net's are not."""
    from copperway.router.grid import INF
    from copperway.router.route import Router
    p = bus_board(tmp_path)
    b = bmod.load(p, "jlcpcb", rules_file={"via_necks": [{**RULE, "min_mm": 7.2}]}, rules_name="r.yaml")
    r = Router(b, 0.05, "cpu")
    (bus, per), = r.neck_ban
    assert bus == r.g.net_id["LS"]
    i, j = r.g.cell(10, 6)
    assert bool(per[0][i, j]) and not bool(per[0][r.g.cell(10, 11)])
    for net, banned in (("A", True), ("LS", False)):
        job = {"net": r.g.net_id[net], "win": (i - 2, i + 3, j - 2, j + 3)}
        CV = torch.full((1, 5, 5), 1.0)  # (a via cost of 1 everywhere in the window)
        r._ban_vias([job], CV)
        assert bool(CV[0, 2, 2] >= INF) == banned


@pytest.mark.parametrize("text, want", [
    ("via_necks: [{net: A}]", "via_necks[0].min_mm: required key is missing"),
    ("via_necks: [{net: A, min_mm: 1, across: z}]", "via_necks[0].across: expected x or y"),
    ("via_necks: [{net: A, min_mm: 1, weights: {F.Cu: -1}}]", "via_necks[0].weights"),
    ("via_necks: [{net: A, min_mm: 1, window: [5, 0, 1, 2]}]", "via_necks[0].window"),
    ("via_necks: [{net: A, min_mm: 1, widht: 2}]", "via_necks[0].widht: unknown key"),
])
def test_via_neck_entries_are_checked(tmp_path, text, want):
    (tmp_path / "r.yaml").write_text(text)
    with pytest.raises(rf.RulesFileError) as e:
        rf.load(tmp_path / "r.yaml")
    assert want in str(e.value)


def test_a_via_neck_without_a_pour_stops_and_an_unfilled_pour_warns(tmp_path):
    p = bus_board(tmp_path)
    with pytest.raises(rf.RulesFileError) as e:
        bmod.load(p, "jlcpcb", rules_file={"via_necks": [{"net": "A", "min_mm": 1}]}, rules_name="r.yaml")
    assert "the board has no pour of this net" in str(e.value)
    with pytest.raises(rf.RulesFileError) as e:
        bmod.load(p, "jlcpcb", rules_file={"via_necks": [{**RULE, "weights": {"B.Cu": 1}}]}, rules_name="r.yaml")
    assert "no pour on B.Cu" in str(e.value)
    text = p.read_text()
    p.write_text(text[:text.index("(filled_polygon")] + "))")
    b = bmod.load(p, "jlcpcb", rules_file={"via_necks": [RULE]}, rules_name="r.yaml")
    assert any("is not filled" in w for w in b.rules.skipped)


def test_route_main_checks_the_routed_board(tmp_path):
    """The whole router command with -c: the report's rules file checks hold via_necks, and it passes."""
    from copperway.router import route
    p = bus_board(tmp_path)
    (tmp_path / "r.yaml").write_text("via_necks:\n  - {net: LS, min_mm: 6.5, across: y}\n")
    rc = route.main([str(p), str(tmp_path / "out"), "--no-drc", "--budget", "60", "--plain", "--device", "cpu",
                     "--pitch", "0.05", "-c", str(tmp_path / "r.yaml"), "--fab", "none"])
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["rules_file"]["checks"]["via_necks"] == {"ok": True, "violations": [], "rules": 1}
    assert rep["via_necks"]["left_open"] == 0 and rc in (0, 2)
