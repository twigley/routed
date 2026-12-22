"""Find where each corpus slug is named in our own work, to see which boards somebody may have tuned on.

    python3 scripts/corpus_mentions.py SLUGS.txt OUT.json --tree DIR [--tree DIR ...] [--git REPO ...] [--names DIR ...]

SLUGS.txt has one slug a line. For each slug the output lists the sources that name it:
  --tree DIR   text files below DIR (docs, tests, code, notes), and file or folder names
  --git REPO   commit messages of every branch (git log --all)
  --names DIR  only file and folder names and the text files up to depth 3 (result folders, run scripts and logs)
A name counts when no letter, digit or hyphen touches it. Skip lists of the whole corpus by passing
--ignore PATH (a file or folder, repeated): the old set lists and the profile itself.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

TEXT = {".md", ".py", ".sh", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".tsv", ".csv", ".log", ".toml", ".rs", ".ps1"}
SKIP_DIRS = {".git", "mamba", "kicad10", "engine", "freerouting", "xpuvenv", "node_modules", "__pycache__", "target",
             "corpus", "corpus2", "tests/fixtures", "fixtures"}


def walk(root: Path, depth: int):
    stack = [(root, 0)]
    while stack:
        d, k = stack.pop()
        try:
            items = list(d.iterdir())
        except OSError:
            continue
        for p in items:
            if p.name in SKIP_DIRS:
                continue
            yield p
            if p.is_dir() and not p.is_symlink() and k < depth:
                stack.append((p, k + 1))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("slugs", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--tree", action="append", default=[])
    ap.add_argument("--git", action="append", default=[])
    ap.add_argument("--names", action="append", default=[])
    ap.add_argument("--ignore", action="append", default=[])
    a = ap.parse_args(argv)
    slugs = sorted(a.slugs.read_text().split(), key=len, reverse=True)
    rx = re.compile(r"(?<![A-Za-z0-9-])(" + "|".join(re.escape(s) for s in slugs) + r")(?![A-Za-z0-9-])")
    ignore = [Path(p).resolve() for p in a.ignore]
    hits: dict[str, set] = defaultdict(set)

    def scan(text: str, where: str):
        for m in rx.finditer(text):
            hits[m.group(1)].add(where)

    def ignored(p: Path) -> bool:
        r = p.resolve()
        return any(r == i or i in r.parents for i in ignore)

    for root, depth, label in [(Path(t), 9, "tree") for t in a.tree] + [(Path(t), 3, "work") for t in a.names]:
        for p in walk(root, depth):
            if ignored(p):
                continue
            scan(p.name, f"{label}:name:{root.name}")
            if p.is_file() and p.suffix.lower() in TEXT and p.stat().st_size < 3_000_000:
                try:
                    scan(p.read_text(encoding="utf-8", errors="replace"), f"{label}:{root.name}/{p.relative_to(root).parts[0]}")
                except OSError:
                    pass
    for repo in a.git:
        out = subprocess.run(["git", "-C", repo, "log", "--all", "--format=%B%x00"], capture_output=True, text=True,
                             errors="replace").stdout
        scan(out, f"git:{Path(repo).name}")
    a.out.write_text(json.dumps({k: sorted(v) for k, v in sorted(hits.items())}, indent=1))
    print(len(hits), "slugs named")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
