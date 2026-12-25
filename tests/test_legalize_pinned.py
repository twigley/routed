"""Legalisation gives the same positions as before the faster spiral search.

The hashes below come from the code before the change (`_spots` without the cell look-up). They pin the final
positions, rotations, sides and escape rooms of synthetic boards: a crowded 400-part board, and two small boards that
include parts which fit nowhere, both sides, off-centre courtyards, edge and corner parts, satellites and a board with
cut-outs.
"""
import hashlib
import json
import random

import pytest

from copperway.io import sexpr
from copperway.place import footprints, function, placer
from copperway.place.netlist import Netlist


def part(ref, w, h, *, off=(0.0, 0.0), tht=False, **pose):
    if tht:
        pads = (f'(pad "1" thru_hole circle (at {-w / 2 + 0.6:g} 0) (size 1.2 1.2) (drill 0.6) (layers "*.Cu"))'
                f'(pad "2" thru_hole circle (at {w / 2 - 0.6:g} 0) (size 1.2 1.2) (drill 0.6) (layers "*.Cu"))')
    else:
        pads = (f'(pad "1" smd rect (at {-w / 2 + 0.4:g} 0) (size 0.6 {h * 0.8:g}) (layers "F.Cu"))'
                f'(pad "2" smd rect (at {w / 2 - 0.4:g} 0) (size 0.6 {h * 0.8:g}) (layers "F.Cu"))')
    court = (f'(fp_rect (start {-w / 2 + off[0]:g} {-h / 2 + off[1]:g}) (end {w / 2 + off[0]:g} {h / 2 + off[1]:g}) '
             f'(layer "F.CrtYd"))')
    fp = footprints.info(ref, sexpr.parse(f'(footprint "{ref}" (layer "F.Cu") {court} {pads})'))
    return placer.Item(ref, fp, "other", **pose)


def crowd(n, W, H, seed):
    """n parts piled near the middle of a W x H board: every part has to travel to find room."""
    rnd = random.Random(seed)
    sizes = [(2, 1.2)] * 6 + [(3, 3), (5, 4), (7, 5), (10, 8)]
    items = []
    for i in range(n):
        w, h = rnd.choice(sizes)
        items.append(part(f"P{i}", w, h, x=W / 2 + rnd.gauss(0, W / 10), y=H / 2 + rnd.gauss(0, H / 10)))
    for it in items[:3]:
        it.fixed, it.x, it.y = True, rnd.uniform(5, W - 5), rnd.uniform(5, H - 5)
    roles = function.Roles()
    roles.edge.update(f"P{i}" for i in range(0, n, 25))
    return placer.Problem(items, Netlist({}, {}), roles, (0, 0, W, H))


def mixed(n, W, H, seed, *, both=False, tht=False, shape=None, sizes=None):
    rnd = random.Random(seed)
    items, roles = [], function.Roles()
    for i in range(n):
        w, h = rnd.choice(sizes or [(2, 1.2)] * 4 + [(3, 3), (5, 4), (8, 6)])
        off = (rnd.uniform(-1, 1), rnd.uniform(-1, 1)) if rnd.random() < 0.3 else (0.0, 0.0)
        it = part(f"P{i}", w, h, off=off, tht=tht and rnd.random() < 0.3, x=W / 2 + rnd.gauss(0, W / 6),
                  y=H / 2 + rnd.gauss(0, H / 6), rot=rnd.choice([0, 0, 90]), bottom=both and rnd.random() < 0.4,
                  may_flip=both and rnd.random() < 0.3)
        if i % 15 == 3:
            it.escape, it.clear_other = rnd.choice([0.5, 1.5]), both
        items.append(it)
    for it in items[:6]:
        it.fixed, it.x, it.y = True, rnd.uniform(5, W - 5), rnd.uniform(5, H - 5)
    roles.edge.update(f"P{i}" for i in range(6, n, 17))
    roles.corner.update(f"P{i}" for i in range(8, n, 29))
    roles.owner.update({f"P{i}": (f"P{i - 1}", "1") for i in range(10, n, 13)})
    return placer.Problem(items, Netlist({}, {}), roles, (0, 0, W, H), both_sides=both, shape=shape)


def digest(problem, failed):
    pos = [(it.ref, round(it.x, 4), round(it.y, 4), it.rot, it.bottom, it.escape, it.clear_other)
           for it in problem.items]
    return hashlib.md5(json.dumps([pos, failed]).encode()).hexdigest()


CUTOUTS = [[(0, 0), (50, 0), (50, 40), (0, 40)], [(10, 10), (22, 10), (22, 25), (10, 25)], [(30, 5), (38, 5), (34, 14)]]

CASES = {
    "crowd-400": (lambda: crowd(400, 150, 110, 3), 0, "8fed3ff53903"),
    "crowded-with-failures": (lambda: mixed(70, 40, 30, 1), 3, "8b5c988fdf84"),
    "both-sides-big-parts": (lambda: mixed(120, 70, 50, 4, both=True, sizes=[(2, 1.2)] * 3 + [(10, 8), (14, 10)]), 4,
                             "c1852be21e86"),
    "cutouts": (lambda: mixed(60, 50, 40, 3, shape=CUTOUTS), 0, "d29c58583ace"),
}


@pytest.mark.parametrize("name", list(CASES))
def test_legalize_keeps_the_pinned_result(name):
    build, n_failed, want = CASES[name]
    problem = build()
    failed = problem.legalize()
    assert len(failed) == n_failed
    got = digest(problem, failed)
    assert got.startswith(want)


def test_shape_test_asks_only_the_loops_near_a_box_and_gives_the_same_answer():
    """_in_shape_exact skips a loop whose box does not meet the candidate box. With every loop box made as large as
    the board (the test before the change), the answers must be the same, also for a thin slot through a box."""
    import numpy as np

    from copperway.place import function, placer
    from copperway.place.netlist import Netlist
    square = lambda x, y, w, h: [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]  # noqa: E731
    shape = [square(0, 0, 60, 40), square(10, 10, 4, 4), square(30, 5, 0.3, 30), square(45, 20, 6, 3)]
    pr = placer.Problem([], Netlist({}, {}), function.Roles(), (0, 0, 60, 40), shape=shape)
    rng = np.random.default_rng(1)
    x0, y0 = rng.uniform(-2, 58, 4000), rng.uniform(-2, 38, 4000)
    x1, y1 = x0 + rng.uniform(0.2, 6, 4000), y0 + rng.uniform(0.2, 6, 4000)
    got = pr._in_shape_exact(x0, y0, x1, y1)
    pr.ring_box = np.tile([-1e9, -1e9, 1e9, 1e9], (len(shape), 1))
    want = pr._in_shape_exact(x0, y0, x1, y1)
    assert (got == want).all() and 0 < got.sum() < len(got)
    across = pr._in_shape_exact(np.array([29.0]), np.array([10.0]), np.array([31.5]), np.array([12.0]))
    assert not across[0]  # the slot at x = 30 runs through this box, with no slot corner inside it


def test_spacing_check_with_kept_boxes_matches_the_direct_gaps():
    """_spacing_ok keeps the box of each part until the part moves. It must agree with _courtyard_gap for every
    pair, also after moves, turns and a change of side."""
    import numpy as np
    rng = random.Random(3)
    items = [part(f"P{i}", rng.choice([1.0, 2.0, 3.5]), rng.choice([0.8, 1.6]), off=(rng.choice([0, 0.3]), 0),
                  x=rng.uniform(2, 28), y=rng.uniform(2, 18), rot=rng.choice([0, 90, 180, 270, 45])) for i in range(30)]
    pr = placer.Problem(items, Netlist({}, {}), function.Roles(), (0, 0, 30, 20), both_sides=True)
    floors = pr._spacing_floors(1.0)

    def direct(i):
        return all(placer._courtyard_gap(items[i], items[j]) + 1e-6 >= floors[i, j] for j in np.nonzero(floors[i])[0])
    seen = set()
    for _ in range(400):
        it = rng.choice(items)
        it.x, it.y = it.x + rng.uniform(-1.5, 1.5), it.y + rng.uniform(-1.5, 1.5)
        if rng.random() < 0.3:
            it.rot = rng.choice([0, 90, 180, 270])
        if rng.random() < 0.1:
            it.bottom = not it.bottom
        for i in range(len(items)):
            seen.add(direct(i))
            assert pr._spacing_ok(i, floors) == direct(i)
    assert seen == {True, False}
