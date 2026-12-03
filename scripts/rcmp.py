"""rcmp.py A B: per board (repo slug and board file) DRC unconnected / DRC errors / seconds for two run dirs that
differ, and totals over the boards both ran."""
import json, os, sys
A, B = sys.argv[1:3]
def rep(d, s):
    try: return json.load(open(f"{d}/{s}/report.json"))
    except (OSError, ValueError): return None
tot = {A: [0, 0, 0, 0], B: [0, 0, 0, 0]}
for s in sorted(set(os.listdir(A)) & set(os.listdir(B))):
    ra, rb = rep(A, s), rep(B, s)
    if not ra or not rb: continue
    row = []
    for d, r in ((A, ra), (B, rb)):
        dr = r.get("kicad_drc", {})
        u, e = dr.get("unconnected", r["unrouted"]), dr.get("errors", 0)
        t = tot[d]; t[0] += u; t[1] += r["seconds"]; t[2] += (u == 0); t[3] += e
        row.append((u, e, r["seconds"]))
    pcb = next((f[:-10] for f in os.listdir(f"{B}/{s}") if f.endswith(".kicad_pcb")), "?")
    if row[0][:2] != row[1][:2]: print(f"{s:30} {pcb:24} {row[0]} -> {row[1]}")
n = sum(1 for s in set(os.listdir(A)) & set(os.listdir(B)) if rep(A, s) and rep(B, s))
for d in (A, B): print(d, f"boards {n} ", "unconnected %d  seconds %.0f  zero-unconnected %d  drc errors %d" % tuple(tot[d]))
