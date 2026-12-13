"""Exercise the real CLI streams, with placement and routing replaced by small stand-ins."""
import json
import subprocess
import sys

import pytest


RUN = """
import json
import sys
from pathlib import Path
from pcbroute import cli, auto
from pcbroute.executor import engine_client

case = sys.argv[1]

def place(args, out, *a, **kw):
    print("placement progress")
    out.mkdir(parents=True, exist_ok=True)
    board = out / "demo.kicad_pcb"
    board.write_text("(kicad_pcb)")
    return dict(board=str(board), outline_mm=[10, 10], unplaced=["R1"] if case == "empty" else [],
                kicad_check={"status": "passed"})

def route(board, out, *a, **kw):
    print("router progress")
    dest = out / "best" / board.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("(kicad_pcb)")
    rep = dict(clean_pass=True, unrouted=0, drv=0, output=str(dest), vias=0, seconds=1,
               agent_cost_usd=0, kicad_cli=dict(unconnected=0, errors=0, clean=True))
    if case == "fab":
        rep.update(fab=dict(violations=[dict(source="input", rule="drill", mm=0.1, limit=0.2)]),
                   result=dict(ok=False, message="NOT READY TO ORDER"))
    (out / "report.json").write_text(json.dumps(rep))
    return rep

cli._place = place
cli._route_gpu = lambda board, out, *a, **kw: route(board, out.parent)
auto.run_auto = route
engine_client.require_engine = lambda *a: None
sys.exit(cli.main(sys.argv[2:]))
"""


@pytest.mark.parametrize("router", ["gpu", "portfolio"])
@pytest.mark.parametrize("ext,case", [("pcb", "ok"), ("sch", "ok"), ("pcb", "fab"), ("sch", "empty")])
def test_auto_json_streams(tmp_path, router, ext, case):
    src = tmp_path / f"demo.kicad_{ext}"
    src.write_text(f"(kicad_{ext})")
    out = tmp_path / "out"
    run = subprocess.run([sys.executable, "-c", RUN, case, "auto", str(src), "--router", router,
                          "--json", "-o", str(out)], text=True, capture_output=True, timeout=60)
    assert run.returncode == (0 if case == "ok" else 2), run.stderr
    result = json.loads(run.stdout)
    report = json.loads((out / "report.json").read_text())
    if ext == "sch":
        assert "placement progress" in run.stderr
        assert result == report
    if case != "empty":
        assert "router progress" in run.stderr
        assert result["output"] == report["output"]
        assert result["fab_ok"] == (case != "fab")
