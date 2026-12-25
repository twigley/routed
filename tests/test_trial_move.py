import json
from pathlib import Path

import pytest

from copperway.bench import trial_move as trial
from copperway.io import sexpr


def _board(tmp_path, extra="", attrs="", x=5):
    path = tmp_path / "b.kicad_pcb"
    path.write_text(f"""(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
      (gr_rect (start 0 0) (end 10 10) (layer "Edge.Cuts"))
      (footprint "Resistor_SMD:R_0603_1608Metric" (layer "F.Cu") (at {x} 5) (uuid "abc")
        (property "Reference" "R1") {attrs}
        (fp_rect (start -1 -0.5) (end 1 0.5) (layer "F.CrtYd"))
        (pad "1" smd rect (at -0.5 0) (size 0.5 0.5) (layers "F.Cu") (net "A"))
        (pad "2" smd rect (at 0.5 0) (size 0.5 0.5) (layers "F.Cu") (net "B")))
      {extra})""")
    return path


@pytest.mark.parametrize("options", [
    {"attrs": "(locked yes)"},
    {"attrs": '(fp_line (start 0 0) (end 0 1) (layer "Edge.Cuts"))'},
    {"extra": '(group "module" (members "abc"))'},
    {"extra": "(via (at 1 1))"},
    {"extra": '(gr_rect (start 6.2 4.9) (end 6.3 5.1) (layer "Edge.Cuts"))'},
    {"extra": '(footprint "Other" (at 7 5) (layer "F.Cu") (property "Reference" "R2"))'},
    {"extra": """(zone (layer "F.Cu") (keepout (footprints not_allowed))
               (polygon (pts (xy 6.1 4.9) (xy 6.1 5.1) (xy 6.3 5.1) (xy 6.3 4.9))))"""},
    {"x": 8.25},
])
def test_protected_moves(tmp_path, options):
    f = _board(tmp_path, **options)
    with pytest.raises(ValueError):
        trial.compare(f, "R1")


def test_frame_or_recorded_anchor_blocks_move(tmp_path):
    f = _board(tmp_path)
    with pytest.raises(ValueError, match="pinned"):
        trial.compare(f, "R1", frame=f)
    log = tmp_path / "placement.json"
    log.write_text(json.dumps({"roles": {"corner": ["R1"]}}))
    with pytest.raises(ValueError, match="protected"):
        trial.compare(f, "R1")
    log.write_text(json.dumps({"frame_checked": True}))
    with pytest.raises(ValueError, match="original"):
        trial.compare(f, "R1")
    log.unlink()
    with pytest.raises(ValueError, match="1 mm"):
        trial.compare(f, "R1", dx=0.8, dy=0.8)


def test_equal_budget_translations_and_copies(tmp_path, monkeypatch):
    f = _board(tmp_path)
    f.with_suffix(".kicad_dru").write_text("(version 1)")
    original = f.read_bytes()
    jobs = []

    def fake(out, spec, env):
        path = Path(spec["input"])
        assert path != f and path.with_suffix(".kicad_dru").read_text() == "(version 1)"
        root = sexpr.parse(path.read_text())
        jobs.append((spec["budget"], trial.run.poses(root)["R1"], path))
        return dict(output=str(path), strict=True, verify_exit=0)

    monkeypatch.setattr(trial.suite, "_run", fake)
    monkeypatch.setattr(trial.drc_kicad, "run_drc", lambda *a, **k: trial.drc_kicad.parse_drc_json(
        {"violations": [], "unconnected_items": [{"items": []}]}))
    report = trial.compare(f, "R1", dx=0.5, budget=8)
    assert report["moved"]["strict"] and report["baseline"]["strict"]
    assert [(b, pose[0]) for b, pose, _ in jobs] == [("8s", 5), ("8s", 5.5)]
    assert f.read_bytes() == original and all(not p.exists() for _, _, p in jobs)
