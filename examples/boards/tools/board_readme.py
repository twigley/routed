"""Write the short README.md of each example board from its expected.yaml and result.json."""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
for exp in sorted(HERE.glob("*/expected.yaml")):
    t = exp.read_text(encoding="utf-8")
    one = lambda key: re.search(rf"^{key}:\s*(.*)$", t, re.M).group(1).strip().strip('"')
    name = one("board")
    shows = re.findall(r"^  - ([^{].*)$", t, re.M)
    checks = re.findall(r'id: (\w+), what: "(.*)"\}', t)
    out = [f"# {name}", "",
           "**Warning:** This board is an example, not a proven design. We checked the circuit against the data sheets "
           "by reading, see the [sample circuit check](../../../docs/release/SAMPLE_CIRCUIT_CHECK.md). Nobody built or "
           "tested it. Check the circuit again before you use any part of it.", "",
           one("purpose"), "",
           f"- Copper layers: {one('layers')} ({one('stackup')})",
           f"- Rules file: {'`rules.yaml`, give it with `-c`' if one('rules_file') != 'none' else 'none'}",
           f"- Time budget: {one('budget')}", "",
           "## What it shows", ""] + [f"- {s[0].upper()}{s[1:]}" for s in shows] + \
          ["", "## What to check in the routed board", ""] + [f"- `{i}`: {w}" for i, w in checks]
    res = exp.parent / "result.json"
    if res.exists():
        r = json.loads(res.read_text(encoding="utf-8"))
        out += ["", "## Last result", ""]
        again = re.search(r"^remeasure:\s*(.*)$", t, re.M)
        if again:
            out += [f"**To measure again:** {again.group(1).strip().strip(chr(34))}", ""]
        out += [
                f"copperway at commit `{r['copperway_commit']}`, on the CPU of a laptop with {(re.search(r'(\d+) threads', r.get('device', '')) or [0, 8])[1]} threads, budget {r['budget']}:",
                "",
                f"- {r.get('connections', '?')} connections, {r.get('unrouted', '?')} open, "
                f"{r.get('kicad_errors', '?')} KiCad DRC errors, {r['seconds']} s.",
                f"- Message: {r.get('message')}"]
        out += [f"- Note from the router: {s}." for s in r.get("skipped_rules") or []]
        if (exp.parent / "routed").exists():
            out += ["", f"The routed board is `routed/{name}.kicad_pcb`."]
    notes = exp.parent / "NOTES.md"
    if notes.exists():
        out += ["", notes.read_text(encoding="utf-8").strip()]
    out += ["", "The files and the scripts are described in the [list of example boards](../README.md)."]
    (exp.parent / "README.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("wrote", name)
