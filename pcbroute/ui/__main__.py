"""`python -m pcbroute.ui [--port 8765]`: a local page to pick a board, press Route, watch the log, get the result.

Binds to 127.0.0.1 only. One job at a time. It just runs `python -m pcbroute.cli auto ...` as a subprocess.
shortcut: stdlib http.server + polling, no auth/CSRF beyond localhost + a per-start token, no image preview;
upgrade to FastAPI/SSE only if the page grows past this.
"""
from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import check_input, to_wsl_path
from .page import PAGE

TOKEN = secrets.token_urlsafe(16)  # a web page you visit cannot start jobs on your machine without it
JOB: dict = {"proc": None, "log": [], "out": None, "started": 0.0, "summary": ""}
LOCK = threading.Lock()


def start_job(board: str, router: str, budget: str, agent: bool) -> str | None:
    """Start `pcbroute auto`; returns a plain-words error, or None."""
    b = to_wsl_path(board)
    if err := check_input(b):
        return err
    with LOCK:
        if JOB["proc"] and JOB["proc"].poll() is None:
            return "A run is already going. Wait for it to finish."
        out = Path(b).parent / "pcbroute-out" / Path(b).stem
        cmd = [sys.executable, "-W", "ignore", "-u", "-m", "pcbroute.cli", "auto", b, "-o", str(out),
               "--budget", budget, "--router", router] + ([] if agent else ["--no-agent"])
        JOB.update(proc=subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True),
                   log=[" ".join(cmd)], out=out, started=time.time(), summary="")
        threading.Thread(target=_pump, args=(JOB["proc"],), daemon=True).start()
    return None


def _pump(proc) -> None:
    for line in proc.stdout:
        JOB["log"].append(line.rstrip())
    proc.wait()
    JOB["log"].append(f"-- finished (exit code {proc.returncode}); 0 = clean, 2 = routed but not clean, 1 = could not start")
    rep = Path(JOB["out"]) / "report.json"
    if rep.exists():
        r = subprocess.run([sys.executable, "-W", "ignore", "-m", "pcbroute.cli", "report", str(JOB["out"])],
                           capture_output=True, text=True)
        JOB["summary"] = r.stdout
    else:
        JOB["summary"] = "No report was written: see the log above for why."


def status() -> dict:
    p = JOB["proc"]
    best = sorted(Path(JOB["out"]).glob("**/best/*.kicad_pcb")) if JOB["out"] and p and p.poll() is not None else []
    return {"running": bool(p and p.poll() is None), "elapsed": round(time.time() - JOB["started"]) if p else 0,
            "log": JOB["log"][-400:], "summary": JOB["summary"], "results": [str(f) for f in best]}


def listing(d: str) -> dict:
    p = Path(to_wsl_path(d or "~"))
    if not p.is_dir():
        return {"dir": str(p), "error": "not a folder", "items": []}
    items = [{"name": c.name, "dir": c.is_dir()} for c in sorted(p.iterdir())
             if not c.name.startswith(".") and (c.is_dir() or c.suffix in (".kicad_pcb", ".kicad_sch"))]
    return {"dir": str(p), "parent": str(p.parent), "items": items[:300]}


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype="application/json", code=200, name=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj).encode(), code=code)

    def _host_ok(self) -> bool:
        """Only a page loaded from localhost may talk to us: a web page you visit could otherwise reach the server
        through DNS rebinding and read folder listings."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def do_GET(self):
        if not self._host_ok():
            return self._json({"error": "forbidden"}, 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            self._send(PAGE.replace("__TOKEN__", TOKEN).encode(), "text/html; charset=utf-8")
        elif u.path == "/doctor":
            from .doctor import run
            self._json(run())
        elif u.path == "/status":
            self._json(status())
        elif u.path == "/ls":
            self._json(listing(q.get("dir", "")))
        elif u.path == "/download":
            f = Path(q.get("file", "")).resolve()
            ok = JOB["out"] and Path(JOB["out"]).resolve() in f.parents and f.suffix in (".kicad_pcb", ".json", ".kicad_pro")
            self._send(f.read_bytes(), "application/octet-stream", name=f.name) if ok and f.is_file() else self._json({"error": "no"}, 404)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._host_ok() or urlparse(self.path).path != "/run" or self.headers.get("X-Token") != TOKEN:
            return self._json({"error": "forbidden"}, 403)
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            err = start_job(str(d["board"]), "portfolio" if d.get("router") == "portfolio" else "gpu",
                            str(d.get("budget") or "10m"), bool(d.get("agent")))
        except (KeyError, ValueError) as e:
            err = f"bad request: {e}"
        self._json({"error": err} if err else {"started": True}, 400 if err else 200)

    def log_message(self, *a):  # quiet
        pass


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m pcbroute.ui")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"pcbroute UI: open http://localhost:{a.port} in your Windows browser (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
