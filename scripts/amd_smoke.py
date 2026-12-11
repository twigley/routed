"""AMD ROCm smoke test (untested on AMD; nothing imports this). Run from the repo root, ~10 min:
    python scripts/amd_smoke.py [board.kicad_pcb] [--budget SEC]
Prints torch/HIP/device info, a matmul, a Triton launch, the Rust-core status, then routes a fixture board on
the GPU and on the CPU (subprocess each) and compares unconnected / DRC errors. Exit 0 = all checks passed."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
fails = []


def check(name, ok, info=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {info}")
    if not ok:
        fails.append(name)


def route(board, device, budget):
    out = tempfile.mkdtemp(prefix=f"amd_smoke_{device}_")
    p = subprocess.run([sys.executable, "-m", "pcbroute.router.route", str(board), out, "--device", device,
                        "--budget", str(budget)], cwd=ROOT, capture_output=True, text=True)
    if p.returncode:
        return None, p.stderr[-1500:]
    rep = json.loads(p.stdout.strip().splitlines()[-1])
    return rep, p.stderr[-500:]


ap = argparse.ArgumentParser()
ap.add_argument("board", nargs="?", default=str(ROOT / "tests/fixtures/ecc83/ecc83-pp.kicad_pcb"))
ap.add_argument("--budget", type=float, default=120.0)
a = ap.parse_args()

print("torch", torch.__version__, "| hip", torch.version.hip, "| cuda", torch.version.cuda)
check("ROCm build of torch", bool(torch.version.hip))
check("torch.cuda.is_available", torch.cuda.is_available())
if not torch.cuda.is_available():
    sys.exit("no GPU visible (see docs/platforms/AMD_ROCM_PLAN.md: HSA_OVERRIDE_GFX_VERSION, render/video groups)")
print("device", torch.cuda.get_device_name(0), "| arch", getattr(torch.cuda.get_device_properties(0), "gcnArchName", "?"))
x = torch.randn(512, 512, device="cuda")
check("matmul vs cpu", torch.allclose((x @ x).cpu(), x.cpu() @ x.cpu(), rtol=1e-3, atol=1e-2))

from pcbroute.router import core, sweep  # noqa: E402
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
print("Rust core:", "loaded (unexpected on AMD)" if core.load() else "not loaded (expected on AMD: Triton path)")

g, gi = route(a.board, "cuda", a.budget)
c, ci = route(a.board, "cpu", a.budget)
check("GPU route ran", g is not None, gi if g is None else "")
check("CPU route ran", c is not None, ci if c is None else "")
if g and c:
    gd, cd = g.get("kicad_drc"), c.get("kicad_drc")
    if gd and cd:
        print("GPU unconnected/errors", gd["unconnected"], gd["errors"], "| CPU", cd["unconnected"], cd["errors"])
        check("unconnected GPU <= CPU", gd["unconnected"] <= cd["unconnected"])
        check("DRC errors GPU <= CPU", gd["errors"] <= cd["errors"])
    else:
        print("no kicad_drc in report (kicad-cli missing?); GPU keys:", sorted(g)[:12])
        check("DRC available", False)
sys.exit(1 if fails else 0)
