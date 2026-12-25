"""Minimal KiCad s-expression tree: parse to nested lists, write back in KiCad's tab-indented style.

Atoms keep their source spelling (quoted strings stay quoted), so untouched content round-trips.
Used for the KiCad 10 -> 9 down-conversion and for splicing routed copper back into a board.
"""
from __future__ import annotations

import re

_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


class Node(list):
    """A list node; node[0] is the head atom (e.g. 'net'). Children are Node or str atoms."""

    @property
    def head(self) -> str | None:
        return self[0] if self and isinstance(self[0], str) else None

    def children(self, head: str | None = None):
        return [c for c in self[1:] if isinstance(c, Node) and (head is None or c.head == head)]

    def child(self, head: str) -> "Node | None":
        for c in self[1:]:
            if isinstance(c, Node) and c.head == head:
                return c
        return None


def parse(text: str) -> Node:
    stack: list[Node] = []
    root: Node | None = None
    for m in _TOK.finditer(text):
        t = m.group(0)
        if t == "(":
            n = Node()
            if stack:
                stack[-1].append(n)
            stack.append(n)
        elif t == ")":
            n = stack.pop()
            if not stack:
                root = n
        else:
            stack[-1].append(t)
    if stack or root is None:
        raise ValueError("unbalanced s-expression")
    return root


def top_level_spans(text: str) -> list[tuple[str, int, int]]:
    """(head, start, end) char offsets of each direct child list of the root node."""
    out, depth, start, head = [], 0, 0, None
    for m in _TOK.finditer(text):
        t = m.group(0)
        if t == "(":
            depth += 1
            if depth == 2:
                start, head = m.start(), None
        elif t == ")":
            if depth == 2:
                out.append((head, start, m.end()))
            depth -= 1
        elif depth == 2 and head is None:
            head = t
    return out


def unquote(atom: str) -> str:
    if len(atom) >= 2 and atom[0] == '"' and atom[-1] == '"':
        return re.sub(r'\\(.)', lambda m: "\n" if m.group(1) == "n" else m.group(1), atom[1:-1])  # KiCad: \n = newline
    return atom


def quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _short(n: Node) -> bool:
    return all(isinstance(c, str) for c in n)


def dumps(n: Node, indent: int = 0) -> str:
    """KiCad style: a node whose children are all atoms goes on one line, otherwise nested with tabs."""
    pad = "\t" * indent
    if _short(n):
        return pad + "(" + " ".join(n) + ")"
    parts, atoms = [], []
    for c in n:
        if isinstance(c, str) and not parts:
            atoms.append(c)
        elif isinstance(c, str):
            parts.append("\t" * (indent + 1) + c)
        else:
            parts.append(dumps(c, indent + 1))
    return pad + "(" + " ".join(atoms) + "\n" + "\n".join(parts) + "\n" + pad + ")"
