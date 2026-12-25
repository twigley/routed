"""What a run is doing, in plain words: lines for a person, and events for the web page.

`with run(budget_s)` sets the progress of the whole command. The placer and the router report to current(). Each text
line goes to stdout (`auto --json` sends that to stderr). With COPPERWAY_PROGRESS=json, each update is also one line
PREFIX + JSON, so a program does not have to read the text. Reports use numbers that the router already has: they
never read the GPU.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from contextlib import contextmanager

ENV = "COPPERWAY_PROGRESS"
PREFIX = "@copperway-progress "
TITLES = {"reading": "Reading the board", "placing": "Placing the parts", "routing": "Routing",
          "resolving": "Resolving conflicts", "finishing": "Finishing", "checking": "Checking"}
NEXT = {"reading": "find a path for each connection", "placing": "route the tracks",
        "routing": "move the tracks that compete for the same space",
        "resolving": "straighten the tracks and remove vias that are not needed",
        "finishing": "check the board", "checking": "the result"}
EVENT_S = 0.5  # at most one event in this time
TTY_S, PIPE_S = (5.0, 10.0), (15.0, 30.0)  # a new text line / a "still working" line, at most once in this time

_LOCK = threading.RLock()  # the heartbeat runs in its own thread
if hasattr(os, "register_at_fork"):  # workers that fork on Linux: never in the middle of a write
    os.register_at_fork(before=_LOCK.acquire, after_in_parent=_LOCK.release, after_in_child=_LOCK.release)


def _pace() -> tuple[float, float]:
    """A log file or a pipe gets fewer lines than a terminal."""
    try:
        return TTY_S if sys.stdout.isatty() else PIPE_S
    except (AttributeError, ValueError):  # no console, or a closed stream
        return PIPE_S


def clock(seconds: float) -> str:
    m, s = divmod(int(max(0, seconds)), 60)
    return f"{m // 60}:{m % 60:02}:{s:02}" if m >= 60 else f"{m}:{s:02}"


def counts_text(settled: int, total: int, competing: int, no_path: int) -> str:
    """A connection that shares space with another net is not settled."""
    if settled == total:
        return f"all {total} connections settled"
    return (f"{settled} of {total} connections settled" + (f", {competing} still competing for space" if competing else "")
            + (f", {no_path} without a path" if no_path else ""))


class Progress:
    def __init__(self, budget_s: float):
        self.start, self.budget_s = time.monotonic(), budget_s
        self.attempt, self.attempts = 1, 1  # placement attempts of a schematic run
        self.now, self.next = "", ""
        self._event_at = self._text_at = float("-inf")
        self._message, self._counts, self._tried = "", None, None
        self._lock = _LOCK

    def stage(self, stage: str, message: str, counts: tuple | None = None, next: str | None = None) -> None:
        """A new step: always shown."""
        with self._lock:
            self._stage(stage, message, counts, next)

    def _stage(self, stage, message, counts, next) -> None:
        self.now, self.next = stage, NEXT[stage] if next is None else next
        if stage == "checking" and self.attempt < self.attempts:
            self.next = "the result, or another placement if this one is not clean"
        self._message, self._counts, self._tried = message, counts, None
        self._show(f"{message}. Next: {self.next}.")

    def counts(self, stage: str, get) -> None:
        """(settled, total, competing, no_path), or a function that returns them, which is called only if it is time
        for an update. The first update of a stage is always shown."""
        with self._lock:
            if stage == self.now and time.monotonic() - self._event_at < EVENT_S:
                return
            c = get() if callable(get) else get
            if stage != self.now:
                return self._stage(stage, counts_text(*c), c, None)
            self._update(counts_text(*c), c)

    def tried(self, n: int, total: int) -> None:
        """The first pass: how many connections had their turn. A tried connection is not a settled one."""
        with self._lock:
            self._tried = n
            self._update(f"first pass, {n} of {total} connections tried", None)

    def _update(self, message: str, counts: tuple | None) -> None:
        changed = message != self._message
        self._message, self._counts = message, counts
        t = time.monotonic()
        if changed and t - self._text_at >= _pace()[0]:
            self._show(f"{message}.")
        elif t - self._event_at >= EVENT_S:
            self._show(None)

    def say(self, text: str) -> None:
        """One line about the run itself, at the current stage."""
        with self._lock:
            if self.now:
                self._show(f"{text}.")

    def beat(self) -> None:
        """Say that the run is alive after a silence. Only the time is new: the state is the last one known."""
        with self._lock:
            if self.now and time.monotonic() - self._text_at >= _pace()[1]:
                self._show(f"{self._message}. Still working.")

    def _show(self, line: str | None) -> None:
        t = self._event_at = time.monotonic()
        took = t - self.start
        if line:
            self._text_at = t
            limit = f"of {clock(self.budget_s)}" if took <= self.budget_s else f"past the {clock(self.budget_s)} limit"
            _write(f"[{clock(took)} {limit}] {TITLES[self.now]}: {line}")
        if os.environ.get(ENV) == "json":
            settled, total, competing, no_path = self._counts or (None,) * 4
            _write(PREFIX + json.dumps({
                "stage": self.now, "title": TITLES[self.now], "message": self._message, "next": self.next, "settled": settled,
                "total": total, "competing": competing, "no_path": no_path, "tried": self._tried, "elapsed_s": round(took, 1),
                "budget_s": self.budget_s, "attempt": self.attempt, "attempts": self.attempts}))


def _write(line: str) -> None:
    sys.stdout.write(line + "\n")  # one write: print() sends the line end apart, where another thread can come between
    sys.stdout.flush()


def _heart(progress: Progress, stop: threading.Event) -> None:
    while not stop.wait(1.0):
        try:
            progress.beat()
        except (OSError, ValueError):  # the reader of our output is gone: the run itself finds out
            return


_current: Progress | None = None


def current() -> Progress | None:
    return _current


@contextmanager
def run(budget_s: float):
    """The progress of one command. Inside another run, that one goes on (its budget is the one the user gave)."""
    global _current
    if _current:
        yield _current
        return
    _current, stop = Progress(budget_s), threading.Event()
    heart = threading.Thread(target=_heart, args=(_current, stop), daemon=True)
    heart.start()
    try:
        yield _current
    finally:
        _current = None
        stop.set()
        heart.join()  # no progress line after this


def parse(line: str) -> dict | None:
    """The event in a line of output, or None for any other text."""
    if not line.startswith(PREFIX):
        return None
    try:
        event = json.loads(line[len(PREFIX):])
    except ValueError:
        return None
    return event if isinstance(event, dict) and event.get("stage") in TITLES else None
