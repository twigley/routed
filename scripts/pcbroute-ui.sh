#!/usr/bin/env bash
# Start the pcbroute web page from a fresh clone. Installs nothing.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PCBROUTE_WORK:-$ROOT/.work}/mamba/envs/pcbroute/bin/python"
[ -x "$PY" ] || { echo "pcbroute is not installed yet. run: bash scripts/setup_env.sh" >&2; exit 1; }
cd "$ROOT" && exec "$PY" -m pcbroute.cli ui "$@"
