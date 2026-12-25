"""Tables of the results so far: summary.py [results folder]. Standard library only."""
import json, sys
from pathlib import Path
rows = {}
for l in (Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / "krt_test/results") / "runs.jsonl").read_text().splitlines():
    r = json.loads(l); rows[r["id"]] = r
def faults(r, rules="original"):
    j = r.get("judge", {}); c, o = j.get("count", {}), j.get(rules, {})
    return None if c.get("open") is None or o.get("routing") is None else (c["open"], o["routing"])
slugs = list(dict.fromkeys(r["slug"] for r in rows.values()))
for limit in (1800, 300, "end"):
    print(f"\nLimit {limit}: open connections + routing errors at the original rules, for the two orders\n")
    print("| Board | Connections | copperway | krt-project | krt-default | krt-default, own rules |\n|---|---|---|---|---|---|"); win = {"copperway": 0, "krt-project": 0, "draw": 0}; fin = {}
    for s in slugs:
        cells, val = [], {}
        for arm, rules in (("copperway", "original"), ("krt-project", "original"), ("krt-default", "original"), ("krt-default", "own")):
            got = [rows.get(f"{s}/o{o}/{arm}" + (f"-{1800 if limit == 'end' else limit}" if arm == "copperway" else "" if limit == "end" else f"@{limit}")) for o in (0, 1)]
            f = [faults(r, rules) if r else None for r in got]; cells.append(", ".join("-" if x is None else f"{x[0]}+{x[1]}" for x in f))
            if rules == "original": val[arm] = [sum(x) for x in f if x]; fin[arm] = fin.get(arm, 0) + (len(val[arm]) == 2 and max(val[arm]) == 0)
        a, b = val["copperway"], val["krt-project"]
        if len(a) == len(b) == 2: win["copperway" if max(a) < min(b) else "krt-project" if max(b) < min(a) else "draw"] += 1
        n = rows.get(f"{s}/input", {}).get("judge", {}).get("count", {}).get("connections"); print(f"| {s} | {n} | " + " | ".join(cells) + " |")
    print("\nWins (project's rules):", win, "| finished in both orders:", fin)
print("\nErrors of the queue:", [(i, r["error"][:120]) for i, r in rows.items() if r.get("error")] or "none")
