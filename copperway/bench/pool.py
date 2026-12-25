"""Draw a test set from the corpus that spans its range, instead of running every board each time.

    python -m copperway.bench.pool <corpus>/manifest.json --n 30 [--seed 1] [--exclude slug ...] [--exclude-file f]
                                  [--heldout]   (draw from the held-out set instead: milestones only)

Designer-routed boards with their project file only (no .kicad_pro: the board's rules are unknown). Strata = category x copper layers (2, 4, 6+) x size (footprints: <50, <200, more);
the draw takes one board from each stratum in turn (a seeded shuffle within each), so a small set still covers
FPGA, power, RF, keyboards, big and small boards. Prints the slugs, one line, space-separated.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

HELDOUT = Path(__file__).with_name("heldout.txt")  # never tuned on (M10_REPORT, Test hygiene): excluded by default


def stratum(e: dict) -> tuple:
    layers = e.get("copper_layers") or 2
    fps = e.get("footprints") or 0
    return e.get("category") or "other", 2 if layers <= 2 else 4 if layers <= 4 else 6, 0 if fps < 50 else 1 if fps < 200 else 2


def draw(manifest: list[dict], n: int, seed: int = 1, exclude: set[str] = frozenset()) -> list[str]:
    rng = random.Random(seed)
    groups = defaultdict(list)
    for e in sorted(manifest, key=lambda e: e["slug"]):
        if e.get("looks_routed") and e["slug"] not in exclude and "no " + e.get("local_pcb", "")[:-10].rsplit("/", 1)[-1] + ".kicad_pro" not in e.get("notes", ""):
            # (and has its project file: without it KiCad's DRC judges by defaults the designer never used)
            groups[stratum(e)].append(e["slug"])
    order = sorted(groups)
    rng.shuffle(order)
    for g in order:
        rng.shuffle(groups[g])
    out: list[str] = []
    while len(out) < n and any(groups.values()):
        for g in order:
            if groups[g] and len(out) < n:
                out.append(groups[g].pop())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("manifest", type=Path)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--exclude-file", type=Path)
    ap.add_argument("--heldout", action="store_true")
    a = ap.parse_args(argv)
    ex = set(a.exclude) | (set(a.exclude_file.read_text().split()) if a.exclude_file else set())
    held = set(HELDOUT.read_text().split())
    m = json.loads(a.manifest.read_text())
    m = [e for e in m if (e["slug"] in held) == a.heldout]
    print(" ".join(draw(m, a.n, a.seed, ex)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
