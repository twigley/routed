"""`copperway revise` of a GPU run, and the strip of the guided nets (copperway/router/reroute.py). On CPU, no engine."""
import json
from pathlib import Path

import pytest

from copperway import cli
from copperway.router import guides as gmod
from copperway.router import reroute
from tests.test_via_neck import bus_board

PATCH = {"version": 1, "notes": "A first", "nets": {"A": {"order": 1, "via_regions": [{"center": [12, 4], "radius": 1}]}}}


def test_a_guides_file_with_a_refused_key_has_problems():
    assert gmod.problems(PATCH) == []
    assert gmod.problems({"version": 1, "nets": {"A": {"mode_pref": "shove"}}})


def test_strip_nets_keeps_locked_copper_and_other_nets(tmp_path):
    p = bus_board(tmp_path)
    text = p.read_text()
    p.write_text(text[:-1] + ' (segment (start 9 4) (end 12 4) (width 0.25) (layer "F.Cu") (net 1) (uuid "a"))'
                 ' (segment (locked yes) (start 9 8) (end 12 8) (width 0.25) (layer "F.Cu") (net 1) (uuid "b"))'
                 ' (via (at 12 4) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "c"))'
                 ' (segment (start 9 8) (end 12 8) (width 0.25) (layer "F.Cu") (net 2) (uuid "d")))')
    assert reroute.strip_nets(p, tmp_path / "s" / p.name, {"A"}) == 2
    out = (tmp_path / "s" / p.name).read_text()
    assert '"a"' not in out and '"c"' not in out and '"b"' in out and '"d"' in out
    assert (tmp_path / "s" / p.with_suffix(".kicad_pro").name).exists()


def _rep(path, unrouted, drv=0):
    return {"clean_pass": unrouted == 0 and not drv, "unrouted": unrouted, "drv": drv, "output": str(path)}


@pytest.fixture
def gpu_stub(monkeypatch):
    calls = []

    def gpu(b, out, budget, fab="jlcpcb", keep="locked", constraints=None, guides=None, copper_rules="auto"):
        calls.append({"board": Path(b), "budget": budget, "keep": keep, "guides": guides, "constraints": constraints})
        out.mkdir(parents=True, exist_ok=True)
        (out / Path(b).name).write_bytes(Path(b).read_bytes())
        return _rep(out / Path(b).name, 1 if len(calls) == 1 else 0)
    monkeypatch.setattr(cli, "_route_gpu", gpu)
    return calls


def test_revise_routes_a_gpu_run_again_without_the_engine(tmp_path, gpu_stub, capsys):
    p = bus_board(tmp_path)
    cli.main(["auto", str(p), "-o", str(tmp_path / "out"), "-c", "none"])
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {A: {order: 1}}\n")
    assert cli.main(["revise", str(tmp_path / "out"), "--guides", str(tmp_path / "g.yaml")]) == 0
    again = gpu_stub[-1]
    assert again["keep"] == "all" and again["board"] == tmp_path / "out" / "revise-0" / "input" / p.name
    assert "was 1" in capsys.readouterr().out
    (tmp_path / "bad.yaml").write_text("version: 1\nnets: {A: {mode_pref: shove}}\n")
    assert cli.main(["revise", str(tmp_path / "out"), "--guides", str(tmp_path / "bad.yaml")]) == 1
