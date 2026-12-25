"""`python -m copperway.ui [--port 8765]` (also `copperway ui`): a local page to pick a project, press Route, watch it, see the board.

Binds to 127.0.0.1 only. One job at a time; a job is `python -m copperway.cli auto ...` in its own process group.
Every /api call except the preview image needs the per-run token (header X-Token) and a localhost Host header.
API: docs/UI_API.md. shortcut: stdlib http.server + polling; upgrade to SSE only if the page needs live push.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import progress
from .. import stop
from ..platform_env import is_wsl, job_popen_kwargs, open_path, open_url, terminate_job
from . import to_wsl_path
from .page import PAGE
from .pick import pick
from .projects import has_tracks, listing, resolve, win_path, windows_users

TOKEN = secrets.token_urlsafe(16)  # a web page you visit cannot start jobs on your machine without it
LOCK = threading.Lock()
IDLE = {"state": "idle", "proc": None, "log": [], "warnings": [], "project": None, "out": None, "started": 0.0,
        "ended": 0.0, "phase": "", "progress": None, "result": None, "image": None, "gen": 0,
        "stopping": False, "killed": False, "stop_file": None}
JOB: dict = dict(IDLE)


def build_cmd(sch_or_pcb: str, frame: str | None, out: str, budget: str,
              keep_tracks: str | None = None, fab: str = "jlcpcb") -> list[str]:
    cmd = [sys.executable, "-W", "ignore", "-u", "-m", "copperway.cli", "auto", sch_or_pcb, "-o", out,
           "--budget", budget, "--fab", fab]
    return cmd + (["--frame", frame] if frame else []) + (["--keep-tracks", keep_tracks] if keep_tracks else [])


def start_job(d: dict) -> dict:
    proj, err = resolve(str(d.get("path") or ""))
    if err:
        return {"ok": False, "error": err}
    budget = str(d.get("budget") or "10m").strip().lower()
    if not re.fullmatch(r"\d+(\.\d+)?[smh]?", budget):
        return {"ok": False, "error": "The time budget should look like 10m, 90s or 1h."}
    fab = str(d.get("fab") or "jlcpcb")
    if fab not in ("jlcpcb", "pcbway", "none"):
        return {"ok": False, "error": "The fab should be jlcpcb, pcbway or none."}
    sch, pcb = proj["sch"], proj["pcb"]
    warnings = []
    if sch and pcb and (w := _copper_warning(pcb)):
        warnings.append(w)
    keep = str(d.get("keep_tracks") or "all")
    if keep not in ("all", "locked"):
        return {"ok": False, "error": "Keep tracks should be all or locked."}
    keep_tracks = None
    if not sch and pcb and has_tracks(Path(pcb)):
        keep_tracks = keep
        warnings.append("This board already has tracks. The router keeps all of them and routes the rest." if keep == "all" else
                        "This board already has tracks. The router keeps the locked ones, removes all others and routes again.")
    if d.get("out"):
        out = Path(to_wsl_path(str(d["out"])))
        if out.exists() and any(out.iterdir() if out.is_dir() else [1]):
            return {"ok": False, "error": f"{out} already has files in it. I never overwrite: choose another output folder."}
    else:
        out = Path(proj["dir"]) / "copperway-out" / f"{proj['name']}-{datetime.now():%Y%m%d-%H%M%S}"
    if ".git" in out.parts:
        return {"ok": False, "error": "I will not write results inside a .git folder. Choose another output folder."}
    cmd = build_cmd(sch or pcb, pcb if sch else None, str(out), budget, keep_tracks, fab)
    with LOCK:
        if JOB["state"] == "running":
            return {"ok": False, "error": "A run is already going. Wait for it to finish or press Stop."}
        gen, kwargs = JOB["gen"] + 1, job_popen_kwargs()
        flag = Path(tempfile.gettempdir()) / f"copperway-stop-{secrets.token_hex(8)}"  # Stop makes this file (stop.py)
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL,
                                    **{**kwargs, "env": {**(kwargs.get("env") or os.environ), progress.ENV: "json",
                                                         stop.ENV: str(flag)}})
        except OSError as e:
            return {"ok": False, "error": f"Could not start copperway: {e}"}
        JOB.update(IDLE, state="running", proc=proc, log=[], warnings=warnings, project=proj, out=str(out), gen=gen,
                   stop_file=str(flag), started=time.time(), phase="placing" if sch else "reading")
    threading.Thread(target=_pump, args=(proc, gen), daemon=True).start()
    return {"ok": True, "warnings": warnings, "out": str(out), "out_win": win_path(out)}


def _pump(proc, gen: int) -> None:
    for line in proc.stdout:
        with LOCK:
            if JOB["gen"] != gen:
                return
            if event := progress.parse(line):
                JOB.update(progress=event, phase=event["stage"])
                continue
            JOB["log"].append(line.rstrip())
            del JOB["log"][:-2000]
    proc.wait()
    with LOCK:
        if JOB["gen"] != gen:
            return
        Path(JOB["stop_file"]).unlink(missing_ok=True)
        if JOB["killed"]:
            _sweep(Path(JOB["out"]))
        res = compute_result(Path(JOB["out"]), time.time() - JOB["started"])
        # stopped: the run says so (in its report, or by its exit code). A run that ended on its own before it saw the
        # stop is a normal result, and one that failed is a failure
        state = "stopped" if JOB["killed"] or proc.returncode == stop.EXIT or res["stopped"] else \
            "done" if res["verdict"] != "FAILED" else "failed"
        if state == "stopped" and not res["board"]:
            res = None
        JOB.update(state=state, result=res, ended=time.time())
        JOB["log"].append(f"-- finished (exit code {proc.returncode})")
    if res and res.get("board"):
        threading.Thread(target=_render, args=(gen, res["board"], Path(JOB["out"]) / "preview.png"), daemon=True).start()


def _sweep(out: Path) -> None:
    """The work folders of a run that was ended at once. The output folder is always new, so they belong to that run."""
    for name in (".auto-*", ".route-*", "*/.route-*"):
        for d in out.glob(name):
            shutil.rmtree(d, ignore_errors=True)


def _copper_warning(pcb: str) -> str | None:
    from ..cli import _frame_copper_warning
    w = _frame_copper_warning(Path(pcb))
    return w[len("warning: "):] if w and w.startswith("warning: ") else w


def compute_result(out: Path, seconds: float) -> dict:
    from ..cli import _status, labels
    from ..verify.opens import listing
    bad = {"verdict": "FAILED", "tone": "bad", "headline": "Routing did not finish: see the log for why.", "unrouted": None,
           "drv": None, "vias": None, "size_mm": None, "seconds": round(seconds, 1), "board": None, "board_win": None,
           "report": None, "open_connections": [], "open_hidden": 0, "stopped": None}
    rp = out / "report.json"
    try:
        rep = json.loads(rp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bad
    best = rep.get("best") or {}
    bad["stopped"] = stop.said(rep["stopped"]) if rep.get("stopped") else None
    if "attempts" in rep and not best:
        reason = rep.get("reason") or "Nothing could be placed on your floorplan: see the log for why."
        return {**bad, "headline": reason, "report": str(rp)}
    rep = {**rep, **{k: v for k, v in best.items() if k in ("unrouted", "drv", "kicad_cli", "fab", "result", "drc_error", "rules_not_met")}}
    lab = labels(rep)
    st = _status({**lab, "fab_ok": True})  # the fab verdict overrides the headline below
    verdict = "BOARD CLEAN" if st.startswith("BOARD") else "ROUTER CLEAN" if st.startswith("ROUTER") else \
        "RULES NOT MET" if st.startswith("RULES") else \
        "CONNECTED" if st.startswith("CONNECTED") else "INCOMPLETE"
    unrouted = rep.get("unrouted")
    boards = [Path(rep["output"])] if rep.get("output") and Path(rep["output"]).is_file() else sorted(out.glob("**/best/*.kicad_pcb"))
    board = boards[0] if boards else None
    say = {"BOARD CLEAN": ("good", "Every connection is routed and KiCad's own checks found no errors."),
           "ROUTER CLEAN": ("warn", "Every connection is routed. KiCad's full board check was not clean or not run: open it in KiCad and run the check."),
           "RULES NOT MET": ("bad", ""),  # (the message below)
           "CONNECTED": ("warn", "Every connection is routed, but some tracks break the design rules: open the board in KiCad to see where."),
           "INCOMPLETE": ("bad", f"{unrouted if unrouted is not None else 'Some'} connection(s) could not be routed. "
                                 "Try a bigger outline, more time, or move parts apart in KiCad.")}[verdict]
    if verdict == "INCOMPLETE" and rep.get("stopped"):  # (nobody knows yet whether more time would route them)
        least = "At least " if (rep.get("kicad_cli") or {}).get("unconnected_capped") else ""
        say = ("bad", f"{least}{unrouted} connection(s) are still open. The tracks that were finished are on the board.")
    if not lab.get("rules_ok", True):
        say = ("bad", (rep.get("result") or {}).get("message") or "Rules of your rules file are not met (see the report).")
    if lab.get("drc_error"):
        say = ("warn", (rep.get("result") or {}).get("message") or "KiCad's design rule check did not finish: open the "
               "board in KiCad and run it before you order.")
    if not lab["fab_ok"]:
        say = ("bad", (rep.get("result") or {}).get("message") or "NOT READY TO ORDER: below the fab's minimums (see the report).")
    shown, hidden = listing(rep.get("open_connections") or best.get("open_connections"))
    return {"verdict": verdict, "open_connections": shown, "open_hidden": hidden, "routed": verdict != "INCOMPLETE", "fab_ok": bool(lab["fab_ok"]), "rules_ok": lab.get("rules_ok", True), "tone": say[0], "headline": say[1], "unrouted": unrouted, "drv": rep.get("drv"),
            "vias": rep.get("vias") if rep.get("vias") is not None else _count_vias(board),
            "size_mm": best.get("outline_mm"), "seconds": round(seconds, 1), "board": str(board) if board else None,
            "board_win": win_path(board) if board else None, "report": str(rp), "stopped": bad["stopped"]}


def _count_vias(board: Path | None) -> int | None:
    try:
        return len(re.findall(r"^\s*\(via\b", board.read_text(encoding="utf-8", errors="replace"), re.M)) if board else None
    except OSError:
        return None


def _render(gen: int, board: str, png: Path) -> None:
    """kicad-cli pcb render (3D view, top) to a PNG. A Windows kicad-cli.exe cannot write to \\\\wsl.localhost, so it
    writes into the Windows temp dir and we copy back."""
    try:
        from ..verify.drc_kicad import find_kicad_cli
        cli = find_kicad_cli()
        if not cli:
            return
        exe = cli.lower().endswith(".exe") and is_wsl()  # native Windows: plain paths, the normal temp dir
        tmp = next((u / "AppData/Local/Temp" for u in windows_users() if (u / "AppData/Local/Temp").is_dir()), None) if exe else None
        work = Path(tempfile.mkdtemp(prefix="copperway-", dir=tmp))
        try:
            shutil.copy(board, work / "b.kicad_pcb")
            a = (lambda p: win_path(p) or str(p)) if exe else str
            subprocess.run([cli, "pcb", "render", "-o", a(work / "o.png"), "--width", "1600", "--height", "1000",
                            "--quality", "basic", "--background", "opaque", a(work / "b.kicad_pcb")],
                           capture_output=True, timeout=180)
            if (work / "o.png").is_file():
                shutil.copy(work / "o.png", png)
                with LOCK:
                    if JOB["gen"] == gen:
                        JOB["image"] = str(png)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    except Exception:  # noqa: BLE001 - a missing preview must never break the result
        pass


def stop_job(now: bool = False) -> dict:
    """The first stop asks the run to end its search and to keep what it has. The second one, or `now`, ends it at once."""
    with LOCK:
        p = JOB["proc"]
        if JOB["state"] != "running" or not p:
            return {"ok": True}
        if not JOB["stopping"] and not now:
            try:
                Path(JOB["stop_file"]).touch()
                JOB["stopping"] = True
                return {"ok": True}
            except OSError:  # no way to ask: end it
                pass
        JOB.update(stopping=True, killed=True)
    terminate_job(p)
    return {"ok": True}


def status() -> dict:
    with LOCK:
        j = dict(JOB)
        log = j["log"][-200:]
    end = j["ended"] if j["state"] != "running" else time.time()
    out = j["out"]
    return {"state": j["state"], "phase": j["phase"] if j["state"] == "running" else "",
            "stopping": j["state"] == "running" and j["stopping"],
            "progress": j["progress"] if j["state"] == "running" else None,
            "elapsed_s": round(end - j["started"], 1) if j["started"] else 0.0, "log": log, "warnings": j["warnings"],
            "project": j["project"], "out": out, "out_win": win_path(out) if out else None, "result": j["result"],
            "image": "/api/image" if j["image"] else None}


def open_what(what: str) -> dict:
    with LOCK:
        target = JOB["out"] if what == "folder" else (JOB["result"] or {}).get("board") if what == "board" else None
    if not target or not Path(target).exists():
        return {"ok": False}
    return {"ok": open_path(target, win_path(target))}


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj).encode(), code=code)

    def _host_ok(self) -> bool:
        """Only a page loaded from localhost may talk to us (DNS rebinding would otherwise let any web page in)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def _guard(self, path: str) -> bool:
        if not self._host_ok() or (path != "/api/image" and path.startswith("/api") and not secrets.compare_digest(
                self.headers.get("X-Token") or "", TOKEN)):
            self._json({"error": "forbidden"}, 403)
            return False
        return True

    def do_GET(self):
        u = urlparse(self.path)
        if not self._guard(u.path):
            return
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            self._send(PAGE.replace("__TOKEN__", TOKEN).encode(), "text/html; charset=utf-8")
        elif u.path == "/api/doctor":
            self._json(doctor())
        elif u.path == "/api/ls":
            body, code = listing(q.get("path", ""))
            self._json(body, code)
        elif u.path == "/api/status":
            self._json(status())
        elif u.path == "/api/image":
            with LOCK:
                img = JOB["image"]
            try:
                self._send(Path(img).read_bytes(), "image/png") if img else self._json({"error": "no image yet"}, 404)
            except OSError:
                self._json({"error": "no image yet"}, 404)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        if not self._guard(p):
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(min(n, 65536)) or b"{}")
            if not isinstance(d, dict):
                raise ValueError("not an object")
        except ValueError:
            return self._json({"ok": False, "error": "Bad request."}, 400)
        if p == "/api/run":
            r = start_job(d)
            self._json(r, 200 if r["ok"] else 400)
        elif p == "/api/stop":
            self._json(stop_job())
        elif p == "/api/open":
            self._json(open_what(str(d.get("what"))))
        elif p == "/api/pick":
            self._json(pick(str(d.get("kind")), str(d.get("start") or "")))
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *a):  # quiet
        pass


def doctor() -> dict:
    from .doctor import run
    rows = [{"name": r["name"], "status": r["level"], "detail": r["what"], "fix": r["fix"]} for r in run()]
    return {"rows": rows, "ready": not any(r["status"] == "fail" for r in rows)}


def open_browser(url: str) -> None:
    """WSL: the Windows browser (wslview, explorer.exe, cmd.exe); native: xdg-open, gio open, sensible-browser; then webbrowser."""
    if not open_url(url):
        webbrowser.open(url)


def make_server(port: int) -> ThreadingHTTPServer:
    for p in range(port, port + 20) if port else [0]:
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), Handler)
        except OSError:
            continue
    raise OSError(f"ports {port} to {port + 19} are all busy: close the other copperway window or use --port")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m copperway.ui")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="do not open the page automatically")
    ap.add_argument("--open-browser", action=argparse.BooleanOptionalAction, default=True, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        srv = make_server(a.port)
    except OSError as e:
        print(f"copperway UI: {e}", file=sys.stderr)
        return 1
    url = f"http://localhost:{srv.server_port}/"
    print(f"copperway UI: {url}  (Ctrl+C to stop)", flush=True)
    if a.open_browser and not a.no_browser:
        open_browser(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        stop_job(now=True)  # nobody is left to read the output of the run
    return 0


if __name__ == "__main__":
    sys.exit(main())
