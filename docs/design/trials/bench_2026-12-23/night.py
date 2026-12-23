"""The night run: weekly set once, daily panel with 3 orders, then the old boards that are not in the weekly set. Resumes."""
import json, os, subprocess, time
from pathlib import Path
B = Path.home() / "bench_night"; SRC = B / "src"; PY = str(Path.home() / "routed/.work/mamba/envs/pcbroute/bin/python")
boards = {}
for c in (Path.home() / "routed/.work/corpus", B / "corpus2"):
    for m in json.loads((c / "manifest.json").read_text()):
        boards.setdefault(m["slug"], c / m["slug"] / m["local_pcb"])
names = lambda f: [l.strip() for l in (B / f"{f}.txt").read_text().splitlines() if l.strip() and l[0] != "#"]
weekly = names("weekly_set")
jobs = [("weekly", s, 0) for s in weekly] + [("panel", s, k) for k in (1, 2, 3) for s in names("daily_panel")]
jobs += [("old", s, 0) for s in names("old_development_43") + names("old_heldout_25") if s not in weekly]
env = dict(os.environ, PYTHONPATH=f"{SRC}/site:{SRC}")
rows = B / "rows.jsonl"
done = {(r["set"], r["slug"], r["seed"]) for r in map(json.loads, rows.read_text().splitlines())} if rows.exists() else set()
print(len(jobs), "runs,", len(done), "done; missing files:", [s for _, s, _ in jobs if not boards.get(s) or not boards[s].exists()], flush=True)
for kind, slug, seed in jobs:
    if (kind, slug, seed) in done or not boards.get(slug):
        continue
    out = B / "runs" / kind / f"{slug}-{seed}"; out.parent.mkdir(parents=True, exist_ok=True)
    t = time.time(); r = dict(set=kind, slug=slug, seed=seed)
    try:
        with out.with_suffix(".log").open("w") as f:
            r["code"] = subprocess.run([PY, "-P", str(SRC / "scripts/compare_versions.py"), "--child", str(seed), "0", str(boards[slug]),
                                        str(out), "--budget", "300"], env=env, stdout=f, stderr=subprocess.STDOUT, timeout=1500).returncode
    except subprocess.TimeoutExpired:
        r["code"] = "timeout"
    r["wall"] = round(time.time() - t, 1)
    try:
        p = json.loads((out / "report.json").read_text()); k = p.get("kicad_drc") or {}
        r.update(conn=p.get("connections"), open=p.get("unrouted"), kopen=k.get("unconnected"), capped=k.get("unconnected_capped"),
                 rerr=k.get("routing_errors"), rtype=k.get("routing_by_type"), ok=(p.get("result") or {}).get("ok"),
                 why=(p.get("open_reasons") or {}).get("by_category"), search=(p.get("timing_s") or {}).get("route_and_repair"))
    except (OSError, ValueError) as e:
        r["error"] = type(e).__name__
    with rows.open("a") as f:
        f.write(json.dumps(r) + "\n")
    print(json.dumps(r), flush=True)
