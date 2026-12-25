import json

from copperway.bench.suite import outcome, summarise


def test_outcome_and_summary(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    (a / "report.json").write_text(json.dumps({"attempts": [], "best": {"unrouted": 3, "drv": 0, "clean": False,
                                                                          "outline_mm": [10, 5], "util": 0.65}}))
    b = tmp_path / "b"
    b.mkdir()
    (b / "report.json").write_text(json.dumps({"unrouted": 0, "drv": 0, "clean_pass": True}))
    ra, rb = outcome(a), outcome(b)
    assert ra["unrouted"] == 3 and ra["area_mm2"] == 50 and not ra["clean"] and rb["clean"]
    rows = [{**ra, "case": "x", "variant": "base", "seed": 0}, {**ra, "unrouted": 5, "case": "x", "variant": "base", "seed": 1},
            {**rb, "case": "y", "variant": "base", "seed": 0}]
    s = summarise(rows)
    assert "| x | base | 2 | 4.0 | 1.4 | 3 | 5 | 0/2 | 50 |" in s and "| y | base | 1 | 0.0" in s
