#!/usr/bin/env bash
# The whole measurement on a machine with an Nvidia card (Linux or WSL):  bash run.sh CORPUS CORE OUT
# CORPUS: the folder with the development boards and manifest.json. CORE: the folder that holds the compiled pcbroute_core of this
# source (rust/ is the same in both versions). OUT: a new folder outside the repository. PYTHON: the Python of the copperway environment.
# The same command goes on after a stop. DRY=1 before it: only make both versions and list the runs.
set -euo pipefail
OLD=7a67774 NEW=6cb2d99
corpus=$(realpath "$1") core=$(realpath "$2")
mkdir -p "$3"
out=$(realpath "$3")
here=$(cd "$(dirname "$0")" && pwd)
root=$(git -C "$here" rev-parse --show-toplevel)
py=${PYTHON:-python}
[ -f "$corpus/manifest.json" ] || { echo "$corpus: no manifest.json"; exit 1; }
ls "$core"/pcbroute_core* > /dev/null || { echo "$core: no pcbroute_core there"; exit 1; }
for v in "old $OLD" "new $NEW"; do
  read -r name commit <<< "$v"
  if [ ! -f "$out/src/$name/ready" ]; then
    mkdir -p "$out/src/$name"
    git -C "$root" archive "$commit" copperway | tar x -C "$out/src/$name"
    cp -r "$core" "$out/src/$name/site"
    touch "$out/src/$name/ready"
  fi
done
if [ -n "${DRY:-}" ]; then
  "$py" "$here/run.py" "$corpus" "$out" --old "$out/src/old" --new "$out/src/new" --dry-run
  exit
fi
"$py" "$here/run.py" "$corpus" "$out" --old "$out/src/old" --new "$out/src/new" 2>&1 | tee -a "$out/queue.log" || true
PYTHONPATH="$out/src/new/site:$out/src/new" "$py" "$here/summary.py" "$out" 2>&1 | tee "$out/summary.md"
