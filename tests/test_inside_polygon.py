"""The fast test for the cells inside a drawn polygon gives matplotlib's answer, also for points on its edges."""
import numpy as np
import pytest
from matplotlib.path import Path

from copperway.router.grid import inside_polygon


@pytest.mark.parametrize("seed", range(40))
def test_the_same_as_matplotlib(seed):
    rng = np.random.default_rng(seed)
    pitch, n = float(rng.choice([0.05, 0.1, 0.037])), int(rng.integers(3, 60))
    xs, ys = 1.3 + np.arange(50) * pitch, 2.7 + np.arange(41) * pitch
    if seed % 2:  # corners and edges exactly on the points of the grid; the polygon crosses itself
        poly = list(zip(xs[rng.integers(0, 50, n)], ys[rng.integers(0, 41, n)]))
    else:  # larger than the grid, too
        poly = list(zip(rng.uniform(xs[0] - 1, xs[-1] + 1, n), rng.uniform(ys[0] - 1, ys[-1] + 1, n)))
    if seed % 5 == 0:
        poly.append(poly[0])  # closed twice
    X, Y = np.meshgrid(xs, ys)
    want = Path(poly).contains_points(np.stack([X.ravel(), Y.ravel()], 1)).reshape(X.shape)
    assert np.array_equal(inside_polygon(poly, xs, ys), want)
