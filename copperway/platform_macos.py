"""macOS specifics (Apple Silicon first, Intel Macs best effort). Imported by platform_env, which dispatches here.

COPPERWAY_FAKE_MACOS=1 pretends to be macOS (tests on Linux). The GPU backend (Apple MPS) is NOT handled here:
copperway/device.py already prefers mps when torch reports it; until that is verified on a Mac, use --device cpu.
"""
from __future__ import annotations

import glob
import os
import platform
import shlex
import sys
from pathlib import Path

APP = "/Applications/KiCad/KiCad.app"          # the official dmg and the Homebrew cask both install here
COMMAND_NAME = "copperway.command"
GPU_NOTE = "routing runs on the CPU by default; the Apple GPU (--device mps) works but was no faster on a small board (docs/platforms/APPLE_MPS.md)"
KICAD_HINT = ("Install KiCad 10: `brew install --cask kicad`, or the dmg from https://www.kicad.org/download/macos/ "
              f"(then kicad-cli is at {APP}/Contents/MacOS/kicad-cli), or set COPPERWAY_KICAD_CLI to its path.")


def is_macos() -> bool:
    return os.environ.get("COPPERWAY_FAKE_MACOS") == "1" or sys.platform == "darwin"


def mac_version() -> str:
    return platform.mac_ver()[0] or "unknown"


def arch() -> str:
    return platform.machine() or "unknown"  # arm64 (Apple Silicon) or x86_64 (Intel, or a Rosetta terminal)


def kicad_cli_candidates() -> list[str]:
    """Where the bundle (and ~/Applications copies) keep kicad-cli; existence is checked."""
    c = [f"{APP}/Contents/MacOS/kicad-cli", str(Path.home() / "Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"),
         "/opt/homebrew/bin/kicad-cli", "/usr/local/bin/kicad-cli"]  # the cask links kicad-cli into Homebrew's bin
    return [p for p in c if Path(p).exists()]


def share_dirs() -> list[str]:
    return [f"{APP}/Contents/SharedSupport"]  # holds footprints/, template/ (template/ verified, footprints/ by layout)


def demo_dirs() -> list[str]:
    return ["/Library/Application Support/kicad/demos", f"{APP}/Contents/SharedSupport/demos"]  # the cask puts demos first


def user_config_dirs() -> list[str]:
    return [str(Path.home() / "Library/Preferences/kicad/10.0")]


def third_party_dirs() -> list[str]:
    return [str(Path.home() / "Documents/KiCad/10.0/3rdparty")]


def command_text(repo: str, python: str) -> str:
    """The double-clickable .command file (Terminal runs it). Pure: no I/O."""
    for v in (repo, python):
        if not v or "\n" in v or "\r" in v:
            raise ValueError(f"cannot put {v!r} in a launcher (empty, or has a newline)")
    return (f"#!/bin/bash\necho 'Copperway is starting, your browser will open; close this window to stop.'\n"
            f"cd {shlex.quote(repo)} && exec {shlex.quote(python)} -m copperway.cli ui\n")


def command_file(dest: str | None) -> Path:
    return (Path(dest) if dest else Path.home() / "Desktop") / COMMAND_NAME


def write_command(dest: str | None, repo: str, python: str) -> Path:
    p = command_file(dest)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(command_text(repo, python), encoding="utf-8")
    p.chmod(0o755)  # created locally: no quarantine flag, so Gatekeeper does not block it
    return p

