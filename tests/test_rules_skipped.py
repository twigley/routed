import json
import shutil
from pathlib import Path

from pcbroute.router import board as bmod

FIX = Path(__file__).parent / "fixtures" / "pic_programmer"


def _load(tmp_path, dru=None, pro=None):
    pcb = tmp_path / "b.kicad_pcb"
    shutil.copy(FIX / "pic_programmer.kicad_pcb", pcb)
    if dru is not None:
        pcb.with_suffix(".kicad_dru").write_text("(version 1)\n" + dru)
    if pro is not None:
        pcb.with_suffix(".kicad_pro").write_text(json.dumps(pro))
    return bmod.load(pcb).rules.skipped


def test_clean_board(tmp_path):
    assert _load(tmp_path) == []


def test_unknown_constraint_type(tmp_path):
    s = _load(tmp_path, '(rule "len" (constraint length (max 50mm)))')
    assert len(s) == 1 and "'len'" in s[0] and "length" in s[0]


def test_inside_area_clearance(tmp_path):
    s = _load(tmp_path, '(rule "zone" (condition "A.insideArea(\'Z\')") (constraint clearance (min 0.5mm)))')
    assert len(s) == 1 and "insideArea" in s[0] and "'zone'" in s[0]


def test_hole_clearance_with_condition(tmp_path):
    s = _load(tmp_path, '(rule "h" (condition "A.NetClass == \'X\'") (constraint hole_clearance (min 0.5mm)))')
    assert s == ["rule 'h': hole_clearance has a condition; applied board-wide"]


def test_netclass_bigger_via_and_diff_pair(tmp_path):
    pro = {"net_settings": {"classes": [
        {"name": "Default", "clearance": 0.2, "track_width": 0.25},
        {"name": "Fat", "via_diameter": 1.2, "via_drill": 0.6, "diff_pair_width": 0.2}]}}
    s = _load(tmp_path, pro=pro)
    assert any("'Fat' asks for via 1.2/0.6" in x for x in s) and any("differential" in x for x in s)


def test_default_via_and_track_capped(tmp_path):
    pro = {"net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.5, "via_diameter": 1.0}]}}
    s = _load(tmp_path, pro=pro)
    assert any("Default via 1 mm" in x for x in s) and any("Default track width 0.5 mm" in x for x in s)
