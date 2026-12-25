#!/usr/bin/env bash
# Reproducible, sudo-free setup for copperway on Linux / WSL2 (tested: WSL2 Ubuntu 24.04) and macOS (untested).
#
#   bash scripts/setup_env.sh                # micromamba env, torch (CUDA + CuPy if an NVIDIA GPU is visible, else
#                                            #   the Intel XPU build), copperway, a kicad-cli check.
#   bash scripts/setup_env.sh --dry-run      # print what each step would do; downloads and installs nothing
#
# AMD (tested on one card, docs/platforms/AMD_ROCM_PLAN.md): with a supported AMD GPU and no NVIDIA GPU, the ROCm build of torch.
# In an image that has a ROCm torch already (rocm/pytorch), the libraries go into that Python and its torch stays.
# Re-running is safe: finished steps are skipped.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DRY=0
for a in "$@"; do
    case "$a" in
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
WORK="${COPPERWAY_WORK:-$ROOT/.work}"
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

# The GPU: NVIDIA first, then AMD. The AMD kernel driver lists its GPUs in sysfs (gfx_target_version 90402 = gfx942).
NVSMI=""
if [ "$OS" = Linux ]; then NVSMI="$(command -v nvidia-smi || ls /usr/lib/wsl/lib/nvidia-smi 2>/dev/null || true)"; fi  # WSL: not on PATH
HAS_NV=0
if [ -n "$NVSMI" ] && "$NVSMI" -L >/dev/null 2>&1; then HAS_NV=1; fi
KFD_NODES="${COPPERWAY_KFD_NODES:-/sys/class/kfd/kfd/topology/nodes}"   # (the variable is for tests)
AMD_GFX=""
AMD_TRY=""   # a card that AMD does not list, but has files for: only scripts/amd_run.sh asks for it (COPPERWAY_AMD_TRY=1)
if [ "$OS" = Linux ] && [ "$HAS_NV" = 0 ]; then
    for f in "$KFD_NODES"/*/properties; do
        [ -r "$f" ] || continue
        v="$(awk '$1 == "gfx_target_version" {print $2; exit}' "$f")"
        case "$v" in ''|0|*[!0-9]*) continue ;; esac
        g="$(printf 'gfx%d%d%x' $((v / 10000)) $((v / 100 % 100)) $((v % 100)))"
        case "$g" in  # the cards that the ROCm wheels support; an integrated GPU keeps the CPU / Intel choice below
            gfx90a|gfx942|gfx950|gfx1030|gfx1100|gfx1101|gfx1102|gfx1200|gfx1201) AMD_GFX="$g"; break ;;
            gfx1031|gfx1032|gfx1034) AMD_TRY="$g" ;;
            gfx1033|gfx1035|gfx1036) if [ -z "$AMD_TRY" ]; then AMD_TRY="$g"; fi ;;   # inside a processor: only if there is no card
            *) echo "note: AMD GPU $g is not in the list of cards that we install ROCm for" ;;
        esac
    done
    if [ -z "$AMD_GFX" ] && [ -n "$AMD_TRY" ]; then
        if [ "${COPPERWAY_AMD_TRY:-}" = 1 ]; then AMD_GFX="$AMD_TRY"
        else echo "note: AMD GPU $AMD_TRY is not on AMD's list, so it is not used here. To test it: bash scripts/amd_run.sh short"; fi
    fi
fi
IMG_PY=""   # a Python that has a ROCm torch already: keep both (COPPERWAY_PYTHON names it)
if [ -n "$AMD_GFX${COPPERWAY_PYTHON:-}" ] && [ ! -d "$ENV_DIR" ] && [ "${COPPERWAY_OWN_ENV:-}" != 1 ]; then
    for c in "${COPPERWAY_PYTHON:-}" python3 python /opt/venv/bin/python; do
        [ -n "$c" ] && command -v "$c" >/dev/null 2>&1 || continue
        if "$c" -c "import sys, torch; sys.exit(0 if sys.version_info >= (3, 12) and torch.version.hip else 1)" >/dev/null 2>&1; then
            IMG_PY="$(command -v "$c")"; break
        fi
    done
fi
if [ -n "$AMD_GFX" ]; then echo "AMD GPU: $AMD_GFX (one AMD card is tested so far)"; fi
if [ -n "$IMG_PY" ]; then
    PY="$IMG_PY"
    export PIP_BREAK_SYSTEM_PACKAGES=1   # the image's Python is ours to use; a venv ignores this
    TORCH_WAS="$("$PY" -c "import torch; print(torch.__version__)")"
fi

step "work folder $WORK"
do_ mkdir -p "$WORK"

step "micromamba"
if [ -n "$IMG_PY" ]; then
    skip "using the Python of this image: $IMG_PY"
elif [ -x "$MM" ]; then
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

step "environment 'copperway' (Python 3.12)"
if [ "$DRY" != 1 ] && [ -f "$CREATING" ] && [ -d "$ENV_DIR" ]; then
    echo "    the last setup stopped halfway: making the environment again (downloaded packages are kept)"
    rm -rf "$ENV_DIR"
fi
MAKE_ENV=0
if [ -z "$IMG_PY" ] && [ ! -d "$ENV_DIR" ] && [ "$DRY" != 1 ]; then MAKE_ENV=1; echo "setup in progress" > "$CREATING"; fi
if [ -n "$IMG_PY" ]; then
    do_ "$PY" -m pip install -q numpy scipy pyyaml pytest           # the list of scripts/env-lite.yml
elif [ -d "$ENV_DIR" ]; then
    skip "already at $ENV_DIR"
else
    do_ "$MM" create -y -f "$ROOT/scripts/env-lite.yml"         # Python + libraries only
fi
if [ "$MAKE_ENV" = 1 ]; then rm -f "$CREATING"; fi

step "PyTorch"
if [ -n "$IMG_PY" ]; then
    skip "keeping the torch of this image: $TORCH_WAS"
elif [ -x "$PY" ] && "$PY" -c "import torch" >/dev/null 2>&1; then
    skip "torch is already importable in the environment"
elif [ "$OS" = Darwin ] && [ -x "$PY" ] && "$PY" -m pip show torch >/dev/null 2>&1; then
    skip "torch is installed (on macOS its import is checked in the OpenMP step below)"
elif [ "$OS" = Darwin ]; then
    # macOS: the PyPI wheel (arm64: CPU + Apple MPS; no CUDA). Recent PyTorch has no Intel-Mac wheels: this may fail there.
    if [ "$MM_PLAT" = osx-64 ]; then echo "    WARNING: Intel Mac: PyTorch may have no wheel for it; this step can fail" >&2; fi
    do_ "$PY" -m pip install -q "$TORCH_SPEC"
elif [ "$HAS_NV" = 1 ]; then
    # NVIDIA (native Linux or WSL2 with the Windows NVIDIA driver): CUDA torch + CuPy (exact GPU EDT, PBA+)
    do_ "$PY" -m pip install -q "$TORCH_SPEC" cupy-cuda12x
elif [ -n "$AMD_GFX" ]; then
    # AMD's own index: PyTorch 2.15 for ROCm 10.2 with Triton, and the libraries for this one card only (about 1.6 GB). PyTorch's
    # index has the files of all cards, and none for gfx1031 to gfx1036. No CuPy. First run on a card: 2026-12-22, gfx1031.
    if [ -n "${COPPERWAY_ROCM_INDEX:-}" ]; then
        do_ "$PY" -m pip install -q "$TORCH_SPEC" --index-url "$COPPERWAY_ROCM_INDEX"
    else
        do_ "$PY" -m pip install "torch[device-$AMD_GFX]==2.15.0+rocm10.2.0" --index-url https://stable.repo.amd.com/rocm/whl-next/
    fi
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

# The compiled GPU search core for an Nvidia card (a release has it in wheels/); where it is, the next two steps need it.
CORE_WHEEL=""
if [ "$HAS_NV" = 1 ] && [ "$MM_PLAT" = linux-64 ] && [ -z "$IMG_PY" ]; then
    CORE_WHEEL="${COPPERWAY_CORE_WHEEL:-}"
    if [ -z "$CORE_WHEEL" ]; then
        for d in "$ROOT/wheels" "$ROOT"; do
            CORE_WHEEL="$(ls -t "$d"/pcbroute_core-*manylinux*x86_64.whl 2>/dev/null | head -n 1 || true)"
            if [ -n "$CORE_WHEEL" ]; then break; fi
        done
    fi
fi

# A C compiler: Triton needs one. AMD always (Triton is its fast path). Nvidia only without the core: with it, Triton is not used.
NEED_CC=0
if [ -n "$AMD_GFX" ]; then NEED_CC=1; fi
if [ "$HAS_NV" = 1 ] && [ "$MM_PLAT" = linux-64 ] && [ -z "$IMG_PY" ] && [ -z "$CORE_WHEEL" ]; then NEED_CC=1; fi
if [ "$NEED_CC" = 1 ] && ! command -v gcc >/dev/null 2>&1 && ! command -v cc >/dev/null 2>&1; then
    if [ -z "$IMG_PY" ] && { [ "$DRY" = 1 ] || [ ! -x "$ENV_DIR/bin/gcc" ]; }; then
        step "a C compiler inside the environment (Triton needs one, and this PC has none)"
        do_ "$MM" install -y -p "$ENV_DIR" -c conda-forge gcc || echo "    WARNING: no C compiler; without it Triton does not start, and the GPU runs the plain path, which is slower than the CPU" >&2
    elif [ -n "$IMG_PY" ]; then
        echo "    WARNING: no C compiler (gcc). Triton needs one; without it routing is very slow. Ubuntu: apt install gcc" >&2
    fi
fi

step "copperway (editable install from $ROOT)"
do_ "$PY" -m pip install -q -e "$ROOT"

step "numba (optional: routing on the CPU is 14-35x faster with it; same routes)"
if [ -x "$PY" ] && "$PY" -c "import numba" >/dev/null 2>&1; then
    skip "numba is already importable"
elif [ "$DRY" = 1 ]; then
    echo "    would run: $PY -m pip install -q numba   (non-fatal: copperway works without it)"
elif ! "$PY" -m pip install -q numba; then
    echo "    WARNING: numba could not be installed; routing on the CPU stays slow (optional: $PY -m pip install numba)" >&2
fi

if [ "$HAS_NV" = 1 ] && [ "$MM_PLAT" = linux-64 ] && [ -z "$IMG_PY" ]; then
    # The compiled search core is the fast path on an Nvidia card. Without it the Triton scans run (about 1.4 times slower on an
    # RTX 3070, docs/history/M10_REPORT.md), or the plain path if Triton has no C compiler. Nothing is built on this PC.
    step "GPU search core (pcbroute_core, a ready-made file: nothing is built on this PC)"
    if [ -n "$CORE_WHEEL" ] && [ ! -f "$CORE_WHEEL" ]; then echo "ERROR: the file $CORE_WHEEL does not exist" >&2; exit 1; fi
    if [ -z "$CORE_WHEEL" ]; then
        echo "    WARNING: this folder has no file wheels/pcbroute_core-...-manylinux...whl. Without it Copperway runs the GPU with the Triton scans (about 1.4 times slower;" >&2
        echo "    the plain path, much slower than the CPU, if Triton finds no C compiler). The ZIP file of a copperway release has the file. Then run this script again." >&2
    elif [ "$DRY" = 1 ]; then
        echo "    would check that $CORE_WHEEL fits these sources and starts (scripts/amd_session.py --check-wheel), then run: $PY -m pip install -q --no-deps --force-reinstall $CORE_WHEEL"
    elif ! "$PY" "$ROOT/scripts/amd_session.py" --check-wheel "$CORE_WHEEL"; then
        echo "    WARNING: $(basename "$CORE_WHEEL") was not installed: it was built from other sources, or it does not start on this PC. Copperway runs the GPU with the Triton scans (about 1.4 times slower), or the plain path if there is no C compiler." >&2
    else
        "$PY" -m pip install -q --no-deps --force-reinstall "$CORE_WHEEL"
        if "$PY" -W ignore -c "import sys; from copperway.router import core; sys.exit(0 if core.load() else 1)" >/dev/null 2>&1; then
            echo "    the core starts on this GPU"
        else
            echo "    WARNING: the core is installed but does not start: $("$PY" -W ignore -c "from copperway.router import core; core.load(); print(core.WHY or 'unknown')" 2>/dev/null | tail -n 1). Copperway runs the GPU with the Triton scans (about 1.4 times slower), or the plain path if there is no C compiler." >&2
        fi
    fi
fi

case "$AMD_GFX" in gfx103*)
    # Triton 3.9.0 refuses these chips ("unsupported target"): AMD's build, PyTorch's and the one on PyPI. 3.8.0 compiles for them.
    # torch asks for 3.9, so this comes after all other pip steps, and pip prints a conflict that is expected.
    step "Triton 3.8.0 for $AMD_GFX (the newer one does not know this chip)"
    if [ "$DRY" = 0 ] && "$PY" -c "import sys, triton; sys.exit(0 if triton.__version__ == '3.8.0' else 1)" >/dev/null 2>&1; then
        skip "Triton 3.8.0 is there"
    else
        do_ "$PY" -m pip install -q --no-deps triton==3.8.0 --index-url https://pypi.org/simple
    fi ;;
esac

step "kicad-cli (KiCad 10: reads schematics, final DRC)"
if [ "$DRY" = 1 ]; then
    echo "    would look for kicad-cli (COPPERWAY_KICAD_CLI, PATH, the usual native dirs, the KiCad.app bundle on macOS, or the Windows KiCad folder under WSL2) and warn if it is missing"
elif "$PY" -c "import sys; from copperway.verify.drc_kicad import find_kicad_cli as f; sys.exit(0 if f() else 1)" 2>/dev/null; then
    echo "    found: $("$PY" -c "from copperway.verify.drc_kicad import find_kicad_cli as f; print(f())")"
else
    echo "    WARNING: kicad-cli not found. Install KiCad 10 (macOS: brew install --cask kicad, or https://www.kicad.org/download/macos/; WSL2: the Windows installer, default folder; native Ubuntu:" >&2
    echo "    sudo add-apt-repository ppa:kicad/kicad-10.0-releases, other distros: https://www.kicad.org/download/linux/)," >&2
    echo "    or set COPPERWAY_KICAD_CLI to the kicad-cli path. Copperway needs it to read schematics and for the final check." >&2
fi

if [ -n "$IMG_PY" ] && [ "$DRY" != 1 ]; then
    TORCH_IS="$("$PY" -c "import torch; print(torch.__version__)" 2>&1 | tail -1)"
    if [ "$TORCH_IS" != "$TORCH_WAS" ]; then echo "ERROR: the torch of this image changed: $TORCH_WAS -> $TORCH_IS" >&2; exit 1; fi
    echo
    echo "installed into the Python of this image ($PY); torch $TORCH_IS is unchanged"
    echo "check:  $PY -m copperway.cli check-env"
    exit 0
fi

echo
if [ "$DRY" = 1 ]; then
    echo "dry run finished: nothing was changed."
else
    echo "installed: micromamba env 'copperway' ($ENV_DIR), torch, askiff, copperway"
fi
echo "check:  $ENV_DIR/bin/copperway check-env"
