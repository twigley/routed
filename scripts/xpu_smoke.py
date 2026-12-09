"""Intel GPU (PyTorch XPU) smoke test, Windows or Linux: python scripts/xpu_smoke.py [--skip-cpu] [--budget S]

Prints the torch / XPU facts, runs the xpu_compat stock-op probe in-process, routes tests/fixtures/si/si.kicad_pcb
with --device xpu and --device cpu (each in its own process), compares the results and ends with a summary to paste
back. Without an XPU it says so and only does the CPU route. The CPU route takes about 5 minutes on si (use --skip-cpu).
Read-only on the repo: outputs go to a temp folder (deleted at the end).
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / "tests" / "fixtures" / "si" / "si.kicad_pcb"


def facts() -> dict:
    out = {"python": sys.version.split()[0], "os": platform.platform(), "torch": None, "xpu": False, "device": None,
           "driver": None, "triton": None}
    try:
        import torch
    except ImportError as e:
        out["error"] = f"torch is not importable: {e}"
        return out
    out["torch"] = torch.__version__
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out["xpu"] = bool(hasattr(torch, "xpu") and torch.xpu.is_available())
        if out["xpu"]:
            p = torch.xpu.get_device_properties(0)
            out["device"] = p.name
            out["driver"] = getattr(p, "driver_version", None)
            out["memory_gb"] = round(p.total_memory / 2**30, 1)
    try:
        import triton
        out["triton"] = triton.__version__
    except ImportError:
        pass
    return out


def stock_probe() -> dict | None:
    import torch  # noqa: F401
    from pcbroute.router import xpu_compat
    try:
        rep = xpu_compat.stock_report()
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}
    return rep


def route(device: str, out_dir: Path, budget: float) -> dict:
    cmd = [sys.executable, "-W", "ignore", "-m", "pcbroute.router.route", str(BOARD), str(out_dir), "--device", device,
           "--no-drc", "--budget", str(budget)]
    t0 = time.monotonic()
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    wall = round(time.monotonic() - t0, 1)
    rep = out_dir / "report.json"
    if r.returncode != 0 or not rep.exists():
        return {"device": device, "ok": False, "wall_s": wall, "error": (r.stderr or r.stdout)[-1500:]}
    j = json.loads(rep.read_text(encoding="utf-8"))
    return {"device": device, "ok": True, "wall_s": wall, "route_s": j.get("seconds"), "negotiation_rounds": len(j.get("rounds") or []),
            "segments": j.get("segments"), "vias": j.get("vias"), "unrouted": j.get("unrouted"),
            "connections": j.get("connections"), "length_mm": (j.get("quality") or {}).get("length_mm")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-cpu", action="store_true", help="route on the XPU only")
    ap.add_argument("--budget", type=float, default=900.0, help="seconds per route")
    a = ap.parse_args()
    f = facts()
    print("== environment")
    for k, v in f.items():
        print(f"  {k}: {v}")
    if f.get("error"):
        print("RESULT: torch missing; run scripts/setup_env.ps1 (Windows) or setup_env.sh")
        return 1
    stock = None
    if f["xpu"]:
        print("== stock XPU ops vs CPU (python -m pcbroute.router.xpu_compat)")
        stock = stock_probe()
        print(" ", {k: ("ok" if v is True else "WRONG" if v is False else v) for k, v in stock.items()})
        if "error" not in stock:
            print("  ->", "shim not needed on this stack" if all(stock.values()) else "shim will be installed by the router")
    else:
        print("== no Intel GPU: torch.xpu.is_available() is False.")
        print("   Windows: update the Intel graphics driver (32.0.101.9175 or newer) and check the torch build is '+xpu'.")
        print("   Doing the CPU part only.")
    tmp = Path(tempfile.mkdtemp(prefix="pcbroute-xpu-smoke-"))
    runs = []
    try:
        for dev in (["xpu"] if f["xpu"] else []) + ([] if a.skip_cpu else ["cpu"]):
            print(f"== routing si on {dev} ...", flush=True)
            runs.append(route(dev, tmp / dev, a.budget))
            print(" ", runs[-1], flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    by = {r["device"]: r for r in runs}
    same = None
    if "xpu" in by and "cpu" in by and by["xpu"]["ok"] and by["cpu"]["ok"]:
        keys = ("segments", "vias", "unrouted", "length_mm")
        same = all(by["xpu"][k] == by["cpu"][k] for k in keys)
        print("== xpu vs cpu:", "identical" if same else "DIFFERENT", {k: (by["xpu"][k], by["cpu"][k]) for k in keys})
    print("\n==== SUMMARY (copy from here) ====")
    print(json.dumps({"env": f, "stock_ops": stock, "runs": runs, "xpu_equals_cpu": same}, indent=1))
    ok = all(r["ok"] for r in runs) and (not f["xpu"] or "xpu" in by)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
