"""Rules from the designer's copper (router/copper_rules.py): a board with no project rules takes its track width, via
size and clearance from the tracks and vias that it already has."""
import json

from pcbroute.router import board as bmod
from pcbroute.router import copper_rules as cr


def _board(tmp_path, width=0.1, pitch=0.22, vias=((0.4, 0.2),) * 8, tracks=40, stubs=1):
    """Parallel tracks of alternating nets, `pitch` apart (centre to centre), a few vias, and odd wide stubs."""
    items = []
    for i in range(tracks):
        net = 1 + i % 2
        items.append(f'(segment (start 2 {2 + i * pitch:.4f}) (end 12 {2 + i * pitch:.4f}) (width {width}) '
                     f'(layer "F.Cu") (net {net}) (uuid "s{i}"))')
    for i in range(stubs):
        items.append(f'(segment (start 15 {2 + i}) (end 17 {2 + i}) (width 0.4) (layer "F.Cu") (net 1) (uuid "w{i}"))')
    for i, (d, h) in enumerate(vias):
        items.append(f'(via (at {20 + i} 5) (size {d}) (drill {h}) (layers "F.Cu" "B.Cu") (net 1) (uuid "v{i}"))')
    p = tmp_path / "t.kicad_pcb"
    p.write_text('(kicad_pcb (version 20241229) (layers (0 "F.Cu" signal) (31 "B.Cu" signal)) (net 0 "") (net 1 "A") '
                 '(net 2 "B") ' + " ".join(items) + ")")
    return p


def test_no_project_takes_the_sizes_of_the_copper(tmp_path):
    b = bmod.load(_board(tmp_path), copper_rules="auto")
    r = b.rules
    assert (r.track, r.via_d, r.via_drill) == (0.1, 0.4, 0.2)
    assert r.neck == 0.1 and r.clearance == 0.12  # the nearest gap: 0.22 pitch minus a 0.1 track
    assert r.copper["applied_mm"] == {"track": 0.1, "via_diameter": 0.4, "via_drill": 0.2, "clearance": 0.12}
    assert r.copper["samples"]["tracks"] == 41 and r.copper["source"] == "existing copper"
    assert "rules from the existing copper" in cr.describe(r.copper)


def test_off_and_the_api_default_keep_the_router_defaults(tmp_path):
    p = _board(tmp_path)
    for kw in ({}, {"copper_rules": "off"}):
        r = bmod.load(p, **kw).rules
        assert (r.track, r.via_d, r.clearance) == (0.25, 0.6, 0.2) and r.copper is None


def test_a_low_percentile_ignores_odd_stubs_and_odd_vias(tmp_path):
    p = _board(tmp_path, stubs=6, vias=((0.4, 0.2),) * 8 + ((0.8, 0.4),))
    r = bmod.load(p, copper_rules="auto").rules
    assert (r.track, r.via_d, r.via_drill) == (0.1, 0.4, 0.2)


def test_the_fab_minimum_is_a_floor(tmp_path):
    p = _board(tmp_path, width=0.05, pitch=0.12, vias=((0.2, 0.1),) * 8)
    r = bmod.load(p, "jlcpcb", copper_rules="auto").rules  # jlcpcb, 2 layers: 0.10 track and clearance, 0.25 via, 0.15 drill
    assert r.track == 0.1 and r.clearance == 0.1 and r.via_d == 0.25 and r.via_drill == 0.15
    assert any("raised to the minimum" in n for n in r.copper["notes"])
    r = bmod.load(p, "none", copper_rules="auto").rules
    assert r.track == 0.05  # no fab: the designer's own size


def test_wider_copper_than_the_default_is_kept_and_explained(tmp_path):
    p = _board(tmp_path, width=0.4, pitch=0.65, vias=((0.8, 0.4),) * 8, stubs=0)
    r = bmod.load(p, copper_rules="auto").rules
    assert r.track == 0.4 and r.via_d == 0.8 and r.clearance == 0.2  # a roomy layout is no clearance rule
    notes = " ".join(r.copper["notes"])
    assert "above the default" in notes and "clearance unchanged" in notes


def test_too_little_copper_says_nothing(tmp_path):
    p = _board(tmp_path, tracks=5, vias=((0.4, 0.2),) * 2, stubs=0)
    r = bmod.load(p, copper_rules="auto").rules
    assert r.copper is None and (r.track, r.via_d, r.clearance) == (0.25, 0.6, 0.2)


def test_a_project_with_only_kicad_defaults_counts_as_no_rules(tmp_path):
    p = _board(tmp_path)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.2, "via_diameter": 0.8, "via_drill": 0.4}]}}))
    r = bmod.load(p, copper_rules="auto").rules
    assert r.track == 0.1 and r.copper is not None


def test_a_project_with_its_own_rules_wins(tmp_path):
    p = _board(tmp_path)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.15, "track_width": 0.15, "via_diameter": 0.5, "via_drill": 0.25}]}}))
    r = bmod.load(p, copper_rules="auto").rules
    assert r.copper is None and r.clearance == 0.15 and r.via_d == 0.5
    assert not cr.rules_are_default({}, True)  # a .kicad_dru file is rules too


def test_the_project_minimum_is_a_floor_too(tmp_path):
    p = _board(tmp_path)
    p.with_suffix(".kicad_pro").write_text(json.dumps({"board": {"design_settings": {"rules": {"min_track_width": 0.15}}}}))
    r = bmod.load(p, copper_rules="auto").rules
    assert r.track == 0.15 and r.copper is not None


def test_a_given_rules_file_wins(tmp_path):
    p = _board(tmp_path)
    r = bmod.load(p, rules_file={"applied": [], "warnings": []}, rules_name="mine.yaml", copper_rules="auto")
    assert r.rules.copper is None
