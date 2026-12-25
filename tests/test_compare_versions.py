"""scripts/compare_versions.py, and the stored stages of two small boards: a change of a route is never silent."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_versions as cv  # noqa: E402

# The stages of each board after two rounds on the CPU: the same on Windows and Linux. If this test fails, the routes
# changed. If you wanted that, first compare the versions on dense boards (docs/design/BENCHMARK_PROTOCOL.md, "Before
# a push that changes routes"). Then put the new values from the message here, and name the change in the commit.
STAGES = {
    "si/si": {"rules": "e2b5ed11e0fa", "maps": "39aeca891020", "jobs": "d0540d4b5c14", "pairs": "5c9bcdf9de8d",
              "round 0": "e6bb2e3984cd", "round 1": "1a630ae9c273"},
    "ecc83/ecc83-pp": {"rules": "da5f58871792", "maps": "19705c34caaf", "jobs": "d509955e5bed", "pairs": "ad3a400841da",
                       "round 0": "d5daf7661663", "round 1": "1099fbecbdb2"},
}


@pytest.mark.parametrize("name", STAGES)
def test_the_routes_of_the_small_boards_did_not_change(tmp_path, name):
    for ext in (".kicad_pcb", ".kicad_pro"):
        shutil.copy(ROOT / "tests" / "fixtures" / f"{name}{ext}", tmp_path)
    board = tmp_path / f"{Path(name).name}.kicad_pcb"
    q = subprocess.run([sys.executable, "-P", str(ROOT / "scripts" / "compare_versions.py"), "--child", "0", "2", str(board),
                        str(tmp_path / "out"), "--budget", "600", "--no-drc", "--device", "cpu"],
                       env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True, timeout=600)
    got = {}
    for line in q.stdout.splitlines():
        if line.startswith("STAGE "):
            got.update(json.loads(line[6:]))
    assert got, q.stderr[-2000:]
    got.pop("nets")
    first = next((s for s in cv.STAGES if got.get(s) != STAGES[name][s]), None)
    assert first is None, f"{name}: the routes changed, first at the stage {first!r}. See the comment above STAGES. Now: {got}"


def test_chance_is_an_exact_permutation_test():
    assert cv.chance([1, 2, 3], [11, 12, 13]) == pytest.approx(2 / 20)  # only the two extreme deals of 20
    assert cv.chance([5, 5, 5], [5, 5, 5]) == 1
    assert cv.chance([91, 115, 104], [112, 96, 109]) > 0.3


def _source(tmp_path, name):
    (tmp_path / name / "copperway" / "router").mkdir(parents=True)
    (tmp_path / name / "copperway" / "router" / "route.py").write_text("")
    return str(tmp_path / name)


def test_a_version_is_a_folder_with_a_name_and_router_options(tmp_path):
    folder = _source(tmp_path, "v1")
    assert cv.arm(folder) == ("v1", Path(folder).resolve(), [])
    assert cv.arm(f"plain={folder},-c,none") == ("plain", Path(folder).resolve(), ["-c", "none"])
    with pytest.raises(SystemExit, match="no copperway source"):
        cv.arm(str(tmp_path))


def test_spread_runs_the_versions_in_turn_and_judges_the_difference(tmp_path, monkeypatch, capsys):
    calls = []

    def run(a, board, out, budget, seed, rounds, drc):
        calls.append((a[0], seed, rounds))
        return {"open": {"old": 90, "new": 90 + shift}[a[0]] + seed}
    monkeypatch.setattr(cv, "run", run)
    args = ["spread", f"old={_source(tmp_path, 'a')}", f"new={_source(tmp_path, 'b')}", "x.kicad_pcb", "--out", str(tmp_path)]
    shift = 1
    assert cv.main(args) == 0 and "no proof of a difference" in capsys.readouterr().out
    assert calls[:4] == [("old", 1, 0), ("new", 1, 0), ("new", 2, 0), ("old", 2, 0)] and len(calls) == 10
    shift = 20
    assert cv.main(args) == 1 and "a real difference" in capsys.readouterr().out


def test_stages_names_the_first_difference_and_the_nets(tmp_path, monkeypatch, capsys):
    same = {s: "x" for s in cv.STAGES}
    rows = {"old": {**same, "nets": {"+1V0": [0.09, 0.1]}}, "new": {**same, "rules": "y", "round 0": "z", "nets": {"+1V0": [0.1, 0.1]}}}
    monkeypatch.setattr(cv, "run", lambda a, *_: {"stages": rows[a[0]]})
    args = ["stages", f"old={_source(tmp_path, 'a')}", f"new={_source(tmp_path, 'b')}", "x.kicad_pcb", "--out", str(tmp_path)]
    assert cv.main(args) == 1
    out = capsys.readouterr().out
    assert "the first stage that differs: rules" in out and "+1V0: [0.09, 0.1] -> [0.1, 0.1]" in out
    rows["new"] = rows["old"]
    assert cv.main(args) == 0 and "the same stages" in capsys.readouterr().out


def test_the_summary_names_a_run_with_no_kicad_count():
    text = cv.summary("new", [3, None, 5])
    assert "mean 4.0" in text and "from 3 to 5" in text and "1 of 3 runs have no KiCad count" in text
    assert "[3, None, 5]" in text
    assert "no KiCad count in any of 2 runs" in cv.summary("old", [None, None])
    assert "no KiCad count" not in cv.summary("old", [3, 5])
