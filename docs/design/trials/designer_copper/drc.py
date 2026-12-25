"""KiCad's verdict on the designer's own board: its design rule check (DRC) with the project's own rules.

    python docs/design/trials/designer_copper/drc.py CORPUS WORK BOARD [BOARD ...]

It checks a copy in WORK/<board> and writes WORK/<board>/drc.json, with all severities and with the violations that the designer
excluded. The input stays as it is.
"""
import sys
from collections import Counter
from pathlib import Path
import json
import shutil
import time

from copperway.verify import drc_kicad

for name in sys.argv[3:]:
    src, dst = Path(sys.argv[1]) / name, Path(sys.argv[2]) / name
    if not dst.exists():
        shutil.copytree(src, dst)
    out, t = dst / "drc.json", time.time()
    if not out.exists():
        d = drc_kicad.run_drc(next(dst.glob("*.kicad_pcb")), timeout=1500)
        out.write_text(json.dumps(d.raw), encoding="utf-8")
    raw = json.loads(out.read_text(encoding="utf-8"))
    print(name, raw["kicad_version"], round(time.time() - t), "s, unconnected", len(raw["unconnected_items"]), dict(
        Counter((v["severity"], v["type"], bool(v.get("excluded"))) for v in raw["violations"]).most_common()), flush=True)
