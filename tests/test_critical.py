import json

import pytest

from copperway.verify.critical import review


def _run(tmp_path, zones, stack=True, spec=None):
    board = tmp_path / "b.kicad_pcb"
    setup = '(setup (stackup (layer "F.Cu" (type "copper")) (layer "B.Cu" (type "copper"))))' if stack else ""
    fills = "".join(f'(zone (net "{net}") (layer "B.Cu") (filled_polygon (layer "B.Cu") '
                    f'(pts (xy {a} 0) (xy {b} 0) (xy {b} 2) (xy {a} 2))))' for net, a, b in zones)
    board.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) {setup} {fills} '
                     '(segment (start 0 1) (end 10 1) (width 0.2) (layer "F.Cu") (net "CLK")))')
    path = tmp_path / "nets.json"
    path.write_text(json.dumps({"CLK": spec if spec is not None else {"reference": "GND"}}))
    return review(board, path)["nets"]["CLK"]


def test_named_reference(tmp_path):
    assert _run(tmp_path, [("GND", 0, 10)])["status"] == "covered_samples"
    split = _run(tmp_path, [("GND", 0, 4), ("GND", 6, 10), ("VCC", 0, 10)])
    assert split["status"] == "review"
    assert split["gaps"][0]["first_gap_mm"] == [4.05, 1.0]
    assert _run(tmp_path, [("VCC", 0, 10)])["gaps"][0]["uncovered_samples"] == 100


def test_unknown_and_layer(tmp_path):
    assert _run(tmp_path, [])["status"] == "unknown"
    assert _run(tmp_path, [("GND", 0, 10)], False)["status"] == "unknown"
    assert _run(tmp_path, [], spec={"reference": "GND", "layers": ["B.Cu"]})["outside_layers"]
    for bad in ({}, {"reference": "CLK"}, {"reference": "GND", "layers": ["In1.Cu"]}):
        with pytest.raises(ValueError):
            _run(tmp_path, [], spec=bad)
