#!/usr/bin/env bash
# Try a fix for "OMP: Error #15: libomp already initialized" on macOS (two OpenMP runtimes: conda's llvm-openmp,
# pulled in by conda's OpenMP build of OpenBLAS, and the copy PyTorch ships). Run from the repo root:
#   bash scripts/omp_fix.sh symlink        make torch use conda's libomp (reversible: `undo-symlink`)
#   bash scripts/omp_fix.sh undo-symlink   put torch's own libomp.dylib back
#   bash scripts/omp_fix.sh pip            replace conda's numpy/scipy by the pip wheels (no OpenMP in those)
#   bash scripts/omp_fix.sh test           only test `import torch`
# After each action it runs `import torch` and says whether the crash is gone. UNTESTED on a Mac before this run.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV="${COPPERWAY_ENV:-$ROOT/.work/mamba/envs/pcbroute}"
PY="$ENV/bin/python"
TLIB="$("$PY" -c 'import importlib.util, pathlib; print(pathlib.Path(importlib.util.find_spec("torch").origin).parent / "lib")' 2>/dev/null)"

test_torch() {
    if out="$("$PY" -c 'import torch; print("torch", torch.__version__, "imports fine")' 2>&1)"; then
        echo "RESULT: OK  - $out"; return 0
    else
        echo "RESULT: still failing - $(echo "$out" | head -1 | cut -c1-120)"; return 1
    fi
}

case "${1:-}" in
    symlink)
        [ -f "$ENV/lib/libomp.dylib" ] || { echo "no $ENV/lib/libomp.dylib to link to"; exit 2; }
        [ -f "$TLIB/libomp.dylib" ] || [ -L "$TLIB/libomp.dylib" ] || { echo "no torch libomp at $TLIB"; exit 2; }
        if [ -L "$TLIB/libomp.dylib" ]; then echo "already a symlink: $(readlink "$TLIB/libomp.dylib")"
        else mv "$TLIB/libomp.dylib" "$TLIB/libomp.dylib.orig" && ln -s "$ENV/lib/libomp.dylib" "$TLIB/libomp.dylib" && echo "linked torch's libomp.dylib to conda's"; fi
        test_torch ;;
    undo-symlink)
        if [ -f "$TLIB/libomp.dylib.orig" ]; then rm -f "$TLIB/libomp.dylib" && mv "$TLIB/libomp.dylib.orig" "$TLIB/libomp.dylib" && echo "restored torch's own libomp.dylib"
        else echo "nothing to undo"; fi ;;
    pip)
        "$PY" -m pip install --force-reinstall --no-deps --no-cache-dir numpy scipy && test_torch ;;
    test)
        test_torch ;;
    *)
        sed -n 2,8p "$0"; exit 2 ;;
esac
