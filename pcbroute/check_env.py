"""`pcbroute check-env`: the M0 platform proof. Each check returns a dict with ok + details."""
from __future__ import annotations

import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from .executor.engine_client import ENGINE_INSTALL, EngineClient, EngineError, engine_installed, engine_paths
from .io import kicad_pcb
from . import platform_macos as mac
from .platform_env import is_macos, is_native_linux, is_windows, is_wsl, kicad_install_hint
from .verify import drc_kicad

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
K9_FIXTURE = FIXTURES / "ecc83" / "ecc83-pp.kicad_pcb"           # KiCad 9 format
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
    from .device import pick_device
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
    if not xpu:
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
    # re-prints in KiCad's style, so our own compact test boards (generator "pcbroute") and pre-KiCad-9 files differ.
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


def _no_engine() -> dict:
    return {"ok": True, "skipped": True,
            "note": f"engine not installed (only needed for --router portfolio): {ENGINE_INSTALL}"}


def _engine_python() -> str:
    return os.environ.get("PCBROUTE_ENGINE_PYTHON", sys.executable)


@_guard
def check_engine_route() -> dict:
    """Load a KiCad 9 board, rip up all routing, route one ratsnest edge through PNS, read DRC back."""
    if not engine_installed():
        return _no_engine()
    with EngineClient(python=_engine_python()) as eng, tempfile.TemporaryDirectory() as td:
        src = Path(td) / K9_FIXTURE.name
        shutil.copy(K9_FIXTURE, src)
        shutil.copy(K9_FIXTURE.with_suffix(".kicad_pro"), src.with_suffix(".kicad_pro"))
        eng.construct(src, engine_seed=0)
        r = eng.r
        nets = sorted({t.net_code for t in r.get_tracks()} | {v.net_code for v in r.get_vias()})
        removed = r.delete_routing_of_nets(nets)
        r.build_connectivity()
        edges = r.get_ratsnest()
        before = r.get_unrouted_count()
        e = min(edges, key=lambda e: math.hypot(e.x2_mm - e.x1_mm, e.y2_mm - e.y1_mm))
        # layer -2 = UNSELECTED_LAYER (THT pad on all layers); start_route accepts it but fix_route then
        # kills the engine process, so always start on a real copper layer (F.Cu = 0 in KiCad 9 ids).
        layer = e.layer1 if e.layer1 >= 0 else 0
        r.set_routing_mode(2)  # walkaround
        started = r.start_route(e.x1_mm, e.y1_mm, layer)
        fixed = r.fix_route(e.x2_mm, e.y2_mm) if started else False
        reason = r.get_failure_reason()
        r.build_connectivity()
        after = r.get_unrouted_count()
        drc = r.run_drc()
        unconnected = [v for v in drc if v.error_type.startswith("Missing connection")]
        out_board = Path(td) / "routed.kicad_pcb"
        r.save(str(out_board))
        ver = kicad_pcb.format_version(out_board)
        # DRC read-back must agree with connectivity: exactly the remaining connections are unconnected
        return {"ok": bool(started and fixed and after == before - 1 and len(unconnected) == after
                           and len(drc) == len(unconnected)),
                "fixture": K9_FIXTURE.name, "copper_layers": r.get_copper_layer_count(),
                "removed_items": removed, "unrouted_before": before, "unrouted_after": after,
                "edge": dict(net=e.net_code, x1=e.x1_mm, y1=e.y1_mm, x2=e.x2_mm, y2=e.y2_mm, layer=layer),
                "start_route": started, "fix_route": fixed, "failure_reason": reason,
                "drc_violations": len(drc), "drc_types": sorted({v.error_type for v in drc}),
                "drc_unconnected": len(unconnected), "saved_format_version": ver[0]}


@_guard
def check_engine_k10() -> dict:
    """R1: does the KiCad 9.0.8 engine load boards saved by KiCad 10?"""
    if not engine_installed():
        return _no_engine()
    from .io.downconvert import downconvert_file

    def try_load(path: Path) -> dict:
        with EngineClient(python=_engine_python()) as eng:
            try:
                eng.construct(path, engine_seed=0)
                return dict(loaded=True, pads=len(eng.r.get_pads()), tracks=eng.r.get_track_count(),
                            vias=eng.r.get_via_count(), unrouted=eng.r.get_unrouted_count())
            except EngineError as e:
                return dict(loaded=False, error=f"{e.etype}: {e.msg}"[:300])

    results = []
    with tempfile.TemporaryDirectory() as td:
        for f in [K9_FIXTURE, *K10_FIXTURES]:
            row = {"file": f"{f.parent.name}/{f.name}", "format_version": kicad_pcb.format_version(f)[0],
                   "raw": try_load(f)}
            if row["format_version"] > kicad_pcb.KICAD9_VERSION:
                dst = Path(td) / f"{f.parent.name}.kicad_pcb"
                downconvert_file(f, dst)
                row["downconverted"] = try_load(dst)
            results.append(row)
    k10 = [r for r in results if "downconverted" in r]
    return {"ok": all(r["raw"]["loaded"] or r["downconverted"]["loaded"] for r in k10),
            "k10_raw_loads": all(r["raw"]["loaded"] for r in k10),
            "k10_downconverted_loads": all(r["downconverted"]["loaded"] for r in k10), "boards": results}


@_guard
def check_claude() -> dict:
    from .agent.planner_agent import claude_exe
    exe = claude_exe()
    if not exe:
        return {"ok": False, "error": "claude CLI not found on PATH or in ~/.local/bin (agent escalation disabled)"}
    v = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    return {"ok": True, "path": exe, "version": v}


CHECKS = {
    "platform": check_platform,
    "torch": check_torch,
    "askiff_roundtrip": check_askiff,
    "kicad_cli_drc": check_kicad_cli,
    "engine_route": check_engine_route,
    "engine_kicad10_load": check_engine_k10,
    "claude_cli": check_claude,
}


def run_all(only: list[str] | None = None) -> dict:
    results = {name: fn() for name, fn in CHECKS.items() if not only or name in only}
    # a lite install (no engine) is complete: the askiff round-trip and the engine route only matter with the engine
    if not engine_installed() and not results.get("askiff_roundtrip", {"ok": True})["ok"]:
        results["askiff_roundtrip"]["optional"] = True  # shown as WARN, does not fail a lite install
    required = [k for k in ("platform", "askiff_roundtrip", "kicad_cli_drc", "engine_route") if k in results
                and (engine_installed() or k not in ("askiff_roundtrip", "engine_route"))]
    return {"ok": all(results[k]["ok"] for k in required), "checks": results}
