"""KiCad's check does not finish: the user still gets the routed board, and nobody calls it clean."""
import json
import subprocess
from pathlib import Path

import pytest

from pcbroute import cli
from pcbroute.router import route
from pcbroute.ui.__main__ import compute_result
from pcbroute.verify import drc_kicad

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
def test_all_kicad_calls_share_a_limit_that_follows_the_budget(board, tmp_path, monkeypatch, capsys, budget, least):
    # rs485_isolated: 697 s for a budget of 300 s, most of it in KiCad. Each call had its own 600 s
    now, seen = [0.0], []
    monkeypatch.setattr(route.time, "monotonic", lambda real=route.time.monotonic: real() + now[0])

    def slow(b, *_, timeout=600, **__):
        seen.append(timeout)
        now[0] += 0.9 * least  # KiCad needs most of the time for the first call
        return drc_kicad.parse_drc_json({"violations": [], "unconnected_items": []})

    monkeypatch.setattr(drc_kicad, "run_drc", slow)
    out = tmp_path / "out"
    assert route.main([str(board), str(out), "--budget", budget, "--device", "cpu", "--fab", "none"]) == 0
    assert least - 5 < seen[0] <= least and len(seen) == 2 and 20 <= seen[1] <= 0.11 * least + 9
    assert "waiting for KiCad: its design rule check (DRC) of the new board (at most " in capsys.readouterr().out
