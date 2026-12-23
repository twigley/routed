"""Measure the pair width change: python run.py CORPUS OUT --old FOLDER --new FOLDER [--set short|full|smoke] [--dry-run]

CORPUS holds the development boards (<slug>/...kicad_pcb). It is only read: the boards are copied to OUT/boards. OLD and NEW
are the sources of the two versions, each with the compiled Rust core in `site` (run.sh makes them). First the boards without
a pair class width: both versions must go through the same stages. Then each board with 3 orders of the connections and 3
changed cost maps, old and new in turn, with KiCad's check. A run that has a result is not repeated, so the same command
goes on after a stop. OUT/DONE.<set> appears at the end. summary.py makes the table and the decision."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_versions as cv  # noqa: E402

RUNS = [("order", 1), ("order", 2), ("order", 3), ("cost", 1), ("cost", 2), ("cost", 3)]


def boards(which: str, group: str) -> list[str]:
    cfg = json.loads((HERE / "boards.json").read_text(encoding="utf-8"))
    return (cfg["short"][group] if which == "full" else []) + cfg[which][group]


def fetch(corpus: Path, out: Path, slug: str) -> Path:
    """A copy of the board with its project and rules, named after the slug."""
    dst = out / "boards" / slug / f"{slug}.kicad_pcb"
    if not dst.exists():
        rows = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
        name = Path(next(r for r in rows if r["slug"] == slug)["path_in_repo"]).name
        src = sorted((corpus / slug).rglob(name))[0]
        dst.parent.mkdir(parents=True, exist_ok=True)
        for ext in (".kicad_pro", ".kicad_dru", ".kicad_pcb"):  # (the board last: it says that the copy is complete)
            if src.with_suffix(ext).exists():
                shutil.copy(src.with_suffix(ext), dst.with_suffix(ext))
    return dst


def stages(arms, board: Path, out: Path) -> str | None:
    """The first stage that differs between the two versions, or None. A run that did not reach its last stage is no result:
    it would look like a difference. Always 300 s: with less, the clock can cut the pair pass."""
    rows = []
    for v in arms:
        row = cv.run(v, board, out / v[0], 300.0, 0, 2, False)
        if cv.STAGES[-1] not in row["stages"]:
            (out / v[0]).with_suffix(".json").unlink()
            raise SystemExit(f"{out / v[0]}: the run stopped before the end of the stages, see its log. Start again")
        rows.append(row)
    return cv.first_difference(*rows)


def cost_run(arm, board: Path, out: Path, budget: float, seed: int) -> None:
    """One run with changed costs (trials/escape/perturbed.py), saved like a run of compare_versions.py."""
    done = out.with_suffix(".json")
    if done.exists():
        return
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(arm[1] / "site"), str(arm[1])]))
    cmd = [sys.executable, "-P", str(HERE.parent / "escape" / "perturbed.py"), str(seed), str(board), str(out), "--budget", str(budget)]
    with out.with_suffix(".log").open("w") as log:
        code = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=2 * budget + 900).returncode
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))  # (no report: the run failed)
    done.write_text(json.dumps({"code": code, "open": rep["unrouted"], "kicad": (rep.get("kicad_drc") or {}).get("unconnected")}))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpus", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--old", type=Path, required=True)
    ap.add_argument("--new", type=Path, required=True)
    ap.add_argument("--set", choices=("short", "full", "smoke"), default="short", dest="which")
    ap.add_argument("--budget", type=float, default=300.0, help="seconds of search for each run")
    ap.add_argument("--allow-cpu", action="store_true", help="for a smoke test: do not stop when a run used no graphics card")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    a.out = a.out.resolve()
    arms = [cv.arm(f"old={a.old}"), cv.arm(f"new={a.new}")]
    runs = RUNS[2:4] if a.which == "smoke" else RUNS
    todo = [(b, kind, s, v) for b in boards(a.which, "wide") + boards(a.which, "narrow") for n, (kind, s) in enumerate(runs)
            for v in (arms if n % 2 else arms[::-1])]
    at = lambda b, kind, s, v: a.out / b / f"{v[0]}-{kind}-{s}"  # noqa: E731
    left = [t for t in todo if not at(*t).with_suffix(".json").exists()]
    none = json.loads((HERE / "boards.json").read_text(encoding="utf-8"))["none"][:1 if a.which == "smoke" else None]
    print(f"{a.which}: {len(none)} boards for the stages, {len(todo)} runs, {len(left)} left, at most "
          f"{len(left) * (a.budget + 90) / 3600:.1f} h", flush=True)
    if a.dry_run:
        print("\n".join(at(*t).relative_to(a.out).as_posix() for t in left))
        return 0
    same = {}
    for b in none:
        f = fetch(a.corpus, a.out, b)
        same[b] = stages(arms, f, a.out / "stages" / b)
        print(f"stages {b}: {same[b] or 'the same'}", flush=True)
    (a.out / "stages.json").write_text(json.dumps(same))
    failed = []
    for n, (b, kind, s, v) in enumerate(left, 1):
        f, out, t0 = fetch(a.corpus, a.out, b), at(b, kind, s, v), time.time()
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(out, ignore_errors=True)  # (what a stopped run left)
        try:
            cv.run(v, f, out, a.budget, s, 0, True) if kind == "order" else cost_run(v, f, out, a.budget, s)
        except (SystemExit, OSError, ValueError, subprocess.TimeoutExpired) as e:
            failed.append(out.relative_to(a.out).as_posix())
            print(f"{n}/{len(left)} {failed[-1]}: FAILED, {e}", flush=True)
            continue
        rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
        print(f"{n}/{len(left)} {out.relative_to(a.out).as_posix()}: {(rep.get('kicad_drc') or {}).get('unconnected')} open, "
              f"{rep['device']}, {time.time() - t0:.0f} s", flush=True)
        if not str(rep["device"]).startswith("cuda") and not a.allow_cpu:
            raise SystemExit("this run used no graphics card: check the machine (--allow-cpu for a smoke test)")
    (a.out / f"DONE.{a.which}").write_text(time.strftime("%Y-%m-%d %H:%M:%S") + f"\nfailed: {failed}\n")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
