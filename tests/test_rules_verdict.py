"""A board that misses a rule of the user's rules file is never called clean, on the command line, on the web page,
in report.json or by verify, although KiCad's DRC finds no error."""
import json

import pytest

from copperway import cli
from copperway.bench.suite import _metrics
from copperway.constraints import rules_file
from copperway.router.route import outcome
from copperway.ui.__main__ import compute_result
from copperway.verify import si_rules
from copperway.verify.si_rules import Track

NOT_MET = ["pair /D+ and /D-: the two tracks run at the 0.2 mm gap on 24% of their length, at least 80% is needed"]


def _router_report(not_met, **kicad):
    k = {"unconnected": 0, "errors": 0, "routing_errors": 0, **kicad}
    rep = {"unrouted": k["unconnected"], "kicad_drc": k, "fab": {"profile": "jlcpcb", "violations": []},
           "rules_file": {"file": "rules.yaml", "checks": {}, "not_met": not_met}}
    return {**rep, "result": outcome(rep)}


@pytest.fixture
def router(monkeypatch):
    """The router replaced by a function that writes a report with these unmet rules."""
    def use(not_met, **kicad):
        from copperway.router import route

        def main(argv):
            out = cli.Path(argv[1])
            out.mkdir(parents=True, exist_ok=True)
            (out / cli.Path(argv[0]).name).write_text(cli.Path(argv[0]).read_text())
            rep = _router_report(not_met, **kicad)
            (out / "report.json").write_text(json.dumps(rep))
            return 0 if rep["result"]["ok"] else 2
        monkeypatch.setattr(route, "main", main)
    return use


def _auto(tmp_path):
    b = tmp_path / "b.kicad_pcb"
    b.write_text('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)))')
    return cli.main(["auto", str(b), "-o", str(tmp_path / "out"), "-c", "none"]), json.loads((tmp_path / "out" / "report.json").read_text())


def test_unmet_rules_change_every_verdict(router, tmp_path, capsys):
    router(NOT_MET)
    rc, rep = _auto(tmp_path)
    said = capsys.readouterr().out
    assert rc == 2 and "BOARD CLEAN" not in said and "RULES NOT MET" in said and NOT_MET[0] in said
    assert rep["board_clean"] and rep["rules_ok"] is False and rep["rules_not_met"] == NOT_MET  # KiCad's verdict stays its own
    assert rep["checks"]["kicad_cli"] == "passed" and rep["checks"]["rules_file"] == "failed"
    assert not rep["result"]["ok"] and rep["result"]["message"].startswith("RULES NOT MET: all connections are routed")
    cli.main(["report", str(tmp_path / "out")])
    said = capsys.readouterr().out
    assert "BOARD CLEAN" not in said and "RULES NOT MET" in said and "rules file failed" in said
    page = compute_result(tmp_path / "out", 1.0)
    assert page["verdict"] == "RULES NOT MET" and page["tone"] == "bad" and not page["rules_ok"] and NOT_MET[0] in page["headline"]
    assert not _metrics(rep)["clean"]


def test_met_rules_and_no_rules_stay_clean(router, tmp_path, capsys):
    router([])
    rc, rep = _auto(tmp_path)
    assert rc == 0 and rep["rules_ok"] and "BOARD CLEAN" in capsys.readouterr().out
    assert compute_result(tmp_path / "out", 1.0)["verdict"] == "BOARD CLEAN" and _metrics(rep)["clean"]
    assert "rules_ok" not in cli.labels({"unrouted": 0, "drv": 0})  # (no rules file)


def test_open_connections_come_first(router, tmp_path, capsys):
    router(NOT_MET, unconnected=2)
    rc, rep = _auto(tmp_path)
    assert rc == 2 and "INCOMPLETE, RULES NOT MET" in capsys.readouterr().out
    msg = rep["result"]["message"]
    assert msg.startswith("NOT READY TO ORDER: 2 connection(s) are missing") and NOT_MET[0] in msg


def test_unmet_says_which_rule_and_by_how_much():
    line = lambda net, y, x1=10, w=0.2: Track(0, y, x1, y, w, 0, net)  # noqa: E731
    checks = {
        "diff_pairs": si_rules.check_diff_pairs([line("P", 0), line("N", 2, 12)], [("P", "N", 0.2)]),
        "impedance": si_rules.check_impedance([line("Z", 0)], {"Z": {"z0_ohm": 50}},
                                              {"dielectric_h_mm": 1.5, "er": 4.5, "outer_copper_mm": 0.035}),
        "length_groups": si_rules.check_length_groups({"A": 30, "B": 32}, [{"name": "G", "nets": ["A", "B"], "max_mm": 1.0}]),
        "keepaway": si_rules.check_keepaway([line("P", 0), line("N", 1)], [{"a": "P", "b": "N", "min_mm": 2.0}]),
        "reference": {"ok": False}, "via_stubs": {"ok": False}}  # (advice: nobody asked for these)
    got = si_rules.unmet(checks)
    assert len(got) == 5
    assert "10 mm of 10 mm" in got[0] and "asks for 50 ohm" in got[0]
    assert "0%" in got[1] and "differ by 2 mm, at most 0.5 mm" in got[2]
    assert "length group G: the lengths differ by 2 mm, at most 1 mm" in got[3] and "closer than 2 mm" in got[4]


def test_reference_plane_of_a_4_layer_board_is_the_next_inner_layer():
    fill = [{"net": "GND", "layer": "In1.Cu", "polygon": [(-1, -1), (11, -1), (11, 1), (-1, 1)]}]
    t = [Track(0, 0, 10, 0, 0.2, 0, "D")]
    assert si_rules.check_reference(t, {"D"}, fill, copper_layers=4)["ok"]
    assert not si_rules.check_reference(t, {"D"}, fill)["ok"]


@pytest.fixture
def routed(tmp_path):
    b = tmp_path / "best" / "b.kicad_pcb"
    b.parent.mkdir()
    b.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "P") (net 2 "N") '
                 '(segment (start 0 0) (end 10 0) (width 0.2) (layer "F.Cu") (net 1)) '
                 '(segment (start 0 5) (end 10 5) (width 0.2) (layer "F.Cu") (net 2)))')
    (tmp_path / "rules.yaml").write_text("diff_pairs: [{p: P, n: N, gap_mm: 0.2}]\n")
    return b


def test_verify_checks_the_rules_of_the_run(routed, tmp_path, capsys, monkeypatch):
    from copperway.verify import drc_kicad, practice
    monkeypatch.setattr(drc_kicad, "find_kicad_cli", lambda: "kicad-cli")
    monkeypatch.setattr(drc_kicad, "run_drc", lambda *a, **k: drc_kicad.parse_drc_json({"violations": [], "unconnected_items": []}))
    monkeypatch.setattr(practice, "check", lambda *a, **k: {"fab": "jlcpcb", "must": [], "counts": {}})

    def verify(*extra):
        rc = cli.main(["verify", str(routed), *extra])
        return rc, json.loads(capsys.readouterr().out)
    assert verify()[0] == 0  # no run beside the board, no -c: only KiCad and the fab
    rc, res = verify("-c", str(tmp_path / "rules.yaml"))
    assert rc == 2 and not res["ok"] and res["checks"]["rules_file"] == "failed" and "at least 80%" in res["rules_not_met"][0]
    (routed.parent / "report.json").write_text(json.dumps({"rules_file": {"file": str(tmp_path / "rules.yaml"), "not_met": []}}))
    assert verify()[0] == 2  # found through the report of the run
    assert verify("-c", "none")[0] == 0
    (tmp_path / "rules.yaml").unlink()
    rc, res = verify()
    assert rc == 0 and "not checked" in res["rules_note"] and verify("--strict")[0] == 1


def test_check_board_refuses_a_rule_that_does_not_fit(routed, tmp_path):
    (tmp_path / "x.yaml").write_text("diff_pairs: [{p: P, n: Q}]\n")
    with pytest.raises(rules_file.RulesFileError, match="net missing"):
        rules_file.check_board(routed, tmp_path / "x.yaml")
