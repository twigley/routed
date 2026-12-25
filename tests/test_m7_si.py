"""M7: the SI checks (pair coupling, length groups, keep-away) find problems."""
from copperway.verify import si_rules


def test_si_checks_detect_problems():
    from collections import namedtuple
    T = namedtuple("T", "x1_mm y1_mm x2_mm y2_mm width_mm layer net_code net_name uuid")
    p = T(0, 0, 20, 0, 0.25, 0, 1, "P", "a")
    n_far = T(0, 3, 20, 3, 0.25, 0, 2, "N", "b")
    assert not si_rules.check_diff_pairs([p, n_far], [("P", "N", 0.2)])["ok"]
    n_close = T(0, 0.45, 20, 0.45, 0.25, 0, 2, "N", "b")
    assert si_rules.check_diff_pairs([p, n_close], [("P", "N", 0.2)])["ok"]
    g = si_rules.check_length_groups({"A": 30, "B": 32}, [{"name": "G", "nets": ["A", "B"], "max_mm": 1.0}])
    assert not g["ok"] and g["groups"][0]["skew_mm"] == 2
    k = si_rules.check_keepaway([p, n_close], [{"a": "P", "b": "N", "min_mm": 2.0}])
    assert not k["ok"] and k["rules"][0]["violating_run_mm"] > 19


def test_short_tracks_do_not_count_twice_and_both_halves_count():
    """usbc_uart: 16.35 mm of track was counted as 26.3 mm, because each short track gave one sample too many."""
    t = lambda x1, y1, x2, y2, n: si_rules.Track(x1, y1, x2, y2, 0.2, 0, n)  # noqa: E731
    stairs = [t(i * 0.05, 5, (i + 1) * 0.05, 5, "P") for i in range(100)]  # 5 mm far from N, in 0.05 mm pieces
    row = si_rules.check_diff_pairs([*stairs, t(5, 5, 5, 0, "P"), t(5, 0, 20, 0, "P"), t(5, 0.4, 20, 0.4, "N")],
                                    [("P", "N", 0.2)])["pairs"][0]
    assert row["length_p_mm"] == 25 and abs(row["uncoupled_mm"] - 9.1) < 0.2  # (5 mm, then 4.1 mm down to N)
    assert abs(row["coupled_fraction"] - 30.9 / 40) < 0.02


def test_pair_lengths_leave_the_connector_loop_out(tmp_path):
    from tests.test_pair_coupling import _board, _pad
    b = _board(tmp_path, [_pad("J1", [(1, 2, 4, 0.6, 0.6, 1, "USB_P"), (2, 2, 6, 0.6, 0.6, 2, "USB_N")]),
                          _pad("U1", [(1, 12, 4, 0.6, 0.6, 1, "USB_P"), (2, 12, 6, 0.6, 0.6, 2, "USB_N")])])
    t = lambda x1, y1, x2, y2, n: si_rules.Track(x1, y1, x2, y2, 0.2, 0, n)  # noqa: E731
    tracks, pairs = [t(2, 4, 12, 4, "USB_P"), t(2, 4, 2, 1, "USB_P"), t(2, 6, 12, 6, "USB_N")], [("USB_P", "USB_N", 0.2)]
    assert si_rules.check_diff_pairs(tracks, pairs)["pairs"][0]["mismatch_mm"] == 3
    assert si_rules.check_diff_pairs(tracks, pairs, spans=si_rules.pair_spans(b.path, tracks, [], pairs))["pairs"][0]["mismatch_mm"] == 0
