"""One reader of the board edge for the placer and the router (footprints.edge_points)."""
import math

import pytest

from copperway.io import sexpr
from copperway.place import run
from copperway.place.footprints import edge_points
from copperway.router import board

EDGE = '(layer "Edge.Cuts")'
P = ((0, 0), (10, 20), (30, -20), (40, 0))


def _curve(p, head="gr_curve"):
    return f"({head} (pts " + " ".join(f"(xy {x} {y})" for x, y in p) + f") {EDGE})"


def _far(points, line):
    """The largest distance from a point to the line."""
    def one(p):
        best = math.inf
        for a, b in zip(line, line[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1)))
            best = min(best, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
        return best
    return max(map(one, points))


def test_a_curve_is_followed_within_a_micrometre():
    line = edge_points(sexpr.parse(_curve(P)))
    assert line[0] == P[0] and line[-1] == P[3]
    true = [tuple((1 - t) ** 3 * a + 3 * t * (1 - t) ** 2 * b + 3 * t * t * (1 - t) * c + t ** 3 * d for a, b, c, d in zip(*P))
            for t in (k / 777 for k in range(778))]
    assert _far(true, line) < 0.0011
    assert len(edge_points(sexpr.parse(_curve([(0, 0), (0.1, 0), (0.2, 0), (0.3, 0)])))) == 9  # a short one stays cheap


@pytest.mark.parametrize("shape", [
    _curve([(0, 0), (0, -8), (10, -8), (10, 0)]) + _curve([(10, 0), (10, 8), (0, 8), (0, 0)]),
    f"(gr_poly (pts (arc (start 0 0) (mid 5 -6) (end 10 0)) (arc (start 10 0) (mid 5 6) (end 0 0))) {EDGE})",
    f"(gr_arc (start 0 0) (mid 5 -6) (end 10 0) {EDGE}) (gr_arc (start 10 0) (mid 5 6) (end 0 0) {EDGE})",
    f"(gr_arc (start 5 0) (end 10 0) (angle 180) {EDGE}) (gr_arc (start 5 0) (end 0 0) (angle 180) {EDGE})",  # KiCad 5
    f"(gr_circle (center 5 0) (end 11 0) {EDGE})", f"(gr_rect (start 0 -6) (end 10 6) {EDGE})",
    f"(gr_poly (pts (xy 0 0) (xy 5 -6) (xy 10 0) (xy 5 6)) {EDGE})"])
def test_the_placer_and_the_router_read_the_same_edge(shape):
    root = sexpr.parse(f"(kicad_pcb {shape})")
    loop, = run.edge_loops(root)
    assert math.dist(loop[0], loop[-1]) < 1e-9
    segs = board._outline_segments(root.children())
    ends = [(a, b) for a, b, *_ in segs] + [(c, d) for *_, c, d in segs]
    for k in (0, 1):
        for pick in (min, max):
            assert pick(p[k] for p in ends) == pytest.approx(pick(p[k] for p in loop), abs=0.02)
    # the same in a footprint, turned and moved
    fp = f'(footprint "m" (layer "F.Cu") (at 20 30 90) {shape.replace("(gr_", "(fp_")})'
    _, moved = run.edge_loops(sexpr.parse(f"(kicad_pcb (gr_rect (start 0 0) (end 90 90) {EDGE}) {fp})"))
    assert moved[0] == pytest.approx((20 + loop[0][1], 30 - loop[0][0]))


def test_text_on_the_edge_layer_is_no_edge_and_does_not_stop_the_frame_check():
    # cm5-minima-rev2 stopped with "Cannot check Edge.Cuts geometry for fp_text"
    text = f'(gr_text "CUT" (at {{}} 5 0) {EDGE})'
    root = sexpr.parse(f"(kicad_pcb (gr_rect (start 0 0) (end 9 9) {EDGE}) {text.format(5)})")
    assert len(run.edge_loops(root)) == 1 and len(board._outline_segments(root.children())) == 4
    moved = sexpr.parse(f"(kicad_pcb (gr_rect (start 0 0) (end 9 9) {EDGE}) {text.format(6)})")
    assert run._edge_signature(root) == run._edge_signature(root) != run._edge_signature(moved)


def test_a_loaded_board_has_the_cut_outs_made_of_curves(tmp_path):
    # The router ran tracks through such a cut-out, and only KiCad's check saw it.
    hole = _curve([(-5, 0), (-5, -8), (5, -8), (5, 0)]) + _curve([(5, 0), (5, 8), (-5, 8), (-5, 0)])
    text = (f'(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) '
            f'(gr_rect (start 0 0) (end 40 20) {EDGE}) (footprint "m" (layer "F.Cu") (at 20 10) '
            f'{hole.replace("(gr_", "(fp_")}))')
    path = tmp_path / "b.kicad_pcb"
    path.write_text(text, encoding="utf-8")
    edges = board.load(path).edges
    assert len(edges) > 20 and any(abs(x1 - 15) < 0.01 and abs(y1 - 10) < 0.01 for x1, y1, *_ in edges)
