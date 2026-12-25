"""The grid cell: tracks of the width that the search uses pack with no lost room."""
import math

import pytest

from copperway.router import route  # noqa: F401  (first: it loads torch in the right order)
from copperway.router.board import Rules


@pytest.mark.parametrize("track,clearance", [(0.127, 0.127), (0.1, 0.127), (0.25, 0.2), (0.1, 0.09), (0.5, 0.3), (1.5, 0.5)])
def test_a_track_takes_just_under_whole_cells(track, clearance):
    r = Rules(clearance=clearance, track=track)
    p = r.pitch()
    n = r.packed(p) / p
    assert 0.025 <= p <= 0.1
    assert math.ceil(n) >= 6 and math.ceil(n) - n < 0.05


def test_the_smallest_cell_stays():
    assert Rules(clearance=0.03, track=0.05).pitch() == 0.025
