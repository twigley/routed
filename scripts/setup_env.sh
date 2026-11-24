#!/usr/bin/env bash
# Reproducible, sudo-free setup for pcbroute on WSL2 Ubuntu 24.04:
#   micromamba env (C++ toolchain + KiCad 9.0.8 build deps from PCBWorld's environment.yml),
#   PCBWorld engine build (kicad_rl_router + kicad-cli 9 + pcbnew module), torch XPU, pcbroute.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${PCBROUTE_WORK:-$ROOT/.work}"
export MAMBA_ROOT_PREFIX="$WORK/mamba"
MM="$WORK/mm/bin/micromamba"
ENG="$ROOT/third_party/pcbworld-engine"
mkdir -p "$WORK"

if [ ! -x "$MM" ]; then
    curl -sSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C "$WORK" --one-top-level=mm bin/micromamba
fi
[ -d "$MAMBA_ROOT_PREFIX/envs/pcbroute" ] || "$MM" create -y -f "$ROOT/scripts/env-engine.yml"
PY="$MAMBA_ROOT_PREFIX/envs/pcbroute/bin/python"

git -C "$ROOT" submodule update --init --recursive --depth 1 third_party/pcbworld-engine
# our engine fixes (router loads .kicad_dru; stale max-clearance cache), idempotent
for p in "$ROOT"/third_party/patches/pcbworld-engine-*.patch; do
    git -C "$ENG" apply --check "$p" 2>/dev/null && git -C "$ENG" apply "$p"
done

# ninja defaults to nproc+2 jobs; KiCad TUs need ~1-2 GB each, so cap jobs for 16 GB machines.
mkdir -p "$WORK/shim"
printf '#!/bin/sh\nexec "$CONDA_PREFIX/bin/ninja" -j%s "$@"\n' "${PCBROUTE_BUILD_JOBS:-6}" > "$WORK/shim/ninja"
chmod +x "$WORK/shim/ninja"
"$MM" run -n pcbroute bash -c "export PATH='$WORK/shim':\$PATH; cd '$ENG' && BUILD_CLI=1 BUILD_PCBNEW=1 bash build_rl_router.sh --conda"

"$PY" -m pip install -q torch --index-url https://download.pytorch.org/whl/xpu
"$PY" -m pip install -q 'git+https://github.com/antmicro/askiff.git' pytest
"$PY" -m pip install -q -e "$ROOT"
echo "done: run  $MAMBA_ROOT_PREFIX/envs/pcbroute/bin/pcbroute check-env"
