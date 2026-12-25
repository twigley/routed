#!/usr/bin/env bash
# The whole AMD test session with one command, on a rented machine (Ubuntu, root) or inside a ROCm container:
#
#   bash scripts/amd_run.sh short      # about 45 minutes, at most 60 after the set-up
#   bash scripts/amd_run.sh long       # about 10 hours: also the benchmark boards, with both paths
#   bash scripts/amd_run.sh setup      # only the set-up
#
# On a Radeon that AMD does not list (RX 6700 XT and others) it needs no root and no Docker: it installs everything into the
# folder .work, checks the card in two minutes, and tries it a second way if the first one fails.
# Else it finds a Python with a ROCm torch, or starts AMD's PyTorch container, installs what is missing (KiCad 10, libraries)
# and starts scripts/amd_session.py. The session goes on when ssh drops. The same command again shows the running
# session, or skips the steps that passed. More arguments go to amd_session.py (for example --fresh).
# First passed on a Radeon RX 6700 XT, 2026-12-22 (docs/platforms/AMD_ROCM_PLAN.md). It uploads nothing.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${COPPERWAY_ROCM_IMAGE:-rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0}"
NAME=copperway-amd
OUT="$ROOT/amd-results"
MODE="${1:-}"
case "$MODE" in
    short|long|setup) shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "usage: bash scripts/amd_run.sh short|long|setup [arguments for amd_session.py]" >&2; exit 2 ;;
esac
mkdir -p "$OUT"
say() { echo "==> $(date +%H:%M:%S) $*"; }

rocm_python() {  # a Python 3.12 or newer whose torch is the ROCm build
    local more=""; if [ "${COPPERWAY_IN_CONTAINER:-0}" = 1 ] || [ "$(id -u)" = 0 ]; then more="python3 python /opt/venv/bin/python"; fi
    for c in "${COPPERWAY_PYTHON:-}" "$ROOT/.work/mamba/envs/pcbroute/bin/python" $more; do   # (never the Python of a private PC)
        [ -n "$c" ] && command -v "$c" >/dev/null 2>&1 || continue
        if "$c" -c "import sys, torch; sys.exit(0 if sys.version_info >= (3, 12) and torch.version.hip else 1)" >/dev/null 2>&1; then
            command -v "$c"; return 0
        fi
    done
    return 1
}

kicad10() { command -v kicad-cli >/dev/null 2>&1 && kicad-cli version 2>/dev/null | grep -q '^10\.'; }

system_packages() {  # gcc for Triton's launcher, KiCad 10 for the design rule check. Without KiCad the kernels are still tested
    if kicad10 && command -v gcc >/dev/null 2>&1; then say "KiCad $(kicad-cli version) and gcc are there"; return 0; fi
    if [ "$(id -u)" != 0 ] || ! command -v apt-get >/dev/null 2>&1; then
        echo "WARNING: KiCad 10 or gcc is missing, and this is not root on Ubuntu. Install both by hand." >&2; return 0
    fi
    say "installing gcc and KiCad 10 (about 3 minutes)"
    export DEBIAN_FRONTEND=noninteractive
    local apt="timeout 900 apt-get -o DPkg::Lock::Timeout=300 -y -q"
    { $apt update; $apt install --no-install-recommends gcc libc6-dev git software-properties-common \
        && timeout 120 add-apt-repository -y ppa:kicad/kicad-10.0-releases \
        && $apt update && $apt install --no-install-recommends kicad; } > "$OUT/apt.log" 2>&1
    if kicad10; then say "KiCad $(kicad-cli version)"
    else echo "WARNING: KiCad 10 was not installed (see $OUT/apt.log). The session runs without the design rule check." >&2; fi
}

# --- the card, from the kernel driver: gfx_target_version 100301 = gfx1031 (the variables are for tests)
KFD_NODES="${COPPERWAY_KFD_NODES:-/sys/class/kfd/kfd/topology/nodes}"
KFD_DEV="${COPPERWAY_KFD_DEV:-/dev/kfd}"
CARD=""; RANK=0
for f in "$KFD_NODES"/*/properties; do
    [ -r "$f" ] || continue
    v="$(awk '$1 == "gfx_target_version" {print $2; exit}' "$f")"
    case "$v" in ''|0|*[!0-9]*) continue ;; esac
    g="$(printf 'gfx%d%d%x' $((v / 10000)) $((v / 100 % 100)) $((v % 100)))"
    case "$g" in
        gfx1033|gfx1035|gfx1036) r=1 ;;                                   # inside a processor
        gfx1031|gfx1032|gfx1034) r=2 ;;                                   # not on AMD's list, but AMD has files for it
        gfx90a|gfx942|gfx950|gfx1030|gfx1100|gfx1101|gfx1102|gfx1200|gfx1201) r=3 ;;
        *) r=0; if [ -z "$CARD" ]; then CARD="$g"; fi ;;
    esac
    if [ "$r" -gt "$RANK" ]; then CARD="$g"; RANK=$r; fi
done
IN_C="${COPPERWAY_IN_CONTAINER:-0}"
OWN=0                                                                     # 1: an environment of our own, all inside this folder
if [ "$IN_C" != 1 ] && { [ "$RANK" = 1 ] || [ "$RANK" = 2 ] || [ "${COPPERWAY_OWN_ENV:-}" = 1 ]; }; then OWN=1; fi

own_folder() {  # nothing of this test outside its folder: caches, temporary files, package files
    export COPPERWAY_OWN_ENV=1 COPPERWAY_AMD_TRY=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_WARN_SCRIPT_LOCATION=0
    local w="$ROOT/.work" c="$ROOT/.work/cache"
    mkdir -p "$w/tmp" "$c/triton" "$c/miopen" "$c/comgr" "$c/numba" "$c/xdg"
    export CONDA_PKGS_DIRS="$w/p" TMPDIR="$w/tmp" XDG_CACHE_HOME="$c/xdg" TRITON_CACHE_DIR="$c/triton" NUMBA_CACHE_DIR="$c/numba"
    export MIOPEN_USER_DB_PATH="$c/miopen" MIOPEN_CUSTOM_CACHE_DIR="$c/miopen" AMD_COMGR_CACHE_DIR="$c/comgr" MPLCONFIGDIR="$c/xdg"
    export PATH="$PATH:$w/mamba/envs/pcbroute/bin"   # its gcc, if the PC has none: Triton looks for one on the PATH
}

check_driver() {
    if [ ! -e "$KFD_DEV" ]; then
        echo "STOPPED: there is no $KFD_DEV, so the Linux driver amdgpu does not offer this card for computing." >&2
        echo "  Is this Linux on the PC itself? WSL and virtual machines do not have it. Else update the Linux kernel, and check: sudo modprobe amdgpu" >&2
        exit 1
    fi
    if [ ! -r "$KFD_DEV" ] || [ ! -w "$KFD_DEV" ]; then
        echo "STOPPED: your user may not use $KFD_DEV. Run this line, then log out and in again (or restart), and start the test again:" >&2
        echo "  sudo usermod -aG render,video $(id -un)" >&2
        exit 1
    fi
}

pick_chip() {  # with a second AMD chip in the PC: the number of ours. The same chip type, else the one with the most memory
    if [ -n "${HIP_VISIBLE_DEVICES:-}" ]; then return 0; fi
    local n
    n="$("$PY" -W ignore - "$CARD" 2>/dev/null <<'P'
import sys, torch
p = [torch.cuda.get_device_properties(i) for i in range(torch.cuda.device_count())]
if len(p) > 1:
    print(max(range(len(p)), key=lambda i: (p[i].gcnArchName.split(":")[0] == sys.argv[1], p[i].total_memory)))
P
)"
    n="$(printf '%s\n' "$n" | grep -xE '[0-9]+' | tail -1)"   # (libraries can print lines of their own)
    if [ -n "$n" ]; then export HIP_VISIBLE_DEVICES="$n"; say "this PC has more than one AMD chip: using number $n"; fi
}

# 1. Where to run: this Python, or AMD's container, or an environment of our own
if [ "$OWN" = 1 ]; then
    say "AMD card: $CARD, Linux $(uname -r)"
    if [ "$RANK" -lt 3 ]; then
        echo "This card is not on AMD's list for ROCm 10.2. AMD publishes files for it all the same, so the test tries it."
    fi
    if [ "$RANK" = 1 ]; then echo "It is the graphics inside the processor: the test is slow on it, and shares the memory of the PC."; fi
    check_driver
    if [ -n "${HSA_OVERRIDE_GFX_VERSION:-}" ]; then
        echo "note: HSA_OVERRIDE_GFX_VERSION=$HSA_OVERRIDE_GFX_VERSION is set on this PC. The test starts without it: it has files for the real card."
        unset HSA_OVERRIDE_GFX_VERSION
    fi
    own_folder
    PY="$ROOT/.work/mamba/envs/pcbroute/bin/python"
    if ! "$PY" -c "import torch, askiff, numba, matplotlib, pytest, sys; sys.exit(0 if torch.version.hip else 1)" >/dev/null 2>&1; then
        free="$(df -Pk "$ROOT" | awk 'NR == 2 {print int($4 / 1048576)}')"
        if [ "${free:-99}" -lt 14 ]; then echo "STOPPED: only $free GB is free here. The test needs 14 GB." >&2; exit 1; fi
        say "installing into $ROOT/.work: about 2.2 GB of download, 8 GB of disk space, about 10 minutes. No root, no Docker"
        bash "$ROOT/scripts/setup_env.sh" 2>&1 | sed "s#$HOME#~#g" | tee "$OUT/setup.txt"
        if [ "${PIPESTATUS[0]}" != 0 ] || ! "$PY" -c "import torch" >/dev/null 2>&1; then
            echo "STOPPED: the set-up did not finish. Check the internet connection and start the same command again: it keeps the finished steps." >&2
            echo "  If it fails at the same place, send the file $OUT/setup.txt" >&2
            exit 1
        fi
        echo "$CARD" > "$ROOT/.work/amd-card.txt"
    fi
elif ! PY="$(rocm_python)"; then
    if [ "$IN_C" = 1 ]; then echo "ERROR: the container has no usable ROCm torch" >&2; exit 1; fi
    check_driver
    case "$CARD" in gfx[678]*|gfx900|gfx902|gfx904|gfx906|gfx909|gfx90c|gfx101*)
        echo "STOPPED: this AMD card ($CARD) is too old for this test. It needs a Radeon RX 6000, 7000 or 9000, or an Instinct MI100 or newer." >&2; exit 1 ;;
    esac
    if command -v docker >/dev/null 2>&1; then
        if [ -z "$(docker ps -q -f "name=^$NAME\$")" ]; then
            docker rm -f "$NAME" >/dev/null 2>&1
            say "starting the container $NAME from $IMAGE (the first time it downloads 12.5 GB)"
            only=()
            for n in HIP_VISIBLE_DEVICES HSA_OVERRIDE_GFX_VERSION; do if [ -n "${!n:-}" ]; then only+=(-e "$n=${!n}"); fi; done
            docker run -d --name "$NAME" --device /dev/kfd --device /dev/dri --group-add video --ipc=host "${only[@]}" \
                --security-opt seccomp=unconfined -e COPPERWAY_IN_CONTAINER=1 \
                -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/root/routed -v "$ROOT":/root/routed -w /root/routed \
                "$IMAGE" sleep infinity || { echo "ERROR: the container did not start" >&2; exit 1; }
        fi
        say "going on inside the container (enter it by hand: docker exec -it $NAME bash)"
        tty=""; if [ -t 0 ] && [ -t 1 ]; then tty="-t"; fi
        exec docker exec -i $tty "$NAME" bash /root/routed/scripts/amd_run.sh "$MODE" "$@"
    fi
    say "no ROCm torch and no Docker: making an environment with scripts/setup_env.sh"
    system_packages
    bash "$ROOT/scripts/setup_env.sh" || exit 1
    PY="$(rocm_python)" || { echo "ERROR: scripts/setup_env.sh did not install a ROCm torch (is the GPU in its list?)" >&2; exit 1; }
fi

# 2. A session that runs already: show it
LOG="$OUT/session.log"; PIDF="$OUT/session.pid"
follow() { tail -n "${1:-20}" --pid="$(cat "$PIDF")" -f "$LOG"; }
if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then
    say "a session is running (process $(cat "$PIDF")); showing it. Ctrl-C leaves it running"
    follow; exit 0
fi

# 3. Set-up
say "Python: $PY"
if [ "$OWN" = 0 ]; then system_packages; fi
if ! "$PY" -c "import askiff, numba, scipy, yaml, matplotlib, pytest, copperway" >/dev/null 2>&1; then
    say "installing the Python libraries"
    case "$PY" in "$ROOT"/.work/*) ;; *) export COPPERWAY_PYTHON="$PY" ;; esac
    bash "$ROOT/scripts/setup_env.sh" || { echo "ERROR: the Python set-up failed" >&2; exit 1; }
fi
if [ "$MODE" = setup ]; then say "set-up done"; exit 0; fi

# 4. A short check of the card, before the long steps: at most two minutes
if [ "$OWN" = 1 ]; then
    card_check() { "$PY" -W ignore "$ROOT/scripts/amd_session.py" short --steps core-install card "$@"; }
    if [ "$(cat "$ROOT/.work/amd-as-gfx1030.txt" 2>/dev/null)" = yes ]; then export HSA_OVERRIDE_GFX_VERSION=10.3.0; fi
    pick_chip
    say "checking the card (at most 2 minutes)"
    card_check; code=$?
    if [ "$code" != 0 ]; then
        case "$code:$CARD:${HSA_OVERRIDE_GFX_VERSION:-}" in
            3:*) ok=0 ;;                                                  # PyTorch sees no card: other files cannot help
            *:gfx1030:*|*:10.3.0) say "The long test makes no sense on this card today."; ok=0 ;;
            *:gfx103*)
                say "second try: the card answers as gfx1030, the chip that AMD tests most (HSA_OVERRIDE_GFX_VERSION=10.3.0). 0.6 GB of download"
                sleep 20   # after a hang the driver needs some seconds to reset the card
                "$PY" -m pip install -q --no-deps amd-torch-device-gfx1030==2.15.0+rocm10.2.0 rocm-sdk-device-gfx1030==10.2.0 --index-url https://stable.repo.amd.com/rocm/whl-next/ >> "$OUT/setup.txt" 2>&1
                export HSA_OVERRIDE_GFX_VERSION=10.3.0
                if card_check; then ok=1; echo yes > "$ROOT/.work/amd-as-gfx1030.txt"; else ok=0; fi ;;
            *) ok=0 ;;
        esac
        if [ "$ok" = 0 ]; then
            say "collecting the versions and the messages of the driver"
            "$PY" -W ignore "$ROOT/scripts/amd_session.py" short --steps versions > /dev/null 2>&1
            echo
            echo "The test ends here. That is a useful result too. Please send this one file:"
            echo "    $(ls -t "$OUT"/amd-*.tar.gz 2>/dev/null | head -1)"
            exit 1
        fi
    fi
fi

# 5. The session, apart from this terminal
say "starting the $MODE session. Ctrl-C or a lost ssh connection leaves it running; the same command shows it again"
: > "$LOG"
setsid nohup "$PY" "$ROOT/scripts/amd_session.py" "$MODE" "$@" >> "$LOG" 2>&1 < /dev/null &
echo $! > "$PIDF"
follow +1
FILE="$(ls -t "$OUT"/amd-*.tar.gz 2>/dev/null | head -1)"
echo
if [ "$OWN" = 1 ]; then
    echo "The test is finished. Thank you! Please send this one file (it holds no user name, computer name or serial number):"
    echo "    $FILE"
    echo "To remove everything, delete the folder $ROOT"
else
    echo "Copy the results to your own computer, for example:"
    echo "    scp root@MACHINE:$(echo "$FILE" | sed 's#^/root/routed#COPPERWAY_FOLDER#') ."
    echo "Then DESTROY the machine: a machine that is switched off still costs money."
fi
