"""A reported fab minimum must point to the feature(s) that set it."""
import json

import pytest

from copperway.verify import fab, practice


def _board(tmp_path, *body):
    path = tmp_path / "features.kicad_pcb"
    path.write_text('(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) ' + " ".join(body) + ")")
    return path


def _track(net, y, width=0.2, layer="F.Cu"):
    return f'(segment (start 2 {y}) (end 9 {y}) (width {width}) (layer "{layer}") (net "{net}"))'


def _via(net, x, y):
    return f'(via (at {x} {y}) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "{net}"))'


def _results(path):
    return {v["rule"]: v for v in json.loads(json.dumps(fab.check(path, "jlcpcb"), allow_nan=False))}


def test_worst_track_pair_keeps_filtered_indices_and_count(tmp_path):
    path = _board(tmp_path, _track("CLK", 4), _track("CLK", 4.04), _track("ignored", 4.22, layer="B.Cu"),
                  _track("A", 3.72), _track("B", 4.27))
    gap = _results(path)["track to track clearance"]
    assert (gap["count"], gap["mm"], gap["limit"]) == (3, 0.03, 0.1)
    assert gap["suggestion"]
    assert gap["features"] == [
        {"kind": "track", "net": net, "layers": ["F.Cu"], "at_mm": [2, y], "end_mm": [9, y]}
        for net, y in [("CLK", 4.04), ("B", 4.27)]]


def test_near_equal_measurements_select_worst_before_rounding(tmp_path):
    p = _board(tmp_path, _track("A", 2, 0.0504), _track("B", 4, 0.0502))
    issue = _results(p)["track width"]
    assert (issue["count"], issue["mm"], issue["features"][0]["net"]) == (2, 0.05, "B")


def test_via_pairs_use_the_matching_holes_and_track(tmp_path):
    p = _board(tmp_path, _via("Distant", 2, 2), _via("CLK", 5, 5), _via("D", 5.45, 5),
               _track("Distant", 9), _track("USB", 5.32))
    r = _results(p)
    for rule in ("hole to hole", "via to via clearance"):
        features = r[rule]["features"]
        assert [f["at_mm"] for f in features] == [[5, 5], [5.45, 5]]
        assert [f["net"] for f in features] == ["CLK", "D"]
    for rule in ("via hole to track", "via to track clearance"):
        a, b = r[rule]["features"]
        assert (a["kind"], b["kind"], b["net"]) == ("via", "track", "USB")


def test_pad_and_hole_identity(tmp_path):
    p = _board(tmp_path, '(footprint "R" (layer "F.Cu") (at 5 5) (property "Reference" "R13") '
               '(pad "2" thru_hole circle (at 0 0) (size 1 1) (drill 0.6) (layers "*.Cu") (net "VDD")))',
               _track("VDD", 2), _track("CLK", 5.65), _via("VDD", 8, 8), _via("A", 5.85, 5))
    r = _results(p)
    a, b = r["track to pad clearance"]["features"]
    assert (a["net"], b["ref"], b["pad"], b["net"], b["at_mm"]) == ("CLK", "R13", "2", "VDD", [5, 5])
    h, t = r["plated hole to track"]["features"]
    assert (h["kind"], h["ref"], h["pad"], t["net"]) == ("pth", "R13", "2", "CLK")
    assert r["via to pad clearance"]["features"][0]["at_mm"] == [5.85, 5]


def test_pour_locations_and_edges(tmp_path):
    p = _board(tmp_path, '(gr_line (start 0 0) (end 12 0) (layer "Edge.Cuts"))',
               '(zone (net "GND") (net_name "GND") (layers "F.Cu") (filled_polygon (layer "F.Cu") '
               '(pts (xy 1 0.1) (xy 10 0.1) (xy 10 4) (xy 1 4))))',
               _track("A", 4.15), _track("B", 4.12), _via("C", 6, 4.36))
    r = _results(p)
    for rule, net in [("pour to via clearance", "C"), ("pour to track clearance", "B")]:
        pour, other = r[rule]["features"]
        assert (pour["net"], pour["layers"], other["net"]) == ("GND", ["F.Cu"], net)
        assert pour["at_mm"][1] == pytest.approx(4.0)
    pour, edge = r["pour to board edge"]["features"]
    assert (edge["layers"], edge["at_mm"], edge["end_mm"]) == (["Edge.Cuts"], [0, 0], [12, 0])
    assert pour["at_mm"][1] == pytest.approx(0.1)


def test_practice_exposes_coverage_even_on_clean_board(tmp_path):
    p = _board(tmp_path, _track("A", 5))
    assert practice.check(p, "none")["fab_coverage"] is None
    for profile in ("jlcpcb", "pcbway"):
        report = practice.check(p, profile)
        assert not report["must"]
        assert "solder mask webs" in report["fab_coverage"]["not_checked"]
        assert "trace-to-pad drill and etch tolerances" in report["fab_coverage"]["not_checked"]


def test_pour_to_edge_in_blocks_gives_the_full_matrix_result():
    """The pour-to-edge minimum is taken block by block to bound the memory: the same value and pair, and the first
    of equal minima, as one argmin over the full distance matrix."""
    import numpy as np

    from copperway.router.route import _pt_seg
    rng = np.random.default_rng(1)
    P, S = rng.uniform(0, 10, (997, 2)), rng.uniform(0, 10, (61, 4))
    P[700] = P[3]  # an equal minimum in a later block: the earlier one wins
    for rows in (1, 61, 500, 10 ** 9):
        d = _pt_seg(P, S)
        i, j = np.unravel_index(d.argmin(), d.shape)
        assert fab._nearest_pair(P, S, rows) == (d[i, j], i, j)


def test_pour_to_edge_with_a_cap_keeps_the_exact_value_below_it():
    """A big problem uses a tree for the candidates and measures them exactly: below the cap, the same result as the
    full matrix; with no pair below the cap, no result."""
    import numpy as np

    from copperway.router.route import _pt_seg
    rng = np.random.default_rng(2)
    P, S = rng.uniform(0, 10, (3000, 2)), rng.uniform(0, 10, (400, 4))
    S[:, 2:] = S[:, :2] + rng.uniform(-0.3, 0.3, (400, 2))  # (short segments, as on a detailed outline)
    P[2500] = P[7]
    d = _pt_seg(P, S)
    i, j = np.unravel_index(d.argmin(), d.shape)
    assert fab._nearest_pair(P, S, 1000, cap=d.min() + 0.5) == (d[i, j], i, j)
    assert fab._nearest_pair(P, S, 1000, cap=d.min() / 2) == (np.inf, 0, 0)
