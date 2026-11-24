"""Grid A* (§6.4) returns optimal paths: its cost equals the reference Dijkstra (pcbroute/grid/sweep_reference.py)."""
import numpy as np
import pytest

from pcbroute.grid import sweep_reference as ref
from pcbroute.grid import waypoint_astar as wa


def _path_cost(path, via):
    c = 0
    for (k0, i0, j0), (k1, i1, j1) in zip(path, path[1:]):
        c += via if k0 != k1 else (wa.DIAG if i0 != i1 and j0 != j1 else wa.ORTHO)
    return c


def test_astar_matches_dijkstra():
    rng = np.random.default_rng(1)
    checked = 0
    for _ in range(200):
        h, w = int(rng.integers(4, 18)), int(rng.integers(4, 18))
        ok = rng.random((2, h, w)) > rng.uniform(0, 0.4)
        free = np.argwhere(ok)
        if len(free) < 2:
            continue
        s, g = (tuple(int(v) for v in free[i]) for i in rng.choice(len(free), 2, replace=False))
        via = int(rng.integers(500, 20000))
        dist = ref.dijkstra(ok.astype(np.int64), [s], via)
        path = wa.astar(ok, ok[0] & ok[1], s, g, via)
        if dist[g] >= ref.INF:
            assert path is None
        else:
            assert path[0] == s and path[-1] == g and _path_cost(path, via) == dist[g]
            checked += 1
    assert checked > 100


def test_turning_points_keeps_corners_and_vias():
    path = [(0, 0, 0), (0, 0, 1), (0, 0, 2), (0, 1, 3), (0, 2, 4), (1, 2, 4), (1, 3, 4)]
    assert wa.turning_points(path) == [(0, 0, 0), (0, 0, 2), (0, 2, 4), (1, 2, 4), (1, 3, 4)]


def test_raster_skips_out_of_window_and_matches_geometry():
    win = wa.Window(0.0, 0.0, 10.0, 10.0, 0.1)
    m = np.zeros((win.h, win.w), bool)
    wa._segment(m, win, 20, 5, 30, 5, 0.5)          # entirely outside: must not paint the border
    wa._rect(m, win, -5, -5, 1, 1)
    assert not m.any()
    r = np.zeros_like(m)
    wa._rect(r, win, 5.0, 5.0, 0.97, 0.97)          # pads are drawn half a cell generous (conservative):
    ys, xs = np.nonzero(r)                          # exact would stop at 4.1 / 5.9
    assert xs.min() * 0.1 == pytest.approx(4.0) and xs.max() * 0.1 == pytest.approx(6.0)
    wa._segment(m, win, 2.0, 5.0, 8.0, 5.0, 0.5)
    ys, xs = np.nonzero(m)
    assert xs.min() * 0.1 == pytest.approx(1.5) and xs.max() * 0.1 == pytest.approx(8.5)
    assert ys.min() * 0.1 == pytest.approx(4.5) and ys.max() * 0.1 == pytest.approx(5.5)
    assert not m[50, 10] and m[50, 15] and not m[44, 50] and m[45, 50]
