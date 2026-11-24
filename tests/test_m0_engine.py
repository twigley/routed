"""End-to-end R1(b) bridge: K10 board -> K9 copy -> engine route -> splice into the K10 original -> KiCad 10 DRC."""
import math
import shutil
import sys
from pathlib import Path

import pytest

from pcbroute.executor.engine_client import EngineClient, engine_paths
from pcbroute.io import downconvert, kicad_pcb, splice
from pcbroute.verify import drc_kicad

FIX = Path(__file__).parent / "fixtures"
K10 = FIX / "ecc83_k10/ecc83-pp.kicad_pcb"

pytestmark = pytest.mark.skipif(not (engine_paths()["module_dir"] / "kicad_rl_router.so").exists(),
                                reason="engine not built")


def test_k10_route_splice_drc(tmp_path):
    work = tmp_path / "k9.kicad_pcb"
    downconvert.downconvert_file(K10, work)
    shutil.copy(K10.with_suffix(".kicad_pro"), work.with_suffix(".kicad_pro"))
    with EngineClient(python=sys.executable) as eng:
        eng.construct(work, engine_seed=0)
        r = eng.r
        r.delete_routing_of_nets(sorted({t.net_code for t in r.get_tracks()}))
        r.build_connectivity()
        before = r.get_unrouted_count()
        e = min(r.get_ratsnest(), key=lambda e: math.hypot(e.x2_mm - e.x1_mm, e.y2_mm - e.y1_mm))
        assert r.start_route(e.x1_mm, e.y1_mm, e.layer1 if e.layer1 >= 0 else 0)
        assert r.fix_route(e.x2_mm, e.y2_mm)
        r.build_connectivity()
        assert r.get_unrouted_count() == before - 1
        routed = tmp_path / "routed.kicad_pcb"
        r.save(str(routed))

    out = tmp_path / "out" / K10.name
    out.parent.mkdir()
    shutil.copy(K10.with_suffix(".kicad_pro"), out.with_suffix(".kicad_pro"))
    res = splice.splice_copper(K10, routed, out)
    assert res["inserted"] == 1 and kicad_pcb.format_version(out)[0] == kicad_pcb.format_version(K10)[0]
    if drc_kicad.find_kicad_cli():
        d = drc_kicad.run_drc(out)
        assert d.kicad_version.startswith("10.") and d.errors == [] and len(d.unconnected) == before - 1


def test_downconverted_k10_boards_are_drc_clean(tmp_path):
    """Regression: K10 omits (filled_areas_thickness no); without restoring it K9 inflates zone fills."""
    for src in (K10, FIX / "pic_programmer/pic_programmer.kicad_pcb"):
        dst = tmp_path / src.name
        downconvert.downconvert_file(src, dst)
        shutil.copy(src.with_suffix(".kicad_pro"), dst.with_suffix(".kicad_pro"))
        with EngineClient(python=sys.executable) as eng:
            eng.construct(dst, engine_seed=0)
            assert eng.r.run_drc() == [], src.name
