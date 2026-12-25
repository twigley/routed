"""The runs and the decision of the smaller-via trial (README.md in this folder).

    trial.py run OLD NEW CORPUS OUT [--boards a,b] [--orders 3]    one run at a time, starts again where it stopped
    trial.py list [--boards a,b] [--orders 3]                      the same runs as JSON lines (board, version, order)
    trial.py read RUNS OUT                                         add the results of runs that another tool made
    trial.py table OUT                                             the table and the decision, also for the folder that
                                                                   scripts/modal_trial.py filled

OLD and NEW are folders with the source of each version. CORPUS has one folder for each board and manifest.json. RUNS is a
file of JSON lines, one for each run (README.md, "The runs of another tool")."""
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


def runs(panel: list[str], boards: str | None, orders: int):
    """The runs of the trial in turn: (board, version, order)."""
    for order in range(1, orders + 1):
        for slug in boards.split(",") if boards else [*ACTS, *EXTRA, *(b for b in panel if b not in ACTS and order == 1)]:
            for version in ("old", "new") if order % 2 else ("new", "old"):  # the order swaps: heat hits both
                yield slug, version, order


def the_panel(source: Path) -> list[str]:
    return (source / "docs/design/corpus_sets/daily_panel.txt").read_text().split()


def show(a) -> int:
    for board, version, order in runs(the_panel(Path(__file__).resolve().parents[4]), a.boards, a.orders):
        print(json.dumps(dict(board=board, version=version, order=order)))
    return 0


def result(report: dict | None, log: str) -> dict:
    """What the table reads of one run: from its report.json (None: the run gave none) and its output."""
    stages = {}
    for line in log.splitlines():
        if line.startswith("STAGE "):
            stages.update(json.loads(line[6:]))
    stages.pop("nets", None)
    out = {"stages": stages}
    if report:
        k = report.get("kicad_drc") or {}
        out.update(router=report["unrouted"],
                   open=max(k["unconnected"], report["unrouted"]) if k.get("unconnected_capped") else k.get("unconnected"),
                   errors=k.get("routing_errors"), by_type=k.get("routing_by_type"),
                   joined=report.get("joined_by_smaller_vias", 0), small=(report.get("small_vias") or {}).get("count", 0),
                   search=report["seconds"], failures=[x["step"] for x in report.get("step_failures", [])])
    return out


def stored(out: Path) -> dict:
    """The rows of OUT: {(board, version, order): row}. The last row of a run counts. Rows of scripts/modal_trial.py are fine:
    they have `arm` for the version, and `host` with the type of the GPU."""
    rows = out / "rows.jsonl"
    lines = rows.read_text(encoding="utf-8").splitlines() if rows.exists() else []
    out = {}
    for r in map(json.loads, lines):
        r.setdefault("version", r.get("arm"))
        r.setdefault("gpu", (r.get("host") or [None])[0])
        out[r["board"], r["version"], r["order"]] = r
    return out


def store(out: Path, row: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with (out / "rows.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def run(a) -> int:
    man = {e["slug"]: e["local_pcb"] for e in json.loads((a.corpus / "manifest.json").read_text(encoding="utf-8"))}
    a.out.mkdir(parents=True, exist_ok=True)
    done = stored(a.out)
    for slug, version, order in runs(the_panel(a.new), a.boards, a.orders):
        if (slug, version, order) in done:
            continue
        src, out = getattr(a, version), a.out / slug / f"{version}-{order}"
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(src / "site"), str(src)]))
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-P", str(src / "scripts/compare_versions.py"), "--child", str(order), "0",
               str(a.corpus / slug / man[slug]), str(out), "--budget", str(a.budget), "--plain"]
        t = time.time()
        with out.with_suffix(".log").open("w") as f:
            try:
                code = subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=1500).returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        report = out / "report.json"
        row = dict(board=slug, version=version, order=order, code=code, wall=round(time.time() - t, 1), gpu=None,
                   **result(json.loads(report.read_text(encoding="utf-8")) if report.exists() else None,
                            out.with_suffix(".log").read_text(errors="replace")))
        store(a.out, row)
        print(time.strftime("%H:%M:%S"), row, flush=True)
    (a.out / "DONE").write_text(time.ctime() + "\n")
    return 0


def read(a) -> int:
    """Check all rows first, then add them: a fault adds nothing. A run that has a result is never replaced."""
    known, had, new = set(runs(the_panel(Path(__file__).resolve().parents[4]), None, 3)), stored(a.out), {}
    for n, line in enumerate(a.runs.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        if missing := [k for k in ("board", "version", "order", "gpu", "code", "report", "log") if k not in r]:
            raise SystemExit(f"{a.runs}, line {n}: no {', '.join(missing)}")
        key = r["board"], r["version"], r["order"]
        if key not in known:
            raise SystemExit(f"{a.runs}, line {n}: {key} is not a run of the trial (trial.py list)")
        if key in new or had.get(key, {}).get("open") is not None:
            raise SystemExit(f"{a.runs}, line {n}: {key} has a result already")
        new[key] = dict(board=key[0], version=key[1], order=key[2], code=r["code"], wall=r.get("wall"), gpu=r["gpu"],
                        **result(r["report"], r["log"] or ""))
    for row in new.values():
        store(a.out, row)
    print(f"{len(new)} run(s) added, {len(known - set(new) - set(had))} of {len(known)} have no row yet")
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
    for r in stored(a.out).values():
        got.setdefault(r["board"], {}).setdefault(r["version"], {})[r["order"]] = r
    print("| Board | Open, old | Open, new | Routing errors, old | Routing errors, new | Smaller vias |\n|---|---|---|---|---|---|")
    for b, arms in got.items():
        say = lambda arm, key: ", ".join(str(r.get(key, "-")) for _, r in sorted(arms.get(arm, {}).items()))  # noqa: E731
        print(f"| `{b}` | " + " | ".join(say(*k) for k in (("old", "open"), ("new", "open"), ("old", "errors"), ("new", "errors"), ("new", "small"))) + " |")
    total, bad, idle = decide(got)
    for b, arms in got.items():
        cards = {r["gpu"] for rows in arms.values() for r in rows.values()}
        if len(cards) > 1:
            bad.append(f"{b}: not all runs on the same type of GPU: {sorted(map(str, cards))}")
        for version, rows in arms.items():
            for order, r in sorted(rows.items()):
                if r.get("failures"):
                    print(f"\nNote: {b}, {version}, order {order}: these steps of the router failed: {', '.join(r['failures'])}")
    need = {b: 3 if b in ACTS else 1 for b in (*ACTS, *the_panel(Path(__file__).resolve().parents[4]))}
    left = [b for b, n in need.items() if any(len(got.get(b, {}).get(x, {})) < n for x in ("old", "new"))]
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
    p = sub.add_parser("list")
    p.add_argument("--boards")
    p.add_argument("--orders", type=int, default=3)
    p.set_defaults(fn=show)
    p = sub.add_parser("read")
    p.add_argument("runs", type=Path)
    p.add_argument("out", type=Path)
    p.set_defaults(fn=read)
    a = ap.parse_args()
    raise SystemExit(a.fn(a))
