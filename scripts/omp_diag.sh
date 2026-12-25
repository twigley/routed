#!/usr/bin/env bash
# Diagnose "OMP: Error #15: libomp already initialized" (two OpenMP runtimes in one process, seen on macOS).
# Run from the repo root:  bash scripts/omp_diag.sh      Prints only; changes nothing.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${COPPERWAY_PYTHON:-$ROOT/.work/mamba/envs/pcbroute/bin/python}"
MM="$ROOT/.work/mm/bin/micromamba"
echo "python: $PY"
"$PY" --version 2>&1
echo
try() {  # try "label" "import statement"
    if out="$("$PY" -c "$2" 2>&1)"; then echo "ok    $1"; else echo "FAIL  $1: $(echo "$out" | head -1 | cut -c1-110)"; fi
}
try "numpy" "import numpy"
try "scipy" "import scipy"
try "torch" "import torch"
try "askiff" "import askiff"
try "numpy then torch" "import numpy, torch"
try "scipy then torch" "import scipy, torch"
try "torch then scipy" "import torch, scipy"
try "askiff then torch" "import askiff, torch"
try "copperway.check_env" "import copperway.check_env"
echo
echo "OpenMP runtimes inside the environment:"
find "$ROOT/.work/mamba/envs/pcbroute" \( -name 'libomp*.dylib' -o -name 'libiomp*.dylib' -o -name 'libgomp*' \) 2>/dev/null
echo
echo "Related conda packages:"
if [ -x "$MM" ]; then
    MAMBA_ROOT_PREFIX="$ROOT/.work/mamba" "$MM" list -n pcbroute 2>/dev/null | grep -i -E "openmp|openblas|libblas|libcblas|liblapack|mkl|numpy|scipy" || echo "(none matched)"
else
    echo "(micromamba not found at $MM)"
fi
echo
echo "Related pip packages:"
"$PY" -m pip list 2>/dev/null | grep -i -E "^(torch|numpy|scipy|askiff)[ -]" || echo "(none matched)"
echo
echo "Done. Paste everything above."
