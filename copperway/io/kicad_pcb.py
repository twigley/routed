"""Board file I/O via askiff (lossless, KiCad 8-10), plus format-version helpers."""
from __future__ import annotations

import re
from pathlib import Path

# KiCad board format versions (the `(version N)` token).
KICAD9_VERSION = 20241229
_VERSION_RE = re.compile(rb"\(version\s+(\d+)\)")
_GENVER_RE = re.compile(rb'\(generator_version\s+"([^"]+)"\)')


def format_version(path: Path) -> tuple[int | None, str | None]:
    head = Path(path).read_bytes()[:400]
    v = _VERSION_RE.search(head)
    g = _GENVER_RE.search(head)
    return (int(v.group(1)) if v else None, g.group(1).decode() if g else None)


def load(path: Path):
    import logging
    import askiff
    root = logging.getLogger()  # askiff logs to the root logger ("Unknown option: none" on legacy tokens)
    old, root.level = root.level, logging.ERROR
    try:
        return askiff.Board.from_file(Path(path))
    finally:
        root.level = old


def save(board, path: Path) -> None:
    board.to_file(Path(path))


def normalize_eol(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


def roundtrip_check(path: Path, tmp_dir: Path) -> dict:
    """Load + save with askiff; compare bytes (line endings normalized: askiff writes LF)."""
    path = Path(path)
    out = Path(tmp_dir) / path.name
    save(load(path), out)
    a, b = normalize_eol(path.read_bytes()), normalize_eol(out.read_bytes())
    import difflib
    al = a.decode("utf-8", "replace").splitlines()
    bl = b.decode("utf-8", "replace").splitlines()
    changed = sum(1 for l in difflib.unified_diff(al, bl, n=0, lineterm="")
                  if l[:1] in "+-" and not l.startswith(("+++", "---")))
    return {"file": path.name, "version": format_version(path)[0], "identical": a == b, "changed_lines": changed}
