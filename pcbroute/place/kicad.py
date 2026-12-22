"""Calls of kicad-cli from the placer: a time limit, one more try, and a clear message."""
from __future__ import annotations

import subprocess
import time

from ..verify.drc_kicad import quiet_off


LEAST_S = 20.0  # a KiCad call gets this much, also when the time budget is almost used up


def run_cli(cmd: list[str], what: str, limit: float, undo=None,
            stop: float | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run kicad-cli. It normally ends in seconds, but it can hang, or its start can fail (seen from WSL). So a call
    that exceeds `limit` seconds or gives an error runs one more time. The caller reads the exit code of the last
    try. A second hang is a RuntimeError. `undo` repairs what a stopped call can leave: it runs before the second try
    and after a second hang. `stop` (a monotonic time) is the end of the user's time budget: a call then gets the time
    that is left, but at least LEAST_S, and no second try starts after it.
    env: the environment of the first try only (drc_kicad.quiet_env). The second try has the user's own settings."""
    for again in (False, True):
        if stop is not None:
            limit = min(limit, max(LEAST_S, round(stop - time.monotonic())))
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=limit, env=None if again else env)
        except subprocess.TimeoutExpired:
            result = None
        if result is not None and not result.returncode:
            if again and env is not None:
                quiet_off()
            return result
        if undo and (result is None or not again):
            undo()
        if stop is not None and time.monotonic() >= stop:
            break
    if result is None:
        raise RuntimeError(f"kicad-cli did not finish the {what} in {limit:g} s"
                           + (". It had two tries" if again else ", and the time budget is used up")
                           + ". Stop other kicad-cli processes, then try again.")
    return result


def message(result: subprocess.CompletedProcess) -> str:
    """What kicad-cli said about an error."""
    return (result.stderr or "").strip() or (result.stdout or "").strip() or "no message"
