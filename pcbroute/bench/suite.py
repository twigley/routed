"""Repeatable A/B benchmark: every case x variant x seed through `pcbroute auto`, results appended to
results.jsonl (re-running resumes), summary.md with mean / spread / clean count per case and variant.

    python -m pcbroute.bench.suite suite.yaml out_dir [--dry-run]
    PYTHONPATH=<frozen copy> python -P -m pcbroute.bench.suite ...   # pin the code (-P: else the repo's copy wins)

suite.yaml:
  seeds: [0, 1, 2]
  cases:                                 # ${VAR} expands from the environment; KICAD_DEMOS is found if unset
    - {name: ecc83, input: "${KICAD_DEMOS}/ecc83/ecc83-pp.kicad_sch", args: [-c, none], budget: 10m}
    - {name: dual_hand, input: board.kicad_pcb, args: [...], budget: 30m, env: {PCBROUTE_REFILL_POURS: "1"}}
  variants:
    - {name: base}
    - {name: no_escape, env: {PCBROUTE_PLACE_ESCAPE: "0"}, schematic_only: true, cases: [dual_sch]}
"""
from __future__ import annotations

import glob
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import yaml


def _demos() -> str:
    for d in ["/usr/share/kicad/demos", *sorted(glob.glob("/mnt/c/Program Files/KiCad/*/share/kicad/demos"))[::-1]]:
        if Path(d).exists():
            return d
    return ""


def _expand(v, env: dict):
    if isinstance(v, str):
        return os.path.expandvars(v) if "$" in v else v
    if isinstance(v, list):
        return [_expand(x, env) for x in v]
    return v


def outcome(out: Path) -> dict:
    """unrouted / drv / clean / board size from an auto output folder (board or schematic input)."""
    r = json.loads((out / "report.json").read_text())
    if "attempts" in r:  # schematic input: the best attempt
        b = r.get("best") or {}
        w, h = (b.get("outline_mm") or [None, None])
        return {"unrouted": b.get("unrouted"), "drv": b.get("drv"), "clean": bool(b.get("clean")),
                "area_mm2": round(w * h, 1) if w else None, "util": b.get("util"),
                "kicad_errors": (b.get("kicad_cli") or {}).get("errors"), "practice": b.get("practice")}
    return {"unrouted": r.get("unrouted"), "drv": r.get("drv"), "clean": bool(r.get("clean_pass")),
            "area_mm2": None, "kicad_errors": (r.get("kicad_cli") or {}).get("errors"),
            "practice": (r.get("practice") or {}).get("counts")}


def summarise(rows: list[dict]) -> str:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["case"], r["variant"]), []).append(r)
    lines = ["| case | variant | runs | unrouted mean | sd | min | max | clean | board mm^2 | must / should |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for (case, var), rs in sorted(groups.items()):
        pr = [r["practice"] for r in rs if r.get("practice")]  # good-practice breaches (verify/practice.py)
        prc = f"{statistics.mean(p['must'] for p in pr):.1f} / {statistics.mean(p['should'] for p in pr):.1f}" if pr else "-"
        u = [r["unrouted"] for r in rs if r.get("unrouted") is not None]
        a = [r["area_mm2"] for r in rs if r.get("area_mm2")]
        lines.append(f"| {case} | {var} | {len(rs)} | {statistics.mean(u):.1f} | "
                     f"{statistics.stdev(u) if len(u) > 1 else 0:.1f} | {min(u)} | {max(u)} | "
                     f"{sum(r['clean'] for r in rs)}/{len(rs)} | {f'{statistics.mean(a):.0f}' if a else '-'} | {prc} |" if u else
                     f"| {case} | {var} | {len(rs)} | - | - | - | - | 0/{len(rs)} | - | {prc} |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    suite, out = Path(argv[0]), Path(argv[1])
    dry = "--dry-run" in argv
    os.environ.setdefault("KICAD_DEMOS", _demos())
    cfg = yaml.safe_load(suite.read_text())
    out.mkdir(parents=True, exist_ok=True)
    res = out / "results.jsonl"
    done = {(r["case"], r["variant"], r["seed"]) for r in map(json.loads, res.read_text().splitlines())} if res.exists() else set()
    exe = str(Path(sys.executable).with_name("pcbroute"))
    for seed in cfg.get("seeds", [0]):  # seed-major: a partial run already covers every case and variant
        for case in cfg["cases"]:
            for var in cfg.get("variants", [{"name": "base"}]):
                inp = _expand(case["input"], os.environ)
                if var.get("schematic_only") and not inp.endswith(".kicad_sch"):
                    continue
                if var.get("cases") and case["name"] not in var["cases"]:  # a feature A/B only where it applies
                    continue
                key = (case["name"], var["name"], seed)
                if key in done:
                    continue
                run_dir = out / case["name"] / var["name"] / f"s{seed}"
                cmd = [exe, "auto", inp, "-o", str(run_dir), "--seed", str(seed), "--budget", case.get("budget", "15m"),
                       *_expand(case.get("args", []), os.environ), *var.get("args", [])]
                env = {**os.environ, **{k: str(v) for k, v in {**case.get("env", {}), **var.get("env", {})}.items()}}
                print(" ".join(cmd), flush=True)
                if dry:
                    continue
                t = time.monotonic()
                p = subprocess.run(cmd, env=env, capture_output=True, text=True)
                (run_dir).mkdir(parents=True, exist_ok=True)
                (run_dir / "run.log").write_text(p.stdout + p.stderr)
                try:
                    row = outcome(run_dir)
                except (OSError, ValueError, KeyError) as e:
                    row = {"unrouted": None, "error": f"{type(e).__name__}: {e}"}
                row.update(case=case["name"], variant=var["name"], seed=seed, seconds=round(time.monotonic() - t))
                with res.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                print("  ->", row, flush=True)
    rows = [json.loads(x) for x in res.read_text().splitlines()] if res.exists() else []
    (out / "summary.md").write_text(summarise(rows))
    print(summarise(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
