"""Apple-silicon (MPS) smoke test. UNTESTED on a Mac; nothing imports this. Run from the repo root:
    python scripts/mps_smoke.py [--budget SEC] [--max-n 100000000] [--skip-route]
Runs every torch op the router uses on mps vs cpu at 100 / 1e4 / 1e6 (/ 1e8 if the unified memory looks big enough)
elements, reports mismatches, errors, CPU-fallback warnings and timings, then routes tests/fixtures/si/si.kicad_pcb with
--device mps and --device cpu. Without mps it says so and only does the CPU parts. Ends with a copy-pasteable summary.
See docs/platforms/APPLE_MPS.md for what each op is expected to do. Exit 0 = no mismatch / error / failed route."""
import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")  # before the torch import (see pcbroute/router/mps_env.py)

import torch  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--budget", type=float, default=120.0, help="seconds per route")
ap.add_argument("--max-n", type=int, default=100_000_000)
ap.add_argument("--skip-route", action="store_true")
a = ap.parse_args()

MPS = getattr(torch.backends, "mps", None)
built, avail = bool(MPS and MPS.is_built()), bool(MPS and MPS.is_available())
print(f"torch {torch.__version__} | {platform.platform()} | {platform.machine()} | mps built={built} available={avail}")
summary = {"torch": torch.__version__, "platform": platform.platform(), "mps_available": avail, "ops": {}, "route": {}}
if not avail:
    print("mps not available: running the CPU-only parts (ops on cpu twice to test this script, then the cpu route)")
DEV = "mps" if avail else "cpu"


def sync(d):
    if d == "mps":
        torch.mps.synchronize()


def inputs(n):
    g = torch.Generator().manual_seed(0)
    m = torch.rand(n, generator=g) < 0.4
    cnt = torch.randint(0, 5, (max(n // 4, 1),), generator=g)
    idx = torch.randint(0, n, (n,), generator=g)
    return dict(f=torch.rand(n, generator=g) * 100, m=m, cnt=cnt, idx=idx, k=torch.randint(0, 1000, (n,), generator=g),
                side=int(n ** 0.5) or 1)


# name -> fn(x: dict of tensors on the device) -> tensor or tuple; the router call sites are in docs/platforms/APPLE_MPS.md
OPS = {
    "nonzero": lambda x: x["m"].nonzero(),
    "nonzero(as_tuple)": lambda x: x["m"][: x["side"] ** 2].view(x["side"], -1).nonzero(as_tuple=True),
    "bool-mask index": lambda x: x["f"][x["m"]],
    "bool-mask setitem": lambda x: x["f"].clone().index_put_((x["m"],), torch.tensor(-1.0, device=x["f"].device)),
    "unique": lambda x: torch.unique(x["k"]),
    "repeat_interleave(tensor counts)": lambda x: torch.repeat_interleave(torch.arange(len(x["cnt"]), device=x["cnt"].device), x["cnt"]),
    "repeat_interleave(int)": lambda x: x["k"][:1000].repeat_interleave(7),
    "bincount": lambda x: torch.bincount(x["k"], minlength=1000),
    "sort": lambda x: torch.sort(x["f"])[0],
    "argsort stable": lambda x: torch.argsort(x["k"], stable=True),
    "cumsum": lambda x: torch.cumsum(x["k"], 0),
    "gather": lambda x: x["f"][: x["side"] ** 2].view(x["side"], -1).gather(1, x["idx"][: x["side"]].view(-1, 1) % x["side"]),
    "index_add_ (float, duplicates)": lambda x: torch.zeros(1000, device=x["f"].device).index_add_(0, x["k"], torch.ones(len(x["k"]), device=x["f"].device)),
    "index_put_ accumulate (3 idx)": lambda x: torch.zeros(10, 10, 10, device=x["f"].device).index_put_(
        (x["k"] % 10, x["k"] // 10 % 10, x["k"] // 100 % 10), torch.ones(len(x["k"]), device=x["f"].device), accumulate=True),
    "min/max/amin": lambda x: (x["f"].amin(), x["f"].max(), x["f"].view(-1)[: x["side"] ** 2].view(1, 1, x["side"], -1).amin(1)),
    "minimum + add out=": lambda x: torch.minimum(x["f"], torch.add(x["f"], 1.0, out=torch.empty_like(x["f"]))),
    "F.pad inf": lambda x: torch.nn.functional.pad(x["f"][: x["side"] ** 2].view(1, 1, x["side"], -1), (1, 1, 1, 1), value=float("inf")),
    "max_pool2d": lambda x: torch.nn.functional.max_pool2d(x["f"][: x["side"] ** 2].view(1, 1, x["side"], -1), 5, 1, 2),
    "avg_pool2d": lambda x: torch.nn.functional.avg_pool2d(x["f"][: x["side"] ** 2].view(1, 1, x["side"], -1)[:, :, : x["side"] // 4 * 4, : x["side"] // 4 * 4], 4),
    "where / isfinite / any / all": lambda x: (torch.where(torch.isfinite(x["f"]), x["f"], 0.0), torch.isfinite(x["f"]).all(), x["m"].any()),
    "int16/uint8/bool/int64 casts": lambda x: (x["k"].to(torch.int16), x["m"].to(torch.uint8), x["f"].to(torch.int64), ~x["m"]),
    "torch.equal (device)": lambda x: torch.tensor(torch.equal(x["f"], x["f"].clone())),
    "masked_fill_ inf": lambda x: x["f"].clone().masked_fill_(x["m"], float("inf")),
}
BIG_OPS = {"sort", "argsort stable", "unique", "cumsum"}  # not run at 1e8 (memory / time)


def run(op, d, n, x):
    xd = {k: (v.to(d) if torch.is_tensor(v) else v) for k, v in x.items()}
    sync(d)
    t = time.perf_counter()
    r = OPS[op](xd)
    sync(d)
    return r, time.perf_counter() - t


def same(r, c):
    r, c = (r if isinstance(r, tuple) else (r,)), (c if isinstance(c, tuple) else (c,))
    if len(r) != len(c):
        return False, "arity"
    worst = 0.0
    for p, q in zip(r, c):
        p, q = p.cpu(), q.cpu()
        if p.shape != q.shape or p.dtype != q.dtype:
            return False, f"shape/dtype {tuple(p.shape)}{p.dtype} vs {tuple(q.shape)}{q.dtype}"
        if p.is_floating_point():
            fin = torch.isfinite(q)
            if not torch.equal(torch.isfinite(p), fin):
                return False, "finite pattern differs"
            if fin.any():
                worst = max(worst, float((p[fin] - q[fin]).abs().max()))
        elif not torch.equal(p, q):
            return False, f"{int((p != q).sum())} of {p.numel()} entries differ"
    return True, "exact" if worst == 0 else f"max abs diff {worst:.3g}"


sizes = [100, 10_000, 1_000_000]
if avail and a.max_n >= 100_000_000:
    mem = torch.mps.recommended_max_memory() if hasattr(torch.mps, "recommended_max_memory") else 0
    if mem >= 24 * 2 ** 30:
        sizes.append(100_000_000)
    else:
        print(f"skipping 1e8 (recommended max memory {mem / 2 ** 30:.1f} GiB < 24; raise nothing, just a safety margin)")
bad = []
print(f"\n{'op':34} {'n':>9}  result            cpu_ms   dev_ms  note")
for n in sizes:
    x = inputs(n)
    for op in OPS:
        if n > 1_000_000 and op in BIG_OPS:
            continue
        note, res = "", "ok"
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            try:
                c, tc = run(op, "cpu", n, x)
                r, td = run(op, DEV, n, x)
                ok, info = same(r, c)
                res = info if ok else f"MISMATCH {info}"
                if not ok:
                    bad.append((op, n, info))
            except Exception as e:  # noqa: BLE001
                tc = td = float("nan")
                res = "ERROR " + repr(e)[:70]
                bad.append((op, n, res))
        fb = [str(m.message)[:60] for m in w if "fall" in str(m.message).lower() and "cpu" in str(m.message).lower()]
        if fb:
            note = "CPU FALLBACK"
        print(f"{op:34} {n:>9}  {res[:17]:17} {tc * 1e3:8.2f} {td * 1e3:8.2f}  {note}")
        summary["ops"].setdefault(op, {})[n] = {"result": res, "fallback": bool(fb), "dev_ms": round(td * 1e3, 2), "cpu_ms": round(tc * 1e3, 2)}

route_ok = True
if not a.skip_route:
    board = ROOT / "tests/fixtures/si/si.kicad_pcb"
    env = dict(os.environ, PYTORCH_ENABLE_MPS_FALLBACK="1")
    for dev in (["mps"] if avail else []) + ["cpu"]:
        out = tempfile.mkdtemp(prefix=f"mps_smoke_{dev}_")
        t = time.monotonic()
        p = subprocess.run([sys.executable, "-m", "pcbroute.router.route", str(board), out, "--device", dev, "--budget", str(a.budget),
                            "--no-drc"], cwd=ROOT, capture_output=True, text=True, env=env)
        el = time.monotonic() - t
        if p.returncode:
            route_ok = False
            summary["route"][dev] = {"error": p.stderr[-400:]}
            print(f"\nroute --device {dev}: FAILED\n{p.stderr[-800:]}")
            continue
        rep = json.loads(p.stdout.strip().splitlines()[-1])
        summary["route"][dev] = {k: rep.get(k) for k in ("connections", "unrouted", "segments", "vias", "total_s")} | {
            "relax_iters": rep.get("profile", {}).get("relax_iters"), "wall_s": round(el, 1),
            "fallback_warnings": p.stderr.lower().count("fall back")}
        print(f"\nroute --device {dev}: {summary['route'][dev]}")
    if avail and "cpu" in summary["route"] and "unrouted" in summary["route"].get("mps", {}):
        m, c = summary["route"]["mps"], summary["route"]["cpu"]
        print("mps vs cpu: unrouted", m["unrouted"], "/", c["unrouted"], "| segments", m["segments"], "/", c["segments"],
              "| vias", m["vias"], "/", c["vias"], "| time", m["wall_s"], "s /", c["wall_s"], "s")
        route_ok &= m["unrouted"] <= c["unrouted"]

fb_ops = sorted(o for o, v in summary["ops"].items() if any(e["fallback"] for e in v.values()))
print("\n=== VERDICT ===")
if not avail:
    print("mps not available here (not a Mac with Apple silicon + macOS 15+, or a torch build without MPS): nothing was tested on a GPU.")
else:
    print("ops that fell back to the CPU:", ", ".join(fb_ops) or "none seen")
    print("mismatches / errors:", len(bad), "-", "; ".join(f"{o}@{n}: {i}" for o, n, i in bad[:6]) or "none")
    print("route:", "ok" if route_ok else "PROBLEM", "(a GPU route not faster than the cpu one is expected: docs/platforms/APPLE_MPS.md)")
print("\n=== COPY THIS BACK ===")
print(json.dumps(summary, separators=(",", ":")))
sys.exit(1 if (bad and avail) or not route_ok else 0)
