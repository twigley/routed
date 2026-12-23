"""Measure the two pair changes together: python run.py CORPUS OUT --old FOLDER --new FOLDER [--smoke] [--dry-run]

CORPUS holds the development boards (<slug>/...kicad_pcb and manifest.json). It is only read: the boards are copied to
OUT/boards. OLD and NEW are the sources of the two versions, each with the compiled Rust core in `site` (run.sh makes them).
First the boards that cannot change: both versions must go through the same stages. Then each board with 3 orders of the
connections, old and new in turn, with KiCad's check. A run that has a result is not repeated, so the same command goes on
after a stop. OUT/DONE appears at the end. summary.py makes the table and the decision."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_versions as cv  # noqa: E402

CFG = json.loads((HERE / "boards.json").read_text(encoding="utf-8"))
ORDERS = (1, 2, 3)


def fetch(corpus: Path, out: Path, slug: str) -> Path:
    """A copy of the board with its project and rules, named after the slug. A sample board comes from examples/boards."""
    dst = out / "boards" / slug / f"{slug}.kicad_pcb"
    if not dst.exists():
        src = ROOT / "examples" / "boards" / slug / f"{slug}.kicad_pcb"
        if not src.exists():
            rows = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
            name = Path(next(r for r in rows if r["slug"] == slug)["path_in_repo"]).name
            src = sorted((corpus / slug).rglob(name))[0]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if (src.parent / "rules.yaml").exists():
            shutil.copy(src.parent / "rules.yaml", dst.parent)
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpus", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--old", type=Path, required=True)
    ap.add_argument("--new", type=Path, required=True)
    ap.add_argument("--budget", type=float, default=300.0, help="seconds of search for each run")
    ap.add_argument("--smoke", action="store_true", help="one board and one order, also without a graphics card")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    a.out = a.out.resolve()
    arms = [cv.arm(f"old={a.old}"), cv.arm(f"new={a.new}")]
    boards, orders, same = (["rp2040_4layer"], ORDERS[:1], CFG["same"][:1]) if a.smoke else (CFG["measure"], ORDERS, CFG["same"])
    at = lambda b, s, v: a.out / b / f"{v[0]}-{s}"  # noqa: E731
    todo = [(b, s, v) for b in boards for s in orders for v in (arms if s % 2 else arms[::-1])]
    left = [t for t in todo if not at(*t).with_suffix(".json").exists()]
    print(f"{len(same)} boards for the stages, {len(todo)} runs, {len(left)} left, about {len(left) * (a.budget + 60) / 3600:.1f} h at most",
          flush=True)
    if a.dry_run:
        print("\n".join(at(*t).relative_to(a.out).as_posix() for t in left))
        return 0
    found = {}
    for b in same:
        found[b] = stages(arms, fetch(a.corpus, a.out, b), a.out / "stages" / b)
        print(f"stages {b}: {found[b] or 'the same'}", flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "stages.json").write_text(json.dumps(found))
    failed = []
    for n, (b, s, v) in enumerate(left, 1):
        f, out, t0 = fetch(a.corpus, a.out, b), at(b, s, v), time.time()
        rules = f.parent / "rules.yaml"
        shutil.rmtree(out, ignore_errors=True)  # (what a stopped run left)
        try:
            cv.run((*v[:2], ["-c", str(rules)] if rules.exists() else []), f, out, a.budget, s, 0, True)
        except (SystemExit, OSError, ValueError, subprocess.TimeoutExpired) as e:
            failed.append(out.relative_to(a.out).as_posix())
            print(f"{n}/{len(left)} {failed[-1]}: FAILED, {e}", flush=True)
            continue
        rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
        print(f"{n}/{len(left)} {out.relative_to(a.out).as_posix()}: {(rep.get('kicad_drc') or {}).get('unconnected')} open, "
              f"{rep['device']}, {time.time() - t0:.0f} s", flush=True)
        if not str(rep["device"]).startswith("cuda") and not a.smoke:
            raise SystemExit("this run used no graphics card: check the machine")
    (a.out / "DONE").write_text(time.strftime("%Y-%m-%d %H:%M:%S") + f"\nfailed: {failed}\n")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
