#!/usr/bin/env bash
# The whole AMD test session with one command, on a rented machine (Ubuntu, root) or inside a ROCm container:
#
#   bash scripts/amd_run.sh short      # about 45 minutes, at most 60 after the set-up
#   bash scripts/amd_run.sh long       # about 10 hours: also the benchmark boards, with both paths
#   bash scripts/amd_run.sh setup      # only the set-up
#
# It finds a Python with a ROCm torch, or starts AMD's PyTorch container, installs what is missing (KiCad 10, libraries)
# and starts scripts/amd_session.py. The session goes on when ssh drops. The same command again shows the running
# session, or skips the steps that passed. More arguments go to amd_session.py (for example --fresh).
# UNTESTED on AMD hardware (docs/platforms/AMD_ROCM_PLAN.md). It uploads nothing.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${PCBROUTE_ROCM_IMAGE:-rocm/pytorch:rocm10.2.0_ubuntu24.04_py3.12_pytorch_release_2.15.0}"
NAME=pcbroute-amd
OUT="$ROOT/amd-results"
MODE="${1:-}"
case "$MODE" in
    short|long|setup) shift ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "usage: bash scripts/amd_run.sh short|long|setup [arguments for amd_session.py]" >&2; exit 2 ;;
esac
mkdir -p "$OUT"
say() { echo "==> $(date +%H:%M:%S) $*"; }

rocm_python() {  # a Python 3.12 or newer whose torch is the ROCm build
    for c in "${PCBROUTE_PYTHON:-}" "$ROOT/.work/mamba/envs/pcbroute/bin/python" python3 python /opt/venv/bin/python; do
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

# 1. Where to run: this Python, or AMD's container, or an environment of our own
if ! PY="$(rocm_python)"; then
    if [ "${PCBROUTE_IN_CONTAINER:-}" = 1 ]; then echo "ERROR: the container has no usable ROCm torch" >&2; exit 1; fi
    if [ ! -e /dev/kfd ]; then
        echo "ERROR: no /dev/kfd: the AMD driver is not loaded, so this machine has no usable AMD GPU." >&2; exit 1
    fi
    if command -v docker >/dev/null 2>&1; then
        if [ -z "$(docker ps -q -f "name=^$NAME\$")" ]; then
            docker rm -f "$NAME" >/dev/null 2>&1
            say "starting the container $NAME from $IMAGE (the first time it downloads 12.5 GB)"
            only=(); if [ -n "${HIP_VISIBLE_DEVICES:-}" ]; then only=(-e "HIP_VISIBLE_DEVICES=$HIP_VISIBLE_DEVICES"); fi
            docker run -d --name "$NAME" --device /dev/kfd --device /dev/dri --group-add video --ipc=host "${only[@]}" \
                --security-opt seccomp=unconfined -e PCBROUTE_IN_CONTAINER=1 \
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
system_packages
if ! "$PY" -c "import askiff, numba, scipy, yaml, matplotlib, pytest, pcbroute" >/dev/null 2>&1; then
    say "installing the Python libraries"
    case "$PY" in "$ROOT"/.work/*) ;; *) export PCBROUTE_PYTHON="$PY" ;; esac
    bash "$ROOT/scripts/setup_env.sh" || { echo "ERROR: the Python set-up failed" >&2; exit 1; }
fi
if [ "$MODE" = setup ]; then say "set-up done"; exit 0; fi

# 4. The session, apart from this terminal
say "starting the $MODE session. Ctrl-C or a lost ssh connection leaves it running; the same command shows it again"
: > "$LOG"
setsid nohup "$PY" "$ROOT/scripts/amd_session.py" "$MODE" "$@" >> "$LOG" 2>&1 < /dev/null &
echo $! > "$PIDF"
follow +1
echo
echo "Copy the results to your own computer, for example:"
echo "    scp root@MACHINE:$(ls -t "$OUT"/amd-*.tar.gz 2>/dev/null | head -1 | sed 's#^/root/routed#PCBROUTE_FOLDER#') ."
echo "Then DESTROY the machine: a machine that is switched off still costs money."
