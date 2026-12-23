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

# the panel boards that have a smaller via for at least one net: these runs decide
ACTS = ("esp32-c3-iot-sensor-board", "espuino-mini4l", "gekkio-gb-bench-g1", "glasgow-revc3", "healthypi-move-main", "luxdmx",
        "mushak-micromouse", "open-can-keypad", "otter-iron", "twistedfields-rp2040-base", "twistedfields-rp2040-debugger")
EXTRA = ("ottercast-audio-v2",)  # extra evidence, not part of the rule
# the other panel boards: one order. The step must do nothing there
SLACK = 0.5  # a mean may always rise by this much


def run(a) -> int:
    man = {e["slug"]: e["local_pcb"] for e in json.loads((a.corpus / "manifest.json").read_text(encoding="utf-8"))}
    panel = (a.new / "docs/design/corpus_sets/daily_panel.txt").read_text().split()
    a.out.mkdir(parents=True, exist_ok=True)
    rows = a.out / "rows.jsonl"
    done = {(r["board"], r["arm"], r["order"]) for r in map(json.loads, rows.read_text().splitlines())} if rows.exists() else set()
    for order in range(1, a.orders + 1):
        for slug in a.boards.split(",") if a.boards else [*ACTS, *EXTRA, *(b for b in panel if b not in ACTS and order == 1)]:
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
                stages = {}
                for line in out.with_suffix(".log").read_text(errors="replace").splitlines():
                    if line.startswith("STAGE "):
                        stages.update(json.loads(line[6:]))
                stages.pop("nets", None)
                row["stages"] = stages
                if (out / "report.json").exists():
                    r = json.loads((out / "report.json").read_text())
                    k = r.get("kicad_drc") or {}
                    row.update(router=r["unrouted"],
                               open=max(k["unconnected"], r["unrouted"]) if k.get("unconnected_capped") else k.get("unconnected"),
                               errors=k.get("routing_errors"), by_type=k.get("routing_by_type"),
                               joined=r.get("joined_by_smaller_vias", 0), small=(r.get("small_vias") or {}).get("count", 0), search=r["seconds"])
                with rows.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                print(time.strftime("%H:%M:%S"), row, flush=True)
    (a.out / "DONE").write_text(time.ctime() + "\n")
    return 0


def decide(got: dict) -> tuple[dict, list, dict]:
    """The rule of the README. got: {board: {"old" / "new": {order: row}}}. Returns the open connections of the boards that
    decide, what speaks against the step, and the boards where the step should do nothing: same stages?"""
    total, bad, slight, idle = {"old": 0, "new": 0}, [], {}, {}  # slight: board -> what got a little worse
    for b, arms in got.items():
        orders = sorted(set(arms.get("old", {})) & set(arms.get("new", {})))
        if b in EXTRA or not orders:
            continue
        if b not in ACTS:
            old, new = (arms[x][orders[0]] for x in ("old", "new"))
            idle[b] = bool(old["stages"]) and old["stages"] == new["stages"]
            if not idle[b] or new.get("small") or new.get("joined"):
                bad.append(f"{b}: the step has no smaller via here, but something changed")
            continue
        if any(arms[x][o].get(key) is None for x in total for o in orders for key in ("open", "errors")):
            bad.append(f"{b}: a run without a result")
            continue
        failed = {x: sum(bool(arms[x][o]["open"] or arms[x][o]["errors"]) for o in orders) for x in total}
        if not failed["old"] and failed["new"] >= 2:
            bad.append(f"{b}: finished in all orders before, now not in {failed['new']}")
        elif not failed["old"] and failed["new"]:
            slight.setdefault(b, []).append("finished in all orders before, now not in 1")
        for key in ("open", "errors"):
            old, new = ([arms[x][o][key] for o in orders] for x in ("old", "new"))
            rise, spread = (sum(new) - sum(old)) / len(orders), max(old) - min(old)
            if key == "open":
                total["old"], total["new"] = total["old"] + sum(old), total["new"] + sum(new)
            if rise > max(spread, SLACK):
                bad.append(f"{b}: {key} {old} -> {new}")
            elif rise > spread:
                slight.setdefault(b, []).append(f"{key} {old} -> {new}")
    if len(slight) >= 2:
        bad += [f"{b}: {'; '.join(x)} (small, but on {len(slight)} boards)" for b, x in slight.items()]
    return total, bad, idle


def table(a) -> int:
    got: dict = {}
    for r in map(json.loads, (a.out / "rows.jsonl").read_text().splitlines()):
        got.setdefault(r["board"], {}).setdefault(r["arm"], {})[r["order"]] = r
    print("| Board | Open, old | Open, new | Routing errors, old | Routing errors, new | Smaller vias |\n|---|---|---|---|---|---|")
    for b, arms in got.items():
        say = lambda arm, key: ", ".join(str(r.get(key, "-")) for _, r in sorted(arms.get(arm, {}).items()))  # noqa: E731
        print(f"| `{b}` | " + " | ".join(say(*k) for k in (("old", "open"), ("new", "open"), ("old", "errors"), ("new", "errors"), ("new", "small"))) + " |")
    total, bad, idle = decide(got)
    left = [b for b in ACTS if any(len(got.get(b, {}).get(x, {})) < 3 for x in ("old", "new"))]
    print(f"\nOpen connections of the {len(ACTS)} boards that decide: {total['old']} -> {total['new']}\n"
          f"Same stages where the step has nothing to do: {sum(idle.values())} of {len(idle)}\nAgainst the step: {bad or 'nothing'}")
    print(f"Not complete yet: {left}" if left else "The rule says: " + ("keep it" if total["new"] < total["old"] and not bad else "do not add it"))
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
