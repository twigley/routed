"""The user stops a run: Ctrl+C, or Stop in the web page. The run then ends early and keeps what it has.

The first stop is a request. The router ends its search as at the end of the time budget, and the run writes and checks
the board as always. Where there is nothing to keep yet (`interruptible`: reading, placement), the request raises
Stopped there. A second Ctrl+C raises KeyboardInterrupt at once.

Signals between processes differ on Windows and Linux. So the web page makes a file instead, named in COPPERWAY_STOP_FILE.
A thread of the run looks for it. The page ends the process itself for a second stop.
"""
from __future__ import annotations

import _thread
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from contextlib import contextmanager

from . import progress

ENV = "COPPERWAY_STOP_FILE"
GRACE_S = 30.0  # after a stop, the router has this long to settle the connections that still compete, and to tidy up
TICK_S = 0.2  # how often a run looks for the file, and how soon it leaves a call of kicad-cli
EXIT = 130  # the exit code of a run that was stopped and has no result (what a shell gives for Ctrl+C)


class Stopped(KeyboardInterrupt):
    """The user stopped the run before it had a result. Not an Exception: no handler for errors may swallow it."""


class _State:
    on = False  # a command listens for a stop
    at: float | None = None  # when the first stop came (a monotonic time)
    stage, after_s = "", 0.0
    abort = 0  # > 0: inside `interruptible`
    from_file = False  # the signal comes from our own thread
    hurry = None  # called once, when the stop comes


_S = _State()


def requested() -> bool:
    return _S.at is not None


def info() -> dict | None:
    """What the report says about the stop: the stage and the time since the start of the command. None: no stop."""
    return {"stage": _S.stage, "after_s": round(_S.after_s, 1)} if requested() else None


def said(stopped: dict) -> str:
    title = progress.TITLES.get(stopped.get("stage") or "")
    return f"You stopped the run while it was {title[0].lower()}{title[1:]}." if title else "You stopped the run."


def request() -> None:
    """The first stop. A later one changes nothing here."""
    if requested():
        return
    p = progress.current()
    _S.stage, _S.after_s = (p.now, time.monotonic() - p.start) if p else ("", 0.0)
    _S.at = time.monotonic()
    if _S.hurry:
        _S.hurry()


@contextmanager
def interruptible():
    """There is nothing to keep yet: a stop in this block, or before it, raises Stopped."""
    if requested():
        raise Stopped
    _S.abort += 1
    try:
        yield
        if requested():
            raise Stopped
    finally:
        _S.abort -= 1


@contextmanager
def on_request(call):
    """Call `call` when a stop comes during this block, or now if it came before."""
    _S.hurry = call
    try:
        if requested():
            call()
        yield
    finally:
        _S.hurry = None


def _signal(*_) -> None:
    """Runs in the main thread. No output here: the signal can come in the middle of a print."""
    if _S.from_file:
        _S.from_file = False
    elif requested():
        raise KeyboardInterrupt
    request()
    if _S.abort:
        raise Stopped


def _watch(end: threading.Event, path: str | None, main: bool) -> None:
    told = False
    while True:
        if path and os.path.exists(path):
            path = None
            if not requested():
                _S.from_file = main
                request()
                if main:
                    _thread.interrupt_main()  # leave placement or a call of kicad-cli, if there is nothing to keep
        if requested() and not told and not _S.abort:
            told = True
            p = progress.current()
            if p:
                p.say("Stopping. If there are finished tracks, Copperway keeps them, then writes and checks the board"
                      + (". Press Ctrl+C again to end at once" if not os.environ.get(ENV) else ""))
        if end.wait(TICK_S):
            return


@contextmanager
def _listen():
    main = threading.current_thread() is threading.main_thread()
    _S.__dict__.clear()  # (an earlier command in this process)
    old = signal.signal(signal.SIGINT, _signal) if main else None
    end = threading.Event()
    watch = threading.Thread(target=_watch, args=(end, os.environ.get(ENV), main), daemon=True)
    _S.on = True
    watch.start()
    try:
        yield
    finally:
        end.set()
        watch.join()
        if main:
            signal.signal(signal.SIGINT, old if old is not None else signal.default_int_handler)
        _S.__dict__.clear()


def guard(command) -> int:
    """Run command() -> exit code, and listen for a stop. A command inside another one leaves this to the outer one."""
    if _S.on:
        return command()
    try:
        with _listen():
            try:
                return command()
            except Stopped:
                print(f"copperway: {said(info())} There is no routed board yet, so there is no result. "
                      "Your own files are not changed.", file=sys.stderr)
            except KeyboardInterrupt:
                print("copperway: ended at once, without the last steps of the run. Your own files are not changed.", file=sys.stderr)
    except KeyboardInterrupt:  # (one more Ctrl+C, during the lines above)
        pass
    return EXIT


def run_child(cmd: list[str], *, timeout: float | None = None, **kw) -> subprocess.CompletedProcess:
    """subprocess.run with captured output, for kicad-cli. In a command that listens, a stop can leave the call: plain
    subprocess.run blocks the signal on Windows until the child ends. And Ctrl+C in a console goes to every process
    there, so the child must ignore it: the final check has to finish."""
    if not _S.on:
        return subprocess.run(cmd, timeout=timeout, capture_output=True, **kw)
    start = cmd
    if sys.platform == "win32":
        kw["creationflags"] = kw.get("creationflags", 0) | subprocess.CREATE_NEW_PROCESS_GROUP
    elif shutil.which(cmd[0]):  # (it stays in our process group, so that the web page can end both)
        start = ["/bin/sh", "-c", 'trap "" INT; exec "$@"', "sh", *cmd]
    end = None if timeout is None else time.monotonic() + timeout
    with subprocess.Popen(start, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw) as p:
        try:
            while True:
                try:
                    out, err = p.communicate(timeout=TICK_S)
                    return subprocess.CompletedProcess(cmd, p.returncode, out, err)
                except subprocess.TimeoutExpired:
                    if end is not None and time.monotonic() >= end:
                        raise subprocess.TimeoutExpired(cmd, timeout) from None
        except BaseException:
            p.kill()
            raise
