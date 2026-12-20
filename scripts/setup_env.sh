#!/usr/bin/env bash
# Reproducible, sudo-free setup for pcbroute on Linux / WSL2 (tested: WSL2 Ubuntu 24.04) and macOS (untested).
#
#   bash scripts/setup_env.sh                # LITE (default): micromamba env, torch (CUDA + CuPy if an NVIDIA GPU is
#                                            #   visible, else the Intel XPU build), pcbroute, a kicad-cli check.
#                                            #   Enough for `pcbroute auto` with the GPU router (the default).
#   bash scripts/setup_env.sh --with-engine  # also the KiCad 9 routing engine (PCBWorld engine at a pinned commit +
#                                            #   our patches: C++ toolchain, KiCad 9.0.8 build). Only needed for
#                                            #   --router portfolio. This is the hour-long, 2.2 GB step.
#   bash scripts/setup_env.sh --dry-run      # print what each step would do; downloads and installs nothing
#
# Re-running is safe: finished steps are skipped. Adding --with-engine to a lite install adds only the engine.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WITH_ENGINE=0
DRY=0
for a in "$@"; do
    case "$a" in
        --with-engine) WITH_ENGINE=1 ;;
        --dry-run) DRY=1 ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        *) echo "unknown option: $a (see --help)" >&2; exit 2 ;;
    esac
done
# Platform for micromamba (portable: BSD/macOS tools, bash 3.2).
OS="$(uname -s)"
case "$OS/$(uname -m)" in
    Linux/x86_64) MM_PLAT=linux-64 ;;
    Linux/aarch64|Linux/arm64) MM_PLAT=linux-aarch64 ;;
    Darwin/arm64) MM_PLAT=osx-arm64 ;;
    Darwin/x86_64) MM_PLAT=osx-64 ;;
    *) echo "unsupported platform: $OS/$(uname -m)" >&2; exit 2 ;;
esac
if [ "$OS" = Darwin ] && [ "$WITH_ENGINE" = 1 ]; then
    echo "--with-engine is Linux-only (the KiCad 9 engine build is not supported on macOS). Use the default lite install." >&2
    exit 2
fi
WORK="${PCBROUTE_WORK:-$ROOT/.work}"
export MAMBA_ROOT_PREFIX="$WORK/mamba"
MM="$WORK/mm/bin/micromamba"
ENV_DIR="$MAMBA_ROOT_PREFIX/envs/pcbroute"
PY="$ENV_DIR/bin/python"
ENG="$WORK/engine"
TORCH_SPEC="torch==2.15.*"   # pinned: 2.16.0 failed to load on Windows (2026-12-20). Raise it after a test.
ENGINE_COMMIT=eb7d598c5da6ca569466d07b3ad784d0cdbc44e5          # PCBWorld-Engine (GPLv3), KiCad 9.0.8
CREATING="$WORK/env-creating.txt"                              # exists only while the environment is being made

# step: announce a step. do_ cmd...: run it, or with --dry-run only print it. skip: a step that is already done.
step() { echo "==> $*"; }
do_() { if [ "$DRY" = 1 ]; then echo "    would run: $*"; else "$@"; fi; }
skip() { echo "    skip: $*"; }
if [ "$DRY" = 1 ]; then echo "(dry run: nothing is downloaded, installed or changed)"; fi
if [ "$WITH_ENGINE" = 1 ]; then echo "mode: lite + KiCad 9 engine"; else echo "mode: lite (GPU router only; add the engine later with --with-engine)"; fi

step "work folder $WORK"
do_ mkdir -p "$WORK"

step "micromamba"
if [ -x "$MM" ]; then
    skip "already at $MM"
elif [ "$DRY" = 1 ]; then
    echo "    would download micromamba ($MM_PLAT) from https://micro.mamba.pm/api/micromamba/$MM_PLAT/latest into $WORK/mm"
elif command -v bzip2 >/dev/null 2>&1; then
    mkdir -p "$WORK/mm"
    curl -fsSL "https://micro.mamba.pm/api/micromamba/$MM_PLAT/latest" | tar -xj -C "$WORK/mm" bin/micromamba
else  # minimal images (Ubuntu 26.04 WSL) have no bzip2: unpack with Python
    curl -fsSL "https://micro.mamba.pm/api/micromamba/$MM_PLAT/latest" -o "$WORK/mm.tar.bz2"
    python3 -c "import tarfile,sys; tarfile.open(sys.argv[1]).extract('bin/micromamba', sys.argv[2])" "$WORK/mm.tar.bz2" "$WORK/mm"
    rm -f "$WORK/mm.tar.bz2"
fi

step "environment 'pcbroute' (Python 3.12)"
if [ "$DRY" != 1 ] && [ -f "$CREATING" ] && [ -d "$ENV_DIR" ]; then
    echo "    the last setup stopped halfway: making the environment again (downloaded packages are kept)"
    rm -rf "$ENV_DIR"
fi
MAKE_ENV=0
if [ ! -d "$ENV_DIR" ] && [ "$DRY" != 1 ]; then MAKE_ENV=1; echo "setup in progress" > "$CREATING"; fi
if [ -d "$ENV_DIR" ]; then
    skip "already at $ENV_DIR"
elif [ "$WITH_ENGINE" = 1 ]; then
    do_ "$MM" create -y -f "$ROOT/scripts/env-engine.yml"       # Python + libraries + the C++ toolchain and KiCad build deps
else
    do_ "$MM" create -y -f "$ROOT/scripts/env-lite.yml"         # Python + libraries only
fi
if [ "$MAKE_ENV" = 1 ]; then rm -f "$CREATING"; fi

step "PyTorch"
NVSMI=""
if [ "$OS" = Linux ]; then NVSMI="$(command -v nvidia-smi || ls /usr/lib/wsl/lib/nvidia-smi 2>/dev/null || true)"; fi  # WSL: not on PATH
if [ -x "$PY" ] && "$PY" -c "import torch" >/dev/null 2>&1; then
    skip "torch is already importable in the environment"
elif [ "$OS" = Darwin ] && [ -x "$PY" ] && "$PY" -m pip show torch >/dev/null 2>&1; then
    skip "torch is installed (on macOS its import is checked in the OpenMP step below)"
elif [ "$OS" = Darwin ]; then
    # macOS: the PyPI wheel (arm64: CPU + Apple MPS; no CUDA). Recent PyTorch has no Intel-Mac wheels: this may fail there.
    if [ "$MM_PLAT" = osx-64 ]; then echo "    WARNING: Intel Mac: PyTorch may have no wheel for it; this step can fail" >&2; fi
    do_ "$PY" -m pip install -q "$TORCH_SPEC"
elif [ -n "$NVSMI" ] && "$NVSMI" -L >/dev/null 2>&1; then
    # NVIDIA (native Linux or WSL2 with the Windows NVIDIA driver): CUDA torch + CuPy (exact GPU EDT, PBA+)
    do_ "$PY" -m pip install -q "$TORCH_SPEC" cupy-cuda12x
else
    do_ "$PY" -m pip install -q "$TORCH_SPEC" --index-url https://download.pytorch.org/whl/xpu   # Intel Arc / CPU fallback
fi

if [ "$OS" = Darwin ]; then
    # conda's OpenBLAS (OpenMP build) loads conda's libomp, PyTorch ships its own: "OMP: Error #15" aborts `import torch`.
    # Fix (verified on one Apple-silicon Mac, 2026-12-09): torch's libomp.dylib becomes a symlink to conda's.
    step "OpenMP runtimes (macOS)"
    if [ "$DRY" = 1 ]; then
        echo "    would check that 'import torch' works and, on the duplicate-libomp error, run scripts/omp_fix.sh symlink"
    elif out="$("$PY" -c "import torch" 2>&1)"; then
        skip "import torch works"
    elif echo "$out" | grep -q "OMP: Error #15"; then
        echo "    duplicate libomp: linking torch's libomp.dylib to conda's (undo: bash scripts/omp_fix.sh undo-symlink)"
        bash "$ROOT/scripts/omp_fix.sh" symlink
    else
        echo "    WARNING: import torch fails: $(echo "$out" | head -1)" >&2
    fi
fi

step "askiff, pytest, matplotlib"
if [ -x "$PY" ] && "$PY" -c "import askiff, pytest, matplotlib" >/dev/null 2>&1; then
    skip "already importable"
else
    # A ZIP of one fixed commit: needs no git. Its build reads the version from git, so the variable gives it one.
    export SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASKIFF=0.0.0
    do_ "$PY" -m pip install -q 'askiff @ https://github.com/antmicro/askiff/archive/11f1820fa90761f1106159b62a0001d6d979ef99.zip' pytest matplotlib
fi

step "pcbroute (editable install from $ROOT)"
do_ "$PY" -m pip install -q -e "$ROOT"

step "numba (optional: routing on the CPU is 14-35x faster with it; same routes)"
if [ -x "$PY" ] && "$PY" -c "import numba" >/dev/null 2>&1; then
    skip "numba is already importable"
elif [ "$DRY" = 1 ]; then
    echo "    would run: $PY -m pip install -q numba   (non-fatal: pcbroute works without it)"
elif ! "$PY" -m pip install -q numba; then
    echo "    WARNING: numba could not be installed; routing on the CPU stays slow (optional: $PY -m pip install numba)" >&2
fi

step "kicad-cli (KiCad 10: reads schematics, final DRC)"
if [ "$DRY" = 1 ]; then
    echo "    would look for kicad-cli (PCBROUTE_KICAD_CLI, PATH, the usual native dirs, the KiCad.app bundle on macOS, or the Windows KiCad folder under WSL2) and warn if it is missing"
elif "$PY" -c "import sys; from pcbroute.verify.drc_kicad import find_kicad_cli as f; sys.exit(0 if f() else 1)" 2>/dev/null; then
    echo "    found: $("$PY" -c "from pcbroute.verify.drc_kicad import find_kicad_cli as f; print(f())")"
else
    echo "    WARNING: kicad-cli not found. Install KiCad 10 (macOS: brew install --cask kicad, or https://www.kicad.org/download/macos/; WSL2: the Windows installer, default folder; native Ubuntu:" >&2
    echo "    sudo add-apt-repository ppa:kicad/kicad-10.0-releases, other distros: https://www.kicad.org/download/linux/)," >&2
    echo "    or set PCBROUTE_KICAD_CLI to the kicad-cli path. pcbroute needs it to read schematics and for the final check." >&2
fi

if [ "$WITH_ENGINE" = 1 ]; then
    step "KiCad 9 routing engine: build tools in the environment"
    if [ -x "$ENV_DIR/bin/cmake" ]; then
        skip "C++ toolchain already in the environment"
    else
        do_ "$MM" install -y -n pcbroute -f "$ROOT/scripts/env-engine.yml"   # lite install: adds the toolchain only
    fi

    step "KiCad 9 routing engine: source at the pinned commit"
    if [ -d "$ENG/.git" ]; then
        skip "already cloned at $ENG"
    elif [ "$DRY" = 1 ]; then
        echo "    would git clone PCBWorld-Engine into $ENG, check out $ENGINE_COMMIT, fetch the KiCad 9.0.8 source (~700 MB)"
    else
        git clone -q https://github.com/LGAI-Research/PCBWorld-Engine.git "$ENG"
        git -C "$ENG" checkout -q "$ENGINE_COMMIT"
        git -C "$ENG" submodule update --init --depth 1 kicad-python
        git -C "$ENG/kicad-python" submodule update --init --depth 1 kicad          # KiCad 9.0.8 source, ~700 MB
    fi

    step "KiCad 9 routing engine: our patches"
    if [ "$DRY" = 1 ]; then
        echo "    would apply the third_party/patches/pcbworld-engine-*.patch files that are not applied yet"
    else
        # our engine fixes (router loads .kicad_dru; stale max-clearance cache); skipped if already applied
        for p in "$ROOT"/third_party/patches/pcbworld-engine-*.patch; do
            if git -C "$ENG" apply --check "$p" 2>/dev/null; then git -C "$ENG" apply "$p"; fi
        done
    fi

    step "KiCad 9 routing engine: build (the hour-long step)"
    if [ "$DRY" = 1 ]; then
        echo "    would build kicad_rl_router + kicad-cli 9 + pcbnew with ninja -j${PCBROUTE_BUILD_JOBS:-6}"
    else
        # ninja defaults to nproc+2 jobs; KiCad TUs need ~1-2 GB each, so cap jobs for 16 GB machines.
        mkdir -p "$WORK/shim"
        printf '#!/bin/sh\nexec "$CONDA_PREFIX/bin/ninja" -j%s "$@"\n' "${PCBROUTE_BUILD_JOBS:-6}" > "$WORK/shim/ninja"
        chmod +x "$WORK/shim/ninja"
        "$MM" run -n pcbroute bash -c "export PATH='$WORK/shim':\$PATH; cd '$ENG' && BUILD_CLI=1 BUILD_PCBNEW=1 bash build_rl_router.sh --conda"
    fi
fi

echo
if [ "$DRY" = 1 ]; then
    echo "dry run finished: nothing was changed."
else
    echo "installed: micromamba env 'pcbroute' ($ENV_DIR), torch, askiff, pcbroute"
    if [ -f "$ENG/build_rl/pcbnew/python/rl/kicad_rl_router.so" ]; then
        echo "KiCad 9 routing engine: installed (for --router portfolio)"
    else
        echo "KiCad 9 routing engine: not installed (only needed for --router portfolio, -c, --guides, existing tracks)."
        echo "  add it later (the hour-long build):  bash scripts/setup_env.sh --with-engine"
    fi
fi
echo "check:  $ENV_DIR/bin/pcbroute check-env"
echo "benchmark data (optional, ~1 h): bash scripts/prepare_data.sh"
