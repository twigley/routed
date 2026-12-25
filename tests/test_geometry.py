import pytest

from copperway.verify.geometry import corners, geometry, merge


def test_right_angle_is_not_acute():
    assert corners([((0, 0), (1, 0)), ((1, 0), (1, 1))]) == (0, 0)


def test_45_degree_corner_is_acute():
    assert corners([((0, 0), (1, 0)), ((1, 0), (0, 0.3))]) == (1, 0)


def test_straight_run_cut_in_pieces_merges():
    run = [((i * 0.05, 0), ((i + 1) * 0.05, 0)) for i in range(40)]
    assert len(merge(run)) == 1 and corners(run) == (0, 0)


def test_t_join_is_fine_and_45_y_join_is_not():
    assert corners([((0, 0), (2, 0)), ((1, 0), (1, 1))]) == (0, 0)
    assert corners([((0, 0), (2, 0)), ((1, 0), (2, 1))]) == (0, 1)


@pytest.mark.parametrize("length,slack", [(10, 1.0), (14, 1.4)])
def test_slack_of_a_two_pad_net(tmp_path, length, slack):
    pad = lambda ref, x: (f'(footprint "R" (layer "F.Cu") (at {x} 5) (property "Reference" "{ref}") '  # noqa: E731
                          f'(pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A")))')
    # a straight track between pads 10 mm apart; the second case adds a 4 mm stub off the end
    segs = '(segment (start 5 5) (end 15 5) (width 0.25) (layer "F.Cu") (net 1))'
    if length > 10:
        segs += ' (segment (start 15 5) (end 15 9) (width 0.25) (layer "F.Cu") (net 1))'
    p = tmp_path / "t.kicad_pcb"
    p.write_text(f'(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 f'{pad("A1", 5)} {pad("A2", 15)} {segs})')
    g = geometry(p)
    assert g["slack_median"] == slack and g["acute_corners"] == 0 and g["y_joins"] == 0
