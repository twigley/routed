"""AMD ROCm smoke test (first passed on a Radeon RX 6700 XT, 2026-12-22). Run from the repository root, about 5 minutes:
    python scripts/amd_smoke.py [board.kicad_pcb] [--budget SEC] [--device cpu]
Prints the torch, HIP and device facts, a matmul, a Triton launch and the Rust core status. Then it routes a fixture board on
the GPU and on the CPU (one process each) and compares unconnected / DRC errors. Exit 0 = all checks passed.
A complete route that is not ready to order (router exit code 2) still goes into the comparison.
--device cpu tries the script itself on a machine without an AMD GPU."""
import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for d in (str(ROOT), str(ROOT / "scripts")):
    if d not in sys.path:
        sys.path.insert(0, d)
from _route_run import run_route  # noqa: E402

fails = []


def check(name, ok, info=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {info}", flush=True)
    if not ok:
        fails.append(name)


def route(board, device, budget, drc=True):
    with tempfile.TemporaryDirectory(prefix=f"amd_smoke_{device}_", ignore_cleanup_errors=True) as td:
        return run_route(board, Path(td) / "out", ["--device", device, *([] if drc else ["--no-drc"])], budget=budget)


def gpu_checks(device):
    import torch
    print("torch", torch.__version__, "| hip", torch.version.hip, "| cuda", torch.version.cuda)
    if device == "cuda":
        check("ROCm build of torch", bool(torch.version.hip))
        check("torch.cuda.is_available", torch.cuda.is_available())
        if not torch.cuda.is_available():
            sys.exit("no GPU visible (see docs/platforms/AMD_ROCM_PLAN.md: /dev/kfd, render and video groups)")
        print("device", torch.cuda.get_device_name(0), "| arch", getattr(torch.cuda.get_device_properties(0), "gcnArchName", "?"))
    x = torch.randn(512, 512, device=device)
    check("matmul vs cpu", torch.allclose((x @ x).cpu(), x.cpu() @ x.cpu(), rtol=1e-3, atol=1e-2))
    if device != "cuda":
        return
    from copperway.router import core, sweep
    D = torch.full((1, 1, 4, 4), float("inf"), device="cuda")
    D[0, 0, 0, 0] = 0
    C = torch.ones_like(D)
    flag = torch.zeros(1, dtype=torch.int32, device="cuda")
    try:
        for _ in range(6):
            sweep.relax(D, C, flag, {})
        check("Triton scan kernel", abs(D[0, 0, 3, 3].item() - 3 * 2 ** 0.5) < 1e-4, f"corner={D[0, 0, 3, 3].item():.4f} (want 4.2426)")
    except Exception as e:  # noqa: BLE001
        check("Triton scan kernel", False, repr(e)[:300])
    check("Rust core not loaded (it is CUDA only)", core.load() is None)


def compare_routes(board, device, budget, drc=True):
    g, c = route(board, device, budget, drc), route(board, "cpu", budget, drc)
    check("GPU route ran", g.report is not None, g.error or "")
    check("CPU route ran", c.report is not None, c.error or "")
    for name, r in (("GPU", g), ("CPU", c)):
        if r.report is not None:
            print(f"info, not a check: {name} board {r.ready}")
    if g.report is not None and c.report is not None:
        gd, cd = g.report.get("kicad_drc"), c.report.get("kicad_drc")
        if gd and cd:
            print("GPU unconnected/errors", gd["unconnected"], gd["errors"], "| CPU", cd["unconnected"], cd["errors"])
            check("unconnected GPU <= CPU", gd["unconnected"] <= cd["unconnected"])
            check("DRC errors GPU <= CPU", gd["errors"] <= cd["errors"])
        elif not drc:  # KiCad is optional on a private PC
            print("info, not a check: no KiCad here, so no design rule check")
            check("open connections GPU <= CPU", g.report["unrouted"] <= c.report["unrouted"], f"{g.report['unrouted']} and {c.report['unrouted']}")
        else:
            print("no kicad_drc in report (kicad-cli missing?); GPU keys:", sorted(g.report)[:12])
            check("DRC available", False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board", nargs="?", default=str(ROOT / "tests/fixtures/ecc83/ecc83-pp.kicad_pcb"))
    ap.add_argument("--budget", type=float, default=120.0)
    ap.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    a = ap.parse_args(argv)
    fails.clear()
    gpu_checks(a.device)
    from copperway.verify.drc_kicad import find_kicad_cli
    compare_routes(a.board, a.device, a.budget, bool(find_kicad_cli()))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
