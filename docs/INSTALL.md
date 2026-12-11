# Install

Status: current, 2026-12-11.

## Requirements

- WSL2 with Ubuntu 24.04, `git` and `curl`.
- KiCad 10 on Windows, in its default folder. pcbroute finds `/mnt/c/Program Files/KiCad/*/bin/kicad-cli.exe`.
- A native `kicad-cli` on `PATH`, or the variable `PCBROUTE_KICAD_CLI` (full path to `kicad-cli`), also works.

## Steps

1. Run the setup script. It needs no `sudo`. It creates a micromamba environment with `torch` and pcbroute, and checks
   `kicad-cli`. You can run it again at any time.

   ```bash
   bash scripts/setup_env.sh
   ```

2. Check the install:

   ```bash
   .work/mamba/envs/pcbroute/bin/pcbroute check-env
   ```

   `check-env` prints one line per check. `overall: OK` needs the platform and the kicad-cli DRC. If the engine is
   installed, it also needs the askiff round-trip and the engine route. The `torch` and `claude_cli` lines are for
   information only.

3. Optional: put the `bin` folder on your `PATH`, so you can type `pcbroute` without the full path.

   ```bash
   export PATH="$PWD/.work/mamba/envs/pcbroute/bin:$PATH"
   ```

If something is missing, run `python -m pcbroute.ui.doctor`. It checks Python, WSL2, the GPU, `kicad-cli`, the engine
and the `claude` command, and it says how to fix each problem.

## The lite install and the engine

The default install is lite. It has all that `pcbroute auto` needs with the GPU router. It skips the KiCad 9 routing
engine. The old install built the engine in about one hour and 2.2 GB (the figures from the plan; we did not time
the lite steps).

You need the engine only for these cases: `--router portfolio`, a rules file (`-c`), `--guides`, existing tracks you
want to keep, and the commands `plan`, `revise` and `bench`. A command that needs the engine stops at once, and its
message names the command. To add the engine later, on top of a lite install:

```bash
bash scripts/setup_env.sh --with-engine   # builds the engine: the one-hour step
bash scripts/setup_env.sh --dry-run       # prints what each step does (add --with-engine to see the engine steps)
```

Without the engine, `check-env` shows `SKIP` or `WARN` for the askiff and engine lines, with the text
`engine not installed (only needed for --router portfolio)`. The overall result can still be OK.

## GPU support

`check-env` (the `torch` line) shows which device the router uses. The default device is `cuda`, else `xpu`, else
`cpu`.

| Hardware | Status |
|---|---|
| Nvidia (CUDA), WSL2 with the Windows Nvidia driver | Fastest. Setup installs CUDA torch and CuPy when `nvidia-smi` works |
| Intel GPU (PyTorch XPU) | Works. Tested on one Lunar Lake iGPU (Arc 140V). Triton scans need `sudo apt install libze-dev` (Ubuntu). The Intel compute runtime should be 26.40 or newer: older versions return wrong results for four basic operations. pcbroute detects this and works around it, about 20 % slower. See [Intel XPU](platforms/INTEL_XPU.md) |
| CPU | Works, slower |
| AMD (ROCm) | A plan only, never run: [AMD ROCm plan](platforms/AMD_ROCM_PLAN.md) |

Setup installs the Intel XPU torch build when no Nvidia GPU is visible. The router then uses `xpu` if the Intel
device is visible, and the CPU if it is not.

## Other platforms

All three are implemented in code and are not tested on a real machine.

- **Native Linux** (no WSL; Ubuntu, Debian or Fedora with a native KiCad 10). Use the same `setup_env.sh`.
  `pcbroute ui` opens your browser with `xdg-open`. `pcbroute ui --make-shortcut` adds an application-menu entry.
  See [Native Linux](platforms/NATIVE_LINUX.md).
- **macOS** (Apple Silicon first). The router runs on the CPU. The Apple GPU (`--device mps`) is opt-in and untested.
  Lite install only. Install KiCad 10 from the dmg or with `brew install --cask kicad`, then run `setup_env.sh`.
  See [macOS](platforms/MACOS.md).
- **Native Windows** (no WSL; Windows 10 or 11 with KiCad 10). In PowerShell, run `.\scripts\setup_env.ps1 -DryRun`
  to see the steps, then `.\scripts\setup_env.ps1`. The script makes a private Python environment under `.work\`
  and installs PyTorch for CUDA, Intel GPU (XPU) or CPU, as Windows reports. `scripts\xpu_smoke.py` checks an Intel GPU.
  The KiCad 9 engine (`--router portfolio`) is not available there. The GPU router is. Triton scans on Windows need
  a manual compiler setup. Without it, the GPU router uses a slower plain path. See [Native Windows](platforms/NATIVE_WINDOWS.md).

Related notes: [CPU scans with numba](platforms/CPU_SCAN.md), [Apple GPU (MPS)](platforms/APPLE_MPS.md).

## Optional: Claude placement hints

Placement uses rules by default. With `--agent` and the `claude` command (Claude Code) on `PATH` or in
`~/.local/bin`, the placement step also reads the netlist for functional blocks. It cost about $0.002 in the one run
we checked. A benchmark showed no clear gain ([model review](history/MODEL_REVIEW.md), section 5). If `claude` is
missing, pcbroute skips this step and writes `claude CLI not on PATH` in `placement.json`.
