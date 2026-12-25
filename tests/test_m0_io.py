from pathlib import Path

import pytest

from copperway.io import kicad_pcb
from copperway.verify import drc_kicad

FIX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("rel", ["ecc83/ecc83-pp.kicad_pcb", "ecc83_k10/ecc83-pp.kicad_pcb",
                                 "pic_programmer/pic_programmer.kicad_pcb"])
def test_askiff_roundtrip_lossless(rel, tmp_path):
    r = kicad_pcb.roundtrip_check(FIX / rel, tmp_path)
    assert r["identical"], r


def test_format_versions():
    assert kicad_pcb.format_version(FIX / "ecc83/ecc83-pp.kicad_pcb") == (20241229, "9.0")
    assert kicad_pcb.format_version(FIX / "ecc83_k10/ecc83-pp.kicad_pcb") == (20260206, "10.0")


def test_parse_drc_json():
    data = {"kicad_version": "10.0.6", "unconnected_items": [{"type": "unconnected_items"}],
            "violations": [{"type": "clearance", "severity": "error", "items": []},
                           {"type": "silk_overlap", "severity": "warning", "items": []}]}
    r = drc_kicad.parse_drc_json(data)
    assert len(r.errors) == 1 and not r.clean and r.by_type() == {"clearance": 1, "silk_overlap": 1}


@pytest.mark.skipif(drc_kicad.find_kicad_cli() is None, reason="no kicad-cli")
def test_kicad_cli_drc_runs():
    r = drc_kicad.run_drc(FIX / "ecc83_k10/ecc83-pp.kicad_pcb")
    assert r.kicad_version.startswith("10.") and r.unconnected == [] and r.errors == []


@pytest.mark.skipif(drc_kicad.find_kicad_cli() is None, reason="no kicad-cli")
def test_kicad_cli_drc_with_refill_leaves_the_board_alone(tmp_path, monkeypatch):
    """With COPPERWAY_REFILL_POURS=1, DRC used to --save-board into whatever it checked (a user's board, a fixture)."""
    import shutil
    b = tmp_path / "b.kicad_pcb"
    shutil.copy(FIX / "ecc83_k10/ecc83-pp.kicad_pcb", b)
    shutil.copy(FIX / "ecc83_k10/ecc83-pp.kicad_pro", b.with_suffix(".kicad_pro"))
    before = b.read_bytes()
    monkeypatch.setenv("COPPERWAY_REFILL_POURS", "1")
    drc_kicad.run_drc(b)
    assert b.read_bytes() == before
