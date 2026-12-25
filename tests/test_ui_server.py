"""The UI server: a real server on an ephemeral port, a fake `copperway auto` (no GPU, no KiCad needed)."""
import http.client
import json
import sys
import threading
import time

import pytest

from copperway.ui import __main__ as ui
from copperway.ui import projects


def test_start_folder_skips_inaccessible_profile(monkeypatch, tmp_path):
    locked, user = tmp_path / "locked", tmp_path / "user"
    target = user / "Documents" / "KiCad"
    target.mkdir(parents=True)
    is_dir = projects.Path.is_dir

    def probe(path):
        if locked in path.parents:
            raise PermissionError(path)
        return is_dir(path)

    monkeypatch.setattr(projects, "is_windows", lambda: False)
    monkeypatch.setattr(projects, "windows_users", lambda: [locked, user])
    monkeypatch.setattr(projects.Path, "is_dir", probe)
    assert projects.start_folder() == target


FAKE = r'''
import json, sys, time
from pathlib import Path
out, mode = Path(sys.argv[1]), sys.argv[2]
print("placed: x.kicad_pcb (40 x 30 mm)", flush=True)
import os
assert os.environ["COPPERWAY_PROGRESS"] == "json"
print("KiCad DRC: a line of text must not change the stage", flush=True)
print("@copperway-progress " + json.dumps({"stage": "resolving", "settled": 3, "total": 4, "message": "3 of 4"}), flush=True)
stop = Path(os.environ["COPPERWAY_STOP_FILE"])
if mode in ("slow", "deaf", "none"):
    (out / ".auto-x").mkdir(parents=True)  # the work folder of a run
    for _ in range(600):
        if stop.exists() and mode != "deaf":
            break
        time.sleep(0.1)
    if mode == "none":
        sys.exit(130)
stopped = {"stopped": {"stage": "resolving", "after_s": 3.0}} if stop.exists() else {}
n = 4 if stopped else 0
(out / "best").mkdir(parents=True)
(out / "best" / "x.kicad_pcb").write_text("(kicad_pcb\n  (via (at 1 1))\n)")
rep = {"best": {"unrouted": n, "drv": 0, "outline_mm": [40, 30], "kicad_cli": {"unconnected": n, "errors": 0}},
       "unrouted": n, "drv": 0, "kicad_cli": {"unconnected": n, "errors": 0}, **stopped,
       "output": str(out / "best" / "x.kicad_pcb")}
(out / "report.json").write_text(json.dumps(rep))
print("BOARD CLEAN: done", flush=True)
'''


@pytest.fixture
def server(tmp_path, monkeypatch):
    fake = tmp_path / "fake.py"
    fake.write_text(FAKE)
    mode = {"m": "fast"}
    monkeypatch.setattr(ui, "build_cmd", lambda sch, frame, out, budget, keep=None, fab="jlcpcb":
                        [sys.executable, str(fake), out, mode["m"]])
    monkeypatch.setattr(ui, "_render", lambda *a: None)
    ui.JOB.clear()
    ui.JOB.update(ui.IDLE)
    srv = ui.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def call(method, path, body=None, host=None, token=True):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port)
        c.putrequest(method, path, skip_host=True)
        c.putheader("Host", host or f"localhost:{srv.server_port}")
        if token:
            c.putheader("X-Token", ui.TOKEN)
        data = json.dumps(body).encode() if body is not None else b""
        c.putheader("Content-Length", str(len(data)))
        c.endheaders(data)
        r = c.getresponse()
        raw = r.read()
        return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw)
    call.mode = mode
    yield call
    ui.stop_job(now=True)
    srv.shutdown()


def wait_state(call, want, secs=20):
    for _ in range(secs * 20):
        st = call("GET", "/api/status")[1]
        if st["state"] in want:
            return st
        time.sleep(0.05)
    raise AssertionError(st)


def make_project(d, sch=True, pcb=True, tracks=False):
    d.mkdir(exist_ok=True)
    (d / "p.kicad_pro").write_text("{}")
    if sch:
        (d / "p.kicad_sch").write_text("(kicad_sch)")
    if pcb:
        (d / "p.kicad_pcb").write_text("(kicad_pcb" + ("\n  (segment (start 0 0) (end 1 1))" if tracks else "") + ")")
    return d


def test_security(server):
    assert server("GET", "/", token=False)[0] == 200
    assert b"__TOKEN__" not in server("GET", "/", token=False)[1]
    assert server("GET", "/api/status", token=False)[0] == 403
    assert server("GET", "/api/ls?path=/", host="evil.example.com")[0] == 403   # DNS rebinding
    assert server("POST", "/api/run", {}, token=False)[0] == 403
    assert server("POST", "/api/stop", {}, host="evil.example.com")[0] == 403
    assert server("GET", "/api/image", token=False)[0] == 404                   # no image yet, but not forbidden
    assert server("GET", "/etc/passwd")[0] == 404
    assert server("GET", "/api/../../etc/passwd")[0] == 404


def test_ls_and_resolve(server, tmp_path):
    make_project(tmp_path / "a")
    (tmp_path / "a" / ".hidden").write_text("x")
    (tmp_path / "a" / "~p.kicad_pcb.lck").write_text("x")
    (tmp_path / "a" / "notes.txt").write_text("x")
    code, j = server("GET", f"/api/ls?path={tmp_path / 'a'}")
    assert code == 200 and [e["kind"] for e in j["entries"]] == ["pcb", "pro", "sch"]
    assert j["project"]["sch"].endswith("p.kicad_sch") and "floorplan" in j["project"]["note"]
    assert j["parent"] == str(tmp_path)
    assert server("GET", f"/api/ls?path={tmp_path}")[1]["entries"][0] == {"name": "a", "kind": "dir", "path": str(tmp_path / "a")}
    assert server("GET", "/api/ls?path=/nonexistent")[0] == 400
    assert server("GET", "/api/ls")[0] == 200  # '' = start folder
    make_project(tmp_path / "b", sch=False, tracks=True)
    assert "route only" in projects.resolve(str(tmp_path / "b"))[0]["note"]
    make_project(tmp_path / "c", pcb=False)
    assert "draw the outline" in projects.resolve(str(tmp_path / "c"))[0]["note"]
    (tmp_path / "d").mkdir()
    assert projects.resolve(str(tmp_path / "d"))[0] is None
    # a picked .kicad_pcb is routed alone even when a schematic sits next to it
    assert projects.resolve(str(tmp_path / "a" / "p.kicad_pcb"))[0]["sch"] is None


def test_windows_paths(wsl):
    assert projects.win_path("/mnt/c/Users/x/a b") == "C:\\Users\\x\\a b"
    assert projects.resolve("C:\\definitely\\not\\here")[1].startswith("I cannot find")


def test_run_status_result(server, tmp_path):
    make_project(tmp_path / "a")
    code, r = server("POST", "/api/run", {"path": str(tmp_path / "a")})
    assert code == 200 and r["ok"] and "copperway-out/p-" in r["out"].replace("\\", "/")
    assert server("GET", "/api/status")[1]["project"]["name"] == "p"
    st = wait_state(server, {"done", "failed"})
    assert st["state"] == "done" and st["phase"] == ""
    res = st["result"]
    assert res["verdict"] == "BOARD CLEAN" and res["tone"] == "good" and res["size_mm"] == [40, 30]
    assert res["vias"] == 1 and res["unrouted"] == 0 and res["board"].endswith("x.kicad_pcb")
    assert any(line.startswith("placed:") for line in st["log"])


def test_run_refusals(server, tmp_path):
    assert not server("POST", "/api/run", {"path": str(tmp_path)})[1]["ok"]
    make_project(tmp_path / "a")
    assert not server("POST", "/api/run", {"path": str(tmp_path / "a"), "budget": "soon"})[1]["ok"]
    assert "never overwrite" in server("POST", "/api/run", {"path": str(tmp_path / "a"), "out": str(tmp_path / "a")})[1]["error"]
    assert ".git" in server("POST", "/api/run", {"path": str(tmp_path / "a"), "out": str(tmp_path / ".git" / "o")})[1]["error"]


def test_frame_with_tracks_warns(server, tmp_path):
    make_project(tmp_path / "a", tracks=True)
    r = server("POST", "/api/run", {"path": str(tmp_path / "a")})[1]
    assert r["ok"] and "keeps the locked ones" in r["warnings"][0]
    wait_state(server, {"done", "failed"})


def test_board_with_tracks_passes_keep_tracks(server, tmp_path, monkeypatch):
    make_project(tmp_path / "b", sch=False, tracks=True)
    seen = []
    monkeypatch.setattr(ui, "build_cmd", lambda *a: seen.append(a) or [sys.executable, "-c", "pass"])
    for body, want in (({}, "all"), ({"keep_tracks": "locked"}, "locked")):
        assert ui.start_job({"path": str(tmp_path / "b"), **body})["ok"]
        wait_state(server, {"done", "failed"})
        assert seen[-1][-2] == want


def test_build_cmd_uses_keep_tracks():
    cmd = ui.__dict__["build_cmd"]
    args = cmd("b.kicad_pcb", None, "o", "1m", "locked")
    assert args[args.index("--keep-tracks") + 1] == "locked" and "--rip-existing" not in args
    assert "--keep-tracks" not in cmd("b.kicad_pcb", None, "o", "1m")


def test_keep_tracks_warning_and_errors(server, tmp_path):
    make_project(tmp_path / "b", sch=False, tracks=True)
    r = server("POST", "/api/run", {"path": str(tmp_path / "b")})[1]
    assert r["ok"] and "keeps all of them" in r["warnings"][0] and "removes them" not in r["warnings"][0]
    wait_state(server, {"done", "failed"})
    ui.JOB.update(ui.IDLE)
    r = server("POST", "/api/run", {"path": str(tmp_path / "b"), "keep_tracks": "locked"})[1]
    assert r["ok"] and "keeps the locked ones" in r["warnings"][0]
    wait_state(server, {"done", "failed"})
    r = server("POST", "/api/run", {"path": str(tmp_path / "b"), "keep_tracks": "some"})
    assert r[0] == 400 and "all or locked" in r[1]["error"]


def test_project_reports_tracks(tmp_path):
    make_project(tmp_path / "b", sch=False, tracks=True)
    make_project(tmp_path / "c", sch=False)
    make_project(tmp_path / "a", tracks=True)
    assert projects.resolve(str(tmp_path / "b"))[0]["tracks"] is True
    assert projects.resolve(str(tmp_path / "c"))[0]["tracks"] is False
    assert projects.resolve(str(tmp_path / "a"))[0]["tracks"] is False


def test_stop_and_one_job_at_a_time(server, tmp_path):
    make_project(tmp_path / "a")
    server.mode["m"] = "slow"
    assert server("POST", "/api/run", {"path": str(tmp_path / "a")})[1]["ok"]
    assert "already going" in server("POST", "/api/run", {"path": str(tmp_path / "a")})[1]["error"]
    for _ in range(200):
        st = server("GET", "/api/status")[1]
        if st["progress"]:
            break
        time.sleep(0.05)
    assert st["phase"] == "resolving" and st["progress"]["settled"] == 3
    assert "KiCad DRC" in st["log"][-1] and not any("@copperway" in line for line in st["log"])
    assert not st["stopping"]
    flag = ui.JOB["stop_file"]
    assert server("POST", "/api/stop", {})[1] == {"ok": True}
    st = wait_state(server, {"stopped"})  # the run keeps what it has
    assert st["result"]["board"].endswith("x.kicad_pcb") and st["result"]["verdict"] == "INCOMPLETE"
    assert st["result"]["stopped"] == "You stopped the run while it was resolving conflicts."
    assert st["result"]["headline"].startswith("4 connection(s) are still open") and st["result"]["tone"] == "bad"
    assert not ui.Path(flag).exists() and not st["stopping"]


@pytest.mark.parametrize("mode, stops", [("none", 1), ("deaf", 2)])
def test_stop_without_a_result(server, tmp_path, mode, stops):
    """The run has nothing to keep yet; or it does not end by itself, and the second stop ends the process."""
    make_project(tmp_path / "a")
    server.mode["m"] = mode
    out = ui.Path(server("POST", "/api/run", {"path": str(tmp_path / "a")})[1]["out"])
    for _ in range(200):
        if (out / ".auto-x").exists():
            break
        time.sleep(0.05)
    flag = ui.JOB["stop_file"]
    for n in range(stops):
        assert server("GET", "/api/status")[1]["stopping"] == (n > 0)
        assert server("POST", "/api/stop", {})[1] == {"ok": True}
    st = wait_state(server, {"stopped"})
    assert st["result"] is None and not ui.Path(flag).exists() and not list(out.rglob("*.kicad_pcb"))
    assert (out / ".auto-x").exists() == (stops == 1)  # what a killed run leaves behind goes


def test_a_run_that_ends_before_it_sees_the_stop_is_a_normal_result(server, tmp_path, monkeypatch):
    make_project(tmp_path / "a")
    monkeypatch.setattr(ui.stop, "ENV", "COPPERWAY_OTHER")  # (the run never learns of the stop)
    monkeypatch.setenv("COPPERWAY_STOP_FILE", str(tmp_path / "never"))
    real = ui.compute_result
    monkeypatch.setattr(ui, "compute_result", lambda *a: ui.JOB.update(stopping=True) or real(*a))
    server("POST", "/api/run", {"path": str(tmp_path / "a")})
    st = wait_state(server, {"done", "stopped"})
    assert st["state"] == "done" and st["result"]["verdict"] == "BOARD CLEAN" and st["result"]["stopped"] is None


def test_schematic_only_project_is_placed_with_an_auto_outline(server, tmp_path):
    make_project(tmp_path / "c", pcb=False)
    r = server("POST", "/api/run", {"path": str(tmp_path / "c")})[1]
    assert r["ok"], r
    server("POST", "/api/stop", {})


def test_pick_dialog(server, monkeypatch):
    from copperway.ui import pick
    seen = []
    monkeypatch.setattr(pick, "_command", lambda kind, start: seen.append((kind, start)) or [
        sys.executable, "-c", "print(r'C:\\x\\a.kicad_pro')"])
    assert server("POST", "/api/pick", {"kind": "file", "start": "C:\\boards"})[1] == {"ok": True, "path": "C:\\x\\a.kicad_pro"}
    assert seen == [("file", "C:\\boards")]
    assert server("POST", "/api/pick", {"kind": "bad"})[1]["ok"] is False
    assert server("POST", "/api/pick", {"kind": "file"}, token=False)[0] == 403
    monkeypatch.setattr(pick, "_command", lambda kind, start: [sys.executable, "-c", "pass"])  # cancel: no output
    assert server("POST", "/api/pick", {"kind": "folder"})[1] == {"ok": True, "path": None}
    monkeypatch.setattr(pick, "_command", lambda kind, start: None)
    assert "Paste the path" in server("POST", "/api/pick", {"kind": "file"})[1]["error"]


def test_pick_powershell_script_has_no_unquoted_input(monkeypatch):
    from copperway.ui import pick
    monkeypatch.setattr(pick.shutil, "which", lambda n: "/x/powershell.exe")
    cmd = pick._powershell("file", "C:\\a' ; evil ; '")
    assert "evil" not in cmd[-1] and "FromBase64String('" in cmd[-1]
