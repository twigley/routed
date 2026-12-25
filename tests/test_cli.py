"""CLI contract (docs/design/V5_DECISION.md, project review finding 1): unsupported options refused, one set of
result words. The router is stubbed: these test dispatch, not routing."""
import json

import pytest

from copperway import cli

BOARD = '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) {copper})'
TRACK = '(segment (start 0 0) (end 1 0) (width 0.2) (layer "F.Cu") (net 1))'


def _gpu_rep(unrouted=0, errors=0, routing_errors=0):
    return {"clean_pass": unrouted == 0 and not routing_errors, "unrouted": unrouted, "drv": routing_errors,
            "output": "x", "kicad_cli": {"unconnected": unrouted, "errors": errors, "routing_errors": routing_errors}}


@pytest.fixture
def board(tmp_path):
    def make(copper=""):
        b = tmp_path / "b.kicad_pcb"
        b.write_text(BOARD.format(copper=copper))
        return b
    return make


@pytest.fixture
def stubs(monkeypatch):
    calls = {"gpu": [], "keep": [], "rules": []}

    def gpu(b, out, budget, fab="jlcpcb", keep="locked", constraints=None, guides=None, copper_rules="auto"):
        calls["gpu"].append(b)
        calls["keep"].append(keep)
        calls["rules"].append((fab, constraints, guides))
        out.mkdir(parents=True, exist_ok=True)
        (out / b.name).write_bytes(b.read_bytes())
        return {**_gpu_rep(errors=3), "output": str(out / b.name)}

    monkeypatch.setattr(cli, "_route_gpu", gpu)
    return calls


def test_board_input_routes_on_the_gpu_router(board, stubs, tmp_path, capsys):
    rc = cli.main(["auto", str(board()), "-o", str(tmp_path / "out"), "-c", "none"])
    assert stubs["gpu"]
    rep = json.loads((tmp_path / "out" / "report.json").read_text())
    assert rep["router"] == "gpu" and rep["router_clean"] and rep["board_clean"] is False  # 3 non-router DRC errors
    assert rc == 0 and "ROUTER CLEAN (board DRC has errors)" in capsys.readouterr().out


def test_rules_file_and_guides_go_to_the_gpu_router(board, stubs, tmp_path):
    (tmp_path / "rules.yaml").write_text("fab: {profile: pcbway}\nnets: {N1: {width_mm: 0.4}}\n")
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {N1: {order: 1}}\n")
    argv = ["auto", str(board()), "-o", str(tmp_path / "out"), "-c", str(tmp_path / "rules.yaml"),
            "--guides", str(tmp_path / "g.yaml")]
    assert cli.main(argv) == 0
    assert stubs["gpu"]
    assert stubs["rules"] == [("pcbway", str(tmp_path / "rules.yaml"), str(tmp_path / "g.yaml"))]  # fab from the file


@pytest.mark.parametrize("extra, copper, why", [
    (["--rip-existing"], TRACK, None),
    ([], TRACK, None),  # the GPU router keeps the tracks
    (["-c", "rules.yaml", "--rip-existing"], "", "via_necks[0].min_mm: required key is missing"),
    (["-c", "rules.yaml"], "", "via_necks[0].min_mm: required key is missing"),
    (["--guides", "g.yaml", "--rip-existing"], "", "mode_pref: the GPU router has no shove"),
    (["-c", "typo.yaml"], "", "nets.\"N1\".widht_mm: unknown key"),
])
def test_gpu_refuses_what_it_cannot_honour(board, stubs, tmp_path, capsys, monkeypatch, extra, copper, why):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "rules.yaml").write_text("via_necks: [{net: A}]\n")
    (tmp_path / "typo.yaml").write_text("nets: {N1: {widht_mm: 0.4}}\n")
    (tmp_path / "g.yaml").write_text("version: 1\nnets: {N1: {mode_pref: shove}}\n")
    rc = cli.main(["auto", str(board(copper)), "-o", str(tmp_path / "out")] + extra)
    if why is None:
        assert rc == 0 and stubs["gpu"] and stubs["keep"] == ["locked" if extra else "all"]
    else:
        assert rc == 1 and not stubs["gpu"] and why in capsys.readouterr().err


def test_result_words():
    assert cli.labels(_gpu_rep()) == {"connected": True, "router_clean": True, "board_clean": True, "fab_ok": True}
    assert cli.labels(_gpu_rep(errors=2)) == {"connected": True, "router_clean": True, "board_clean": False, "fab_ok": True}
    assert cli.labels(_gpu_rep(routing_errors=1, errors=1))["router_clean"] is False
    assert cli.labels(_gpu_rep(unrouted=3)) == {"connected": False, "router_clean": False, "board_clean": False, "fab_ok": True}
    assert cli.labels({"unrouted": 0, "drv": 0})["board_clean"] is None  # kicad-cli did not run


def test_revise_refuses_a_run_it_cannot_use(tmp_path, capsys):
    """A GPU run revises with the GPU router (tests/test_gpu_revise.py), but only if its routed board is there."""
    (tmp_path / "report.json").write_text(json.dumps({"router": "gpu", "output": "x"}))
    assert cli.main(["revise", str(tmp_path), "--guides", "g.yaml"]) == 1
    assert "the routed board of" in capsys.readouterr().err
    (tmp_path / "report.json").unlink()
    assert cli.main(["revise", str(tmp_path), "--guides", "g.yaml"]) == 1
    assert "report.json not found" in capsys.readouterr().err


def test_report_reads_a_run(tmp_path, capsys):
    (tmp_path / "report.json").write_text(json.dumps({"router": "gpu", "output": "x", **_gpu_rep(errors=0)}))
    assert cli.main(["report", str(tmp_path)]) == 0
    assert "BOARD CLEAN" in capsys.readouterr().out


@pytest.mark.parametrize("extra, keep", [([], "all"), (["--keep-tracks", "locked"], "locked"),
                                         (["--rip-existing"], "locked"), (["--keep-tracks", "all"], "all")])
def test_board_with_tracks_routes_on_gpu_and_keeps_them(board, stubs, tmp_path, extra, keep):
    assert cli.main(["auto", str(board(TRACK)), "-o", str(tmp_path / "out"), "-c", "none"] + extra) == 0
    assert stubs["gpu"] and stubs["keep"] == [keep]


def test_rip_existing_with_keep_all_is_refused(board, stubs, tmp_path):
    with pytest.raises(SystemExit, match="contradict"):
        cli.main(["auto", str(board(TRACK)), "-o", str(tmp_path / "out"), "--rip-existing", "--keep-tracks", "all"])
    assert not stubs["gpu"] and not (tmp_path / "out").exists()



def test_router_gpu_is_still_accepted(board, stubs, tmp_path):
    """--router gpu from older scripts is accepted and ignored; the removed portfolio choice is refused."""
    assert cli.main(["auto", str(board()), "-o", str(tmp_path / "out"), "-c", "none", "--router", "gpu"]) == 0
    assert stubs["gpu"]
    with pytest.raises(SystemExit) as e:
        cli.main(["auto", str(board()), "-o", str(tmp_path / "out2"), "--router", "portfolio"])
    assert e.value.code == 2


def test_the_place_command_reaches_the_placer(tmp_path, monkeypatch, capsys):
    """`copperway place` has no --fab and no -c option: it stopped with an AttributeError before it placed a part."""
    from copperway.place import run
    seen = {}

    def fake(sch, out, **kw):
        seen.update(kw)
        return dict(board="b.kicad_pcb", outline_mm=[40, 30], parts=1, bottom=[], hpwl_mm=0, unplaced=[],
                    kicad_check={"status": "passed"})
    monkeypatch.setattr(run, "place_schematic", fake)
    assert cli.main(["place", str(tmp_path / "t.kicad_sch"), "-o", str(tmp_path / "out")]) == 0
    assert seen["fab"] == "jlcpcb" and "placed:" in capsys.readouterr().out
