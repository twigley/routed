"""Check with KiCad that the kept copper of each variant is legal: python legal.py VARIANTS_DIR [--timeout 300] [--tries 5]

It runs KiCad's design rule check on the designer's board (variant A holds the same copper) and on the boards with the kept
copper alone (only/B, C, D). "new" counts the errors of tracks and vias that the designer's board does not have. A cut
changes the length of a track, so the lengths do not count. "other" are new errors with no track or via, for example a pad
that lost a spoke of its pour because the other tracks are gone. KiCad stops at 199 errors of a type (499 for clearance). If the designer's board
reaches this limit, new errors of the type prove nothing, and "limit" counts them. Writes VARIANTS_DIR/legal.json."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from copperway.verify import drc_kicad



LIMIT = 199


def key(e: dict) -> tuple:
    return e["type"], tuple(sorted(re.sub(r", length [\d.]+ mm", "", i.get("description", "")) for i in e.get("items", [])))


def on_copper(e: dict) -> bool:
    return any(re.match(r"(Track|Via|Arc)\b", i.get("description", "")) for i in e.get("items", []))


def drc(board: Path):
    """KiCad's check, tried again after a time limit: on a busy laptop kicad-cli sometimes stops for ever."""
    for n in range(a.tries):
        try:
            return drc_kicad.run_drc(board, timeout=a.timeout)
        except subprocess.TimeoutExpired:
            print(f"{board}: no answer in {a.timeout} s (try {n + 1})", file=sys.stderr)
    raise SystemExit(f"{board}: no result from KiCad")


ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("folder", type=Path)
ap.add_argument("--timeout", type=int, default=300)
ap.add_argument("--tries", type=int, default=5)
a = ap.parse_args()
name = json.loads((a.folder / "variants.json").read_text())["board"] + ".kicad_pcb"
was = drc(a.folder / "A" / name)
types = Counter(e["type"] for e in was.errors)
full = {t for t, n in types.items() if n >= LIMIT}
out = {"designer": {"unconnected": len(was.unconnected), "errors": len(was.errors), "types": dict(types)}}
for v in "BCD":
    d = drc(a.folder / "only" / v / name)
    old = {key(e) for e in was.errors}
    fresh = [e for e in d.errors if key(e) not in old]
    new = [e for e in fresh if on_copper(e) and e["type"] not in full]
    out[v] = {"unconnected": len(d.unconnected), "errors": len(d.errors), "new": dict(Counter(e["type"] for e in new)),
              "other": dict(Counter(e["type"] for e in fresh if not on_copper(e) and e["type"] not in full)),
              "limit": dict(Counter(e["type"] for e in fresh if e["type"] in full)),
              "examples": [[i.get("description") for i in e.get("items", [])] for e in new[:3]]}
(a.folder / "legal.json").write_text(json.dumps(out, indent=1))
print(a.folder.name, json.dumps(out))
