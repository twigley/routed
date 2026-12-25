"""`copperway check-env`: the M0 platform proof. Each check returns a dict with ok + details."""
from __future__ import annotations

import os
import platform
import sys
import tempfile
import time
import traceback
from pathlib import Path

from .io import kicad_pcb
from . import platform_macos as mac
from .platform_env import is_macos, is_native_linux, is_windows, is_wsl, kicad_install_hint
from .verify import drc_kicad

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
K10_FIXTURES = [FIXTURES / "ecc83_k10" / "ecc83-pp.kicad_pcb",     # same board, saved by KiCad 10.0.6
                FIXTURES / "pic_programmer" / "pic_programmer.kicad_pcb"]  # KiCad 10 demo


def _guard(fn):
    def wrapped(*a, **k):
        t = time.time()
        try:
            out = fn(*a, **k)
        except Exception as e:  # noqa: BLE001 — check-env reports, never crashes
            out = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc(limit=3)}
        out["seconds"] = round(time.time() - t, 2)
        return out
    wrapped.__name__ = fn.__name__
    return wrapped


@_guard
def check_platform() -> dict:
    rel = platform.release()
    distro = ""
    if Path("/etc/os-release").exists():
        kv = dict(l.split("=", 1) for l in Path("/etc/os-release").read_text().splitlines() if "=" in l)
        distro = kv.get("PRETTY_NAME", "").strip('"')
    wsl2 = is_wsl()
    if is_windows():
        distro = platform.platform()
    out = {"ok": sys.platform == "linux" or is_macos() or is_windows(), "wsl2": wsl2, "kernel": rel, "distro": distro,
           "python": sys.version.split()[0], "cpus": os.cpu_count()}
    if is_macos():  # shortcut: no Apple GPU yet (MPS is a separate piece of work); torch runs on the CPU
        out.update(macos=mac.mac_version(), arch=mac.arch(), note=f"macOS: {mac.GPU_NOTE}; tried on one Apple Silicon Mac without a full run, see docs/platforms/MACOS.md")
    elif is_native_linux():
        out["note"] = "native Linux (wsl2: false); untested on a real native machine, see docs/platforms/NATIVE_LINUX.md"
    if is_windows():
        out["note"] = "native Windows (wsl2: false); tried on one Windows 11 laptop, see docs/platforms/NATIVE_WINDOWS.md"
    return out


@_guard
def check_torch() -> dict:
    import warnings
    import numpy as np
    import torch
    from .device import amd_cards, gpu_info, is_hip, pick_device
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        xpu = bool(hasattr(torch, "xpu") and torch.xpu.is_available())
        name = torch.xpu.get_device_name(0) if xpu else None
    dev = pick_device()
    rng = np.random.default_rng(0)
    a = rng.standard_normal((512, 512), dtype=np.float32)
    b = rng.standard_normal((512, 512), dtype=np.float32)
    ref = a.astype(np.float64) @ b.astype(np.float64)
    got = (torch.from_numpy(a).to(dev) @ torch.from_numpy(b).to(dev)).cpu().numpy()
    rel = float(np.abs(got - ref).max() / np.abs(ref).max())
    out = {"ok": rel < 1e-4, "torch": torch.__version__, "device": dev, "xpu_available": xpu,
           "xpu_device": name, "matmul_rel_err": rel}
    if dev == "cuda":
        out["gpu"] = gpu_info()
    if is_hip():
        out["note"] = "AMD (ROCm) build of PyTorch: tested on one card so far, see docs/platforms/AMD_ROCM_PLAN.md"
        if dev == "cpu":
            out["gpu_reason"] = ("this PyTorch sees no AMD GPU. The Linux driver reports: " + (", ".join(amd_cards()) or "none")
                                 + ". Check that /dev/kfd exists and that your user is in the groups render and video")
    elif not xpu:
        out["xpu_reason"] = ("torch build has no XPU support" if "+xpu" not in torch.__version__
                             else ("XPU build present but no device visible (update the Intel graphics driver: Windows "
                              "32.0.101.9175 or newer; on WSL2 also check /dev/dxg)"))
    return out


@_guard
def check_askiff() -> dict:
    res = []
    with tempfile.TemporaryDirectory() as td:
        for p in sorted(FIXTURES.glob("*/*.kicad_pcb")):
            sub = Path(td) / p.parent.name
            sub.mkdir()
            res.append(kicad_pcb.roundtrip_check(p, sub))
    # Lossless = byte-identical after EOL normalization, for boards KiCad itself saved (generator "pcbnew"): askiff
    # re-prints in KiCad's style, so our own compact test boards (generator "copperway") and pre-KiCad-9 files differ.
    for r, p in zip(res, sorted(FIXTURES.glob("*/*.kicad_pcb"))):
        r["kicad_written"] = b'(generator "pcbnew")' in p.read_bytes()[:400]
    k9plus = [r for r in res if (r["version"] or 0) >= kicad_pcb.KICAD9_VERSION and r["kicad_written"]]
    return {"ok": bool(k9plus) and all(r["identical"] for r in k9plus), "files": res}


@_guard
def check_kicad_cli() -> dict:
    cli = drc_kicad.find_kicad_cli()
    if not cli:
        return {"ok": False, "error": "kicad-cli not found", "fix": kicad_install_hint()}
    ver = drc_kicad.kicad_cli_version(cli)
    r = drc_kicad.run_drc(K10_FIXTURES[0], cli)
    return {"ok": True, "path": cli, "version": ver, "drc_fixture": K10_FIXTURES[0].name,
            "drc_kicad_version": r.kicad_version, "violations": len(r.violations),
            "errors": len(r.errors), "unconnected": len(r.unconnected), "by_type": r.by_type()}


CHECKS = {
    "platform": check_platform,
    "torch": check_torch,
    "askiff_roundtrip": check_askiff,
    "kicad_cli_drc": check_kicad_cli,
}


def run_all(only: list[str] | None = None) -> dict:
    results = {name: fn() for name, fn in CHECKS.items() if not only or name in only}
    # The askiff round-trip is advisory: the router does not need it. It shows as WARN and does not fail the run.
    if not results.get("askiff_roundtrip", {"ok": True})["ok"]:
        results["askiff_roundtrip"]["optional"] = True
    required = [k for k in ("platform", "kicad_cli_drc") if k in results]
    return {"ok": all(results[k]["ok"] for k in required), "checks": results}
