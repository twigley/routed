#!/usr/bin/env bash
# Reproducible, sudo-free setup for pcbroute on Linux / WSL2 (tested: WSL2 Ubuntu 24.04) and macOS (untested).
#
#   bash scripts/setup_env.sh                # micromamba env, torch (CUDA + CuPy if an NVIDIA GPU is visible, else
#                                            #   the Intel XPU build), pcbroute, a kicad-cli check.
#   bash scripts/setup_env.sh --dry-run      # print what each step would do; downloads and installs nothing
#
# Re-running is safe: finished steps are skipped.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DRY=0
for a in "$@"; do
    case "$a" in
        --dry-run) DRY=1 ;;
        -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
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
WORK="${PCBROUTE_WORK:-$ROOT/.work}"
export MAMBA_ROOT_PREFIX="$WORK/mamba"
MM="$WORK/mm/bin/micromamba"
ENV_DIR="$MAMBA_ROOT_PREFIX/envs/pcbroute"
PY="$ENV_DIR/bin/python"
TORCH_SPEC="torch==2.15.*"   # pinned: 2.16.0 failed to load on Windows (2026-12-20). Raise it after a test.
CREATING="$WORK/env-creating.txt"                              # exists only while the environment is being made

# step: announce a step. do_ cmd...: run it, or with --dry-run only print it. skip: a step that is already done.
step() { echo "==> $*"; }
do_() { if [ "$DRY" = 1 ]; then echo "    would run: $*"; else "$@"; fi; }
skip() { echo "    skip: $*"; }
if [ "$DRY" = 1 ]; then echo "(dry run: nothing is downloaded, installed or changed)"; fi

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

echo
if [ "$DRY" = 1 ]; then
    echo "dry run finished: nothing was changed."
else
    echo "installed: micromamba env 'pcbroute' ($ENV_DIR), torch, askiff, pcbroute"
fi
echo "check:  $ENV_DIR/bin/pcbroute check-env"
