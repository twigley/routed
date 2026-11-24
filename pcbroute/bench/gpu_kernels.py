"""M8: GPU kernel benchmarks (Arc XPU vs CPU). Each kernel is checked against its CPU reference, timed (median of
3 after a warm-up) at board-relevant sizes, and kept only if it wins. Writes pcbroute/bench/RESULTS.md.
Run on an otherwise idle machine:  python -m pcbroute.bench.gpu_kernels
"""
from __future__ import annotations

import statistics
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import torch

warnings.filterwarnings("ignore")
HAS_XPU = hasattr(torch, "xpu") and torch.xpu.is_available()
HAS_CUDA = torch.cuda.is_available()
GPU_DEVICES = ["cpu"] + (["xpu"] if HAS_XPU else []) + (["cuda"] if HAS_CUDA else [])
OUT = Path(__file__).parent / "RESULTS.md"


def _sync(dev):
    if dev == "xpu":
        torch.xpu.synchronize()
    elif dev == "cuda":
        torch.cuda.synchronize()


def _machine() -> str:
    import os
    import platform
    cpu = next((ln.split(":", 1)[1].strip() for ln in open("/proc/cpuinfo") if ln.startswith("model name")),
               platform.processor()) if Path("/proc/cpuinfo").exists() else platform.processor()
    gpus = ([torch.xpu.get_device_name(0)] if HAS_XPU else []) + ([torch.cuda.get_device_name(0)] if HAS_CUDA else [])
    return f"{cpu} ({os.cpu_count()} threads), {', '.join(gpus) or 'no GPU'}"


def timeit(fn, dev="cpu", reps=3) -> float:
    fn()
    _sync(dev)
    ts = []
    for _ in range(reps):
        t = time.perf_counter()
        fn()
        _sync(dev)
        ts.append(time.perf_counter() - t)
    return statistics.median(ts)


def bench_edt(rows):
    from scipy.ndimage import distance_transform_edt

    from ..grid.edt import edt
    rng = np.random.default_rng(0)
    for n in (256, 512, 1024):
        obs = rng.random((n, n)) < 0.02
        ref = distance_transform_edt(~obs)
        r = {"kernel": "EDT", "size": f"{n}x{n}", "scipy (CPU)": timeit(lambda: distance_transform_edt(~obs))}
        try:  # NVIDIA: CuPy ships an exact GPU EDT (the linear-time algorithm, PBA+)
            import cupy
            from cupyx.scipy.ndimage import distance_transform_edt as cp_edt
            g = cupy.asarray(~obs)
            got = cupy.asnumpy(cp_edt(g))
            assert np.allclose(got, ref), "cupy EDT mismatch"
            r["cupy (cuda)"] = timeit(lambda: cp_edt(g), "cuda")
        except ImportError:
            pass
        for dev in GPU_DEVICES:
            t = torch.as_tensor(obs, device=dev)
            got = edt(t).cpu().numpy()
            assert np.array_equal(np.round(got.astype(np.float64) ** 2), np.round(ref ** 2)), f"EDT mismatch {dev}"
            r[f"torch {dev}"] = timeit(lambda: edt(t), dev)
        rows.append(r)


def bench_sweep(rows):
    from ..grid import sweep_reference as ref
    from ..grid import sweep_torch
    rng = np.random.default_rng(0)
    for n in (64, 128, 256):
        cost = rng.integers(1, 4, size=(2, n, n)).astype(np.int64)
        cost[rng.random(cost.shape) < 0.15] = 0
        free = np.argwhere(cost > 0)
        src = [tuple(int(v) for v in free[0])]
        r = {"kernel": "sweep shortest paths (2 layers)", "size": f"{n}x{n}"}
        t0 = time.perf_counter()
        d_ref = ref.dijkstra(cost, src, 5000)
        r["Dijkstra heapq (CPU)"] = time.perf_counter() - t0
        if n <= 128:
            r["numpy sweep (CPU)"] = timeit(lambda: ref.sweep_shortest_paths(cost, src, 5000), reps=1)
        for dev in GPU_DEVICES:
            got, rounds = sweep_torch.sweep_shortest_paths(cost, src, 5000, device=dev)
            assert np.array_equal(got, d_ref), f"sweep mismatch {dev}"
            r[f"torch {dev}"] = timeit(lambda: sweep_torch.sweep_shortest_paths(cost, src, 5000, device=dev), dev, reps=1)
            r["rounds"] = rounds
        rows.append(r)


def bench_congestion(rows):
    rng = np.random.default_rng(0)
    for E, nnz, M in ((20_000, 200_000, 8), (200_000, 2_000_000, 8)):
        cols = rng.integers(0, E, nnz)
        vals = rng.random((M, nnz)).astype(np.float32)
        ref = np.stack([np.bincount(cols, weights=vals[m], minlength=E) for m in range(M)])
        r = {"kernel": "congestion (demand index_add)", "size": f"E={E}, nnz={nnz}, M={M}",
             "numpy bincount (CPU)": timeit(lambda: [np.bincount(cols, weights=vals[m], minlength=E) for m in range(M)])}
        for dev in GPU_DEVICES:
            c, v = torch.as_tensor(cols, device=dev), torch.as_tensor(vals, device=dev)
            f = lambda: torch.zeros((M, E), device=dev).index_add_(1, c, v)  # noqa: E731
            assert np.allclose(f().cpu().numpy(), ref, rtol=1e-4, atol=1e-3), f"congestion mismatch {dev}"
            r[f"torch {dev}"] = timeit(f, dev)
        rows.append(r)


def bench_planner(rows, board: Path | None):
    if board is None or not board.exists():
        return
    from ..planner import diffplan
    from ..planner.plan import plan_board
    for restarts in (4, 32):
        r = {"kernel": "planner optimise (300 iters)", "size": f"{board.parent.name[:24]}, M={restarts}"}
        for dev in GPU_DEVICES:
            hp = diffplan.Hyper(iters=300, stop_rel=0)
            out = plan_board(board, restarts=restarts, device=dev, hp=hp, python=sys.executable)  # warm
            ts = [plan_board(board, restarts=restarts, device=dev, hp=hp, python=sys.executable)["optimise_seconds"]
                  for _ in range(3)]
            r[f"torch {dev}"] = statistics.median(ts)
            r["connections"] = out["connections"]
        rows.append(r)


def main():
    rows: list[dict] = []
    board = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    bench_edt(rows)
    bench_sweep(rows)
    bench_congestion(rows)
    bench_planner(rows, board)
    lines = ["# M8 — GPU kernel benchmarks", "",
             f"Machine: {_machine()}; torch {torch.__version__}; "
             f"XPU available: {HAS_XPU}; CUDA available: {HAS_CUDA}. Median of 3 timed runs after a warm-up (seconds); every kernel was checked "
             "against its CPU reference first.", ""]
    verdicts = []
    for kernel in dict.fromkeys(r["kernel"] for r in rows):
        rs = [r for r in rows if r["kernel"] == kernel]
        cols = [c for c in rs[0] if c not in ("kernel", "size", "rounds", "connections")]
        lines += [f"## {kernel}", "", "| size | " + " | ".join(cols) + " | best GPU speed-up vs best CPU |",
                  "|---|" + "---|" * (len(cols) + 1)]
        wins = []
        for r in rs:
            gpu_cols = [c for c in cols if "xpu" in c or "cuda" in c]
            cpu_best = min(v for c, v in r.items() if c in cols and c not in gpu_cols)
            gpu_best = min((r[c] for c in gpu_cols if c in r), default=None)
            sp = cpu_best / gpu_best if gpu_best else None
            wins.append(sp is not None and sp > 1.0)
            lines.append(f"| {r['size']} | " + " | ".join(f"{r.get(c, float('nan')):.4f}" for c in cols) +
                         f" | {'' if sp is None else f'{sp:.2f}x'} |")
        keep = all(wins[-1:]) and any(wins)
        verdicts.append((kernel, keep))
        lines += ["", f"**Verdict: {'keep the XPU path (wins at the largest size)' if keep else 'CPU path (XPU does not win)'}**", ""]
    lines += ["## Summary", ""] + [f"- {k}: {'XPU' if v else 'CPU'}" for k, v in verdicts]
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
