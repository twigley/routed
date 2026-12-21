"""M6: `auto` runs unattended; scripted revision with the legacy router."""
import shutil
from pathlib import Path

import pytest

from pcbroute import auto
from pcbroute.executor.engine_client import engine_paths

FIX = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(),
                                reason="engine not built")


def _blocked_board(tmp_path) -> Path:
    """Channel board: net A cannot pass on F.Cu under a 1.0 mm keep-away (see test_m1)."""
    text = (FIX / "clearance/clearance.kicad_pcb").read_text() \
        .replace('(at 110 101.5)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 103.85)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace('(at 110 106)\n\t\t(pad "1" smd rect (at 0 0) (size 1 1)', '(at 110 96.15)\n\t\t(pad "1" smd rect (at 0 0) (size 1 6.3)') \
        .replace("(start 90 90) (end 130 110)", "(start 90 92) (end 130 108)")
    b = tmp_path / "in" / "ch.kicad_pcb"
    b.parent.mkdir(parents=True)
    b.write_text(text)
    shutil.copy(FIX / "clearance/clearance.kicad_pro", b.with_suffix(".kicad_pro"))
    (tmp_path / "c.yaml").write_text("keepaway: [{a: A, b: B, min_mm: 1.0}]\n")
    return b


def test_auto_completes(tmp_path):
    b = _blocked_board(tmp_path)
    rep = auto.run_auto(b, tmp_path / "out", constraints=str(tmp_path / "c.yaml"), budget_s=120, workers=2, k=2,
                        verify=False)
    assert not rep["clean_pass"] and Path(rep["output"]).exists()
    assert (tmp_path / "out/report.json").exists() and rep["failures"]
    assert b.read_text() == _blocked_board(tmp_path / "again").read_text()  # original untouched
