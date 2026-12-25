#!/usr/bin/env bash
# Start the copperway web page from a fresh clone. Installs nothing.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${COPPERWAY_WORK:-$ROOT/.work}/mamba/envs/pcbroute/bin/python"
[ -x "$PY" ] || { echo "Copperway is not installed yet. run: bash scripts/setup_env.sh" >&2; exit 1; }
cd "$ROOT" && exec "$PY" -m copperway.cli ui "$@"
