"""The AMD test session: every check in order, each in its own process with a time limit. Start it with scripts/amd_run.sh.
The Triton path comes first. The steps of the HIP core (names with "core" or "-hip") come after it and depend on it nowhere.

    python scripts/amd_session.py short|long [--device cpu] [--fresh] [--steps ID ...] [--minutes N]
    python scripts/amd_session.py --files-id                             # names this version of the code, also without git
    python scripts/amd_session.py --check-wheel FILE                     # is this Rust core built from these sources
    python scripts/amd_session.py --pack-boards CORPUS boards.tar.gz     # the 43 benchmark boards, for the long mode

A step writes its result at once to amd-results/<commit>-<device>/<step>/, and a failed step does not stop the later
ones. A second start skips the steps that passed. The session ends with summary.md and a tar file. It uploads nothing.
--device cpu tries the script itself on a machine without an AMD GPU. See docs/platforms/AMD_ROCM_PLAN.md.
"""
from __future__ import annotations

import argparse
import functools
import getpass
import hashlib
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from _route_run import read_report  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
CORPUS = ROOT / ".work" / "corpus"
BOARDS_TSV = ROOT / "scripts" / "amd_boards.tsv"
SMALL = {"ecc83": FIXTURES / "ecc83_k10" / "ecc83-pp.kicad_pcb", "si": FIXTURES / "si" / "si.kicad_pcb",
         "pic_programmer": FIXTURES / "pic_programmer" / "pic_programmer.kicad_pcb"}
MEDIUM = {"multichannel": FIXTURES / "multichannel" / "multichannel_mixer-unrouted.kicad_pcb"}
WINDOWS = sys.platform == "win32"
GRAPH_RESERVE_S = 900  # kept free at the end of the session for the graph capture steps


# ---------------------------------------------------------------- the checks (each runs in a child process)
def _dev(a):
    import torch
    return torch.device(a.device)


def _sync(dev):
    import torch
    if dev.type in ("cuda", "xpu"):
        getattr(torch, dev.type).synchronize()


def child_ping(a) -> dict:
    """Does the GPU answer at all."""
    import torch
    x = torch.ones(1000, device=_dev(a)).sum().item()
    return {"ok": x == 1000}


CONV = "convolution (MIOpen)"


def child_card(a) -> dict:
    """A quick check of the card, one small job after another. It writes down each job before it starts it, so that a hang or a
    crash has a name. Each result is compared with the CPU."""
    import torch
    import torch.nn.functional as F
    t0, out = time.perf_counter(), {"ok": False, "done": [], "job": "", "hsa_override": os.environ.get("HSA_OVERRIDE_GFX_VERSION")}
    dev = _dev(a)

    def job(name, fn):
        out["job"] = name
        a.result.write_text(json.dumps(out), encoding="utf-8")
        t = time.perf_counter()
        good = fn()
        out["done"].append([name, round(time.perf_counter() - t, 1)])
        print(f"{name}: {'ok' if good else 'WRONG'}, {out['done'][-1][1]} s", flush=True)
        if not good:
            raise ArithmeticError(f"wrong numbers from: {name}")
    if not torch.cuda.is_available() and a.device != "cpu":
        return {**out, "job": "find the card", "error": "PyTorch sees no card", "cuda_available": False}
    if a.device != "cpu":
        p = torch.cuda.get_device_properties(0)
        out.update(name=torch.cuda.get_device_name(0), arch=getattr(p, "gcnArchName", "?"), memory_gb=round(p.total_memory / 2**30, 1), cuda_available=True)
    g = torch.Generator().manual_seed(0)
    A, v = torch.rand(512, 512, generator=g), torch.randint(0, 999, (100_000,), generator=g)
    x = (torch.rand(1, 1, 200, 300, generator=g) < 0.1).float()
    job("first kernel", lambda: torch.ones(1000, device=dev).sum().item() == 1000)
    job("PyTorch kernels", lambda: torch.equal(torch.unique(v.to(dev)).cpu(), torch.unique(v)) and torch.equal(F.max_pool2d(x.to(dev), 9, 1, 4).cpu(), F.max_pool2d(x, 9, 1, 4)))
    job("matrix product (rocBLAS)", lambda: torch.allclose((A.to(dev) @ A.to(dev)).cpu(), A @ A, rtol=1e-4))
    from copperway.router import sweep
    if sweep.triton is not None and a.device != "cpu":
        def scan():
            D = torch.full((1, 1, 4, 4), float("inf"), device=dev)
            D[0, 0, 0, 0] = 0
            for _ in range(6):
                sweep.relax(D, torch.ones_like(D), torch.zeros(1, dtype=torch.int32, device=dev), {})
            return abs(D[0, 0, 3, 3].item() - 3 * 2 ** 0.5) < 1e-4
        job("our Triton kernel", scan)
    if a.device != "cpu":  # the compiled core can fail alone: the long test then runs without it
        out["job"] = "our compiled core"
        a.result.write_text(json.dumps(out), encoding="utf-8")
        t, why = time.perf_counter(), _load_core()
        out["core"] = why or f"ok, {time.perf_counter() - t:.1f} s"
        print(f"our compiled core: {out['core']}", flush=True)
    # last: MIOpen compiles this kernel on the PC the first time. That can need a minute on a slow processor
    job(CONV, lambda: torch.equal(F.conv2d(x.to(dev), torch.ones(1, 1, 15, 15, device=dev)).cpu().round(), F.conv2d(x, torch.ones(1, 1, 15, 15)).round()))
    return {**out, "ok": True, "job": "", "seconds": round(time.perf_counter() - t0, 1)}


def verdict(row: dict) -> str:
    """What the quick check means, and what to do, for a person who does not know the software."""
    job, err = row.get("job") or "the start", str(row.get("error", ""))
    if row["status"] == "ok":
        core = str(row.get("core", ""))
        return f"VERDICT: {row.get('name')} works for this test ({row.get('arch')}, {row.get('seconds')} s)." + \
            (f" Only our compiled core does not start: {core}" if core and not core.startswith("ok") else "") + \
            (" The first convolution is very slow: boards with differential pairs will take longer." if row.get("note_conv") else "")
    if row["status"] == "TIME LIMIT":
        return (f"VERDICT: the card took the job '{job}' and did not answer. This is a hang. If the screen or the next try hangs too, "
                "restart the PC before you use the card again.")
    if row.get("cuda_available") is False:
        return ("VERDICT: PyTorch does not see the card. " + ("Update the Adrenalin driver, and restart the PC." if WINDOWS else
                "Check that the Linux driver works (ls -l /dev/kfd /dev/dri), and that your user is in the groups render and video. Then restart the PC."))
    if "wrong numbers" in err:
        return f"VERDICT: the card calculates wrong numbers in the job '{job}'. A library of AMD does not fit this card. You cannot repair this."
    if re.search(r"(?i)unsupported target|tensile|hsaco|kpack|no kernel image|invalid device function|no ?binary|kernel object|code object|\.kdb", err):
        return f"VERDICT: the job '{job}' found no program for this card. A file for this chip is missing in AMD's packages. You cannot repair this."
    return f"VERDICT: the job '{job}' failed: {err[:300]}"


def child_gpu(a) -> dict:
    """What PyTorch and Triton see."""
    import torch
    out = {"torch": torch.__version__, "hip": torch.version.hip, "cuda": torch.version.cuda,
           "cuda_available": torch.cuda.is_available(), "devices": torch.cuda.device_count()}
    try:
        import triton
        out["triton"] = triton.__version__
    except ImportError as e:
        out["triton"] = f"not importable: {e}"
    if a.device == "cpu":
        return {"ok": True, **out}
    if not out["cuda_available"]:
        from copperway.device import amd_cards
        why = "PyTorch sees no GPU" + (": is the Adrenalin driver 26.11.2 or newer?" if WINDOWS else "")
        return {"ok": False, "error": why, "linux_driver_reports": amd_cards(), **out}
    from copperway.device import gpu_info
    from copperway.router import core, grid, sweep
    out.update(gpu_info(), free_gb=round(torch.cuda.mem_get_info()[0] / 2**30, 1), rust_core_loaded=core.load() is not None,
               graphs_default=grid.GRAPHS, scan_options=sweep.scan_opts())
    path = "plain relaxation (slow)" if WINDOWS else "Triton scans"  # (there is no Triton for Windows: that is as it should be)
    return {"ok": bool(out["hip"]) and out["path"] == path and not out["rust_core_loaded"], **out}


def child_ops(a) -> dict:
    """Each torch operation that the router uses, against the CPU, at several sizes. All of them must be equal: the
    values are integers, or a maximum / minimum of the inputs."""
    import torch
    import torch.nn.functional as F
    dev, bad = _dev(a), {}
    g = torch.Generator().manual_seed(0)

    def same(name, fn, *xs):
        want, got = fn(*xs), fn(*(x.to(dev) for x in xs))
        want, got = (want, got) if isinstance(want, tuple) else ((want,), (got,))
        if not all(torch.equal(w, r.cpu()) for w, r in zip(want, got)):
            bad.setdefault(name, []).append(list(xs[0].shape))
    for n in (7, 1000, 65_537, 3_000_000):
        m = torch.rand(n, generator=g) < 0.3
        v = torch.randint(0, max(2, n // 3), (n,), generator=g)
        f = torch.randint(0, 9, (n,), generator=g).float()
        same("nonzero", torch.nonzero, m)
        same("boolean index", lambda x, y: x[y], v, m)
        same("unique", torch.unique, v)
        same("bincount", lambda x: torch.bincount(x, minlength=5), v)
        same("argmin (value)", lambda x: x[x.argmin()], f)
        same("index_add_", lambda x, y: torch.zeros(len(x), dtype=torch.float32, device=x.device).index_add_(0, x, y), v, f)
        same("repeat_interleave", lambda c: torch.repeat_interleave(torch.arange(len(c), device=c.device), c), v[:5000] % 7)
        same("int16 compare", lambda x: (x == 3) | (x == -1), (v % 9 - 1).to(torch.int16))
        same("masked_fill inf", lambda x, y: torch.isfinite(x.masked_fill(y, float("inf"))), f, m)
        same("floor division", lambda x: torch.stack([x // 77, x % 77]), v)
    for h, w, k in ((40, 60, 3), (257, 301, 9), (900, 1100, 31)):
        x = (torch.rand(3, h, w, generator=g) < 0.02).float()
        same("max_pool2d", lambda t, k=k: F.max_pool2d(t, k, 1, k // 2), x)
        same("conv2d mask", lambda t, k=k: F.conv2d(t[:, None], torch.ones(1, 1, k, k, device=t.device))[:, 0] > 0.5, x)
        same("amin", lambda t: t.amin(0), x)
    return {"ok": not bad, "wrong": bad}


def child_conv(a) -> dict:
    """F.conv2d uses MIOpen on ROCm, which can compile a kernel for each new input size. The router calls it with many
    window sizes on boards with differential pairs (route._near_partner). Times of 12 new sizes, with MIOpen and without."""
    import torch
    import torch.nn.functional as F
    dev, out = _dev(a), {}
    K = torch.ones(1, 1, 15, 15, device=dev)
    for name, on in (("native", False), ("miopen", True)):
        with torch.backends.cudnn.flags(enabled=on):
            first, again = [], []
            for n in range(12):
                x = torch.zeros(4, 1, 150 + 37 * n, 180 + 29 * n, device=dev)
                for times in (first, again):
                    _sync(dev)
                    t = time.perf_counter()
                    F.conv2d(x, K)
                    _sync(dev)
                    times.append(round(1000 * (time.perf_counter() - t), 2))
            out[name] = {"new_size_ms": first, "same_size_ms": again}
    med = sorted(out["miopen"]["new_size_ms"])[6]
    return {"ok": med < 200, "miopen_new_size_median_ms": med, **out,
            **({} if med < 200 else {"error": "MIOpen is slow for each new size: boards with pairs lose time"})}


DIRS = ((1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1))


def _case(shape, seed):
    """Fixed input: costs 1 to 6 with 25 % blocked cells, one source per plane batch and some distances already set."""
    import torch
    g = torch.Generator().manual_seed(seed)
    B, L, H, W = shape
    inf = float("inf")
    C = torch.rand(shape, generator=g) * 5 + 1
    C[torch.rand(shape, generator=g) < 0.25] = inf
    CV = torch.rand(B, H, W, generator=g) * 8 + 1
    D = torch.where(torch.rand(shape, generator=g) < 0.02, torch.rand(shape, generator=g) * 40, inf)
    D[torch.arange(B), 0, H // 2, W // 2] = 0.0
    return D, C, CV


def _scan(sweep, D, C, flag, dy, dx, opts):
    B, L, H, W = D.shape
    nl = W + H - 1 if dx else W
    n = -(-nl // sweep.BLOCK)
    sweep._scan_vertical[(B * L, n)](D, C, flag, H, W, nl, dy, dx, BLOCK=sweep.BLOCK, **opts)


def child_kernels(a) -> dict:
    """Each Triton kernel against the CPU path (numba) on fixed inputs, bit for bit, and the change flag."""
    import torch
    from copperway.router import cpu_scan, grid, sweep
    dev = _dev(a)
    if not cpu_scan.available(torch.zeros(1)):
        return {"ok": False, "error": "numba is missing: the CPU path to compare with is not there"}
    if a.device == "cpu":
        return {"ok": True, "note": "device cpu: no Triton kernels to compare"}
    if not sweep.available(torch.zeros(1, device=dev)):
        return {"ok": False, "error": "the Triton scans do not start (see the warning in log.txt)"}
    K = cpu_scan._K
    res, t0 = {}, time.perf_counter()

    def note(name, ok, info=None):
        r = res.setdefault(name, {"runs": 0, "bad": 0})
        r["runs"] += 1
        if not ok:
            r["bad"] += 1
            r.setdefault("first_bad", info)
    shapes = ((1, 1, 4, 4), (3, 2, 70, 50), (1, 4, 257, 131), (2, 1, 3, 700), (4, 4, 512, 384))
    opts = sweep.scan_opts()
    for s, shape in enumerate(shapes):
        B, L, H, W = shape
        D, C, CV = _case(shape, s)
        Cd, CVd = C.to(dev), CV.to(dev)
        for dy, dx in DIRS:
            want = D.clone()
            n = K.scan(want.numpy(), C.numpy(), dy, dx)
            got, flag = D.to(dev, copy=True), torch.zeros(1, dtype=torch.int32, device=dev)
            _scan(sweep, got, Cd, flag, dy, dx, opts)
            diff = (got.cpu() != want).sum().item()
            note(f"scan {dy:+d}{dx:+d}", diff == 0 and bool(flag.item()) == bool(n), f"{shape}: {diff} cells differ, flag {flag.item()}, lowered {n}")
        want, got = D.clone(), D.to(dev, copy=True)
        K.via(want.numpy(), CV.numpy())
        sweep.via(got, CVd)
        note("via", torch.equal(got.cpu(), want), str(shape))
        # the whole search: distances, number of rounds, and the traced paths
        want, got = D.clone(), D.to(dev, copy=True)
        nw = grid.relax(want, C, CV[:, None], 5000, scan=True)
        ng = grid.relax(got, Cd, CVd[:, None], 5000, scan=True)
        note("relax to the fixed point", torch.equal(got.cpu(), want) and nw == ng, f"{shape}: rounds {ng}, CPU {nw}")
        fin = torch.where(torch.isfinite(want), want, -1.0).reshape(B, -1)
        start = fin.argmax(1)
        for tie in (0.0, 1e-3):
            grid.TIE = tie
            cw, kw = cpu_scan.trace(want, C, CV, start, 4 * (H + W) * L)
            cg, kg = sweep.trace(want.to(dev), Cd, CVd, start.to(dev), 4 * (H + W) * L)
            ok = torch.equal(kw, kg.cpu()) and all(torch.equal(cw[b, :kw[b]], cg.cpu()[b, :kw[b]]) for b in range(B))
            note(f"trace, tie {tie:g}", ok, f"{shape}: counts {kg.tolist()}, CPU {kw.tolist()}")
        grid.TIE = 0.0
    # The change flag when only one cell of one lane goes down. With two threads per lane (Triton's default on a wave64
    # GPU) the flag can get lost: this is counted apart, as proof for sweep.scan_opts. It is no failure.
    lost = {}
    for name, o in (("used", opts), ("num_warps=4", {"num_warps": 4})):
        lost[name] = 0
        D = torch.full((1, 1, 64, 500), 1.0, device=dev)
        C = torch.full((1, 1, 64, 500), 5.0, device=dev)
        for i in range(300):
            D.fill_(1.0)
            D[0, 0, 31, (i * 37) % 500] = 100.0
            flag = torch.zeros(1, dtype=torch.int32, device=dev)
            _scan(sweep, D, C, flag, 1, 0, o)
            lost[name] += flag.item() == 0
    note("change flag for one cell", lost["used"] == 0, f"lost {lost['used']} of 300")
    # the speed of one round on a board-sized search, for the comparison with other GPUs
    D, C, _ = _case((2, 4, 1500, 1500), 9)
    D, C, cache, flag = D.to(dev), C.to(dev), {}, torch.zeros(1, dtype=torch.int32, device=dev)
    for _ in range(3):
        sweep.relax(D, C, flag, cache)
    speed = {}
    _sync(dev)
    t = time.perf_counter()
    for _ in range(20):
        sweep.relax(D, C, flag, cache)
    _sync(dev)
    speed["round_ms_2x4x1500x1500"] = round(1000 * (time.perf_counter() - t) / 20, 3)
    return {"ok": all(r["bad"] == 0 for r in res.values()), "kernels": res, "lost_flags_of_300": lost, "scan_options": opts,
            "speed": speed, "seconds": round(time.perf_counter() - t0, 1)}


def child_graphs(a) -> dict:
    """Capture one round of the scans in a graph and replay it: the same distances as round by round? It can hang."""
    import torch
    from copperway.router import grid
    dev = _dev(a)
    if a.device == "cpu":
        return {"ok": True, "note": "device cpu: no graphs"}
    counts = {"captures": 0, "replays": 0}
    G = torch.cuda.CUDAGraph

    class Counted(G):
        def capture_end(self):
            super().capture_end()
            counts["captures"] += 1

        def replay(self):
            counts["replays"] += 1
            super().replay()
    torch.cuda.CUDAGraph = Counted
    out, ok = [], True
    for s, shape in enumerate(((3, 2, 70, 50), (1, 4, 257, 131), (4, 4, 512, 384))):
        D, C, CV = _case(shape, s)
        res = {}
        for on in (False, True):
            grid.GRAPHS, x = on, D.to(dev, copy=True)
            _sync(dev)
            t = time.perf_counter()
            n = grid.relax(x, C.to(dev), CV.to(dev)[:, None], 5000, scan=True)
            _sync(dev)
            res[on] = (x.cpu(), n, round(1000 * (time.perf_counter() - t), 1))
        same = torch.equal(res[False][0], res[True][0]) and res[False][1] == res[True][1]
        ok &= same
        out.append({"shape": shape, "same": same, "rounds": [res[False][1], res[True][1]], "ms_plain_graph": [res[False][2], res[True][2]]})
        print(json.dumps(out[-1]), flush=True)
    if not counts["replays"]:
        return {"ok": False, "error": "no graph was captured: grid.relax fell back to single rounds", "searches": out, **counts}
    return {"ok": ok, "searches": out, **counts}


def _load_core() -> str | None:
    """Turn the HIP core on in this process. Returns None, or why it does not start."""
    import warnings
    from copperway.router import core
    os.environ["COPPERWAY_HIP_CORE"] = "1"
    core._CORE = False
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        pc = core.load()
    return None if pc is not None else "; ".join(str(x.message) for x in w) or "core.load() gave None"


def child_core_compile(a) -> dict:
    """Compile kernels.cu with this machine's hipRTC, start the core and pass its self-test."""
    import torch
    torch.cuda.init()
    import pcbroute_core as pc
    arch = torch.cuda.get_device_properties(0).gcnArchName
    t = time.perf_counter()
    code = pc.compile_hip(arch)
    secs = round(time.perf_counter() - t, 2)
    why = _load_core()
    return {"ok": why is None, "arch": arch, "code_bytes": len(code), "compile_s": secs, **({"error": why} if why else {})}


def _router_with_classes(device):
    """pic_programmer after a few rounds, with a class that has a required width, a larger clearance and larger vias."""
    import tempfile
    from copperway.router import board
    from copperway.router.route import Router
    src = SMALL["pic_programmer"]
    pro = json.loads(src.with_suffix(".kicad_pro").read_text(encoding="utf-8"))
    ns = pro["net_settings"]
    ns["classes"].append({"name": "Wide", "clearance": 0.3, "track_width": 0.8, "via_diameter": 2.0, "via_drill": 0.8})
    ns["netclass_patterns"] = [{"netclass": "Wide", "pattern": x} for x in ("*VCC*", "*VPP*", "*PC-CLOCK*")]
    with tempfile.TemporaryDirectory() as td:
        dst = Path(td) / src.name
        shutil.copy(src, dst)
        dst.with_suffix(".kicad_pro").write_text(json.dumps(pro), encoding="utf-8")
        r = Router(board.load(dst), 0.1, device)
    r.run(iters=2, budget_s=60, log=lambda *_: None)
    return r


def child_core_kernels(a) -> dict:
    """Each kernel of the HIP core against the CPU path (numba, or plain torch for the costs), bit for bit."""
    import torch
    from copperway.router import core, cpu_scan, grid
    dev = _dev(a)
    if why := _load_core():
        return {"ok": False, "error": why}
    if not cpu_scan.available(torch.zeros(1)):
        return {"ok": False, "error": "numba is missing: the CPU path to compare with is not there"}
    pc, K, res = core.load(), cpu_scan._K, {}

    def note(name, ok, info=None):
        r = res.setdefault(name, {"runs": 0, "bad": 0})
        r["runs"] += 1
        if not ok:
            r["bad"] += 1
            r.setdefault("first_bad", info)

    def relax(D, C, CV, n, tgt, on):
        os.environ["COPPERWAY_CORE"] = on
        try:
            return grid.relax(D, C, CV[:, None], n, scan=True, tgt=tgt)
        finally:
            os.environ["COPPERWAY_CORE"] = "1"
    stream = torch.cuda.current_stream().cuda_stream
    for s, shape in enumerate(((1, 1, 4, 4), (3, 2, 70, 50), (1, 4, 257, 131), (2, 1, 3, 700), (4, 4, 512, 384), (150, 2, 33, 31),
                               (1, 1, 1, 1), (2, 2, 1, 200), (2, 2, 200, 1), (1, 2, 2, 129))):  # (one row, one column, one cell)
        B, L, H, W = shape
        D, C, CV = _case(shape, s)
        Cd, CVd = C.to(dev), CV.to(dev)
        for dy, dx in DIRS:
            want, got, state = D.clone(), D.to(dev, copy=True), torch.zeros(5, dtype=torch.int32, device=dev)
            n = K.scan(want.numpy(), C.numpy(), dy, dx)
            pc.scan(got.data_ptr(), Cd.data_ptr(), state.data_ptr(), B * L, H, W, W + H - 1 if dx else W, dy, dx, stream)
            _sync(dev)
            note(f"scan {dy:+d}{dx:+d}", torch.equal(got.cpu(), want) and state.tolist() == [int(n > 0), 0, 0, 0, 0], f"{shape}: state {state.tolist()}")
        want, got, state = D.clone(), D.to(dev, copy=True), torch.zeros(5, dtype=torch.int32, device=dev)
        K.via(want.numpy(), CV.numpy())
        pc.via(got.data_ptr(), CVd.data_ptr(), B, H * W, L, state.data_ptr(), stream)
        _sync(dev)
        note("via", torch.equal(got.cpu(), want), str(shape))
        g = torch.Generator().manual_seed(s)
        tgt = torch.randint(0, L * H * W, (B, 5), generator=g)
        for name, n, t in (("to the fixed point", 5000, None), ("with targets", 5000, tgt), ("with a round limit", 3, None)):
            want, got = D.clone(), D.to(dev, copy=True)
            nw, ng = relax(want, C, CV, n, t, "0"), relax(got, Cd, CVd, n, None if t is None else t.to(dev), "1")
            note(f"relax {name}", torch.equal(got.cpu(), want) and nw == ng, f"{shape}: rounds {ng}, CPU {nw}")
        want = D.clone()
        relax(want, C, CV, 5000, None, "0")
        start = torch.where(torch.isfinite(want), want, -1.0).reshape(B, -1).argmax(1)
        for tie in (0.0, 1e-3):
            grid.TIE, m = tie, 4 * (H + W) * L
            cw, kw = cpu_scan.trace(want, C, CV, start, m)
            cg, kg = torch.zeros((B, m), dtype=torch.int64, device=dev), torch.zeros(B, dtype=torch.int64, device=dev)
            wd, sd = want.to(dev), start.to(dev)
            pc.trace(wd.data_ptr(), Cd.data_ptr(), CVd.data_ptr(), sd.data_ptr(), cg.data_ptr(), kg.data_ptr(), B, H, W, m, tie, L, stream)
            _sync(dev)
            cg, kg = cg.cpu(), kg.cpu()
            note(f"trace, tie {tie:g}", torch.equal(kw, kg) and all(torch.equal(cw[b, :kw[b]], cg[b, :kw[b]]) for b in range(B)), str(shape))
        grid.TIE = 0.0
    r = _router_with_classes(a.device)
    jobs = [j for j in r.jobs if j["path"] is not None]
    if not (any(r.must[j["net"]] for j in jobs) and any(r.extra[j["net"]] for j in jobs) and any(r.vgrow)):
        note("costs", False, "the board does not exercise the wide classes")
    names = ("owner_t", "owner_n", "owner_v", "tht")
    for bits, kind in ((16, torch.int16), (32, torch.int32)):
        for n in names:
            setattr(r.g, n, getattr(r.g, n).to(kind).contiguous())
        r.g.owner_vs = [r.g.owner_v, *r.g.owner_vs[1:]]
        for hard in (False, True):
            for n in range(0, len(jobs), 7):
                os.environ["COPPERWAY_CORE"] = "0"
                want = r._costs(jobs[n:n + 7], 3.7, hard)
                os.environ["COPPERWAY_CORE"] = "1"
                got = r._costs(jobs[n:n + 7], 3.7, hard)
                note(f"costs int{bits}", all(torch.equal(x, y) for x, y in zip(want, got)), f"jobs {n}, hard {hard}")
    return {"ok": all(v["bad"] == 0 for v in res.values()), "kernels": res}


def child_core_stress(a) -> dict:
    """The same searches again and again: a race or a lost flag shows as another result. And the time against Triton."""
    import torch
    from copperway.router import grid, sweep
    dev = _dev(a)
    if why := _load_core():
        return {"ok": False, "error": why}
    other = "triton" if sweep.triton is not None else "cpu"  # (Windows has no Triton: the CPU path is the measure)
    bad, runs = {}, a.repeat
    for s, shape in enumerate(((4, 4, 512, 384), (24, 2, 90, 110), (1, 6, 900, 700))):
        D, C, CV = (x.to(dev) for x in _case(shape, s))
        first = None
        for _ in range(runs):
            x = D.clone()
            n = grid.relax(x, C, CV[:, None], 5000, scan=True)
            first = first or (x, n)
            if n != first[1] or not torch.equal(x, first[0]):
                bad[str(shape)] = bad.get(str(shape), 0) + 1
    D, C, CV = (x.to(dev) for x in _case((2, 4, 1500, 1500) if a.repeat > 20 else (1, 2, 200, 300), 9))
    ms, out = {}, {}
    from copperway.router import cpu_scan
    cpu_scan.available(torch.zeros(1))
    on_cpu = [x.cpu() for x in (D, C, CV)]
    for name, on in ((other, "0"), ("core", "1"), (other, "0"), ("core", "1")):  # (the first of each pair warms up)
        os.environ["COPPERWAY_CORE"] = on
        d, c, cv = on_cpu if name == "cpu" else (D, C, CV)
        x = d.clone()
        _sync(dev)
        t = time.perf_counter()
        n = grid.relax(x, c, cv[:, None], 5000, scan=True)
        _sync(dev)
        ms[name], out[name] = round(1000 * (time.perf_counter() - t), 1), (x, n)
    os.environ["COPPERWAY_CORE"] = "1"
    same = out[other][1] == out["core"][1] and torch.equal(out[other][0].cpu(), out["core"][0].cpu())
    return {"ok": not bad and same, "runs_each": runs, "different_results": bad, f"equals_{other}": same, "big_search_ms": ms,
            "rounds": out["core"][1], **({} if not bad and same else {"error": f"the results differ between runs or from the {other} path"})}


def _tracks(board: Path) -> str:
    """A fingerprint of the tracks and vias of a written board: positions, sizes, layers and net names. It does not depend on
    the order, the ids or the number format: KiCad writes the file again when the design rule check runs."""
    import hashlib
    import re
    t = board.read_text(encoding="utf-8")
    nets, items = dict(re.findall(r'\(net (\d+) "([^"]*)"\)', t)), []
    for m in re.finditer(r"\((segment|via|arc)\s", t):
        depth, end = 0, m.start()
        while depth or end == m.start():  # (no brackets inside the strings of these items)
            depth += (t[end] == "(") - (t[end] == ")")
            end += 1
        s = t[m.start():end]

        def nums(key):
            g = re.search(rf"\({key} ([-\d. ]+)\)", s)
            return tuple(round(float(x), 4) + 0.0 for x in g[1].split()) if g else ()
        n = re.search(r'\(net (?:(\d+)|"([^"]*)")', s)
        items.append(repr((m[1], sorted((nums("start"), nums("end"))), [nums(k) for k in ("mid", "at", "width", "size", "drill")],
                           sorted(re.findall(r'"([^"]*\.Cu)"', s)), n and nets.get(n[1], n[2] if n[1] is None else n[1]))))
    return f"{len(items)}:{hashlib.sha256(chr(10).join(sorted(items)).encode()).hexdigest()[:12]}"


def child_route(a) -> dict:
    """One board through the router, with the peak GPU memory."""
    import torch
    from copperway.device import gpu_info
    from copperway.router import route
    path = gpu_info()["path"] if a.device != "cpu" else "CPU"
    if os.environ.get("COPPERWAY_HIP_CORE") == "1" and path != "Rust core":
        return {"ok": False, "error": f"the HIP core does not start (see the warning in log.txt), path: {path}"}
    from copperway.verify.drc_kicad import find_kicad_cli
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)  # an old report must never pass for a new one
    args = [a.board, str(out), "--device", a.device, "--budget", str(a.budget), *(["--iters", str(a.iters)] if a.iters else [])]
    if a.no_drc or not find_kicad_cli():
        print("no design rule check: " + ("not asked for" if a.no_drc else "there is no kicad-cli"), flush=True)
        args.append("--no-drc")
    t = time.monotonic()
    code = route.main(args)
    wall = time.monotonic() - t
    if code not in (0, 2):
        return {"ok": False, "exit": code, "error": f"the router exits with {code}, see log.txt"}
    rep = read_report(out / "report.json")
    k = rep.get("kicad_drc") or {}
    r = {"ok": True, "exit": code, "ready_to_order": (rep.get("result") or {}).get("ok"), "open": k.get("unconnected", rep.get("unrouted")), "routing_errors": k.get("routing_errors"),
         "vias": rep.get("vias"), "length_mm": (rep.get("quality") or {}).get("length_mm"), "segments": rep.get("segments"),
         "wall_s": round(wall, 1), "device": a.device, "path": path, "tracks": _tracks(out / Path(a.board).name), "timing_s": rep.get("timing_s")}
    if a.device != "cpu":
        r["peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
        r["reserved_gb"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)
    return r


CHILDREN = {"ping": child_ping, "card": child_card, "gpu": child_gpu, "ops": child_ops, "conv": child_conv, "kernels": child_kernels,
            "graphs": child_graphs, "route": child_route, "core-compile": child_core_compile, "core-kernels": child_core_kernels,
            "core-stress": child_core_stress}


def run_child(argv) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", choices=CHILDREN)
    ap.add_argument("result", type=Path)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--board")
    ap.add_argument("--out")
    ap.add_argument("--budget", type=float, default=60)
    ap.add_argument("--iters", type=int, help="route: a fixed number of rounds, so that the time limit decides nothing")
    ap.add_argument("--repeat", type=int, default=200)
    ap.add_argument("--no-drc", action="store_true", help="route: leave out the design rule check")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    if site := os.environ.get("COPPERWAY_CORE_SITE"):  # the core lives apart, so that no Triton step can see it
        sys.path.insert(0, site)
    try:
        r = CHILDREN[a.name](a)
    except Exception as e:  # noqa: BLE001  (a check reports its failure)
        traceback.print_exc()
        r = {"ok": False, "error": f"{type(e).__name__}: {e}"[:600]}
    a.result.write_text(json.dumps(r, indent=1, default=str), encoding="utf-8")
    print(json.dumps(r, default=str)[:3000])
    return 0 if r["ok"] else 1


# ---------------------------------------------------------------- the session (this part never touches the GPU)
def _run(cmd, log: Path, limit: float, env=None) -> tuple[int | None, float]:
    """Run cmd with a time limit, output to log. Returns (exit code or None after the limit, seconds). A process that hangs
    in the GPU driver can survive a kill: then we leave it behind and go on."""
    t = time.monotonic()
    posix = os.name == "posix"
    with open(log, "ab") as f:
        f.write(f"$ {' '.join(map(str, cmd))}\n".encode())
        f.flush()
        try:
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=ROOT,
                                 env={**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH")])),
                                      "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", **(env or {})}, start_new_session=posix)
        except OSError as e:
            f.write(f"cannot start: {e}\n".encode())
            return 127, 0.0

        def stop():
            for sig in ((signal.SIGTERM, signal.SIGKILL) if posix else (None,)):
                try:
                    os.killpg(p.pid, sig) if posix else subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
                    p.wait(10)
                    return
                except ProcessLookupError:
                    return
                except subprocess.TimeoutExpired:
                    continue
            f.write(b"the process does not stop: the GPU driver may hang. If later steps fail too, restart the machine\n")
        try:
            return p.wait(limit), time.monotonic() - t
        except subprocess.TimeoutExpired:
            f.write(f"\nTIME LIMIT: stopped after {limit:.0f} s\n".encode())
            f.flush()
            stop()
            return None, time.monotonic() - t
        except BaseException:  # the session itself is being stopped
            stop()
            raise


@functools.lru_cache
def files_id() -> str:
    """Names the version of the code where git cannot (a ZIP file from GitHub): --files-id gives the same for the commit."""
    h = hashlib.sha256()
    files = [*(ROOT / "copperway").rglob("*.py"), *(ROOT / "scripts").glob("*.py"), *(ROOT / "scripts").glob("*.ps1")]
    for f in sorted(files, key=lambda p: p.relative_to(ROOT).as_posix()):
        h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + f.read_bytes().replace(b"\r", b""))
    return f"files-{h.hexdigest()[:9]}"


def commit() -> str:
    if (f := ROOT / "COMMIT.txt").is_file():  # (a ZIP from gpu_test.py --pack has no git folder)
        return f.read_text().strip()
    if not (ROOT / ".git").exists():
        return files_id()
    try:
        p = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "--short=9", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        return p.stdout.strip() or files_id()
    except OSError:
        return files_id()


def versions(d: Path, limit: float, dev: str) -> dict:
    """Write down the machine and the software. Only GPU and router settings of the environment, no other variables."""
    cmds = {"rocminfo": ["rocminfo"], "amd-smi": ["amd-smi", "static"], "amd-smi-version": ["amd-smi", "version"],
            "rocm-smi": ["rocm-smi", "--showproductname", "--showmeminfo", "vram"], "lscpu": ["lscpu"], "memory": ["free", "-g"],
            "disk": ["df", "-h", str(ROOT)], "kernel": ["uname", "-srvmo"], "os": ["cat", "/etc/os-release"], "gcc": ["gcc", "--version"],
            "pip": [sys.executable, "-m", "pip", "freeze"], 
            "kicad": [sys.executable, "-P", "-c", "from copperway.verify.drc_kicad import find_kicad_cli as f, kicad_cli_version as v; "
                      "c = f(); print(c, c and v(c)); raise SystemExit(not c)"],
            "doctor": [sys.executable, "-P", "-m", "copperway.ui.doctor"],
            "check-env": [sys.executable, "-P", "-m", "copperway.cli", "check-env"],
            "kernel-log": ["sh", "-c", "(dmesg 2>/dev/null || journalctl -k -b --no-hostname 2>/dev/null) | grep -iE 'amdgpu|kfd|drm' | tail -120"],
            "devices": ["sh", "-c", "ls -ln /dev/kfd /dev/dri; cat /sys/class/kfd/kfd/topology/nodes/*/properties | grep -E 'gfx_target_version|simd_count|vendor_id|device_id'"]}
    if WINDOWS:  # chosen facts only: systeminfo would name the owner and the computer
        for name in ("rocminfo", "amd-smi", "amd-smi-version", "rocm-smi", "lscpu", "memory", "disk", "kernel", "os", "gcc", "kernel-log", "devices"):
            del cmds[name]
        cim = {"card": "Win32_VideoController | Select-Object Name, DriverVersion, DriverDate, AdapterRAM",
               "os": "Win32_OperatingSystem | Select-Object Caption, Version, BuildNumber, TotalVisibleMemorySize",
               "cpu": "Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors"}
        cmds |= {k: ["powershell.exe", "-NoProfile", "-Command", f"Get-CimInstance {v} | Format-List | Out-String -Width 200"] for k, v in cim.items()}
    codes = {}
    for name, cmd in cmds.items():
        codes[name] = _run(cmd, d / f"{name}.txt", min(limit, 120))[0]
    keep = ("COPPERWAY_", "HIP_", "HSA_", "ROCR_", "ROCM_", "TRITON_", "PYTORCH_", "MIOPEN_", "CUDA_VISIBLE")
    (d / "environment.txt").write_text("".join(f"{k}={v}\n" for k, v in sorted(os.environ.items()) if k.startswith(keep)))
    own = os.environ.get("COPPERWAY_OWN_ENV") == "1"  # a private PC: KiCad is optional there, and gcc is in our environment
    need = [n for n in ("pip", *([] if WINDOWS or own else ["kicad"]), *(["gcc"] if dev != "cpu" and not WINDOWS and not own else [])) if codes[n] != 0]
    note = {"note": "no KiCad on this PC: the design rule check is left out"} if codes["kicad"] != 0 else {}
    return {"ok": not need, "exit_codes": codes, **note, **({"error": f"missing: {', '.join(need)}"} if need else {})}


CRATE = ROOT / "rust" / "pcbroute-core"


def source_hash() -> int:
    """As lib.rs source_hash(): FNV-1a over the sources of the core, without carriage returns."""
    h = 0xcbf29ce484222325
    for n in ("lib.rs", "cuda.rs", "hip.rs", "hip_prelude.h", "kernels.cu"):
        for b in (CRATE / "src" / n).read_bytes().replace(b"\r", b""):
            h = (h ^ b) * 0x100000001b3 & 0xffffffffffffffff
    return h


def _unpack_core(wheel: Path, site: Path, log: Path) -> str | None:
    """Unpack a wheel into its own folder and compare it with the sources. Returns None, or why it does not fit."""
    import zipfile
    shutil.rmtree(site, ignore_errors=True)
    try:
        with zipfile.ZipFile(wheel) as z:
            z.extractall(site)
    except (OSError, zipfile.BadZipFile) as e:
        return f"{wheel.name}: {e}"
    code = f"import sys; sys.path.insert(0, {str(site)!r}); import pcbroute_core as p; sys.exit(0 if p.source_hash() == {source_hash()} else 7)"
    r = _run([sys.executable, "-c", code], log, 60)[0]
    return None if r == 0 else f"{wheel.name}: " + ("built from other sources" if r == 7 else "does not load on this machine")


def core_install(d: Path, limit: float, dev: str) -> dict:
    """The wheel of the Rust core: one that came with the code, else built here (this downloads Rust, about 5 minutes)."""
    site, log, why = d.parent / "core-site", d / "log.txt", []
    mine = "pcbroute_core-*win_amd64.whl" if WINDOWS else "pcbroute_core-*linux*.whl"
    for w in [w for f in (ROOT, ROOT / "wheels", CRATE / "target" / "wheels") for w in sorted(f.glob(mine))]:
        if (r := _unpack_core(w, site, log)) is None:
            return {"ok": True, "wheel": w.name, "note": f"used {w.name}"}
        why.append(r)
    if WINDOWS:
        return {"ok": False, "error": "; ".join(why) or "no Windows wheel came with the code"}
    t = time.monotonic()
    script = ("set -e; export PATH=\"$HOME/.cargo/bin:$PATH\"; command -v cargo || { curl -fsSL https://static.rust-lang.org/rustup/dist/"
              "x86_64-unknown-linux-gnu/rustup-init -o /tmp/rustup-init; chmod +x /tmp/rustup-init; /tmp/rustup-init -y --profile minimal; }; "
              f"'{sys.executable}' -m pip install -q 'maturin>=1.16,<2'; cd '{CRATE}'; rm -rf target/wheels; "
              f"'{sys.executable}' -m maturin build --release --locked -i '{sys.executable}'")
    code, _ = _run(["bash", "-c", script], log, limit - 60, {"PIP_BREAK_SYSTEM_PACKAGES": "1"})
    for w in sorted((CRATE / "target" / "wheels").glob("pcbroute_core-*.whl")) if code == 0 else []:
        if (r := _unpack_core(w, site, log)) is None:
            return {"ok": True, "wheel": w.name, "note": f"built on this machine in {time.monotonic() - t:.0f} s"}
        why.append(r)
    return {"ok": False, "error": "; ".join([*why, "no wheel came with the code" if not why else "", f"the build here gave exit code {code}"]).strip("; ")}


def check_wheel(wheel: Path) -> int:
    """For the person who packs the files: does this wheel fit these sources? It must run on the Linux of the build."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        why = _unpack_core(wheel, Path(td) / "site", Path(td) / "log.txt")
    print(why or f"{wheel.name} fits these sources")
    return 1 if why else 0


def reference() -> list[dict]:
    keys = ("slug", "layers", "open", "routing_errors", "vias", "length_mm", "wall_s")
    lines = BOARDS_TSV.read_text(encoding="utf-8").splitlines()
    return [dict(zip(keys, x.split("\t"))) for x in lines if x and not x.startswith("#")]


def corpus_boards() -> dict[str, Path]:
    try:
        man = {e["slug"]: e["local_pcb"] for e in json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {}
    out = {r["slug"]: CORPUS / r["slug"] / man[r["slug"]] for r in reference() if r["slug"] in man}
    return {k: p for k, p in out.items() if p.is_file()}


def private(text: str, home: str, user: str, host: str) -> str:
    """The text without what names a person or one single card: the home folder, the user, the computer, serial numbers."""
    text = re.sub(r"(?im)^(.*?(?:serial|uuid|unique[ _]id)[^:\n]*:)[^\n]*$", r"\1 (removed)", text)
    if len(home) > 1:
        text = text.replace(home, "~")
    if re.match(r"[A-Za-z]:\\", home):  # Windows: any case, \\ or / or the doubled \\\\ of JSON, and the short form C:\\Users\\JANEDO~1
        parts = [re.escape(x) for x in home.split("\\")]
        stem = re.sub(r"[^A-Za-z0-9_-]", "", home.split("\\")[-1])[:6]
        text = re.sub(r"(?i)" + r"(?:\\\\|\\|/)".join(parts) + r"(?![A-Za-z0-9])", "~", text)
        text = re.sub(r"(?i)" + r"(?:\\\\|\\|/)".join([*parts[:-1], re.escape(stem) + r"~\d+"]), "~", text) if stem else text
        text = re.sub(r"(?i)([A-Z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/))(?!Public\b)[^\\/\"'\s:;,]+", r"\1USER", text)  # any other account name
    for word, new in ((host, "COMPUTER"), (user, "USER")):
        if len(word) > 2 and word not in ("root", "localhost"):
            text = re.sub(rf"(?i)(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", new, text)
    return text


def pack_results(res: Path, dst: Path) -> None:
    """The results as one file to send. Its text files go through private(). The folder itself stays as it is."""
    try:
        user = getpass.getuser()
    except (OSError, KeyError):
        user = ""
    import zipfile
    pack = zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) if dst.suffix == ".zip" else tarfile.open(dst, "w:gz")
    with pack as t:
        for f in sorted(p for p in res.rglob("*") if p.is_file() and "core-site" not in p.parts):
            data = f.read_bytes()
            if f.suffix not in (".kicad_pcb", ".kicad_sch"):
                try:
                    data = private(data.decode("utf-8"), str(Path.home()), user, socket.gethostname()).encode("utf-8")
                except UnicodeDecodeError:
                    pass
            name = f"{res.name}/{f.relative_to(res).as_posix()}"
            if dst.suffix == ".zip":
                t.writestr(name, data)
                continue
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(data), int(f.stat().st_mtime)
            t.addfile(info, io.BytesIO(data))


def pack_boards(corpus: Path, dst: Path) -> int:
    man = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
    want = {r["slug"] for r in reference()}
    rows = [e for e in man if e["slug"] in want and (corpus / e["slug"] / e["local_pcb"]).is_file()]
    with tarfile.open(dst, "w:gz") as t:
        t.add(corpus / "manifest.json", ".work/corpus/manifest.json")
        for e in rows:
            t.add(corpus / e["slug"], f".work/corpus/{e['slug']}", filter=lambda i: None if Path(i.name).name in (".git", ".history") else i)
    print(f"{dst}: {len(rows)} of {len(want)} boards, {dst.stat().st_size / 1e6:.0f} MB. Unpack it in the copperway folder on the machine.")
    return 0 if len(rows) == len(want) else 1


def quick_check(dev: str) -> list[dict]:
    """The first steps: is this card able to do the test at all? The wheel is unpacked first, because the check tries it too."""
    if dev == "cpu":
        return []
    name = "card-as-gfx1030" if os.environ.get("HSA_OVERRIDE_GFX_VERSION") else "card"
    return [dict(id="core-install", fn=core_install, limit=900), dict(id=name, child="card", limit=120, core=True, verdict=True)]


def plan_windows(dev: str) -> list[dict]:
    """Native Windows has no Triton. The general path is then the slow plain one, so it gets one small board. The CPU is the
    measure for the HIP core: with a fixed number of rounds both must give the same tracks."""
    py, hip = [sys.executable, "-P"], dict(core=True, env={"COPPERWAY_HIP_CORE": "1"})
    S = [*quick_check(dev), dict(id="gpu", child="gpu", limit=180), dict(id="versions", fn=versions, limit=600), dict(id="ops", child="ops", limit=300, gpu=True),
         dict(id="conv", child="conv", limit=240, gpu=True)]

    def route(name, board, how, n=1, limit=600):
        S.append(dict(id=f"route-{name}-3rounds{how}-{n}", child="route", board=str(board), budget=900, iters=3, limit=limit, route=name,
                      device="cpu" if how == "-cpu" else dev, gpu=how != "-cpu", **(hip if how == "-hip" else {})))
    route("si", SMALL["si"], "-cpu")
    route("si", SMALL["si"], "")
    if dev == "cpu":
        return S
    S += [dict(id="core-compile", child="core-compile", limit=180, gpu=True, core=True),
          dict(id="core-kernels", child="core-kernels", limit=900, gpu=True, core=True),
          dict(id="core-stress", child="core-stress", limit=600, gpu=True, core=True)]
    for n in (1, 2):
        route("si", SMALL["si"], "-hip", n)
    for name, board in (("ecc83", SMALL["ecc83"]), ("pic_programmer", SMALL["pic_programmer"]), ("multichannel", MEDIUM["multichannel"])):
        route(name, board, "-hip")
        route(name, board, "-cpu", limit=900)
    S.append(dict(id="pytest", cmd=[*py, "-m", "pytest", "-q", "--maxfail=20", "-p", "no:cacheprovider", "tests/test_router.py", "tests/test_blocked_skip.py"],
                  limit=900, gpu=True, **hip))
    return S


def plan(mode: str, dev: str) -> list[dict]:
    """The steps in order: {id, limit (s), and child + args, cmd, or fn}. gpu: needs a GPU that answers."""
    if WINDOWS:
        return plan_windows(dev)
    py = [sys.executable, "-P"]
    S = [*quick_check(dev), dict(id="gpu", child="gpu", limit=180), dict(id="versions", fn=versions, limit=600),
         dict(id="kernels", child="kernels", limit=600, gpu=True), dict(id="ops", child="ops", limit=300, gpu=True),
         dict(id="smoke", cmd=[*py, "scripts/amd_smoke.py", "--budget", "60", *(["--device", "cpu"] if dev == "cpu" else [])], limit=900, gpu=True),
         dict(id="conv", child="conv", limit=240, gpu=True)]

    def route(name, board, budget, n=1, device=dev, limit=None, hip=False, iters=None):
        S.append(dict(id=f"route-{name}{f'-{iters}rounds' if iters else ''}{'-hip' if hip else '-cpu' if device == 'cpu' != dev else ''}-{n}", child="route", board=str(board),
                      budget=budget, device=device, limit=limit or budget * 2 + 300, gpu=device != "cpu", route=name,
                      **(dict(iters=iters) if iters else {}),
                      **(dict(core=True, env={"COPPERWAY_HIP_CORE": "1"}) if hip else {})))
    for n in (1, 2):  # twice: the same board must give the same tracks
        route("si", SMALL["si"], 60, n)
    route("si", SMALL["si"], 60, device="cpu") if dev != "cpu" else None
    route("pic_programmer", SMALL["pic_programmer"], 90)
    route("multichannel", MEDIUM["multichannel"], 180)
    tests = ["tests/test_amd.py", "tests/test_core_load.py", "tests/test_router.py", "tests/test_blocked_skip.py"]
    S.append(dict(id="pytest", cmd=[*py, "-m", "pytest", "-q", "--maxfail=20", "-p", "no:cacheprovider", *tests],
                  limit=420 if mode == "short" else 1800, gpu=True))
    if dev != "cpu":  # the HIP core, after every Triton step of the short mode: a fault here cannot spoil those
        S += [dict(id="core-compile", child="core-compile", limit=180, gpu=True, core=True),
              dict(id="core-kernels", child="core-kernels", limit=600, gpu=True, core=True),
              dict(id="core-stress", child="core-stress", limit=600, gpu=True, core=True)]
        for hip in (False, True):  # the sharpest test of the core: the same rounds must give the same tracks
            route("pic_programmer", SMALL["pic_programmer"], 900, limit=600, hip=hip, iters=3)
        for n in (1, 2):
            route("si", SMALL["si"], 60, n, hip=True)
        route("pic_programmer", SMALL["pic_programmer"], 90, hip=True)
        route("multichannel", MEDIUM["multichannel"], 180, hip=True)
    if mode == "long":
        for hip in (False, True) if dev != "cpu" else (False,):
            route("pic_programmer", SMALL["pic_programmer"], 300, 2, hip=hip)
            route("multichannel", MEDIUM["multichannel"], 900, 2, hip=hip)
        for n in (1, 2, 3):  # a full round of the benchmark boards first, then the repeats; each board with both paths
            for slug, p in corpus_boards().items():
                for hip in (False, True) if dev != "cpu" else (False,):
                    route(slug, p, 300, n, limit=1800, hip=hip)  # (the slowest took 797 s on the Nvidia box)
    S.append(dict(id="graphs", child="graphs", limit=300, gpu=True, last=True, env={"COPPERWAY_GRAPHS": "1"}))
    S.append(dict(id="route-si-graphs", child="route", board=str(SMALL["si"]), budget=60, device=dev, limit=300, gpu=True, last=True,
                  env={"COPPERWAY_GRAPHS": "1"}))
    return S


def _bad(kernels: dict) -> str:
    return "; ".join(f"{k}: {v['bad']} of {v['runs']} bad" for k, v in kernels.items() if v["bad"])


def summary(res: Path, rows: list[dict], mode: str, dev: str) -> str:
    ref = {r["slug"]: r for r in reference()}
    count = {s: sum(r["status"] == s for r in rows) for s in ("ok", "FAILED", "TIME LIMIT", "skipped")}
    out = [f"# AMD test session: {mode}, device {dev}, commit {commit()}", "", ", ".join(f"{v} {k}" for k, v in count.items()), ""]
    g = next((r for r in rows if r["id"] == "gpu"), {})
    out += [f"GPU: {g.get('name')} ({g.get('arch')}), {g.get('runtime')}, torch {g.get('torch')}, Triton {g.get('triton')}, path: {g.get('path')}" +
            (f", HSA_OVERRIDE_GFX_VERSION={o}" if (o := os.environ.get("HSA_OVERRIDE_GFX_VERSION")) else ""),
            "", "| Step | Result | Seconds | Note |", "|---|---|---|---|"]
    for r in rows:
        why = r.get("note") if str(r.get("note")).startswith("VERDICT") else r.get("error") or r.get("note") or ""
        if "wrong" in r and r["wrong"]:
            why = f"wrong: {', '.join(r['wrong'])}"
        if r["id"] == "kernels" and "kernels" in r:
            why = why or _bad(r["kernels"]) or f"all equal to the CPU; lost flags {r['lost_flags_of_300']}; {r['speed']}"
        if r["id"] == "core-kernels" and "kernels" in r:
            why = why or _bad(r["kernels"]) or "all equal to the CPU"
        if r["id"] == "core-stress" and "big_search_ms" in r:
            why = f"{r['runs_each']} runs each, different results: {r['different_results'] or 'none'}; one big search in ms: {r['big_search_ms']}"
        out.append(f"| {r['id']} | {r['status']} | {r.get('seconds_total', 0):.0f} | {str(why).replace('|', '/')[:300]} |")
    routes = [r for r in rows if r.get("route") and "open" in r]
    if routes:
        out += ["", "Boards. The Nvidia columns are an RTX 3070 Laptop with the Rust core (docs/design/BENCHMARK_2026-12-21.md).", "",
                "| Board run | Open | Routing errors | Vias | Length mm | Wall s | Peak GB | Nvidia open | Nvidia wall s |", "|---|---|---|---|---|---|---|---|---|"]
        for r in routes:
            n = ref.get(r["route"], {})
            out.append(f"| {r['id'][6:]} | {r['open']} | {r['routing_errors']} | {r['vias']} | {r['length_mm']} | {r['wall_s']} | "
                       f"{r.get('peak_gb', '-')} | {n.get('open', '-')} | {n.get('wall_s', '-')} |")
        groups: dict = {}
        for r in routes:
            if r["device"] == dev:
                groups.setdefault((r["route"], (r["budget"], r.get("iters")), r["path"]), []).append(r["tracks"])
        rep = {k: v for k, v in groups.items() if len(v) > 1}
        both = [(k[0], v, groups[(*k[:2], "Rust core")]) for k, v in groups.items() if k[2] == "Triton scans" and (*k[:2], "Rust core") in groups]
        if both:
            wall = {p: sum(r["wall_s"] for r in routes if r["path"] == p and any(r["route"] == b[0] for b in both)) for p in ("Triton scans", "Rust core")}
            out += ["", f"Triton against the HIP core: {sum(bool(set(t) & set(h)) for _, t, h in both)} of {len(both)} boards have the same tracks. "
                    f"Wall time {wall['Triton scans']:.0f} s against {wall['Rust core']:.0f} s. A board that uses its whole time budget can differ. The runs with '3rounds' in the name must not differ."]
            if any(k[1][1] and len({x for p in ("Triton scans", "Rust core") for x in groups.get((*k[:2], p), [])}) > 1 for k in groups):
                out += ["", "**PROBLEM: the runs with a fixed number of rounds differ between Triton and the HIP core.**"]
        cpu = {r["route"]: r["tracks"] for r in routes if r.get("iters") and r["path"] == "CPU"}
        core = {r["route"]: r["tracks"] for r in routes if r.get("iters") and r["path"] == "Rust core"}
        if WINDOWS and cpu and core:
            other = [k for k in core if k in cpu and core[k] != cpu[k]]
            wall = {p: sum(r["wall_s"] for r in routes if r["path"] == p and r["id"].endswith("-1") and r["route"] in core and r["route"] in cpu) for p in ("CPU", "Rust core")}
            out += ["", f"HIP core against the CPU, 3 rounds each: {len(core) - len(other)} of {len(core)} boards have the same tracks. "
                    f"Wall time {wall['Rust core']:.0f} s against {wall['CPU']:.0f} s." + (f" **PROBLEM: other tracks on {', '.join(other)}.**" if other else "")]
        if rep:
            out += ["", f"Repeats: {sum(len(set(v)) == 1 for v in rep.values())} of {len(rep)} repeated boards gave the same tracks each time."
                    " A board that uses its whole time budget can differ."]
    text = "\n".join(out) + "\n"
    (res / "summary.md").write_text(text, encoding="utf-8")
    return text


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--child"]:
        return run_child(argv[1:])
    if argv[:1] == ["--files-id"]:
        print(files_id())
        return 0
    if argv[:1] == ["--check-wheel"]:
        return check_wheel(Path(argv[1]))
    if argv[:1] == ["--pack-boards"]:
        return pack_boards(Path(argv[1]), Path(argv[2]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["short", "long"])
    ap.add_argument("--device", default="cuda", choices=["cuda", "cpu"], help="cpu: try this script without a GPU")
    ap.add_argument("--minutes", type=float, help="time limit of the session (default 60 short, 600 long)")
    ap.add_argument("--fresh", action="store_true", help="run the steps that passed before again")
    ap.add_argument("--steps", nargs="+", metavar="ID", help="only these steps")
    ap.add_argument("--results", type=Path, default=ROOT / "amd-results")
    ap.add_argument("--list", action="store_true", help="print the steps and their time limits, run nothing")
    a = ap.parse_args(argv)
    steps = [s for s in plan(a.mode, a.device) if not a.steps or s["id"].replace("-as-gfx1030", "") in a.steps]
    if not steps:
        ap.error("no such step; see --list")
    if a.list:
        print("\n".join(f"{s['id']:45} at most {s['limit']:5.0f} s" for s in steps))
        return 0
    if a.mode == "long" and not corpus_boards():
        print("WARNING: no benchmark boards in .work/corpus: the long mode runs only the boards of tests/fixtures. See the plan, "
              "section 'Run the AMD test on a rented machine'.", flush=True)
    end = time.monotonic() + 60 * (a.minutes or (60 if a.mode == "short" else 600))
    res = (a.results / f"{commit()}-{a.device}").resolve()
    res.mkdir(parents=True, exist_ok=True)
    rows, hung = [], 0
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        i = -1
        while (i := i + 1) < len(steps):
            s = steps[i]
            d = res / s["id"]
            key = {k: str(v) for k, v in s.items() if k in ("child", "cmd", "board", "budget", "device", "env", "core", "iters")}
            if o := os.environ.get("HSA_OVERRIDE_GFX_VERSION"):
                key["hsa_override"] = o
            old = {}
            try:
                old = json.loads((d / "result.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            if old.get("status") == "ok" and old.get("key") == key and not a.fresh:
                rows.append(old)
                print(f"[{i + 1}/{len(steps)}] {s['id']}: passed before, skipped", flush=True)
                continue
            d.mkdir(parents=True, exist_ok=True)
            row = {"id": s["id"], "key": key, **{k: s[k] for k in ("route", "budget", "device", "iters") if k in s}}
            left = end - time.monotonic() - (0 if s.get("last") else GRAPH_RESERVE_S if a.mode == "long" else 0)
            if left < min(120, s["limit"]):
                row.update(status="skipped", error="no time left in this session")
            elif s.get("gpu") and a.device != "cpu" and hung and not _answers(res, a.device, hung):
                hung += 1
                row.update(status="skipped", error="the GPU does not answer after a step that hung")
            else:
                limit = min(s["limit"], left)
                print(f"[{i + 1}/{len(steps)}] {s['id']} (at most {limit:.0f} s) ...", flush=True)
                (d / "log.txt").unlink(missing_ok=True)
                t = time.monotonic()
                if "fn" in s:
                    r, code = s["fn"](d, limit, a.device), 0
                else:
                    f = d / "child.json"
                    f.unlink(missing_ok=True)
                    cmd = s.get("cmd") or [sys.executable, "-P", str(Path(__file__).resolve()), "--child", s["child"], str(f), "--device", s.get("device", a.device),
                                           *(["--board", s["board"], "--out", str(d / "out"), "--budget", str(s["budget"])] if "board" in s else []),
                                           *(["--iters", str(s["iters"])] if "iters" in s else [])]
                    env = {**s.get("env", {}), **({"COPPERWAY_CORE_SITE": str(res / "core-site")} if s.get("core") else {})}
                    code, _ = _run(cmd, d / "log.txt", limit, env)
                    try:
                        r = json.loads(f.read_text(encoding="utf-8")) if "child" in s else {"ok": code == 0}
                    except (OSError, ValueError):
                        r = {"ok": False}
                    if code is None:
                        r.pop("ok", None)
                        hung = 1 if s.get("gpu") else hung
                        r["error"] = f"stopped at its time limit of {limit:.0f} s"
                        if r.get("job") == CONV and _answers(res, a.device, 1):  # slow, not hung: the card does other work at once
                            r = {**r, "ok": True, "seconds": limit, "note_conv": f"{CONV} needed more than the time limit"}
                            r.pop("error")
                            code = 0
                    elif code and not r.get("error") and not r.get("ok"):
                        r["error"] = f"exit code {code}, see {s['id']}/log.txt"
                row.update(r, seconds_total=round(time.monotonic() - t, 1), exit_code=code,
                           status="TIME LIMIT" if code is None else "ok" if r.get("ok") else "FAILED")
            rows.append(row)
            (d / "result.json").write_text(json.dumps(row, indent=1, default=str), encoding="utf-8")
            summary(res, rows, a.mode, a.device)
            print(f"    {row['status']} {row.get('seconds_total', 0):.0f} s  {row.get('error', '')}", flush=True)
            if s.get("verdict"):
                row["note"] = verdict(row)
                (d / "result.json").write_text(json.dumps(row, indent=1, default=str), encoding="utf-8")
                print(row["note"], flush=True)
            if WINDOWS and s["id"] == "card" and row.get("cuda_available") is False:  # a private PC: do not waste its time
                steps = [*steps[:i + 1], *[x for x in steps if x["id"] == "versions"]]
                print("    There is no card to test, so only the facts of this PC follow.", flush=True)
    except KeyboardInterrupt:
        print("stopped by hand: the results so far are kept", flush=True)
    text = summary(res, rows, a.mode, a.device)
    dst = a.results / f"amd-{res.name}-{a.mode}.{'zip' if WINDOWS else 'tar.gz'}"
    pack_results(res, dst)
    print(f"\n{text}\nresults: {dst.resolve()} ({dst.stat().st_size / 1e6:.1f} MB)")
    if any(r.get("cuda_available") is False and r["id"].startswith("card") for r in rows):
        return 3  # no card at all: amd_run.sh does not try a second way
    return 0 if all(r["status"] == "ok" for r in rows) and len(rows) == len(steps) else 1


def _answers(res: Path, device: str, hung: int) -> bool:
    """After a hang: does the GPU answer again? (After four silent tries we stop asking.)"""
    if hung > 4:
        return False
    return _run([sys.executable, "-P", str(Path(__file__).resolve()), "--child", "ping", str(res / "ping.json"), "--device", device],
                res / "ping.txt", 60)[0] == 0


if __name__ == "__main__":
    sys.exit(main())
