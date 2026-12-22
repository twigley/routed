"""M7: the SI checks (pair coupling, length groups, keep-away) find problems."""
from pcbroute.verify import si_rules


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
