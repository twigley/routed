#!/usr/bin/env bash
# Reproducible, sudo-free setup for pcbroute on Linux / WSL2 (tested: WSL2 Ubuntu 24.04):
#   micromamba env (C++ toolchain + KiCad 9.0.8 build deps from PCBWorld's environment.yml),
#   PCBWorld engine at a pinned commit + our patches (kicad_rl_router + kicad-cli 9 + pcbnew),
#   torch (CUDA + CuPy if an NVIDIA GPU is visible, else the Intel XPU build), pcbroute itself.
# Re-running is safe: finished steps are skipped. ~1 h on 8 cores (the engine build dominates).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${PCBROUTE_WORK:-$ROOT/.work}"
export MAMBA_ROOT_PREFIX="$WORK/mamba"
MM="$WORK/mm/bin/micromamba"
ENG="$WORK/engine"
ENGINE_COMMIT=eb7d598c5da6ca569466d07b3ad784d0cdbc44e5          # PCBWorld-Engine (GPLv3), KiCad 9.0.8
mkdir -p "$WORK"

if [ ! -x "$MM" ]; then
    if command -v bzip2 >/dev/null 2>&1; then
        curl -sSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C "$WORK" --one-top-level=mm bin/micromamba
    else  # minimal images (Ubuntu 26.04 WSL) have no bzip2: unpack with Python
        curl -sSL https://micro.mamba.pm/api/micromamba/linux-64/latest -o "$WORK/mm.tar.bz2"
        python3 -c "import tarfile,sys; tarfile.open(sys.argv[1]).extract('bin/micromamba', sys.argv[2])" "$WORK/mm.tar.bz2" "$WORK/mm"
        rm -f "$WORK/mm.tar.bz2"
    fi
fi
[ -d "$MAMBA_ROOT_PREFIX/envs/pcbroute" ] || "$MM" create -y -f "$ROOT/scripts/env-engine.yml"
PY="$MAMBA_ROOT_PREFIX/envs/pcbroute/bin/python"

if [ ! -d "$ENG/.git" ]; then
    git clone -q https://github.com/LGAI-Research/PCBWorld-Engine.git "$ENG"
    git -C "$ENG" checkout -q "$ENGINE_COMMIT"
    git -C "$ENG" submodule update --init --depth 1 kicad-python
    git -C "$ENG/kicad-python" submodule update --init --depth 1 kicad          # KiCad 9.0.8 source, ~700 MB
fi
# our engine fixes (router loads .kicad_dru; stale max-clearance cache); skipped if already applied
for p in "$ROOT"/third_party/patches/pcbworld-engine-*.patch; do
    if git -C "$ENG" apply --check "$p" 2>/dev/null; then git -C "$ENG" apply "$p"; fi
done

# ninja defaults to nproc+2 jobs; KiCad TUs need ~1-2 GB each, so cap jobs for 16 GB machines.
mkdir -p "$WORK/shim"
printf '#!/bin/sh\nexec "$CONDA_PREFIX/bin/ninja" -j%s "$@"\n' "${PCBROUTE_BUILD_JOBS:-6}" > "$WORK/shim/ninja"
chmod +x "$WORK/shim/ninja"
"$MM" run -n pcbroute bash -c "export PATH='$WORK/shim':\$PATH; cd '$ENG' && BUILD_CLI=1 BUILD_PCBNEW=1 bash build_rl_router.sh --conda"

NVSMI="$(command -v nvidia-smi || ls /usr/lib/wsl/lib/nvidia-smi 2>/dev/null || true)"  # WSL: not on PATH
if [ -n "$NVSMI" ] && "$NVSMI" -L >/dev/null 2>&1; then
    # NVIDIA (native Linux or WSL2 with the Windows NVIDIA driver): CUDA torch + CuPy (exact GPU EDT, PBA+)
    "$PY" -m pip install -q torch cupy-cuda12x
else
    "$PY" -m pip install -q torch --index-url https://download.pytorch.org/whl/xpu   # Intel Arc / CPU fallback
fi
"$PY" -m pip install -q 'git+https://github.com/antmicro/askiff.git' pytest matplotlib
"$PY" -m pip install -q -e "$ROOT"
echo "done: run  $MAMBA_ROOT_PREFIX/envs/pcbroute/bin/pcbroute check-env"
echo "benchmark data (optional, ~1 h): bash scripts/prepare_data.sh"
