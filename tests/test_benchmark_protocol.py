import json
import subprocess
from pathlib import Path

import pytest
import yaml

from copperway.bench import paired, suite


def test_board_and_schematic_score_same_failure(tmp_path):
    b = {"unrouted": 0, "drv": 0, "clean_pass": True, "clean": True, "checks": {"fab": "failed"},
         "fab": {"profile": "jlcpcb", "violations": [{"rule": "pad gap"}]}, "kicad_cli": {"errors": 0}}
    f = tmp_path / "report.json"
    f.write_text(json.dumps(b))
    board = suite.outcome(tmp_path)
    f.write_text(json.dumps({"attempts": [{"unplaced": ["U1"]}, b], "best": b}))
    schematic = suite.outcome(tmp_path)
    for row in (board, schematic):
        assert not row["clean"] and row["board_clean"] and row["fab"] == "failed"
    assert schematic["first"]["unplaced"] == 1 and schematic["attempts"] == 2


def test_missing_report_stays_in_denominator():
    fields = {"case": "abc", "variant": "base", "strict_requested": True}
    text = suite.summarise([{**fields, "unrouted": 0, "clean": True, "strict": True},
                            {**fields, "unrouted": None, "error": "missing"}])
    assert "0 | 0 | 1/2" in text and "1/2 | 1 |" in text


def test_paired_comparison_excludes_partial_routes_and_unmatched_seeds():
    rows = [dict(case="x", variant=var, split="development", seed=seed, strict=clean, length_mm=length)
            for seed, var, clean, length in [(0, "fixed", True, 20), (0, "capacity", True, 22),
                                              (1, "fixed", True, 20), (1, "capacity", False, 5),
                                              (2, "capacity", True, 90)]]
    assert "| development | capacity | 1 | 2 | 0 / 1 | 1 | +2.00 | - |" in suite.summarise(rows)


def test_resume_keys_include_source_rules_options_and_budget(tmp_path, monkeypatch):
    f = tmp_path / "a.kicad_pcb"
    f.write_text("board")
    cfg = tmp_path / "suite.yaml"
    out = tmp_path / "results"
    calls = []
    revision = {"revision": "abc"}
    monkeypatch.setattr(suite, "_source", lambda: revision)
    monkeypatch.setattr(suite, "_run", lambda run, spec, env: calls.append(spec) or {"clean": True})

    def run(*args, budget="20s"):
        cfg.write_text(yaml.safe_dump({"cases": [dict(name="x", input=str(f), budget=budget, args=list(args))]}))
        assert suite.main([str(cfg), str(out)]) == 0

    run()
    run()
    assert len(calls) == 1
    f.with_suffix(".kicad_dru").write_text("(version 1)")
    run()
    run("--fab=pcbway")
    run(budget="10s")
    revision["revision"] = "def"
    run()
    f.write_text("changed")
    run()
    monkeypatch.setenv("COPPERWAY_PLACE_ALIGN", "1")
    run()
    assert len(calls) == 7 and calls[2]["fab"] == "pcbway"
    assert len(list(out.glob("*/manifest.json"))) == 7
    assert "| x | base | 1 |" in (out / "summary.md").read_text()


def test_timeout_and_verification_failure(tmp_path, monkeypatch):
    spec = dict(input="board.kicad_pcb", seed=0, budget="1m", args=[], strict=True, timeout=5,
                verify_timeout=5, parity=False, fab="jlcpcb")

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(subprocess, "run", hang)
    missing = suite._run(tmp_path, spec, {})
    assert not missing["clean"] and missing["timeout"] == "auto"

    def run(cmd, **kw):
        if "verify" in cmd:
            return subprocess.CompletedProcess(cmd, 2, '{"ok":false,"checks":{"kicad_cli":"failed"}}', "")
        (tmp_path / "report.json").write_text(json.dumps({"output": "f", "unrouted": 0, "clean_pass": True}))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    row = suite._run(tmp_path, spec, {})
    assert row["exit"] == 0 and row["clean"] and not row["strict"] and row["verify_exit"] == 2


def test_staged_variants_share_frames_and_isolate_inputs(tmp_path, monkeypatch):
    corpus = tmp_path / "corpus"
    case = corpus / "x"
    case.mkdir(parents=True)
    (corpus / "manifest.json").write_text('[{"slug":"x","local_pcb":"x.kicad_pcb"}]')
    board = case / "x.kicad_pcb"
    board.write_text("(kicad_pcb)")
    board.with_suffix(".kicad_sch").touch()

    def make(board, dest, ics=False, replay=False):
        assert board.parent != case
        dest.write_text("x")
        return {"pinned": ["U1"], "both_sides": False}

    monkeypatch.setattr(paired, "make_frame", make)
    cfg = yaml.safe_load(paired.build(corpus, tmp_path / "stage", ["x"], [], "10m", 900).read_text())
    assert cfg["seeds"] == [0, 4, 8, 12] and cfg["variants"][0]["seeds"] == [0]
    # the placer tries seeds s .. s+3, so no two benchmark seeds may share a candidate
    cands = [set(range(s, s + 4)) for s in cfg["seeds"]]
    assert all(not a & b for i, a in enumerate(cands) for b in cands[i + 1:])
    case_cfg = cfg["cases"][0]
    assert Path(case_cfg["input"]).parent != case
    assert case_cfg["env"]["COPPERWAY_PLACE_REGIONS"] == "1"  # the default, stated for `fixed` and all other arms
    noregions = cfg["variants"].pop()
    assert noregions == {"name": "noregions", "env": {"COPPERWAY_PLACE_REGIONS": "0"}}
    assert case_cfg["variant_args"]["noregions"] == case_cfg["variant_args"]["fixed"]
    for arm in cfg["variants"][3:]:
        assert set(arm["env"].values()) == {"1"} and len(arm["env"]) == 1
        assert all(case_cfg["env"][key] == "0" for key in arm["env"])  # each switch is off in every other arm
        assert case_cfg["variant_args"][arm["name"]] == case_cfg["variant_args"]["fixed"]
    with pytest.raises(ValueError, match="overlap"):
        paired.build(corpus, tmp_path / "oops", ["x"], ["x"], "1m", 60)
