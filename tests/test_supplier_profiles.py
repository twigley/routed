"""Boundary checks for feature-specific supplier limits and nonblocking assembly advice."""
import json

import pytest

from copperway.verify import fab, practice


def _board(tmp_path, *parts, thickness=0.035, multi=False):
    board = tmp_path / "sample.kicad_pcb"
    inner = '(1 "In1.Cu" power) (2 "In2.Cu" power)' if multi else ""
    stack = f'(stackup (layer "F.Cu" (type "copper") (thickness {thickness})))' if thickness else ""
    board.write_text(f'(kicad_pcb (layers (0 "F.Cu" signal) {inner} (31 "B.Cu" signal)) '
                     f'(setup {stack}) {" ".join(parts)})')
    return board


def _pad(x, net="B", pad_type="smd", side="F", margin=0, package="R_0402_1005Metric", masked=True):
    mask = f'"{side}.Mask"' if masked else ""
    return (f'(footprint "{package}" (property "Reference" "R{x}") (at {x} 5) (layer "{side}.Cu") '
            f'(pad "1" {pad_type} rect (at 0 0) (size 1 1) (net "{net}") '
            f'(solder_mask_margin {margin}) (layers "{side}.Cu" {mask})))')


@pytest.mark.parametrize("gap,fail", [(0.12, True), (0.148, True), (0.1495, False), (0.15, False), (0.16, False)])
def test_smd_different_nets(tmp_path, gap, fail):
    board = _board(tmp_path, _pad(5, "A"), _pad(6 + gap))
    findings = fab.check(board, "jlcpcb")
    assert bool(findings) == fail
    if fail:
        assert findings[0]["limit"] == 0.15
        assert findings[0]["mm"] == pytest.approx(gap)
        assert [f["net"] for f in findings[0]["features"]] == ["A", "B"]
    assert not fab.check(board, "pcbway")


@pytest.mark.parametrize("args", [{"net": "A"}, {"side": "B"}, {"pad_type": "connect"}])
def test_smd_spacing_scope(tmp_path, args):
    assert not fab.check(_board(tmp_path, _pad(5, "A"), _pad(6.12, **args)), "jlcpcb")


def test_separate_limits_keep_their_own_worst_pair(tmp_path):
    board = _board(tmp_path, _pad(5, "A"), _pad(6.12), _pad(10, "A"), _pad(11.08, pad_type="connect"))
    assert {(v["mm"], v["limit"]) for v in fab.check(board, "jlcpcb")} == {(0.12, 0.15), (0.08, 0.10)}


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("ring,fail", [(0.20, True), (0.252, True), (0.2535, False), (0.254, False), (0.26, False)])
def test_two_ounce_component_ring(tmp_path, multi, ring, fail):
    diameter = 0.8 + 2 * ring
    part = (f'(footprint "J" (layer "F.Cu") (at 5 5) (pad "1" thru_hole circle (at 0 0) '
            f'(size {diameter} {diameter}) (drill 0.8) (layers "*.Cu") (net "GND")))')
    board = _board(tmp_path, part, thickness=0.07, multi=multi)
    findings = fab.check(board, "jlcpcb")
    assert bool(findings) == fail
    if fail:
        assert findings[0]["limit"] == 0.254
        assert findings[0]["rule"] == "plated pad annular ring"
    assert not fab.check(_board(tmp_path, part, multi=multi), "jlcpcb")


def test_two_ounce_via_is_not_a_plated_component(tmp_path):
    board = _board(tmp_path, '(via (at 5 5) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "GND"))',
                   thickness=0.07)
    assert not fab.check(board, "jlcpcb")


def test_advice_is_not_a_failure(tmp_path):
    board = _board(tmp_path, _pad(5, "A"), _pad(6.17, package="QFN-16"), thickness=0.07)
    report = practice.check(board, "jlcpcb")
    assert not report["must"]
    advice = report["supplier_review"]
    assert advice["advisory"] and advice["recognised_packages"] == 2
    assert {(f["rule"], f["limit"]) for f in advice["findings"]} == {
        ("assembly pad gap", 1.0), ("mask bridge pad spacing", 0.20)}
    assert report["fab_coverage"]["outer_copper_mm"] == 0.07
    assert report["fab_coverage"]["source"].startswith("https://jlcpcb.com/")
    json.dumps(report, allow_nan=False)


def test_mask_only_where_openings_exist(tmp_path):
    board = _board(tmp_path, _pad(5), _pad(6.12, package="unknown"), thickness=None)
    report = practice.check(board, "jlcpcb")
    assert report["fab_coverage"]["assumptions"]
    assert [f["condition"] for f in report["supplier_review"]["findings"]] == ["1oz black/white"]
    board = _board(tmp_path, _pad(5), _pad(6.12, package="unknown", masked=False))
    assert not practice.check(board, "jlcpcb")["supplier_review"]["findings"]
    assert practice.check(board, "none")["supplier_review"] is None


def test_mask_web_and_copper_spacing_are_different_measurements(tmp_path):
    board = _board(tmp_path, _pad(5, "A", margin=0.03), _pad(6.15, margin=0.03))
    report = practice.check(board, "pcbway")
    assert not report["must"]
    assert {f["mm"] for f in report["supplier_review"]["findings"]} == {0.09}
    assert not practice.check(board, "jlcpcb")["supplier_review"]["findings"]
