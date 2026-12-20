"""What a run is doing, in plain words: lines for a person, and events for the web page.

`with run(budget_s)` sets the progress of the whole command. The placer and the router report to current(). Each text
line goes to stdout (`auto --json` sends that to stderr). With PCBROUTE_PROGRESS=json, each update is also one line
PREFIX + JSON, so a program does not have to read the text. Reports use numbers that the router already has: they
never read the GPU.
"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager

ENV = "PCBROUTE_PROGRESS"
PREFIX = "@pcbroute-progress "
TITLES = {"reading": "Reading the board", "placing": "Placing the parts", "routing": "Routing",
          "resolving": "Resolving conflicts", "finishing": "Finishing", "checking": "Checking"}
NEXT = {"reading": "find a path for each connection", "placing": "route the tracks",
        "routing": "move the tracks that compete for the same space",
        "resolving": "straighten the tracks and remove vias that are not needed",
        "finishing": "check the board", "checking": "the result"}
EVENT_S, TEXT_S, SAME_S = 0.5, 5.0, 30.0  # at most one event / text line / repeated text line in this time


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
        self._said = ""

    def stage(self, stage: str, message: str, counts: tuple | None = None, next: str | None = None) -> None:
        """A new step: always shown."""
        self.now, self.next = stage, NEXT[stage] if next is None else next
        if stage == "checking" and self.attempt < self.attempts:
            self.next = "the result, or another placement if this one is not clean"
        self._show(message, counts, f"{message}. Next: {self.next}.")

    def counts(self, stage: str, get) -> None:
        """(settled, total, competing, no_path), or a function that returns them, which is called only if it is time
        for an update. The first update of a stage is always shown."""
        t = time.monotonic()
        if stage == self.now and t - self._event_at < EVENT_S:
            return
        c = get() if callable(get) else get
        text = counts_text(*c)
        if stage != self.now:
            return self.stage(stage, text, c)
        due = t - self._text_at >= (TEXT_S if text != self._said else SAME_S)
        self._show(text, c, f"{text}." if due else None)

    def _show(self, message: str, counts: tuple | None, line: str | None) -> None:
        t = self._event_at = time.monotonic()
        took = t - self.start
        if line:
            self._text_at, self._said = t, message
            limit = f"of {clock(self.budget_s)}" if took <= self.budget_s else f"past the {clock(self.budget_s)} limit"
            print(f"[{clock(took)} {limit}] {TITLES[self.now]}: {line}", flush=True)
        if os.environ.get(ENV) == "json":
            settled, total, competing, no_path = counts or (None,) * 4
            print(PREFIX + json.dumps({
                "stage": self.now, "title": TITLES[self.now], "message": message, "next": self.next, "settled": settled,
                "total": total, "competing": competing, "no_path": no_path, "elapsed_s": round(took, 1),
                "budget_s": self.budget_s, "attempt": self.attempt, "attempts": self.attempts}), flush=True)


_current: Progress | None = None


def current() -> Progress | None:
    return _current


@contextmanager
def run(budget_s: float):
    """The progress of one command. Inside another run, that one goes on (its budget is the one the user gave)."""
    global _current
    before = _current
    _current = before or Progress(budget_s)
    try:
        yield _current
    finally:
        _current = before


def parse(line: str) -> dict | None:
    """The event in a line of output, or None for any other text."""
    if not line.startswith(PREFIX):
        return None
    try:
        event = json.loads(line[len(PREFIX):])
    except ValueError:
        return None
    return event if isinstance(event, dict) and event.get("stage") in TITLES else None
