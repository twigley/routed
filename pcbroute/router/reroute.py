"""Route a board again with guides (`pcbroute revise`): take the unlocked copper of the guided nets out of the last
result. The rest of the copper stays (--keep-tracks all).

Nothing here needs the KiCad engine.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from ..io import sexpr
from ..io.outputs import COMPANIONS
from . import board as bmod


def strip_nets(src: Path, dst: Path, nets) -> int:
    """Copy the board (and its project files) without the unlocked tracks, arcs and vias of `nets`. Returns how many
    items it removed. Locked copper always stays."""
    nets = set(nets)
    text = Path(src).read_text(encoding="utf-8")
    root = sexpr.parse(text)
    codes = {c[1]: sexpr.unquote(c[2]) for c in root.children("net") if len(c) > 2}
    grouped = bmod.locked_group_members(root)
    out, last, n = [], 0, 0
    for head, a, c in sexpr.top_level_spans(text):
        if head not in ("segment", "arc", "via"):
            continue
        node = sexpr.parse(text[a:c])
        nn = node.child("net")
        net = "" if nn is None or len(nn) < 2 else sexpr.unquote(nn[2]) if len(nn) > 2 else codes.get(nn[1], sexpr.unquote(nn[1]))
        uid = node.child("uuid")
        if net in nets and not bmod.is_locked(node) and (uid is None or sexpr.unquote(uid[1]) not in grouped):
            out.append(text[last:a])
            last, n = c, n + 1
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(out) + text[last:], encoding="utf-8")
    for ext in COMPANIONS:
        if Path(src).with_suffix(ext).exists():
            shutil.copy(Path(src).with_suffix(ext), dst.with_suffix(ext))
    return n
