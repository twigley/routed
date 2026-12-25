"""KiCad's check does not finish: the user still gets the routed board, and nobody calls it clean."""
import json
import subprocess
from pathlib import Path

import pytest

from copperway import cli
from copperway.router import route
from copperway.ui.__main__ import compute_result
from copperway.verify import drc_kicad

PAD = '(footprint "p" (layer "F.Cu") (at {} {}) (property "Reference" "{}") (pad "1" smd rect (at 0 0) (size 1 1) ' \
      '(layers "F.Cu" "F.Mask") (net 1 "A")))'
BOARD = ('(kicad_pcb (version 20260206) (generator "t") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) '
         '(net 0 "") (net 1 "A") (gr_rect (start 0 0) (end 12 8) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts")) '
         f'{PAD.format(3, 4, "R1")} {PAD.format(9, 4, "R2")})')
LATE = subprocess.TimeoutExpired("kicad-cli", 600)


@pytest.fixture
def board(tmp_path):
    path = tmp_path / "in" / "b.kicad_pcb"
    path.parent.mkdir()
    path.write_text(BOARD, encoding="utf-8")
    return path


@pytest.mark.parametrize(("error", "said"), [(LATE, "did not finish in 600 s"), (FileNotFoundError("x"), "was not found"),
                                             (RuntimeError("kicad-cli drc failed (3221225477): no complete report"), "3221225477")])
def test_the_router_writes_the_board_and_a_report_that_is_not_ok(board, tmp_path, monkeypatch, capsys, error, said):
    def fail(*_, **__):
        raise error

    monkeypatch.setattr(drc_kicad, "run_drc", fail)
    out = tmp_path / "out"
    assert route.main([str(board), str(out), "--budget", "20", "--device", "cpu", "--fab", "none"]) == 2
    rep = json.loads((out / "report.json").read_text())
    assert "(segment" in (out / "b.kicad_pcb").read_text(encoding="utf-8")
    assert rep["unrouted"] == 0 and said in rep["drc_error"] and "kicad_drc" not in rep and "open_connections" not in rep
    assert not rep["result"]["ok"] and rep["result"]["message"].startswith("NOT CHECKED") and said in capsys.readouterr().out


def test_auto_does_not_call_it_clean(board, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(drc_kicad, "run_drc", lambda *_, **__: (_ for _ in ()).throw(LATE))
    monkeypatch.setattr(route.mps_env, "default_device", lambda: "cpu")
    out = tmp_path / "out"
    assert cli.main(["auto", str(board), "--budget", "20s", "-o", str(out)]) == 2
    rep = json.loads((out / "report.json").read_text())
    assert rep["connected"] and not rep["router_clean"] and rep["board_clean"] is None and rep["drc_error"]
    assert "NOT CHECKED" in capsys.readouterr().out and list(out.rglob("b.kicad_pcb"))
    page = compute_result(out, 1.0)
    assert page["verdict"] == "CONNECTED" and page["tone"] == "warn" and "did not finish" in page["headline"]


def test_the_status_words():
    lab = cli.labels({"unrouted": 0, "drv": 0, "drc_error": "late"})
    assert not lab["router_clean"] and not cli._auto_ok(True, lab) and "NOT CHECKED" in cli._status(lab)
    assert cli._status(cli.labels({"unrouted": 2, "drc_error": "late"})).startswith("INCOMPLETE, NOT CHECKED")
    assert "drc_error" not in cli.labels({"unrouted": 0})
    text = route.outcome({"unrouted": 3, "drc_error": "late"})["message"]
    assert text.startswith("NOT CHECKED") and "3 connection(s) are missing" in text
    assert route.outcome({"unrouted": 0})["ok"]  # --no-drc: the user asked for no check


@pytest.mark.parametrize("budget, least", [("20", 120), ("200", 200)])
def test_the_first_kicad_call_follows_the_budget_and_the_next_gets_enough_for_the_same_work(board, tmp_path, monkeypatch, capsys, budget, least):
    # rs485_isolated: 697 s for a budget of 300 s, most of it in KiCad. Each call had its own 600 s.
    # key-ripper: the first check took 200 of 300 s, so a second one in the rest of the time could never finish
    now, seen = [0.0], []
    monkeypatch.setattr(route.time, "monotonic", lambda real=route.time.monotonic: real() + now[0])

    def slow(b, *_, timeout=600, **__):
        seen.append(timeout)
        now[0] += 0.9 * least  # KiCad needs most of the time for the first call
        return drc_kicad.parse_drc_json({"violations": [], "unconnected_items": []})

    monkeypatch.setattr(drc_kicad, "run_drc", slow)
    out = tmp_path / "out"
    assert route.main([str(board), str(out), "--budget", budget, "--device", "cpu", "--fab", "none"]) == 0
    assert least - 5 < seen[0] <= least + 1e-6 and len(seen) == 2 and 1.35 * least - 1e-6 <= seen[1] <= 1.35 * least + 9  # (1e-6: float rounding of the clock sum)
    assert "waiting for KiCad: its design rule check (DRC) of the new board (at most " in capsys.readouterr().out


@pytest.mark.parametrize("late", [False, True])
def test_a_second_check_that_fails_keeps_the_first_result(board, tmp_path, monkeypatch, capsys, late):
    via = '(zone (net 1) (net_name "A") (layer "B.Cu") (polygon (pts (xy 1 1) (xy 11 1) (xy 11 7) (xy 1 7))))' \
          '(via (at 6 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))'
    board.write_text(BOARD[:-1] + via + ")", encoding="utf-8")
    seen = []
    monkeypatch.setattr(route, "loose_kept_vias", lambda k, d: list(k) if len(seen) == 1 else [])
    monkeypatch.setattr(route, "stitching_that_fits", lambda vias, *_: list(vias))

    def check(b, *_, **__):
        seen.append(Path(b).read_text(encoding="utf-8"))
        if late and len(seen) == 2:
            raise LATE
        return drc_kicad.parse_drc_json({"violations": [], "unconnected_items": []})

    monkeypatch.setattr(drc_kicad, "run_drc", check)
    out = tmp_path / "out"
    assert route.main([str(board), str(out), "--budget", "20", "--device", "cpu", "--fab", "none"]) == 0
    rep, final = json.loads((out / "report.json").read_text()), (out / "b.kicad_pcb").read_text(encoding="utf-8")
    assert len(seen) == 3 and seen[0].count("(via") == 1 and seen[1].count("(via") == 0
    assert final == seen[0 if late else 1]
    assert "drc_error" not in rep and rep["kicad_drc"]["unconnected"] == 0 and rep["result"]["ok"]
    assert ("so they stay" in capsys.readouterr().out) == late
    assert rep["stitching_vias"]["kept"] == (1 if late else 0)
