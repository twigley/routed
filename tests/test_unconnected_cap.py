"""KiCad stops listing unconnected items at 499: a count at the limit means "at least", not an exact count.

Evidence: cm4-baseboard (1428 connections) gave 499 in two runs while the router left 612 and 661 not settled.
"""
from copperway import cli
from copperway.router.route import outcome
from copperway.verify import drc_kicad
from copperway.verify.drc_kicad import UNCONNECTED_LIMIT, parse_drc_json


def _drc(n):
    return parse_drc_json({"kicad_version": "10", "violations": [],
                           "unconnected_items": [{"type": "unconnected_items"}] * n})


def test_count_at_the_limit_is_capped():
    assert UNCONNECTED_LIMIT == 499
    assert _drc(499).unconnected_capped and not _drc(498).unconnected_capped and not _drc(0).unconnected_capped


def test_outcome_says_at_least_and_names_the_router_count():
    k = {"unconnected": 499, "unconnected_capped": True, "routing_errors": 0, "errors": 0}
    msg = outcome({"unrouted": 612, "kicad_drc": k})["message"]
    assert "at least 499 connection(s) are missing" in msg and "612" in msg


def test_outcome_exact_count_is_unchanged():
    k = {"unconnected": 7, "unconnected_capped": False, "routing_errors": 0, "errors": 0}
    assert "7 connection(s) are missing" in outcome({"unrouted": 7, "kicad_drc": k})["message"]
    assert "at least" not in outcome({"unrouted": 7, "kicad_drc": k})["message"]


def test_cli_count_text():
    assert cli._count({"unrouted": 499, "kicad_cli": {"unconnected_capped": True}}) == "at least 499"
    assert cli._count({"unrouted": 12, "kicad_cli": {"unconnected": 12}}) == "12"
    assert cli._count({"unrouted": 3}) == "3"
