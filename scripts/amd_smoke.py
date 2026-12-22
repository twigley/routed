"""AMD ROCm smoke test (never run on AMD yet). Run from the repository root, about 5 minutes:
    python scripts/amd_smoke.py [board.kicad_pcb] [--budget SEC] [--device cpu]
Prints the torch, HIP and device facts, a matmul, a Triton launch and the Rust core status. Then it routes a fixture board on
the GPU and on the CPU (one process each) and compares open connections and DRC errors. Exit 0 = all checks passed.
--device cpu tries the script itself on a machine without an AMD GPU."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
fails = []


def check(name, ok, info=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {info}", flush=True)
    if not ok:
        fails.append(name)


def route(board, device, budget, drc):
    with tempfile.TemporaryDirectory(prefix=f"amd_smoke_{device}_", ignore_cleanup_errors=True) as td:
        out = Path(td) / "out"
        try:
            p = subprocess.run([sys.executable, "-P", "-m", "pcbroute.router.route", str(board), str(out), "--device", device,
                                "--budget", str(budget), *([] if drc else ["--no-drc"])], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=budget * 2 + 120)
        except subprocess.TimeoutExpired:
            return None, "stopped at the time limit"
        if p.returncode not in (0, 2):  # (2: the board is not complete, but there is a result)
            return None, p.stderr[-1500:]
        return json.loads((out / "report.json").read_text(encoding="utf-8")), p.stderr[-500:]


ap = argparse.ArgumentParser()
ap.add_argument("board", nargs="?", default=str(ROOT / "tests/fixtures/ecc83/ecc83-pp.kicad_pcb"))
ap.add_argument("--budget", type=float, default=120.0)
ap.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
a = ap.parse_args()

print("torch", torch.__version__, "| hip", torch.version.hip, "| cuda", torch.version.cuda)
if a.device == "cuda":
    check("ROCm build of torch", bool(torch.version.hip))
    check("torch.cuda.is_available", torch.cuda.is_available())
    if not torch.cuda.is_available():
        sys.exit("no GPU visible (see docs/platforms/AMD_ROCM_PLAN.md: /dev/kfd, render and video groups)")
    print("device", torch.cuda.get_device_name(0), "| arch", getattr(torch.cuda.get_device_properties(0), "gcnArchName", "?"))
x = torch.randn(512, 512, device=a.device)
check("matmul vs cpu", torch.allclose((x @ x).cpu(), x.cpu() @ x.cpu(), rtol=1e-3, atol=1e-2))

from pcbroute.router import core, sweep  # noqa: E402
from pcbroute.verify.drc_kicad import find_kicad_cli  # noqa: E402
if a.device == "cuda":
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

drc = bool(find_kicad_cli())
check("kicad-cli found", drc)
g, gi = route(a.board, a.device, a.budget, drc)
c, ci = route(a.board, "cpu", a.budget, drc)
check("GPU route ran", g is not None, gi if g is None else "")
check("CPU route ran", c is not None, ci if c is None else "")
if g and c:
    print("open connections: GPU", g["unrouted"], "| CPU", c["unrouted"])
    check("open connections GPU <= CPU", g["unrouted"] <= c["unrouted"])
    gd, cd = g.get("kicad_drc"), c.get("kicad_drc")
    if gd and cd:
        print("KiCad unconnected / errors: GPU", gd["unconnected"], gd["errors"], "| CPU", cd["unconnected"], cd["errors"])
        check("KiCad unconnected GPU <= CPU", gd["unconnected"] <= cd["unconnected"])
        check("routing errors GPU <= CPU", gd["routing_errors"] <= cd["routing_errors"])
sys.exit(1 if fails else 0)
