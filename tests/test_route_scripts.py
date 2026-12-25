"""scripts/_route_run.py and the four scripts that use it, with the router process mocked: no GPU, no routing.

Exit codes 0 and 2 both mean a complete route with a report.json. The printed text ends with a sentence, not with JSON."""
import importlib.util
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _route_run  # noqa: E402

REAL_RUN = subprocess.run
SENTENCE = "NOT READY TO ORDER: 1 connection(s) are missing. Open the board in KiCad."


def report(unconnected=0, errors=0, **more):
    ok = not (unconnected or errors)
    return {"connections": 9, "unrouted": unconnected, "segments": 5, "vias": 1, "seconds": 1.0, "total_s": 2.0,
            "profile": {"relax_iters": 7}, "quality": {"length_mm": 10.0},
            "kicad_drc": {"unconnected": unconnected, "errors": errors, "routing_errors": errors},
            "result": {"ok": ok, "message": "All connections routed." if ok else SENTENCE}, **more}


class Router:
    """Stands in for subprocess.run. by_device: device -> (exit code or an exception, report or raw text or None)."""

    def __init__(self, **by_device):
        self.by_device, self.calls = by_device, []

    def __call__(self, cmd, **kw):
        if "copperway.router.route" not in cmd:
            return REAL_RUN(cmd, **kw)
        self.calls.append((cmd, kw))
        i = cmd.index("copperway.router.route")
        board, out = Path(cmd[i + 1]), Path(cmd[i + 2])
        code, rep = self.by_device[cmd[cmd.index("--device") + 1]]
        text = ""
        if rep is not None:
            out.mkdir(parents=True, exist_ok=True)
            (out / board.name).write_text("(kicad_pcb\n (segment (start 0 0) (uuid 1))\n)")
            (out / "report.json").write_text(rep if isinstance(rep, str) else json.dumps(rep))
            text = f"reading\n{rep if isinstance(rep, str) else json.dumps(rep)}\n{SENTENCE}\n"
        if isinstance(code, subprocess.TimeoutExpired):
            raise code
        return subprocess.CompletedProcess(cmd, code, stdout=text or "some output", stderr="some stderr")


def go(monkeypatch, tmp_path, code, rep):
    r = Router(cpu=(code, rep))
    monkeypatch.setattr(subprocess, "run", r)
    return _route_run.run_route("b.kicad_pcb", tmp_path / "out", ["--device", "cpu"], budget=60), r


# ------------------------------------------------------------ the helper
@pytest.mark.parametrize("code,rep", [(0, report()), (2, report(1))])
def test_complete_route_with_text_after_the_json(monkeypatch, tmp_path, code, rep):
    got, r = go(monkeypatch, tmp_path, code, rep)
    assert got.report == rep and got.error is None and got.code == code and got.stdout.endswith(SENTENCE + "\n")
    assert got.ready.startswith("ready" if code == 0 else "NOT ready")
    (cmd, kw), = r.calls
    assert kw["timeout"] == 420 and kw["cwd"] == ROOT and cmd[cmd.index("--budget") + 1] == "60"


@pytest.mark.parametrize("code", [0, 2])
@pytest.mark.parametrize("rep,why", [(None, "no report"), ("{half", "malformed report"), ("", "malformed report"), ("[1]", "not an object")])
def test_no_usable_report_is_a_failure_with_diagnostics(monkeypatch, tmp_path, code, rep, why):
    got, _ = go(monkeypatch, tmp_path, code, rep)
    assert got.report is None and why in got.error and f"exit code: {code}" in got.error
    assert "some stderr" in got.error and str(tmp_path / "out" / "report.json") in got.error and "stdout: " in got.error


@pytest.mark.parametrize("code,why", [(1, "the router failed"), (-9, "killed by signal 9"), (3221225477, "the router failed")])
def test_other_exit_codes_fail_even_with_a_report(monkeypatch, tmp_path, code, why):
    got, _ = go(monkeypatch, tmp_path, code, report())
    assert got.report is None and why in got.error and str(code) in got.error and "some stderr" in got.error


@pytest.mark.parametrize("raw", [b"last \xff words", "last words", None])
def test_time_limit_is_a_failure_with_diagnostics(monkeypatch, tmp_path, raw):
    got, _ = go(monkeypatch, tmp_path, subprocess.TimeoutExpired("x", 420, output=raw, stderr=raw), report())
    assert got.report is None and got.code is None and "time limit of 420 s" in got.error
    assert ("last" in got.error) == (raw is not None)


def test_an_old_report_never_passes_for_a_new_one(tmp_path):
    (tmp_path / "report.json").write_text("{}")
    with pytest.raises(ValueError, match="not empty"):
        _route_run.run_route("b.kicad_pcb", tmp_path, budget=1)


def test_a_wrong_option_of_the_real_router_is_a_failure(tmp_path):
    got = _route_run.run_route("b.kicad_pcb", tmp_path / "out", ["--no-such-option"], budget=1)
    assert got.code == 2 and got.report is None and "unrecognized arguments" in got.error


# ------------------------------------------------------------ the scripts
def _smoke():
    spec = importlib.util.spec_from_file_location("amd_smoke_under_test", ROOT / "scripts" / "amd_smoke.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)  # (needs no GPU: nothing runs at import)
    return m


@pytest.mark.parametrize("gpu,cpu,failed", [(report(1), report(1), []), (report(0), report(3, 2), []),
                                            (report(2), report(1), ["unconnected GPU <= CPU"]),
                                            (report(1, 4), report(1, 1), ["DRC errors GPU <= CPU"])])
def test_amd_smoke_compares_two_boards_that_are_not_ready(monkeypatch, capsys, gpu, cpu, failed):
    m = _smoke()
    monkeypatch.setattr(subprocess, "run", Router(cuda=(0 if gpu["result"]["ok"] else 2, gpu), cpu=(2, cpu)))
    m.compare_routes("b.kicad_pcb", "cuda", 60)
    out = capsys.readouterr().out
    assert m.fails == failed and "GPU unconnected/errors" in out and "[PASS] CPU route ran" in out
    ready = [x for x in out.splitlines() if "ready to order" in x]
    assert len(ready) == 2 and all(x.startswith("info, not a check") for x in ready) and "NOT ready to order (exit code 2)" in ready[1]


def test_amd_smoke_reports_a_failed_route(monkeypatch, capsys):
    m = _smoke()
    monkeypatch.setattr(subprocess, "run", Router(cuda=(-11, None), cpu=(0, report())))
    m.compare_routes("b.kicad_pcb", "cuda", 60)
    assert m.fails == ["GPU route ran"] and "signal 11" in capsys.readouterr().out


def _run_script(monkeypatch, name, *args):
    monkeypatch.setattr(sys, "argv", [name, *args])
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(ROOT / "scripts" / name), run_name="__main__")
    return e.value.code


def test_xpu_smoke_takes_exit_2_as_a_complete_route(monkeypatch, capsys):
    r = Router(cpu=(2, report(1)), xpu=(2, report(1)))
    monkeypatch.setattr(subprocess, "run", r)
    monkeypatch.setattr("torch.xpu.is_available", lambda: False)
    assert _run_script(monkeypatch, "xpu_smoke.py") == 0
    s = json.loads(capsys.readouterr().out.split("(copy from here) ====")[1])
    assert s["runs"][0]["ok"] and s["runs"][0]["unrouted"] == 1 and "--no-drc" in r.calls[0][0]


def test_mps_smoke_takes_exit_2_as_a_complete_route(monkeypatch, capsys):
    r = Router(cpu=(2, report(1)))
    monkeypatch.setattr(subprocess, "run", r)
    monkeypatch.setattr("torch.backends.mps.is_available", lambda: False)
    assert _run_script(monkeypatch, "mps_smoke.py", "--max-n", "100") == 0
    s = json.loads(capsys.readouterr().out.split("=== COPY THIS BACK ===")[1])
    assert s["route"]["cpu"]["unrouted"] == 1 and s["route"]["cpu"]["relax_iters"] == 7
    assert r.calls[0][1]["env"]["PYTORCH_ENABLE_MPS_FALLBACK"] == "1"


def test_cpu_scan_bench_takes_exit_2_as_a_complete_route(monkeypatch, capsys):
    pytest.importorskip("numba")
    r = Router(cpu=(2, report(1)))
    monkeypatch.setattr(subprocess, "run", r)
    assert _run_script(monkeypatch, "cpu_scan_bench.py", "--repeat", "1") == 0
    assert '"all_identical": true' in capsys.readouterr().out
    assert [kw["env"]["COPPERWAY_CPU_SCAN"] for _, kw in r.calls] == ["0", "1", "0", "1"]


def test_amd_session_takes_exit_2_as_a_complete_route_and_ignores_an_old_report(monkeypatch, tmp_path):
    import types
    import amd_session
    from copperway.router import route
    out, code = tmp_path / "out", 2

    def fake_main(args):
        assert not out.exists()
        if code == 2:
            out.mkdir()
            (out / "report.json").write_text(json.dumps(report(1)))
            (out / "b").write_text("(kicad_pcb\n\t(via (at 1 2) (uuid 1))\n)\n")
        return code
    monkeypatch.setattr(route, "main", fake_main)
    a = types.SimpleNamespace(out=str(out), board="b", device="cpu", budget=1, iters=None, no_drc=False)
    r = amd_session.child_route(a)
    assert r["ok"] and r["open"] == 1 and r["ready_to_order"] is False and r["tracks"].startswith("1:")
    code = 1
    assert amd_session.child_route(a)["ok"] is False


def test_smoke_without_kicad_compares_the_open_connections(monkeypatch, capsys):
    from types import SimpleNamespace as N
    for gpu, bad in ((0, []), (2, ["open connections GPU <= CPU"])):
        m = _smoke()
        monkeypatch.setattr(m, "route", lambda b, d, *_, n=gpu: N(report={"unrouted": 0 if d == "cpu" else n}, error=None, ready="ok"))
        m.compare_routes("b", "cuda", 1, drc=False)
        assert m.fails == bad and "no KiCad here" in capsys.readouterr().out
