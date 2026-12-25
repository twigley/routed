#!/usr/bin/env bash
# Run our router on corpus boards on a GPU pod (Nvidia: Runpod, image ghcr.io/<owner>/pcbroute-pod; AMD, untested: the
# image of docker/rocm/Dockerfile) and pull the results
# back. The pod is created / deleted outside this script; this copies the working tree's code and the boards,
# runs them one at a time, detached (a dropped ssh does not stop it), waits, and fetches <out>/.
#
#   copperway/bench/pod_run.sh <host> <port> <local out dir> <budget s> slug...
set -euo pipefail
host=$1 port=$2 out=$3 budget=$4
shift 4
ssh_=(ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -p "$port" "root@$host")
root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$root"

boards=(.work/corpus/manifest.json)
for s in "$@"; do boards+=(".work/corpus/$s"); done
tar czf - --exclude __pycache__ copperway "${boards[@]}" | "${ssh_[@]}" 'mkdir -p /root/routed && tar xzf - -C /root/routed'
# the Rust core (rust/pcbroute-core), when built here: without it the router keeps the Triton search loop
# (CUDA only: an AMD pod always uses Triton)
whl=$(ls -t rust/pcbroute-core/target/wheels/pcbroute_core-*.whl 2>/dev/null | head -1 || true)
if "${ssh_[@]}" 'test -e /dev/kfd && ! nvidia-smi -L > /dev/null 2>&1' < /dev/null; then whl=""; fi
if [ -n "$whl" ]; then
  "${ssh_[@]}" 'cat > /tmp/core.whl.tmp' < "$whl"
  "${ssh_[@]}" "mv /tmp/core.whl.tmp /tmp/$(basename "$whl") && pip install -q --break-system-packages --force-reinstall --no-deps /tmp/$(basename "$whl")"
fi

"${ssh_[@]}" "cat > /root/routed/batch.sh" <<'EOF'
cd /root/routed; budget=$1; shift; mkdir -p out
# the host matters: the router's Python side is one thread (a 2.4 GHz EPYC 7532 ran 1.7-2x slower than a faster host)
{ lscpu | grep -E "Model name|^CPU\(s\)|max MHz"; 
  if nvidia-smi -L > /dev/null 2>&1; then nvidia-smi --query-gpu=name,clocks.max.sm --format=csv,noheader
  else { amd-smi static --asic || rocm-smi --showproductname || rocminfo | grep -m3 -E "Marketing Name|gfx"; } 2>/dev/null || echo "no GPU tool"; fi
} > out/host.txt
for s in "$@"; do
  b=$(python3 -c "import json,sys; m={e['slug']: e for e in json.load(open('.work/corpus/manifest.json'))}; print('.work/corpus/'+sys.argv[1]+'/'+m[sys.argv[1]]['local_pcb'])" "$s")
  PYTHONPATH=/root/routed timeout $((budget + 600)) python -u -P -m copperway.router.route "$b" "out/$s" --budget "$budget" \
    > "out/$s.log" 2>&1; code=$?
  # exit 2 with a report: a complete route that is not ready to order, so not an error of the run
  if { [ $code != 0 ] && [ $code != 2 ]; } || [ ! -s "out/$s/report.json" ]; then echo "$s exit $code" >> out/errors.txt; fi
done
echo done > out/DONE
EOF
"${ssh_[@]}" "rm -rf /root/routed/out; setsid nohup bash /root/routed/batch.sh $budget $* > /root/routed/batch.log 2>&1 < /dev/null &"

until "${ssh_[@]}" 'test -f /root/routed/out/DONE' < /dev/null 2>/dev/null; do sleep 30; done
mkdir -p "$out"
rsync -a -e "ssh -o BatchMode=yes -p $port" "root@$host:/root/routed/out/" "$out/" < /dev/null
echo "results in $out ($(ls "$out"/*/report.json 2>/dev/null | wc -l) reports)"
