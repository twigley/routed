"""Compare two versions of the router on the same boards. Standard library only (the router runs in its own process).

    python scripts/compare_versions.py stages --out DIR OLD NEW board.kicad_pcb ...
    python scripts/compare_versions.py spread --out DIR OLD NEW board.kicad_pcb ... --budget 300 --seeds 5 [--drc]

OLD and NEW are folders with the source of a version (`git archive COMMIT | tar x -C FOLDER`). A folder `site` inside is
put on the path too (the compiled Rust core). Options for the router follow after commas: NAME=FOLDER,-c,none

stages: two negotiation rounds for each version, one minute or so for a board. It shows the first stage that differs:
rules, maps, jobs, pairs, round 0, round 1, and the nets whose clearance or width changed. The same stages in both mean
that the change does not touch this board's search.

spread: one run is not evidence, because a run repeats closely but any small change moves the result. So each version
routes the board with several orders of its connections (seeds), in turn. The output gives the mean and the spread of
the open connections, and how often chance alone gives such a difference (an exact permutation test).

A run that has a result in DIR is not repeated. docs/design/BENCHMARK_PROTOCOL.md says when to run this.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import statistics
import subprocess
import sys
from pathlib import Path

STAGES = ("rules", "maps", "jobs", "pairs", "round 0", "round 1")


def arm(text: str) -> tuple[str, Path, list[str]]:
    """'NAME=FOLDER,option,option' -> (name, folder, router options); the name is the folder's when none is given."""
    head, *options = text.split(",")
    name, _, folder = head.rpartition("=")
    path = Path(folder).resolve()
    if not any((path / n / "router" / "route.py").exists() for n in ("copperway", "pcbroute")):  # (pcbroute: the name before)
        raise SystemExit(f"{folder}: no copperway source there")
    return name or path.name, path, options


def run(a: tuple[str, Path, list[str]], board: Path, out: Path, budget: float, seed: int, rounds: int, drc: bool) -> dict:
    """One run in its own process: the stages, and the report if the run was not cut after `rounds`."""
    done = out.with_suffix(".json")
    if done.exists():
        return json.loads(done.read_text())
    out.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(a[1] / "site"), str(a[1])]))
    cmd = [sys.executable, "-P", str(Path(__file__).resolve()), "--child", str(seed), str(rounds), str(board), str(out),
           "--budget", str(budget), *a[2], *([] if drc else ["--no-drc"])]
    log = out.with_suffix(".log")
    with log.open("w") as f:
        code = subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=2 * budget + 900).returncode
    row = {"stages": {}, "code": code}
    for line in log.read_text(errors="replace").splitlines():
        if line.startswith("STAGE "):
            row["stages"].update(json.loads(line[6:]))
    report = out / "report.json"
    if report.exists():
        rep = json.loads(report.read_text())
        row.update(open=rep["unrouted"], kicad=(rep.get("kicad_drc") or {}).get("unconnected"),
                   rounds=sum("iter" in x for x in rep["rounds"]), coupled=rep.get("coupled"))
    if not (row["stages"] if rounds else report.exists()):
        raise SystemExit(f"{a[0]}: the run failed (exit code {code}), see {log}")
    done.write_text(json.dumps(row))
    return row


def first_difference(a: dict, b: dict) -> str | None:
    """The first stage whose result differs between two runs, or None."""
    return next((s for s in STAGES if a["stages"].get(s) != b["stages"].get(s)), None)


def changed_nets(a: dict, b: dict) -> list[str]:
    old, new = a["stages"].get("nets", {}), b["stages"].get("nets", {})
    return [f"{n}: {old.get(n)} -> {new.get(n)}" for n in sorted(set(old) | set(new)) if old.get(n) != new.get(n)]


def chance(a: list[float], b: list[float]) -> float:
    """The share of all ways to deal the results into two groups of these sizes whose means differ at least as much."""
    both, seen, hit = a + b, 0, 0
    want = abs(statistics.mean(a) - statistics.mean(b)) - 1e-9
    for pick in itertools.combinations(range(len(both)), len(a)):
        x = [both[i] for i in pick]
        y = [v for i, v in enumerate(both) if i not in pick]
        seen, hit = seen + 1, hit + (abs(statistics.mean(x) - statistics.mean(y)) >= want)
    return hit / seen


def summary(name: str, v: list) -> str:
    """The mean and the spread of the counts. None is a run with no count (KiCad's check gave none): it is named, and it is
    not a zero."""
    known = [x for x in v if x is not None]
    lost = len(v) - len(known)
    note = f", {lost} of {len(v)} runs have no KiCad count" if lost else ""
    if not known:
        return f"  {name:12} no KiCad count in any of {len(v)} runs: {v}"
    sd = f", standard deviation {statistics.stdev(known):.1f}" if len(known) > 1 else ""
    return f"  {name:12} mean {statistics.mean(known):.1f}{sd}, from {min(known)} to {max(known)}{note}: {v}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("stages", "spread"))
    ap.add_argument("old", type=arm)
    ap.add_argument("new", type=arm)
    ap.add_argument("boards", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--budget", type=float, default=300.0, help="seconds")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--drc", action="store_true", help="also run KiCad's check, and compare its count of open connections")
    a = ap.parse_args(argv)
    if a.old[0] == a.new[0]:
        ap.error("the two versions need different names (NAME=FOLDER)")
    differ = False
    for board in a.boards:
        print(board.stem, flush=True)
        go = lambda v, seed, rounds: run(v, board.resolve(), a.out / board.stem / f"{v[0]}-{a.mode}-{seed}",  # noqa: E731
                                         a.budget, seed, rounds, a.drc)
        if a.mode == "stages":
            x, y = go(a.old, 0, 2), go(a.new, 0, 2)
            at = first_difference(x, y)
            differ |= at is not None
            print("  the same stages" if at is None else f"  the first stage that differs: {at}")
            for line in changed_nets(x, y):
                print(f"  {line}")
            continue
        rows: dict[str, list] = {a.old[0]: [], a.new[0]: []}
        for seed in range(1, a.seeds + 1):  # in turn, and the order swaps: heat and other work hit both
            for v in ((a.old, a.new) if seed % 2 else (a.new, a.old)):
                rows[v[0]].append(go(v, seed, 0)["kicad" if a.drc else "open"])
        for name, v in rows.items():
            print(summary(name, v))
        known = [[x for x in v if x is not None] for v in rows.values()]
        if not all(known):
            print("  no chance value: a version has no count in any run", flush=True)
            continue
        p = chance(*known)
        differ |= p < 0.05
        print(f"  chance alone gives such a difference in {100 * p:.0f} % of cases: "
              + ("a real difference" if p < 0.05 else "no proof of a difference"), flush=True)
    return int(differ)


# --- in the process of the router, with the version under test on the path
def child(seed: int, rounds: int, args: list[str]) -> int:
    import hashlib
    import random

    from copperway.router import route as R  # (first: it loads torch in the right order)
    import numpy as np

    def digest(*items) -> str:
        h = hashlib.sha256()
        for x in items:
            h.update(np.ascontiguousarray(x).tobytes() if isinstance(x, np.ndarray) else repr(x).encode())
        return h.hexdigest()[:12]

    def paths(r) -> str:
        jobs = sorted(r.jobs, key=lambda j: (j["net"], j["src"].tobytes(), j["dst"].tobytes()))
        return digest(*[j["path"] if j["path"] is None else j["path"].astype(np.int32) for j in jobs])

    say = lambda **k: print("STAGE", json.dumps({n.replace("_", " "): v for n, v in k.items()}), flush=True)  # noqa: E731
    pairs_first, count = R.Router._pairs_first, 0

    def first(self, *a):
        b, g = self.b, self.g
        nets = {n: [round(b.rules.clr(n), 4), round(float(w), 4)] for n, w in zip(b.nets, self.width)}
        say(nets=nets, rules=digest(sorted(nets.items()), b.rules.track, b.rules.neck, b.rules.via_d, b.rules.via_drill),
            maps=digest(*[m.cpu().numpy() for m in (g.owner_t, g.owner_n, *g.owner_vs)]),
            jobs=digest(*[x for j in self.jobs for x in (j["net"], np.asarray(j["src"]), np.asarray(j["dst"]))]))
        if seed:  # another order of the connections; a pair's stay in their places
            pair = set(self.follow) | set(self.follow.values())
            at = [n for n, j in enumerate(self.jobs) if j["net"] not in pair]
            jobs = [self.jobs[n] for n in at]
            random.Random(seed).shuffle(jobs)
            for n, j in zip(at, jobs):
                self.jobs[n] = j
        pairs_first(self, *a)
        say(pairs=paths(self))

    def trace(stage, r):
        nonlocal count
        if stage == "round" and count < 2:
            say(**{f"round_{count}": paths(r)})
            count += 1
            if count == rounds:
                sys.stdout.flush()
                os._exit(0)

    R.Router._pairs_first, R.TRACE = first, trace
    return R.main(args)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        sys.exit(child(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]))
    sys.exit(main())
