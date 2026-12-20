"""Open connections: from KiCad's unconnected items to report.json, `pcbroute report` and the web page."""
import json

import pytest

from pcbroute import cli
from pcbroute.ui import __main__ as ui
from pcbroute.verify.opens import SHOWN, open_connections


def _items(*texts):
    return {"type": "unconnected_items", "items": [
        {"description": t, "pos": {"x": 10.0 + i, "y": 20.5}, "uuid": str(i)} for i, t in enumerate(texts)]}


@pytest.mark.parametrize("text,net,want", [  # the first three are verbatim from KiCad 10.0.6
    ("PTH pad 1 [/VPP/MCLR] of P2", "/VPP/MCLR", ("pad", "P2", "1", None)),
    ("Pad 2 [/pic_sockets/VCC_PIC] of JP1 on bottom_layer", "/pic_sockets/VCC_PIC", ("pad", "JP1", "2", "bottom_layer")),
    ("Track [VCC] on top_layer, length 10.8725 mm", "VCC", ("track", None, None, "top_layer")),
    ("Pad A1 [D[0]] of U1 on F.Cu", "D[0]", ("pad", "U1", "A1", "F.Cu")),
    ("Pad [GND] of J1 on F.Cu", "GND", ("pad", "J1", None, "F.Cu")),
    ("Via [GND] on F.Cu - B.Cu", "GND", ("via", None, None, "F.Cu - B.Cu")),
    ("Zone 'top' [GND] on F.Cu, priority 1", "GND", ("pour", None, None, "F.Cu")),
    ("something new", None, ("other", None, None, None)),
])
def test_each_kind_of_end(text, net, want):
    [row] = open_connections([_items(text, text)])
    end = row["ends"][0]
    assert row["net"] == net and (end["kind"], end["part"], end["pad"], end["layer"]) == want
    assert (end["x"], end["y"], end["description"]) == (10.0, 20.5, text)


def _auto(tmp_path, monkeypatch, ext, n):
    """`pcbroute auto` with the router replaced by a report of n open connections."""
    rows = open_connections([_items(f"PTH pad {k + 1} [N{k:02}] of J1", f"Pad 1 [N{k:02}] of R{k} on F.Cu") for k in range(n)])

    def place(args, folder, *a, **k):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "b.kicad_pcb").write_text("(kicad_pcb)")
        return {"board": str(folder / "b.kicad_pcb"), "outline_mm": [10, 10], "unplaced": [],
                "kicad_check": {"status": "passed"}}

    def route(argv):
        from pathlib import Path
        out = Path(argv[1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "b.kicad_pcb").write_text("(kicad_pcb)")
        (out / "report.json").write_text(json.dumps({"unrouted": n, "kicad_drc": {
            "unconnected": n, "errors": 0, "routing_errors": 0}, "open_connections": rows}))

    monkeypatch.setattr(cli, "_place", place)
    monkeypatch.setattr("pcbroute.router.route.main", route)
    src, out = tmp_path / f"b.kicad_{ext}", tmp_path / "out"
    src.write_text("(kicad_pcb)")
    assert cli.main(["auto", str(src), "-o", str(out), "--router", "gpu"]) == (2 if n else 0)
    return out, rows


@pytest.mark.parametrize("ext", ["pcb", "sch"])
def test_list_reaches_every_reader(tmp_path, monkeypatch, capsys, ext):
    n = SHOWN + 3
    out, rows = _auto(tmp_path, monkeypatch, ext, n)
    rep = json.loads((out / "report.json").read_text())
    assert rep["open_connections"] == rows and len(rows) == rep["unrouted"] == n
    capsys.readouterr()
    assert cli.main(["report", str(out)]) == 0
    text = capsys.readouterr().out
    assert "open:    N00: J1 pad 1 at (10.00, 20.50) mm to R0 pad 1 on F.Cu at (11.00, 20.50) mm" in text
    assert text.count("open: ") == SHOWN + 1 and "3 more not shown" in text
    monkeypatch.setattr(ui, "win_path", str)
    res = ui.compute_result(out, 1)
    assert len(res["open_connections"]) == SHOWN and res["open_hidden"] == 3


def test_complete_board_lists_nothing(tmp_path, monkeypatch, capsys):
    out, _ = _auto(tmp_path, monkeypatch, "pcb", 0)
    assert json.loads((out / "report.json").read_text())["open_connections"] == []
    capsys.readouterr()
    cli.main(["report", str(out)])
    assert "open:" not in capsys.readouterr().out


def test_legacy_failures_still_print(tmp_path, capsys):
    (tmp_path / "report.json").write_text(json.dumps({"output": "x", "unrouted": 1, "drv": 0, "failures": [
        {"net": 1, "net_name": "SDA", "from": [1, 2, 0], "to": [3, 4, 0], "suggested_category": "blocked"}]}))
    assert cli.main(["report", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "unrouted: SDA [1, 2] -> [3, 4] (blocked)" in out and "open:" not in out


def test_report_prints_vias_from_best(tmp_path, capsys):
    (tmp_path / "best").mkdir()
    (tmp_path / "report.json").write_text(json.dumps({"output": "x", "unrouted": 0, "drv": 0}))
    (tmp_path / "best" / "report.json").write_text(json.dumps({"vias": 7}))
    assert cli.main(["report", str(tmp_path)]) == 0
    assert "vias 7" in capsys.readouterr().out


def test_report_omits_unknown_vias(tmp_path, capsys):
    (tmp_path / "report.json").write_text(json.dumps({"output": "x", "unrouted": 0, "drv": 0}))
    assert cli.main(["report", str(tmp_path)]) == 0
    assert "vias" not in capsys.readouterr().out
