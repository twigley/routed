"""Benchmark the numba CPU scans against the plain CPU relaxation. Run from the repo root (needs `pip install numba`):
    python scripts/cpu_scan_bench.py [--board PATH ...] [--budget 300] [--repeat 2] [--device cpu]
Routes tests/fixtures/si and ecc83 (plus any --board) with PCBROUTE_CPU_SCAN=0 (plain) and =1 (numba), in subprocesses.
The first numba run uses an empty numba cache (cold: includes compiling), the next ones the filled cache (warm).
Checks that both modes give the same routes (segments / vias lines of the output boards) and the same counters, prints a
table and a copy-pasteable JSON summary. Keep the machine otherwise idle while it runs. Exit 0 = identical results."""
import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--board", action="append", default=[], help="extra board(s); default: the si and ecc83 fixtures")
ap.add_argument("--budget", type=float, default=300.0)
ap.add_argument("--repeat", type=int, default=2, help="runs per mode (numba: the first is cold)")
ap.add_argument("--device", default="cpu")
a = ap.parse_args()
boards = [str(ROOT / "tests/fixtures/si/si.kicad_pcb"), str(ROOT / "tests/fixtures/ecc83/ecc83-pp.kicad_pcb")] + a.board
env0 = {**os.environ, "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}

try:
    import numba
    print(f"numba {numba.__version__}, {numba.config.NUMBA_NUM_THREADS} threads, {os.cpu_count()} cpus")
except ImportError:
    sys.exit("numba is not installed: pip install numba")
print(f"{platform.platform()} | {platform.machine()} | python {platform.python_version()}")


def routes(path):  # the output board's tracks and vias, without uuids (the router writes a project folder)
    t = next(Path(path).glob("*.kicad_pcb")).read_text()
    return sorted(re.sub(r"\(uuid [^)]*\)", "", m) for m in re.findall(r"\((?:segment|via)\b[^\n]*", t))


def run(board, mode, cache, out):
    env = {**env0, "PCBROUTE_CPU_SCAN": mode, "NUMBA_CACHE_DIR": cache}
    cmd = [sys.executable, "-m", "pcbroute.router.route", board, out, "--device", a.device, "--budget", str(a.budget)]
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, cwd=ROOT)
    js = [ln for ln in p.stdout.splitlines() if ln.startswith('{"connections"')]
    if p.returncode or not js:
        sys.exit(f"route failed ({board}, scans={mode}):\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}")
    r = json.loads(js[-1])
    d = r.get("kicad_drc") or {}
    return dict(seconds=r["seconds"], segments=r["segments"], vias=r["vias"], unrouted=r["unrouted"],
                relax_iters=r["profile"]["relax_iters"], drc_errors=d.get("errors"), routing_errors=d.get("routing_errors"),
                numba_on="cpu scans: numba" in p.stdout)


summary, same = {}, True
with tempfile.TemporaryDirectory() as tmp:
    cache = os.path.join(tmp, "numba_cache")  # fresh: the first numba run compiles
    for board in boards:
        name = Path(board).stem
        res, outs = {}, {}
        for mode, label in (("0", "plain"), ("1", "numba")):
            for k in range(a.repeat):
                out = os.path.join(tmp, f"{name}_{label}{k}")
                r = run(board, mode, cache, out)
                tag = label if label == "plain" else ("numba cold" if k == 0 and board == boards[0] else "numba warm")
                res.setdefault(tag, []).append(r)
                outs.setdefault(label, routes(out))
                print(f"{name:14s} {tag:11s} {r['seconds']:7.1f} s  segments {r['segments']} vias {r['vias']} unrouted {r['unrouted']} "
                      f"relax_iters {r['relax_iters']} drc_errors {r['drc_errors']}")
        a0, b0 = res["plain"][0], (res.get("numba warm") or res["numba cold"])[0]
        ident = outs["plain"] == outs["numba"]
        keys = ("segments", "vias", "unrouted", "drc_errors")
        same &= ident and all(a0[k] == b0[k] for k in keys)
        best = lambda rs: min(x["seconds"] for x in rs)  # noqa: E731
        summary[name] = dict(plain_s=best(res["plain"]), numba_s=best(res.get("numba warm") or res["numba cold"]),
                             numba_cold_s=res.get("numba cold", [{}])[0].get("seconds"), identical_routes=ident,
                             rounds_plain=a0["relax_iters"], rounds_numba=b0["relax_iters"], numba_on=b0["numba_on"])
        print(f"{name}: identical routes: {ident}; speedup x{summary[name]['plain_s'] / summary[name]['numba_s']:.1f}")
print("SUMMARY " + json.dumps(dict(platform=platform.platform(), machine=platform.machine(), numba=numba.__version__,
                                  threads=numba.config.NUMBA_NUM_THREADS, boards=summary, all_identical=same)))
sys.exit(0 if same else 1)
