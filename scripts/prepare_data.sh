#!/usr/bin/env bash
# Benchmark data, rebuilt with PCBWorld's own scripts (BSD-3-Clause) at a pinned commit:
#   D3 (PCBench real boards -> 679 KiCad 9 boards + DSN/ORP for Freerouting) and D2-A (128 synthetic test boards),
#   plus the Freerouting 2.1.0 jar (sha256-checked) for `bench --compare freerouting`.
# Needs scripts/setup_env.sh first. Output: $PCBROUTE_WORK/data (default .work/data), what pcbroute.bench reads.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${PCBROUTE_WORK:-$ROOT/.work}"
export MAMBA_ROOT_PREFIX="$WORK/mamba"
MM="$WORK/mm/bin/micromamba"
PW="$WORK/pcbworld"
PCBWORLD_COMMIT=57738250415db0d409f44aca36dd43af25432971
JOBS="${PCBROUTE_PREP_JOBS:-6}"

if [ ! -d "$PW/.git" ]; then
    git clone -q https://github.com/LGAI-Research/PCBWorld.git "$PW"
    git -C "$PW" checkout -q "$PCBWORLD_COMMIT"
fi
# PCBWorld's scripts look for the engine at <repo>/engine; point it at ours
[ -L "$PW/engine" ] || { rmdir "$PW/engine" 2>/dev/null || true; ln -s "$WORK/engine" "$PW/engine"; }

export PYTHONPATH="$PW" PCBWORLD_DATA_ROOT="$WORK/data" PCBWORLD_ENGINE_HOME="$WORK/engine"
export PCBWORLD_KICAD_RL_BUILD_DIR="$WORK/engine/build_rl"
R="$PCBWORLD_DATA_ROOT"
export PCBENCH_PCBS_ROOT="$R/PCBench/PCBs" PCBENCH_V9_ROOT="$R/pcbench_work/v9" PCBENCH_NEWDRC_OUT="$R/pcbench_work/newdrc"
export PCBENCH_SORTED_OUT="$R/pcbench/exacad_sorted" PCBENCH_DSN_ROOT="$R/pcbench/exacad_sorted_dsn"
run() { "$MM" run -n pcbroute env PYTHONPATH="$PYTHONPATH" "$@"; }
mkdir -p "$R"
cd "$PW"
[ -d "$PCBENCH_PCBS_ROOT" ] || git clone -q --depth 1 https://github.com/PCBench/PCBench.git "$R/PCBench"
PP=tools/datagen/pcbench_prep
if [ ! -d "$PCBENCH_SORTED_OUT" ]; then
    run python "$PP/convert_v9.py" --workers "$JOBS"
    run python "$PP/drc_fix_v9.py" --workers "$JOBS"
    run python "$PP/make_guide.py" --base-dir "$PCBENCH_NEWDRC_OUT" --stem processed_v9 --suffix _guide_v3 --workers "$JOBS"
    run python "$PP/sort_prefix.py"
fi
[ -d "$PCBENCH_DSN_ROOT" ] || { run python "$PP/make_dsn_orp.py" || [ $? = 3 ]; }

D2="$R/synthetic/synth_2L_v2/test"
if [ ! -d "$D2" ]; then
    run env SKIP_TRAIN=1 TEST_N=128 TEST_DIR="$D2" WORKERS_UPGRADE=2 \
        bash tools/datagen/synthetic_generator/generate_2layer_v2.sh || true   # its .kicad_pro step needs the engine:
    run env PYTHONPATH="$WORK/engine/build_rl/pcbnew/python/rl:$PW" \
        python tools/datagen/synthetic_generator/migrate_dataset_to_pro.py --src "$D2" --dst "$D2" --overwrite --workers 2
fi

JAR="$WORK/freerouting/freerouting-2.1.0.jar"
if [ ! -f "$JAR" ]; then
    mkdir -p "$(dirname "$JAR")"
    curl -sSL -o "$JAR" https://github.com/freerouting/freerouting/releases/download/v2.1.0/freerouting-2.1.0.jar
fi
echo "2c07d58f75dac03782664081e7a58b41c25400d871a9fcf166a2ea6fe60d5def  $JAR" | sha256sum -c -
echo "D3 boards: $(ls "$PCBENCH_SORTED_OUT" | wc -l)   D2-A boards: $(ls "$D2"/*.kicad_pcb | wc -l)"
