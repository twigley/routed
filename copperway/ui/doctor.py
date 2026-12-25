"""`python -m copperway.ui.doctor`: look at the machine, say in plain words what works and how to fix what does not.

Cheap and read-only (no routing). Each check returns (level, what, fix): level is ok / warn / fail.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import warnings
from pathlib import Path

from .. import platform_macos as mac
from .. import platform_windows
from ..platform_env import is_macos, is_native_linux, is_windows, is_wsl, kicad_install_hint, setup_hint

OK, WARN, FAIL = "ok", "warn", "fail"


def _python():
    v = sys.version_info
    if v >= (3, 12):
        return OK, f"Python {v.major}.{v.minor}", ""
    return FAIL, f"Python {v.major}.{v.minor}", "Copperway needs Python 3.12 or newer: use the Copperway environment's python."


def _wsl():
    if is_macos():
        return OK, f"macOS {mac.mac_version()} ({mac.arch()}); {mac.GPU_NOTE}", "Tried on one Apple Silicon Mac, without a full run: see docs/platforms/MACOS.md."
    if is_windows():
        level, what, _ = platform_windows.platform_row()
        return level, what, "Tried on one Windows 11 laptop so far: see docs/platforms/NATIVE_WINDOWS.md."
    if not is_wsl():
        if not is_native_linux():
            return FAIL, f"unsupported platform ({sys.platform})", "Copperway runs on Windows, Linux (native or WSL2) and macOS."
        return OK, "native Linux (not WSL2)", "Untested on a real native Linux machine so far: see docs/platforms/NATIVE_LINUX.md."
    cwd = str(Path.cwd())
    if cwd.startswith("/mnt/"):
        return WARN, f"working folder is on a Windows drive ({cwd})", \
            "Files there are slow to read from WSL. Fine for your board; keep the Copperway install itself under your Linux home (~)."
    return OK, "WSL2 detected", ""


def _torch():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # the Level Zero Sysman warning is harmless
            import torch
            from ..device import amd_cards, gpu_info, is_hip, pick_device
            dev = pick_device()
            xpu_present = bool(hasattr(torch, "xpu") and torch.xpu.is_available())
            name = torch.cuda.get_device_name(0) if dev == "cuda" else torch.xpu.get_device_name(0) if dev == "xpu" else "no GPU"
            gpu = gpu_info() if dev == "cuda" and is_hip() else None
            nvidia = gpu_info() if torch.cuda.is_available() and not is_hip() else None
            cuda_build = getattr(getattr(torch, "version", None), "cuda", None)
    except Exception as e:  # noqa: BLE001 — a diagnostic must not crash
        again = "Close copperway, then double-click Start-copperway.cmd (it repairs PyTorch)." if is_windows() else \
            f"Run {setup_hint()} again (it installs the right PyTorch for your GPU)."
        return FAIL, f"PyTorch is not usable ({type(e).__name__})", again
    if nvidia and is_windows() and nvidia["path"] == "plain relaxation (slow)":  # no Triton there, and the core does not start
        what = f"PyTorch {torch.__version__}: {nvidia['name']} found, but the fast GPU path does not start"
        from ..router import core
        what += ", routing on the CPU" if dev == "cpu" else " (slow path)"
        if "driver" in core.WHY:
            return WARN, what, f"Reason: {core.WHY}. Then start copperway again. Until then routing works, without the GPU."
        return WARN, what, (f"Reason: {core.WHY or 'unknown'}. To repair it, use the ZIP file of a copperway release (it has the folder "
                            "wheels), and run Start-copperway.cmd -Gpu. Until then routing works, without the GPU.")
    if nvidia and not is_windows() and nvidia["path"] == "plain relaxation (slow)":  # no core, and Triton does not start (no C compiler?)
        from ..device import core_note
        what = f"PyTorch {torch.__version__}: {nvidia['name']} found, but the fast GPU path does not start"
        what += ", routing on the CPU" if dev == "cpu" else " (plain path, slow)"
        return WARN, what, (core_note("cuda") or "") + " Until then routing works" + (", on the CPU." if dev == "cpu" else ", but slowly.")
    if nvidia and dev == "cuda" and nvidia["path"] == "Triton scans":  # no core: Triton runs, a little slower
        from ..device import core_note
        note = core_note(dev)
        if note:
            return OK, f"PyTorch {torch.__version__} on cuda: {nvidia['name']}, search path: Triton scans", note
    if cuda_build and not nvidia and dev == "cpu" and is_windows():
        return WARN, f"PyTorch {torch.__version__} is the build for Nvidia cards, but it sees no card: routing on the CPU", \
            ("Install or update the Nvidia driver (595 or newer): https://www.nvidia.com/drivers. No Nvidia card in this PC? Run "
             "Start-copperway.cmd -Cpu for the smaller CPU build. Routing works in both cases.")
    if gpu is None and dev == "cpu" and is_hip() and is_windows() and torch.cuda.is_available():
        return WARN, f"PyTorch {torch.__version__}: AMD GPU {torch.cuda.get_device_name(0)} found, routing on the CPU", \
            ("The compiled search core for AMD has never run on Windows, so it is off. To try it, set the variable "
             "COPPERWAY_HIP_CORE=1. To test your card, run Test-AMD.cmd: see docs/platforms/AMD_TEST.md.")
    amd = "Only one AMD card has been tested so far: see docs/platforms/AMD_ROCM_PLAN.md."
    if gpu:
        msg = f"PyTorch {torch.__version__} on an AMD GPU: {gpu['name']} ({gpu['arch']}, {gpu['runtime']}), {gpu['path']}"
        return (OK, msg, amd) if gpu["path"] in ("Triton scans", "Rust core") else \
            (WARN, msg, ("There is no Triton for Windows. " if is_windows() else "The Triton scans do not start. They need the package triton-rocm "
                                "(or triton) and a C compiler (gcc). ") + amd)
    if dev == "cpu" and is_hip():
        return WARN, f"PyTorch {torch.__version__} (ROCm build) sees no AMD GPU, running on the CPU", \
            ("The Linux driver reports: " + (", ".join(amd_cards()) or "no AMD GPU") + ". Check that /dev/kfd exists and that "
             "your user is in the groups render and video. " + amd)
    if dev == "cpu" and (cards := amd_cards()):
        return WARN, f"PyTorch {torch.__version__}, running on the CPU; an AMD GPU is present ({', '.join(cards)})", \
            "This PyTorch build cannot use it. The ROCm build can. " + amd
    if dev == "cpu" and xpu_present:  # device.pick_device: Intel GPU without Triton scans < CPU with numba scans
        return OK, f"PyTorch {torch.__version__}: Intel GPU found, routing on the CPU with numba scans (faster here)", \
            "The GPU only wins with Triton scans (20-60x fewer rounds); setting those up on Windows is manual, see docs/platforms/INTEL_XPU.md."
    fast = importlib.util.find_spec("numba") is not None  # optional fast CPU scans (docs/platforms/CPU_SCAN.md)
    hint = "" if fast else f" Faster CPU routing (much fewer router seconds in tests, same routes): {sys.executable} -m pip install numba (optional)."
    if dev == "cpu" and is_macos():
        mps = "The Apple GPU (--device mps) works but was no faster than the CPU on a small board; see docs/platforms/APPLE_MPS.md."
        if fast:
            return OK, f"PyTorch {torch.__version__}, running on the CPU with numba scans (the normal choice on a Mac)", mps
        return WARN, f"PyTorch {torch.__version__}, running on the CPU (works; faster with numba)", mps + hint
    if dev == "cpu" and is_windows():
        if fast:
            return OK, f"PyTorch {torch.__version__}, running on the CPU with numba scans (the normal choice on Windows)", \
                "A GPU is optional: see docs/INSTALL.md, section GPU support."
        return WARN, f"PyTorch {torch.__version__}, running on the CPU without numba (slow)", \
            ("Install numba first." + hint + " For a GPU: update its driver (Intel: 32.0.101.9175 or newer), then run Start-copperway.cmd -Gpu; "
             "see docs/platforms/NATIVE_WINDOWS.md.")
    if dev == "cpu":
        return WARN, f"PyTorch {torch.__version__}, running on the CPU" + (" with numba scans" if fast else ""), \
            ("Works" + (", with numba scans." if fast else ", but slow without a GPU.") + " Nvidia: update the Windows driver (WSL2 needs no extra driver). Intel: see docs/platforms/INTEL_XPU.md." + hint)
    msg = f"PyTorch {torch.__version__} on {dev}: {name}"
    if nvidia:
        return OK, f"{msg}, search path: {nvidia['path']}", ""
    if dev == "xpu" and is_windows():  # torch's wheel pulls triton-xpu; whether it builds needs MSVC + Level Zero SDK
        return OK, msg, ("Triton scans (20-60x fewer rounds on Linux) need MSVC Build Tools + the Level Zero SDK here "
                         "(manual, see docs/platforms/INTEL_XPU.md); without them the plain path runs. The 'Level Zero Sysman' warning is harmless.")
    if dev == "xpu" and not Path("/usr/include/level_zero/ze_api.h").exists():
        return WARN, msg + " (slow path)", "Optional 20x speed-up on Intel: sudo apt install libze-dev. The 'Level Zero Sysman' warning is harmless."
    return OK, msg, ""


def _kicad_cli():
    try:
        from ..verify.drc_kicad import find_kicad_cli, kicad_cli_version
        cli = find_kicad_cli()
    except Exception as e:  # noqa: BLE001
        return FAIL, f"cannot look for kicad-cli ({type(e).__name__})", "Reinstall copperway."
    if not cli:
        return FAIL, "kicad-cli not found", kicad_install_hint()
    try:
        ver = kicad_cli_version(cli) or "version unknown"
    except (OSError, subprocess.SubprocessError):
        return FAIL, f"kicad-cli does not start: {cli}", (
            "Check the path in the variable COPPERWAY_KICAD_CLI, or remove the variable. " + kicad_install_hint())
    kind = "the Windows one (fine)" if cli.lower().endswith(".exe") and is_wsl() else "native"
    if not ver.startswith("10"):
        return WARN, f"kicad-cli {ver} ({kind})", "Copperway needs KiCad 10 to read schematics and to check the board. " + kicad_install_hint()
    return OK, f"kicad-cli {ver}, {kind}", ""


CHECKS = [("Python", _python), ("Platform", _wsl), ("GPU / PyTorch", _torch), ("kicad-cli", _kicad_cli)]


def run() -> list[dict]:
    out = []
    for name, fn in CHECKS:
        try:
            level, what, fix = fn()
        except Exception as e:  # noqa: BLE001
            level, what, fix = FAIL, f"check crashed: {type(e).__name__}: {e}", "Please report this."
        out.append({"name": name, "level": level, "what": what, "fix": fix})
    return out


def main() -> int:
    rows = run()
    for r in rows:
        print(f"[{r['level'].upper():4}] {r['name']}: {r['what']}")
        if r["fix"]:
            print(f"         -> {r['fix']}")
    bad = [r for r in rows if r["level"] == FAIL]
    print("\nReady to route." if not bad else f"\n{len(bad)} problem(s) must be fixed first (marked FAIL).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
