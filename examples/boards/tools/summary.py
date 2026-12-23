"""Print the result table of the example boards (Markdown) from each `result.json`."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
print("| Board | Layers | Connections | Open | KiCad DRC errors | Time | Result |")
print("|---|---|---|---|---|---|---|")
for f in sorted(HERE.glob("*/result.json")):
    r = json.loads(f.read_text(encoding="utf-8"))
    exp = (f.parent / "expected.yaml").read_text(encoding="utf-8")
    layers = [ln.split(":")[1].strip() for ln in exp.splitlines() if ln.startswith("layers:")][0]
    print(f"| `{r['board']}` | {layers} | {r.get('connections', '?')} | {r.get('unrouted', '?')} | "
          f"{r.get('kicad_errors', '?')} | {r['seconds']} s | {'clean' if r['exit_code'] == 0 else r.get('message')} |")
    for s in r.get("skipped_rules") or []:
        print(f"|  | | | | | | {s} |")
