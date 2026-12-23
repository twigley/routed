"""The runs and the decision of the smaller-via trial (README.md in this folder).

    trial.py run OLD NEW CORPUS OUT [--boards a,b] [--orders 3]    one run at a time, starts again where it stopped
    trial.py table OUT                                             the table and the decision

OLD and NEW are folders with the source of each version. CORPUS has one folder for each board and manifest.json."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

EXTRA = ("cynthion", "ottercast-audio-v2")  # extra evidence, not part of the rule


def run(a) -> int:
    man = {e["slug"]: e["local_pcb"] for e in json.loads((a.corpus / "manifest.json").read_text(encoding="utf-8"))}
    panel = (a.new / "docs/design/corpus_sets/daily_panel.txt").read_text().split()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = a.out / "rows.jsonl"
    done = {(r["board"], r["arm"], r["order"]) for r in map(json.loads, rows.read_text().splitlines())} if rows.exists() else set()
    for order in range(1, a.orders + 1):
        for slug in a.boards.split(",") if a.boards else [*panel, *EXTRA]:
            for arm in ("old", "new") if order % 2 else ("new", "old"):  # the order swaps: heat hits both
                if (slug, arm, order) in done:
                    continue
                src, out = getattr(a, arm), a.out / slug / f"{arm}-{order}"
                env = dict(os.environ, PYTHONPATH=str(src))
                out.parent.mkdir(parents=True, exist_ok=True)
                cmd = [sys.executable, "-P", str(src / "scripts/compare_versions.py"), "--child", str(order), "0",
                       str(a.corpus / slug / man[slug]), str(out), "--budget", str(a.budget), "--plain"]
                t = time.time()
                with out.with_suffix(".log").open("w") as f:
                    try:
                        code = subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=1500).returncode
                    except subprocess.TimeoutExpired:
                        code = "timeout"
                row = dict(board=slug, arm=arm, order=order, code=code, wall=round(time.time() - t, 1))
                if (out / "report.json").exists():
                    r = json.loads((out / "report.json").read_text())
                    k = r.get("kicad_drc") or {}
                    row.update(router=r["unrouted"], open=k.get("unconnected"), errors=k.get("routing_errors"), by_type=k.get("routing_by_type"),
                               joined=r.get("joined_by_smaller_vias", 0), small=(r.get("small_vias") or {}).get("count", 0), search=r["seconds"])
                with rows.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                print(time.strftime("%H:%M:%S"), row, flush=True)
    (a.out / "DONE").write_text(time.ctime() + "\n")
    return 0


def table(a) -> int:
    got: dict = {}
    for r in map(json.loads, (a.out / "rows.jsonl").read_text().splitlines()):
        got.setdefault(r["board"], {}).setdefault(r["arm"], {})[r["order"]] = r
    total, bad = {"old": 0, "new": 0}, []
    print("| Board | Open, old | Open, new | Routing errors, old | Routing errors, new | Smaller vias |\n|---|---|---|---|---|---|")
    for b, arms in got.items():
        orders = sorted(set(arms.get("old", {})) & set(arms.get("new", {})))
        v = {(x, key): [arms[x][o].get(key) for o in orders] for x in ("old", "new") for key in ("open", "errors", "small")}
        cells = [", ".join("-" if y is None else str(y) for y in v[k]) for k in (("old", "open"), ("new", "open"), ("old", "errors"), ("new", "errors"), ("new", "small"))]
        print(f"| `{b}` | " + " | ".join(cells) + " |")
        if b in EXTRA or not orders:
            continue
        if any(y is None for k, ys in v.items() if k[1] != "small" for y in ys):
            bad.append(f"{b}: a run without a result")
            continue
        for x in total:
            total[x] += sum(v[x, "open"])
        for key in ("open", "errors"):  # the mean may not grow by more than the spread of the old arm over its orders
            old, new = v["old", key], v["new", key]
            if (sum(new) - sum(old)) / len(orders) > max(old) - min(old):
                bad.append(f"{b}: {key} {old} -> {new}")
        if not any(v["old", "open"]) and any(v["new", "open"]):
            bad.append(f"{b}: it was connected in all orders, now it is not")
    keep = total["new"] < total["old"] and not bad
    print(f"\nOpen connections of the panel: {total['old']} -> {total['new']}\nBoards against the rule: {bad or 'none'}\nThe rule says: {'keep it' if keep else 'do not add it'}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    p = sub.add_parser("run")
    for n in ("old", "new", "corpus", "out"):
        p.add_argument(n, type=lambda x: Path(x).resolve())
    p.add_argument("--boards")
    p.add_argument("--orders", type=int, default=3)
    p.add_argument("--budget", type=float, default=300.0)
    p.set_defaults(fn=run)
    p = sub.add_parser("table")
    p.add_argument("out", type=Path)
    p.set_defaults(fn=table)
    a = ap.parse_args()
    raise SystemExit(a.fn(a))
