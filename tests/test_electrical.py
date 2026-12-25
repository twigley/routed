"""Critical signal checks use explicit targets and completed routes only."""
import json

import pytest

from copperway.verify.critical import review


def _run(tmp_path, opts, *, zones=((0, 12),), mate=10, change=False, incomplete=False):
    board = tmp_path / "signal.kicad_pcb"
    stack = """(setup (stackup (layer "F.Cu" (type "copper") (thickness 0.035))
                         (layer "dielectric 1" (type "core") (thickness 0.2) (epsilon_r 4.2))
                         (layer "B.Cu" (type "copper") (thickness 0.035))))"""
    fills = "".join(f'(zone (net "GND") (layer "{layer}") (filled_polygon (layer "{layer}") '
                    f'(pts (xy {a} 0) (xy {b} 0) (xy {b} 3) (xy {a} 3))))'
                    for a, b in zones for layer in ("F.Cu", "B.Cu"))
    signal = '(segment (start 1 1) (end 11 1) (width 0.2) (layer "F.Cu") (net "P"))'
    if mate:
        signal += f'(segment (start 1 1.4) (end {1 + mate} 1.4) (width 0.2) (layer "F.Cu") (net "N"))'
    if change:
        signal += """(via (at 11 1) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "P"))
                     (via (at 11 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "GND"))
                     (segment (start 11 1) (end 8 1) (width 0.2) (layer "B.Cu") (net "P"))"""
    board.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) {stack} {fills} {signal})')
    path = tmp_path / "targets.json"
    path.write_text(json.dumps({"P": {"reference": "GND", **opts}}))
    result = review(board, path, incomplete=incomplete)
    json.dumps(result, allow_nan=False)
    return result["nets"]["P"]


def test_subsample_slit_and_separate_fills(tmp_path):
    for split in [((0, 5.995), (6.005, 12)), ((0, 6), (6, 12))]:
        row = _run(tmp_path, {}, zones=split)
        assert row["boundaries"] and not row["gaps"] and row["status"] == "review"
    row = _run(tmp_path, {"reference_layers": ["F.Cu"]})
    assert row["status"] == "review" and row["gaps"][0]["reason"]


def test_transition_lists_both_reference_layers(tmp_path):
    row = _run(tmp_path, {}, change=True)
    assert row["transitions"] == [{"at_mm": [11, 1], "layers": ["B.Cu", "F.Cu"],
                                   "reference_layers": ["B.Cu", "F.Cu"], "nearest_reference_via_mm": 1}]
    assert row["status"] == "review"


def test_skew_and_unsupported_run(tmp_path):
    opts = {"pair": "N", "max_skew_mm": 0.2, "impedance_ohm": 90}
    row = _run(tmp_path, opts, mate=9)
    assert row["pair"]["skew_mm"] == 1 and row["pair"]["status"] == "review"
    assert row["impedance"]["status"] == "unknown"
    for kwargs in ({"incomplete": True}, {"mate": None}):
        row = _run(tmp_path, opts, **kwargs)
        assert "skew_mm" not in row["pair"] and "range_ohm" not in row["impedance"]
        assert row["status"] == "unknown"


def test_supported_explicit_impedance(tmp_path):
    row = _run(tmp_path, {"pair": "N", "max_skew_mm": 0, "impedance_ohm": 90})
    assert row["pair"]["skew_mm"] == 0 and row["impedance"]["status"] == "estimated"
    assert row["impedance"]["range_ohm"][0] > 0
    row = _run(tmp_path, {"impedance_ohm": 10, "impedance_tolerance_pct": 2}, mate=None)
    assert row["impedance"]["status"] == "review"


@pytest.mark.parametrize("opts", [{"pair": "P"}, {"pair": "GND"}, {"max_skew_mm": 1},
                                  {"impedance_ohm": 0}, {"impedance_ohm": True}, {"impedance_tolerance_pct": 1},
                                  {"pair": "N", "max_skew_mm": -1}, {"reference_layers": []}])
def test_invalid_target(tmp_path, opts):
    with pytest.raises(ValueError):
        _run(tmp_path, opts)
