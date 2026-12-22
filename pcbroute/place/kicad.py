"""Calls of kicad-cli from the placer: a time limit, one more try, and a clear message."""
from __future__ import annotations

import subprocess


def run_cli(cmd: list[str], what: str, limit: float, undo=None) -> subprocess.CompletedProcess:
    """Run kicad-cli. It normally ends in seconds, but it can hang, or its start can fail (seen from WSL). So a call
    that exceeds `limit` seconds or gives an error runs one more time. The caller reads the exit code of the last
    try. A second hang is a RuntimeError. `undo` repairs what a stopped call can leave: it runs before the second try
    and after a second hang."""
    for again in (False, True):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=limit)
        except subprocess.TimeoutExpired:
            result = None
        if result is not None and not result.returncode:
            return result
        if undo and (result is None or not again):
            undo()
    if result is None:
        raise RuntimeError(f"kicad-cli did not finish the {what} in {limit:g} s. It had two tries. Stop other "
                           "kicad-cli processes, then try again.")
    return result


def message(result: subprocess.CompletedProcess) -> str:
    """What kicad-cli said about an error."""
    return (result.stderr or "").strip() or (result.stdout or "").strip() or "no message"
