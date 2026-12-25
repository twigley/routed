"""Which boards of a corpus do the cut-outs divide into regions, and does the designer route through the necks?

    python docs/design/trials/routability/regions_scan.py CORPUS OUT.jsonl [SLUG ...]

For each board of CORPUS/manifest.json, one JSON line: the regions that the placer finds with the rules of the project
(experiments.Regions), and what the designer's own board does with them: the nets that have pads in two regions, the
nets with a track that goes from one region to another, and the parts that have pads in two regions.

This is a research script of docs/design/PLACEMENT_ROUTABILITY.md.
"""
from __future__ import annotations

import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path


def scan(job) -> dict:
    from copperway.io import sexpr
    from copperway.place import board, experiments, run
    slug, pcb = job
    out = {"slug": slug, "schematic": pcb.with_suffix(".kicad_sch").is_file()}
    try:
        root = sexpr.parse(pcb.read_text(encoding="utf-8"))
        loops = run.edge_loops(root)
        copper = sum(1 for c in root.child("layers").children()
                     if len(c) > 1 and sexpr.unquote(c[1]).endswith(".Cu"))
        pro = pcb.with_suffix(".kicad_pro")
        rules, pitch = run._placement_clearances(pro, "jlcpcb", copper, root), run._pitch(pro)
        out.update(parts=len(root.children("footprint")), copper=copper, pitch=pitch,
                   edge_clearance=rules["edge_clearance"], loops=len(loops))
        if not loops or not pitch:
            return {**out, "regions": 0, "why": "no closed outline" if not loops else "no track width"}
        t = time.monotonic()
        found = experiments.Regions(loops, rules["edge_clearance"] + pitch - rules["clearance"] / 2)
        out.update(regions=found.count, seconds=round(time.monotonic() - t, 3))
        if found.count < 2:
            return out
        out["areas_mm2"] = sorted((round(a, 1) for a in found.area.values()), reverse=True)
        names = {n[1]: sexpr.unquote(n[2]) for n in root.children("net") if len(n) > 2}

        def net(node):
            c = node.child("net")
            return names.get(c[-1], sexpr.unquote(c[-1])) if c is not None else ""

        pads, split = defaultdict(set), []
        for f in root.children("footprint"):
            at, here = f.child("at"), set()
            rot = float(at[3]) if len(at) > 3 and at[3] not in ("locked", "unlocked") else 0.0
            a = math.radians(rot)
            for p in f.children("pad"):
                if not net(p):
                    continue
                x, y = float(p.child("at")[1]), float(p.child("at")[2])
                r = int(found.at(float(at[1]) + x * math.cos(a) + y * math.sin(a),
                                 float(at[2]) - x * math.sin(a) + y * math.cos(a)))
                here.add(r)
                pads[net(p)].add(r)
            if len(here) > 1:
                split.append(board.reference(f))
        through = defaultdict(list)
        for s in root.children("segment"):
            (x0, y0), (x1, y1) = ((float(s.child(k)[1]), float(s.child(k)[2])) for k in ("start", "end"))
            n = max(1, int(math.hypot(x1 - x0, y1 - y0) / 0.1))
            before = int(found.at(x0, y0))
            for k in range(1, n + 1):
                x, y = x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n
                if (now := int(found.at(x, y))) != before:
                    through[net(s)].append((round(x, 2), round(y, 2), before, now))
                before = now
        out.update(nets=len(pads), nets_in_two=sorted(n for n, r in pads.items() if len(r) > 1),
                   tracks_between=dict(through), split_parts=split)
    except Exception as exc:  # one bad board must not stop the scan
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def main() -> None:
    corpus, dst, only = Path(sys.argv[1]), Path(sys.argv[2]), set(sys.argv[3:])
    jobs = [(m["slug"], corpus / m["slug"] / m["local_pcb"])
            for m in json.loads((corpus / "manifest.json").read_text()) if not only or m["slug"] in only]
    with ProcessPoolExecutor(3) as pool, dst.open("w") as f:
        for r in pool.map(scan, jobs):
            f.write(json.dumps(r) + "\n")
            f.flush()


if __name__ == "__main__":
    main()
