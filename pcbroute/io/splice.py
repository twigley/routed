"""Splice routed copper from an engine-saved (KiCad 9) board into the user's original board file.

Replaces the original's top-level segment/arc/via items with the routed board's, rewriting net references
into the original file's format (KiCad 10: by name; KiCad 9: by code). All other bytes of the original
are preserved, so KiCad-10-only content survives routing. Original file is read, never written.
"""
from __future__ import annotations

import sys
from pathlib import Path

from . import sexpr
from .sexpr import Node

COPPER_HEADS = ("segment", "arc", "via")


def _net_table(root: Node) -> dict[str, str]:
    """K9 code -> quoted name, from the top-level (net N "name") table."""
    return {n[1]: n[2] for n in root.children("net") if len(n) == 3}


def refuse_overwrite(board: Path, *dsts: Path) -> None:
    """Exit if an output path is the input board itself: the original file is never written."""
    for d in dsts:
        if Path(d).exists() and Path(d).samefile(board):
            sys.exit(f"pcbroute: the output would overwrite the input board {board}. Choose another output folder.")


def splice_copper(original: Path, routed: Path, out: Path) -> dict:
    refuse_overwrite(original, out)
    orig_text = Path(original).read_text(encoding="utf-8")
    routed_root = sexpr.parse(Path(routed).read_text(encoding="utf-8"))
    orig_root = sexpr.parse(orig_text)
    by_name = not orig_root.children("net")  # K10 files have no net table
    code2name = _net_table(routed_root)
    if not by_name:
        name2code = {v: k for k, v in _net_table(orig_root).items()}

    items = []
    for n in routed_root[1:]:
        if not (isinstance(n, Node) and n.head in COPPER_HEADS):
            continue
        net = n.child("net")
        if net is not None:
            name = code2name.get(net[1], '""')
            net[1:] = [name] if by_name else [name2code.get(name, "0")]
        items.append(sexpr.dumps(n, 1))

    eol = "\r\n" if "\r\n" in orig_text else "\n"
    spans = [(s, e) for h, s, e in sexpr.top_level_spans(orig_text) if h in COPPER_HEADS]
    pieces, pos = [], 0
    for s, e in spans:
        line_start = orig_text.rfind("\n", 0, s) + 1          # drop the whole line(s) the item occupied
        line_end = orig_text.find("\n", e)
        line_end = len(orig_text) if line_end < 0 else line_end + 1
        pieces.append(orig_text[pos:line_start])
        pos = line_end
    pieces.append(orig_text[pos:])
    body = "".join(pieces)
    close = body.rstrip().rfind(")")
    new_items = "".join(i.replace("\n", eol) + eol for i in items)
    result = body[:close] + new_items + body[close:]
    Path(out).write_text(result, encoding="utf-8", newline="")
    return {"removed": len(spans), "inserted": len(items), "nets_by_name": by_name}
