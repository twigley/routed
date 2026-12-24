"""The grid cell: tracks pack with no lost room, and the rows of cells meet the gaps of a tight ball array."""
import math
from pathlib import Path

import pytest

from pcbroute.router import route  # noqa: F401  (first: it loads torch in the right order)
from pcbroute.router import cell
from pcbroute.router.board import Board, Pad, Rules
from pcbroute.router.grid import FREE, Grid


def rules(track=0.127, clearance=0.127, narrow=0.1) -> Rules:
    return Rules(clearance=clearance, track=narrow, neck=narrow, grid_track=track, via_d=0.45, via_drill=0.2)


def bga(x0=0.0133, n=8, step=0.8, ball=0.41, r=None) -> Board:
    pads = [Pad("U1", f"{i}-{j}", f"N{i}_{j}", x0 + j * step, 0.021 + i * step, ball, ball, 0.0, ball / 2, ("F.Cu",), fp=0)
            for i in range(n) for j in range(n)]
    return Board(Path("x.kicad_pcb"), ["F.Cu", "B.Cu"], pads, [], [], r or rules(), nets=sorted(p.net for p in pads))


def rows(b: Board, pitch: float) -> int:
    """The gaps between two columns whose middle, half way between two rows of balls and on the row itself, takes a track."""
    g = Grid(b, pitch)
    t, balls, n = g.owner_t[0, 0], cell.arrays(b)[0], 0
    for k in range(-3, 4):
        i, j = g.cell(balls.x + k * balls.step, b.pads[27].y)
        n += any(bool((t[i - 9:i + 10, q] == FREE).all()) for q in (j - 1, j, j + 1))
    return n


@pytest.mark.parametrize("track,clearance", [(0.127, 0.127), (0.25, 0.2), (0.1, 0.09), (0.5, 0.3), (1.5, 0.5)])
def test_a_track_takes_just_under_whole_cells(track, clearance):
    r = Rules(clearance=clearance, track=track)
    p = r.pitch()
    n = r.packed(p) / p
    assert 0.025 <= p <= 0.1
    assert math.ceil(n) >= 6 and math.ceil(n) - n < 0.05


def test_the_smallest_cell_stays():
    assert Rules(clearance=0.03, track=0.05).pitch() == 0.025


@pytest.mark.parametrize("x0", [0.0, 0.0133, 0.0271])
def test_every_gap_of_a_tight_array_takes_a_track(x0):
    b = bga(x0)
    p = cell.size(b)
    assert cell.tight(b, b.rules.pitch()).ref == "U1"
    assert abs(0.8 / p - round(0.8 / p)) < 1e-9
    assert rows(b, p) == 7


def test_the_corner_moves_out_by_less_than_a_cell():
    b = bga()
    p = cell.size(b)
    x, y = cell.shift(b, p, -1.0, -1.0)
    assert -1.0 - p < x <= -1.0 and -1.0 - p < y <= -1.0


@pytest.mark.parametrize("b", [bga(ball=0.3), bga(ball=0.5), bga(n=5)], ids=["wide gaps", "no room at all", "few balls"])
def test_other_boards_keep_the_cell_of_the_rules(b):
    p = b.rules.pitch()
    assert cell.size(b) == p
    assert cell.shift(b, p, 3.0, 4.0) == (3.0, 4.0)
