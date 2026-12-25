"""Compare two wheels of the Rust core on one Nvidia PC: the same tracks, and is the new one as fast?

    python scripts/core_ab.py OLD.whl NEW.whl [--repeats 6] [--board BOARD.kicad_pcb ...] [--out FOLDER]

Run it with the Python of copperway, on a PC that does nothing else. Nothing is installed: each wheel is unpacked into FOLDER.
The wheels run in turn (old new, new old, old new ...), each time in a new process. A run that has a result is not repeated.
It takes about 15 to 40 minutes.

The rule, fixed before the first run. The new wheel is kept only if
1. all results are the same: the distances of the searches bit for bit, and the tracks of each board, in all runs of both wheels;
2. for each time below, the median of the new wheel is not above the median of the old one plus the spread of the old one
   (slowest minus fastest run). A spread above 10 % of the median decides nothing: the PC was too busy. Then run it again with
   another --out, or raise --repeats.
The times: the straight scans, the diagonal scans, a big search, many small searches, and the set-up, routing and repair of
each board. The boards have a fixed number of rounds (3), so that no time limit decides the result. No design rule check runs.

Exit code: 0 = keep, 1 = do not keep, 2 = not decided.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
NOISE = 0.10
BOARDS = (*(ROOT / "tests" / "fixtures" / p for p in ("pic_programmer/pic_programmer.kicad_pcb", "multichannel/multichannel_mixer-unrouted.kicad_pcb")),
          *(ROOT / "examples" / "boards" / n / f"{n}.kicad_pcb" for n in ("rp2040_4layer", "fpga_bga_6layer")))


def child(small: bool) -> dict:
    """The kernel times (ms) and a hash of each result, with the wheel in COPPERWAY_CORE_SITE."""
    import torch
    site = os.environ["COPPERWAY_CORE_SITE"]
    sys.path.insert(0, site)
    import amd_session as ses
    from copperway.router import core, grid
    pc = core.load()
    if pc is None or not Path(pc.__file__).resolve().is_relative_to(Path(site).resolve()):
        raise SystemExit(f"the core of this wheel does not start: {core.WHY or pc}")
    stream = torch.cuda.current_stream().cuda_stream
    ms, digest = {}, {}

    def timed(name, fn, runs=5):
        fn()  # (the first run warms up)
        ts = []
        for _ in range(runs):
            torch.cuda.synchronize()
            t = time.perf_counter()
            out = fn()
            torch.cuda.synchronize()
            ts.append(1000 * (time.perf_counter() - t))
        ms[name], digest[name] = round(statistics.median(ts), 3), hashlib.sha256(b"".join(x.cpu().numpy().tobytes() for x in out)).hexdigest()[:16]

    big, many, n = ((1, 2, 90, 70), (3, 2, 30, 40), 2) if small else ((2, 4, 1500, 1500), (24, 2, 90, 110), 40)
    D, C, CV = (x.to("cuda") for x in ses._case(big, 9))
    B, L, H, W = big

    def scans(dirs):
        def run():
            x, state = D.clone(), torch.zeros(5, dtype=torch.int32, device="cuda")
            for _ in range(n):
                for dy, dx in dirs:
                    pc.scan(x.data_ptr(), C.data_ptr(), state.data_ptr(), B * L, H, W, W + H - 1 if dx else W, dy, dx, stream)
            return [x]
        return run

    def search(case, times):
        d, c, cv = case

        def run():
            for _ in range(times):
                x = d.clone()
                grid.relax(x, c, cv[:, None], 5000, scan=True)
            return [x]
        return run
    timed("straight scans", scans([(1, 0), (-1, 0)]))
    timed("diagonal scans", scans([(1, 1), (1, -1), (-1, 1), (-1, -1)]))
    timed("big search", search((D, C, CV), 1 if small else 3))
    timed("small searches", search([x.to("cuda") for x in ses._case(many, 1)], n))
    return {"ms": ms, "hash": digest, "gpu": torch.cuda.get_device_name(0), "source": str(pc.source_hash())}


def judge(times: dict, results: dict) -> tuple[int, list[str]]:
    """times[name][wheel] = values, results[name][wheel] = hashes. Returns the exit code and one line for each finding."""
    lines, code = [], 0
    for name, r in results.items():
        if len(set(r["old"]) | set(r["new"])) != 1:
            lines.append(f"DIFFERENT RESULTS: {name}: old {sorted(set(r['old']))}, new {sorted(set(r['new']))}")
            code = 1
    for name, t in times.items():
        old, new, spread = statistics.median(t["old"]), statistics.median(t["new"]), max(t["old"]) - min(t["old"])
        word = "ok" if new <= old + spread else "SLOWER"
        if spread > NOISE * old:
            word = "TOO NOISY"
        lines.append(f"{word:<10} {name:<28} old {old:10.2f}  new {new:10.2f}  ({100 * (new / old - 1):+5.1f} %)  spread of old {spread:.2f}")
        code = 1 if word == "SLOWER" else max(code, 2) if word == "TOO NOISY" and code != 1 else code
    return code, lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--repeats", type=int, default=6)
    ap.add_argument("--board", type=Path, action="append", help="in place of the four standard boards")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--out", type=Path, default=ROOT / "core-ab")
    ap.add_argument("--small", action="store_true", help="tiny searches: only to test this script")
    a = ap.parse_args(argv)
    if a.repeats < 3:
        ap.error("a spread needs 3 repeats or more")
    out, sites = a.out.resolve(), {}
    for name, wheel in (("old", a.old), ("new", a.new)):
        mark = hashlib.sha256(wheel.read_bytes()).hexdigest()[:12]  # (another wheel gets other results)
        sites[name] = out / f"{name}-{mark}"
        if not (sites[name] / "site").exists():
            with zipfile.ZipFile(wheel) as z:
                z.extractall(sites[name] / "site")
        print(f"{name}: {wheel.name}, sha256 {mark}...", flush=True)
    boards = a.board or list(BOARDS)
    times, results, gpu, source = {}, {}, "?", {}

    def run(name, step, cmd):
        res = sites[name] / f"{step}.json"
        if not res.exists():
            env = {**os.environ, "COPPERWAY_CORE_SITE": str(sites[name] / "site"), "COPPERWAY_CORE": "1"}
            tmp = res.with_suffix(".tmp")
            with res.with_suffix(".log").open("w", encoding="utf-8") as f:
                code = subprocess.run([sys.executable, "-W", "ignore", *map(str, cmd(tmp))], env=env, stdout=f, stderr=subprocess.STDOUT, cwd=ROOT).returncode
            if code or not tmp.exists():
                raise SystemExit(f"STOPPED: {name} {step} failed, see {res.with_suffix('.log')}")
            tmp.replace(res)
        return json.loads(res.read_text(encoding="utf-8"))

    def add(name, what, value, digest):
        if value is not None:
            times.setdefault(what, {"old": [], "new": []})[name].append(value)
        results.setdefault(what, {"old": [], "new": []})[name].append(digest)
    for k in range(a.repeats):
        for name in (("old", "new"), ("new", "old"))[k % 2]:
            r = run(name, f"kernels-{k}", lambda tmp: [__file__, "--child", tmp, *(["--small"] if a.small else [])])
            gpu, source[name] = r["gpu"], r["source"]
            for what in r["ms"]:
                add(name, f"{what} (ms)", r["ms"][what], r["hash"][what])
            for b in boards:
                r = run(name, f"{b.stem}-{k}", lambda tmp: [ROOT / "scripts" / "amd_session.py", "--child", "route", tmp, "--board", b.resolve(),
                                                            "--out", sites[name] / "board", "--iters", a.rounds, "--budget", 36000, "--no-drc"])
                if r["path"] != "Rust core":
                    raise SystemExit(f"STOPPED: {b.stem} ran on another path: {r['path']}")
                add(name, f"{b.stem} (s)", r["timing_s"]["setup"] + r["timing_s"]["route_and_repair"], r["tracks"])
        print(f"repeat {k + 1} of {a.repeats} done", flush=True)
    code, lines = judge(times, results)
    if source["old"] == source["new"]:
        code, lines = 2, ["Both wheels have the same source: nothing to compare."]
    if source["new"] != str(__import__("amd_session").source_hash()):
        code, lines = 2, [*lines, "The new wheel does not fit the sources in this folder."]
    text = "\n".join([f"GPU: {gpu}, {a.repeats} repeats", *lines, "", "RESULT: " + ("KEEP the change", "DO NOT KEEP the change", "NOT DECIDED")[code]])
    print(text)
    (out / "result.txt").write_text(text + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    if "--child" in sys.argv:
        Path(sys.argv[2]).write_text(json.dumps(child("--small" in sys.argv)), encoding="utf-8")
        sys.exit(0)
    sys.exit(main())
