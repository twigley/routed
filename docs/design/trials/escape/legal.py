"""Check with KiCad that the kept copper of each variant is legal: python legal.py VARIANTS_DIR [--timeout 1800]

It runs KiCad's design rule check on the designer's board (variant A holds the same copper) and on the boards with the kept
copper alone (only/B, C, D). "new" counts the errors of tracks and vias that the designer's board does not have. A cut
changes the length of a track, so the lengths do not count. "other" are new errors with no track or via, for example a pad
that lost a spoke of its pour because the other tracks are gone. Writes VARIANTS_DIR/legal.json."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from pcbroute.verify import drc_kicad



def key(e: dict) -> tuple:
    return e["type"], tuple(sorted(re.sub(r", length [\d.]+ mm", "", i.get("description", "")) for i in e.get("items", [])))


def on_copper(e: dict) -> bool:
    return any(re.match(r"(Track|Via|Arc)\b", i.get("description", "")) for i in e.get("items", []))


ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("folder", type=Path)
ap.add_argument("--timeout", type=int, default=1800)
a = ap.parse_args()
name = json.loads((a.folder / "variants.json").read_text())["board"] + ".kicad_pcb"
was = drc_kicad.run_drc(a.folder / "A" / name, timeout=a.timeout)
out = {"designer": {"unconnected": len(was.unconnected), "errors": len(was.errors)}}
for v in "BCD":
    d = drc_kicad.run_drc(a.folder / "only" / v / name, timeout=a.timeout)
    old = {key(e) for e in was.errors}
    fresh = [e for e in d.errors if key(e) not in old]
    new = [e for e in fresh if on_copper(e)]
    out[v] = {"unconnected": len(d.unconnected), "errors": len(d.errors), "new": dict(Counter(e["type"] for e in new)),
              "other": dict(Counter(e["type"] for e in fresh if not on_copper(e))),
              "examples": [[i.get("description") for i in e.get("items", [])] for e in new[:3]]}
(a.folder / "legal.json").write_text(json.dumps(out, indent=1))
print(a.folder.name, json.dumps(out))
