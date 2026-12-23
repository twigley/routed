"""The rule of scripts/core_ab.py, which compares two wheels of the Rust core."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import core_ab  # noqa: E402

SAME = {"b": {"old": ["x", "x"], "new": ["x", "x"]}}


@pytest.mark.parametrize("old,new,results,code,word", [
    ([100, 101, 104], [90, 91, 92], SAME, 0, "ok"),
    ([100, 101, 104], [104, 105, 106], SAME, 0, "ok"),  # 105 = 101 + the spread of 4
    ([100, 101, 104], [105, 106, 107], SAME, 1, "SLOWER"),
    ([100, 101, 120], [90, 90, 90], SAME, 2, "TOO NOISY"),
    ([100, 101, 104], [90, 91, 92], {"b": {"old": ["x", "x"], "new": ["x", "y"]}}, 1, "DIFFERENT"),
    ([100, 101, 120], [90, 90, 90], {"b": {"old": ["x"], "new": ["y"]}}, 1, "DIFFERENT")])
def test_the_rule(old, new, results, code, word):
    got, lines = core_ab.judge({"t": {"old": old, "new": new}}, results)
    assert got == code and any(x.startswith(word) for x in lines), lines


def test_one_slow_time_is_enough_to_refuse_the_change():
    fast, slow, noisy = ({"old": [10, 10, 10.1], "new": n} for n in ([9] * 3, [11] * 3, [9] * 3))
    noisy["old"] = [10, 12, 14]
    for order in ((slow, noisy, fast), (noisy, slow, fast)):
        assert core_ab.judge(dict(enumerate_names(order)), SAME)[0] == 1
    assert core_ab.judge(dict(enumerate_names((noisy, fast))), SAME)[0] == 2


def enumerate_names(rows):
    return [(f"t{i}", r) for i, r in enumerate(rows)]


def test_the_standard_boards_exist():
    assert all(b.exists() for b in core_ab.BOARDS)
