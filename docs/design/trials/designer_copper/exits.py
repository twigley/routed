"""KiCad's verdict on the ways out alone: the design rule check of a board with only the exit copper of study.py.

    python docs/design/trials/designer_copper/exits.py WORK BOARD [BOARD ...]

KiCad stops at 199 errors of a kind (499 for clearances), so on a board with many errors its list can miss an exit. This removes
all pours (keep-outs stay) and all tracks and vias that are no exit, and checks what is left. The pads, the project and the rules stay.
It writes WORK/<board>/exits.json: uuid -> violations.
"""
import json
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from copperway.io import sexpr
from copperway.router import board as bmod
from copperway.verify import drc_kicad

for name in sys.argv[2:]:
    work = Path(sys.argv[1])
    rows = [json.loads(x) for x in (work / f"{name.removesuffix('-netname')}.jsonl").read_text(encoding="utf-8").splitlines()]
    keep = {i["uid"] for r in rows for i in r.get("items", [])}
    src = next((work / name).glob("*.kicad_pcb"))
    text, out, at = src.read_text(encoding="utf-8"), [], 0
    for head, a, b in sexpr.top_level_spans(text):
        if head in ("segment", "arc", "via", "zone", "generated"):
            n = sexpr.parse(text[a:b])
            if bmod._uid(n) in keep or head == "zone" and n.child("keepout") is not None:
                continue
            out.append(text[at:a])
            at = b
    with tempfile.TemporaryDirectory(dir=work) as td:
        dst = Path(td) / src.name
        dst.write_text("".join(out) + text[at:], encoding="utf-8")
        for ext in (".kicad_pro", ".kicad_dru"):
            if src.with_suffix(ext).exists():
                shutil.copyfile(src.with_suffix(ext), dst.with_suffix(ext))
        d = drc_kicad.run_drc(dst, timeout=1500)
    hits = defaultdict(list)
    for v in d.violations:
        for i in v["items"]:
            if i["uuid"] in keep:
                hits[i["uuid"]].append(dict(type=v["type"], severity=v["severity"], excluded=bool(v.get("excluded")), text=v["description"],
                                            items=[x["description"] for x in v["items"]]))
    (work / name / "exits.json").write_text(json.dumps(hits), encoding="utf-8")
    print(name, "exit items", len(keep), dict(Counter((v["severity"], v["type"]) for v in d.violations).most_common(12)), flush=True)
