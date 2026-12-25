"""The rules file (-c) and the guides (--guides) in our GPU router, and the SI checks.
Runs on CPU. The routing test also needs kicad-cli."""
import json
import math
import shutil
from pathlib import Path

import pytest

from copperway.constraints import rules_file as rf
from copperway.constraints import standards
from copperway.router import board as bmod
from copperway.router import guides as gmod
from copperway.verify import drc_kicad, si_rules

FIX = Path(__file__).parent / "fixtures"
SI = FIX / "si"


@pytest.fixture
def si_board(tmp_path):
    for f in SI.glob("si.kicad_*"):
        shutil.copy(f, tmp_path / f.name)
    shutil.copy(SI / "constraints.yaml", tmp_path / "constraints.yaml")
    return tmp_path / "si.kicad_pcb"


def _rules(path, text):
    path.write_text(text)
    return rf.load(path)


# --- the file alone
@pytest.mark.parametrize("text, want", [
    ("via_necks: [{net: A, min_mm: 1.4, across: z}]", "via_necks[0].across: expected x or y"),
    ("nets: {A: {widht_mm: 0.3}}", 'nets."A".widht_mm: unknown key'),
    ("nets: {A: {width_mm: -1}}", 'nets."A".width_mm: expected a number above 0'),
    ("nets: {A: {role: loud}}", 'nets."A".role'),
    ("fab: {profile: acme}", "fab.profile"),
    ("diff_pairs: [{p: A}]", "diff_pairs[0].n: required key is missing"),
    ("keepaway: [{a: A, b: B}]", "keepaway[0].min_mm: required key is missing"),
    ("rules: {}", "rules: unknown key"),
])
def test_file_problems_name_the_key(tmp_path, text, want):
    with pytest.raises(rf.RulesFileError) as e:
        _rules(tmp_path / "r.yaml", text)
    assert want in str(e.value)


def test_every_legacy_key_is_known():
    """The schema of constraints/derive_rules.py: each key is applied, recorded, or refused by name (never dropped)."""
    import inspect
    from copperway.constraints import derive_rules
    doc = inspect.getdoc(derive_rules)
    for key in ("current_a", "voltage_v", "z0_ohm", "role", "width_mm", "zdiff_ohm", "gap_mm", "max_skew_mm", "min_mm",
                "temp_rise_c", "outer_copper_mm", "inner_copper_mm", "dielectric_h_mm", "er", "voltage_clearance_table"):
        assert key in doc and key in rf.__doc__
    assert rf.problems({"nets": {"A": {"confidence": 0.3, "source": "x"}}}) == []  # inferred files load


# --- the file against a board
def test_apply_maps_each_rule(si_board, tmp_path):
    intent = _rules(tmp_path / "r.yaml", """
fab: {outer_copper_mm: 0.035, dielectric_h_mm: 0.2, er: 4.5}
nets:
  SPI_*: {width_mm: 0.3}
  OBST: {voltage_v: 300}
  GND: {current_a: 3, role: power}
diff_pairs: [{p: USB_D+, n: USB_D-, zdiff_ohm: 90, gap_mm: 0.25}]
length_groups: [{name: SPI, nets: [SPI_SCK, SPI_MOSI, SPI_MISO], max_skew_mm: 1.0}]
keepaway: [{a: SW_NODE, b: AUDIO_IN, min_mm: 2.0}]
""")
    b = bmod.load(si_board, "jlcpcb", rules_file=intent, rules_name="r.yaml")
    r = b.rules
    assert r.net_width["SPI_SCK"] == pytest.approx(0.3) and r.net_width["GND"] > 1.0  # 3 A on 35 um copper
    assert r.clr("OBST") == pytest.approx(standards.ipc2221b_b2(300))  # IPC-2221B B2
    assert r.pair_gap["USB_D+"] == r.pair_gap["USB_D-"] == 0.25
    assert ("USB_D+", "USB_D-") in r.extra_pairs and 0.2 < r.net_width["USB_D+"] < 0.4  # 90 ohm
    assert r.between("SW_NODE", "AUDIO_IN") == 2.0 and r.clr("SW_NODE") < 2.0  # between these two nets only
    rows = {x["rule"]: x for x in r.audit["rules_file"]["rules"]}
    assert rows["keepaway"]["status"] == "enforced" and rows["role"]["status"] == "recorded"
    assert rows["length_group"]["status"] == "enforced"
    json.dumps(r.audit)  # the report holds it


@pytest.mark.parametrize("text, want", [
    ("nets: {NOPE_*: {width_mm: 0.3}}", "matches no net"),
    ("nets: {GND: {current_a: 2}}", "no copper thickness"),
    ("diff_pairs: [{p: USB_D+, n: NOPE}]", "net missing"),
    ("keepaway: [{a: SW_NODE, b: NOPE, min_mm: 1}]", "matches no net"),
    ("length_groups: [{name: G, nets: [NOPE]}]", "matches no net"),
])
def test_rules_that_do_not_fit_the_board_stop(si_board, tmp_path, text, want):
    intent = _rules(tmp_path / "r.yaml", text)
    with pytest.raises(rf.RulesFileError, match=want):
        bmod.load(si_board, "jlcpcb", rules_file=intent)


def test_current_on_a_board_with_inner_layers_uses_the_inner_width(si_board, monkeypatch):
    from copperway.constraints import derive_rules, ipc2221
    facts = derive_rules.board_facts(si_board)
    facts["copper_layers"] = 4
    monkeypatch.setattr(derive_rules, "board_facts", lambda _b: facts)
    intent = {"fab": {"outer_copper_mm": 0.035, "inner_copper_mm": 0.0175}, "nets": {"GND": {"current_a": 2}}}
    d = rf.derive(intent, si_board)
    assert d["specs"]["GND"].width_mm == pytest.approx(ipc2221.width_mm(2, 10, 0.0175, external=False), abs=1e-4)


def test_write_project_adds_classes_and_rules_and_keeps_the_input(si_board, tmp_path):
    before = si_board.with_suffix(".kicad_pro").read_bytes()
    intent = rf.load(si_board.parent / "constraints.yaml")
    b = bmod.load(si_board, "jlcpcb", rules_file=intent)
    out = tmp_path / "o"
    out.mkdir()
    for f in si_board.parent.glob("si.kicad_*"):
        shutil.copy(f, out / f.name)
    got = rf.write_project(out / "si.kicad_pcb", b.rules.rules_file)
    pro = json.loads((out / "si.kicad_pro").read_text())
    assert got["netclasses"] and any(p["netclass"].startswith("prt_") for p in pro["net_settings"]["netclass_patterns"])
    dru = (out / "si.kicad_dru").read_text()
    assert got["custom_rules"] == 2 and "constraint skew" in dru and "constraint clearance (min 2.0mm)" in dru
    assert si_board.with_suffix(".kicad_pro").read_bytes() == before


# --- guides
def test_guides_problems_name_the_key(tmp_path):
    assert "mode_pref: the GPU router has no shove" in "\n".join(gmod.problems({"version": 1, "nets": {"A": {"mode_pref": "shove"}}}))
    assert "anchors" in "\n".join(gmod.problems({"version": 1, "nets": {"A": {"anchors": [[0, 0]]}}}))
    assert "version: must be 1" in "\n".join(gmod.problems({"nets": {}}))
    assert gmod.problems({"version": 1, "notes": "x", "nets": {"A": {"order": 2, "lock_on_success": True,
                         "corridors": [{"layer": "B.Cu", "polygon": [[0, 0], [1, 0], [1, 1]]}],
                         "via_regions": [{"center": [0, 0], "radius": 1}]}}}) == []


def test_guides_steer_the_router(si_board):
    """A corridor on B.Cu around SPI_SCK puts most of its track there; order and lock_on_success route it first and
    hold it."""
    from copperway.router import route
    g = {"version": 1, "nets": {"SPI_SCK": {"order": 1, "lock_on_success": True,
                                            "corridors": [{"layer": "B.Cu", "polygon": [[112, 118], [153, 118], [153, 122], [112, 122]]}]},
                                "NOPE": {"order": 2}}}
    b = bmod.load(si_board, "jlcpcb")
    errors, warnings = gmod.against_board(g, b.nets, b.copper)
    assert not errors and "NOPE" in warnings[0]
    r = route.Router(b, b.rules.pitch(), "cpu", g)
    k = b.nets.index("SPI_SCK")
    assert r.g_first == [k] and r.g_held == {k} and k in r.g_track
    rep = r.run(200, 60, log=lambda _: None)
    assert rep["unrouted"] == 0
    segs, _ = r.items({k})
    on_b = sum(math.dist(s[:2], s[2:4]) for s in segs if s[4] == "B.Cu")
    assert on_b > 0.6 * sum(math.dist(s[:2], s[2:4]) for s in segs)


# --- SI checks from the board file
def test_board_copper_reads_tracks_vias_and_arcs(tmp_path):
    t, v, n = si_rules.board_copper(FIX / "pic_programmer" / "pic_programmer.kicad_pcb")
    assert (len(t), len(v), n) == (370, 6, 2) and all((x.top_layer, x.bottom_layer) == (0, 2) for x in v)
    board = tmp_path / "a.kicad_pcb"
    board.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (4 "In1.Cu" signal) (2 "B.Cu" signal))'
                     ' (net 0 "") (net 1 "A")'
                     ' (arc (start 0 0) (mid 1 1) (end 2 0) (width 0.2) (layer "In1.Cu") (net 1))'
                     ' (via blind (at 5 5) (size 0.6) (drill 0.3) (layers "F.Cu" "In1.Cu") (net 1)))')
    t, v, n = si_rules.board_copper(board)
    assert n == 3 and {x.layer for x in t} == {4} and {x.net_name for x in t} == {"A"}
    assert sum(math.hypot(x.x2_mm - x.x1_mm, x.y2_mm - x.y1_mm) for x in t) == pytest.approx(math.pi, rel=2e-3)
    assert (v[0].top_layer, v[0].bottom_layer) == (0, 4)


def test_the_si_checks_read_the_board_file(si_board):
    intent = rf.load(si_board.parent / "constraints.yaml")
    d = rf.derive(intent, si_board)
    applied = {"specs": d["specs"], "rules": d["rules"],
               "stackup": {**d["facts"].get("stackup", {}), **(intent.get("fab") or {})}}
    si = rf.check_routed(si_board, applied)  # unrouted: pairs and groups fail, nothing raises
    assert not si["ok"] and not si["diff_pairs"]["ok"] and not si["length_groups"]["ok"]


@pytest.mark.skipif(not drc_kicad.find_kicad_cli(), reason="kicad-cli not installed")
def test_route_with_the_rules_file(si_board, monkeypatch):
    """The SI fixture: the length group is tuned, the file's rules are in the
    output project, KiCad finds no routing error with them, and the input files do not change."""
    from copperway.router import route
    before = {f.name: f.read_bytes() for f in si_board.parent.glob("si.kicad_*")}
    out = si_board.parent / "out"
    rc = route.main([str(si_board), str(out), "--device", "cpu", "--budget", "120", "--plain",
                     "-c", str(si_board.parent / "constraints.yaml")])
    rep = json.loads((out / "report.json").read_text())
    assert rc == 0, rep["result"]
    assert rep["kicad_drc"]["unconnected"] == 0 and rep["kicad_drc"]["routing_errors"] == 0
    assert rep["length_groups_tuned"] == 1 and rep["rules_file"]["checks"]["length_groups"]["ok"]
    assert rep["rules_file"]["checks"]["keepaway"]["ok"] and rep["rules_file"]["custom_rules"] == 2
    # the USB pair goes round the obstacle on one side, together (it split round it before: coupled 0.77)
    pair = rep["rules_file"]["checks"]["diff_pairs"]["pairs"][0]
    assert pair["coupled_fraction"] >= 0.8 and rep["rules_file"]["checks"]["ok"], pair
    assert "prt_skew_SPI" in (out / "si.kicad_dru").read_text()
    assert {f.name: f.read_bytes() for f in si_board.parent.glob("si.kicad_*")} == before


# --- rules from net names, when no -c is given
def _hv_board(tmp_path):
    """Two pads of +48V and two of +5V on a 20 x 10 mm board, KiCad Default clearance 0.2 mm."""
    pad = lambda ref, x, y, net, code: (f'(footprint "R" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") '  # noqa: E731
                                        f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net {code} "{net}")))')
    edge = " ".join(f'(gr_line (start {a}) (end {b}) (layer "Edge.Cuts"))'
                    for a, b in [("0 0", "20 0"), ("20 0", "20 10"), ("20 10", "0 10"), ("0 10", "0 0")])
    p = tmp_path / "hv.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "+48V") '
                 f'(net 2 "+5V") {pad("A1", 3, 3, "+48V", 1)} {pad("A2", 17, 3, "+48V", 1)} {pad("B1", 3, 7, "+5V", 2)} '
                 f'{pad("B2", 17, 7, "+5V", 2)} {edge})')
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [{"name": "Default", "clearance": 0.2,
                                           "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3}]}}))
    return p


def test_a_voltage_in_a_net_name_raises_its_clearance(tmp_path):
    p = _hv_board(tmp_path)
    got = rf.inferred(p)
    assert got == {"nets": {"+48V": {"voltage_v": 48.0, "source": "the net name"}}}  # +5V: 0.1 mm, below the class
    b = bmod.load(p, rules_file=got, rules_name=rf.INFERRED)
    assert b.rules.clr("+48V") == standards.ipc2221b_b2(48) == 0.6 and b.rules.clr("+5V") == 0.2
    assert b.rules.audit["rules_file"]["name"] == rf.INFERRED
    assert rf.inferred(_board_without_volts(tmp_path)) is None


def test_a_low_voltage_in_a_net_name_does_not_overrule_a_fine_clearance(tmp_path):
    """+1V0 at 0.09 mm (zynq-som-pinguz): IPC-2221B asks 0.1 mm at 30 V or less only for bare outer copper."""
    p = _hv_board(tmp_path)
    p.write_text(p.read_text().replace("+5V", "+1V0"))
    pro = p.with_suffix(".kicad_pro")
    pro.write_text(pro.read_text().replace('"clearance": 0.2', '"clearance": 0.09'))
    assert list(rf.inferred(p)["nets"]) == ["+48V"]
    given = {"nets": {"+1V0": {"voltage_v": 1.0}}}  # the user's own rule still counts
    assert bmod.load(p, rules_file=given).rules.clr("+1V0") == standards.ipc2221b_b2(1) == 0.1


def _board_without_volts(tmp_path):
    p = _hv_board(tmp_path)
    q = tmp_path / "plain.kicad_pcb"
    q.write_text(p.read_text().replace("+48V", "MOTOR").replace("+5V", "SENSE"))
    shutil.copy(p.with_suffix(".kicad_pro"), q.with_suffix(".kicad_pro"))
    return q


def test_the_router_names_each_rule_from_a_net_name_and_c_none_turns_them_off(tmp_path, capsys):
    from copperway.router import route
    p = _hv_board(tmp_path)
    assert route.main([str(p), str(tmp_path / "out"), "--device", "cpu", "--budget", "60", "--plain", "--no-drc"]) == 0
    assert "rule from the net name: +48V gets 0.6 mm clearance" in capsys.readouterr().out
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["rules_file"]["file"] == rf.INFERRED and rep["rule_audit"]["rules_file"]["rules"][0]["net"] == "+48V"
    assert any(c.get("clearance") == 0.6 for c in json.loads((tmp_path / "out" / "hv.kicad_pro").read_text())
               ["net_settings"]["classes"])  # KiCad sees the rule too
    assert route.main([str(p), str(tmp_path / "none"), "--device", "cpu", "--budget", "60", "--plain", "--no-drc",
                       "-c", "none"]) == 0
    assert "rule from the net name" not in capsys.readouterr().out
    assert "rules_file" not in json.loads((tmp_path / "none" / "report.json").read_text())
