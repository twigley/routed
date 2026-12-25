"""Run the escape experiment, one run at a time: python run_queue.py VARIANTS RUNS --set short|full [--budget 300] [--dry-run]

VARIANTS holds one folder for each board (variants.py). A run that has a RUNS/<name>.json is not run again, so start the
same command again after a stop. RUNS/DONE.<set> appears at the end and names the runs that failed (start again to repeat
only these). summary.py makes the table. The caller sets PYTHONPATH to the copperway tree (and the folder of its Rust core)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def jobs(which: str) -> list[tuple[str, str, int]]:
    """(board, variant, seed) in the order of the runs. Each board runs all its variants before the next board, and the
    variant that goes first moves on, so that a drift of the machine does not favour one variant."""
    cfg = json.loads((HERE / "boards.json").read_text())
    out = []
    for seeds, boards in cfg[which]:
        for s in seeds:
            for n, b in enumerate(boards):
                k = (n + s) % 4
                out += [(b, v, s) for v in "ABCD"[k:] + "ABCD"[:k]]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("variants", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--set", choices=("short", "full", "smoke"), default="short", dest="which")
    ap.add_argument("--budget", type=float, default=300.0)
    ap.add_argument("--timeout", type=float, default=2400.0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--route-args", nargs=argparse.REMAINDER, default=[], help="more options for the router (last)")
    a = ap.parse_args()
    todo = jobs(a.which)
    boards = {}
    names = list(dict.fromkeys(b for b, _, _ in todo))
    if missing := [b for b in names if not (a.variants / b / "variants.json").exists()]:
        raise SystemExit(f"make these variants first (variants.py): {', '.join(missing)}")
    for b in names:
        info = json.loads((a.variants / b / "variants.json").read_text())
        if not info["same_rules"]:
            raise SystemExit(f"{b}: the variants do not have the same rules")
        boards[b] = info["board"] + ".kicad_pcb"
    left = [t for t in todo if not (a.runs / f"{t[0]}.{t[1]}.{t[2]}.json").exists()]
    print(f"{a.which}: {len(todo)} runs, {len(left)} left, at most {len(left) * (a.budget + 90) / 3600:.1f} h", flush=True)
    if a.dry_run:
        print("\n".join(".".join(map(str, t)) for t in left))
        return 0
    a.runs.mkdir(parents=True, exist_ok=True)
    failed = []
    for n, (b, v, s) in enumerate(left, 1):
        name = f"{b}.{v}.{s}"
        out, done = a.runs / name, a.runs / f"{name}.json"
        if out.exists():
            out.rename(out.with_name(f"{name}.partial-{int(time.time())}"))
        cmd = [sys.executable, "-u", "-P", str(HERE / "perturbed.py"), str(s), str(a.variants / b / v / boards[b]), str(out),
               "--budget", f"{a.budget:g}", *a.route_args]
        row = {"board": b, "variant": v, "seed": s, "budget": a.budget, "start": time.time()}
        with (a.runs / f"{name}.log").open("w") as log:
            try:
                row["exit"] = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout, env=os.environ).returncode
            except subprocess.TimeoutExpired:
                row["exit"] = "timeout"
        row["wall_s"] = round(time.time() - row["start"], 1)
        rep = out / "report.json"
        if rep.exists():
            r = json.loads(rep.read_text())
            d = r.get("kicad_drc") or {}
            row.update(connections=r["connections"], unrouted=r["unrouted"], rounds=len(r["rounds"]), kicad=d.get("unconnected"),
                       routing_errors=d.get("routing_errors"), kept=r.get("kept_copper"), device=r.get("device"),
                       reasons=(r.get("open_reasons") or {}).get("by_category"), search_s=r.get("seconds"))
        if "unrouted" in row:
            tmp = done.with_suffix(".tmp")
            tmp.write_text(json.dumps(row))
            tmp.replace(done)
        else:  # no result: the next start of this command tries it again
            failed.append(name)
        print(f"{n}/{len(left)} {name}: {row.get('unrouted')} open, KiCad {row.get('kicad')}, {row.get('rounds')} rounds, "
              f"{row['wall_s']} s, exit {row['exit']}", flush=True)
    (a.runs / f"DONE.{a.which}").write_text(time.strftime("%Y-%m-%d %H:%M:%S") + f"\nfailed: {failed}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
