"""Run the router on one board in its own process, for the smoke and benchmark scripts. Standard library only.

The result is report.json, never the printed text: the router prints a sentence after its JSON line. Exit code 0 and
exit code 2 both mean that the route is complete and has a report. 2 means that the board is not ready to order (open
connections or rule errors). A wrong command-line option also exits with 2, but then there is no report.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAIL = 1500  # characters of each output in an error


@dataclass
class RouteRun:
    report: dict | None  # None: the run failed, see error
    error: str | None
    code: int | None     # None: stopped at the time limit
    wall_s: float
    stdout: str
    stderr: str

    @property
    def ready(self) -> str:
        """The router's own verdict in words. A complete route is not always ready to order."""
        r = (self.report or {}).get("result")
        if not isinstance(r, dict):
            return "no verdict in the report"
        return f"{'ready' if r.get('ok') else 'NOT ready'} to order (exit code {self.code}): {r.get('message', '')}"


def time_limit(budget: float) -> float:
    """Seconds for a whole run: --budget limits only the search, then come the writing and the checks."""
    return 2 * budget + 300


def read_report(path: Path) -> dict:
    """The report of a complete route. Raises ValueError with the reason when it is missing or malformed."""
    try:
        r = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"no report ({type(e).__name__})") from e
    except ValueError as e:
        raise ValueError(f"malformed report ({e})") from e
    if not isinstance(r, dict):
        raise ValueError(f"malformed report (a {type(r).__name__}, not an object)")
    return r


def _text(x) -> str:  # (TimeoutExpired can hold bytes, also in text mode)
    return x.decode("utf-8", "replace") if isinstance(x, bytes) else x or ""


def run_route(board, out, options=(), *, budget: float, timeout: float | None = None, env=None, python=()) -> RouteRun:
    """Route `board` into the new folder `out`. options: more router options; python: options of Python itself."""
    out = Path(out)
    if out.exists() and any(out.iterdir()):  # an old report must never pass for a new one
        raise ValueError(f"{out} is not empty")
    limit = timeout or time_limit(budget)
    cmd = [sys.executable, *python, "-m", "copperway.router.route", str(board), str(out), "--budget", str(budget), *map(str, options)]
    t = time.monotonic()
    code, rep, why = None, None, None
    try:
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=limit)
        code, so, se = p.returncode, _text(p.stdout), _text(p.stderr)
    except subprocess.TimeoutExpired as e:
        so, se, why = _text(e.stdout), _text(e.stderr), f"stopped at the time limit of {limit:.0f} s"
    wall = time.monotonic() - t
    if code in (0, 2):
        try:
            rep = read_report(out / "report.json")
        except ValueError as e:
            why = str(e)
    elif code is not None:
        why = f"the router was killed by signal {-code}" if code < 0 else "the router failed"
    err = None if rep is not None else (f"{why}; exit code: {'none' if code is None else code}; report: {out / 'report.json'}\n"
                                        f"stderr: {se[-TAIL:].strip() or '(empty)'}\nstdout: {so[-TAIL:].strip() or '(empty)'}")
    return RouteRun(rep, err, code, wall, so, se)
