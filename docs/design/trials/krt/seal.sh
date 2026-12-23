#!/bin/bash
# The seal. Code of KRT runs only through this script.
#   seal.sh NAME OUTDIR CMD...    variables: MEM (4G) TASKS (200) LIMIT (seconds, 11400) SIZE_MB (6000, of OUTDIR) KRT_RW (a
#                                 writable copy of the sources, for the build only) INPUT (a folder, read-only at /in)
set -u
K=$HOME/krt_test; NAME=$1; OUT=$(realpath "$2"); shift 2
case "$OUT" in "$K"/out/*) ;; *) echo "the output folder must be in $K/out"; exit 90;; esac
MEM=${MEM:-4G}; TASKS=${TASKS:-200}; LIMIT=${LIMIT:-11400}; SIZE_MB=${SIZE_MB:-6000}
R=$K/parts/kicadroot; T=$K/parts/mamba/envs/tool; SRC=${KRT_SRC:-$K/seal/krtsrc}; INPUT=${INPUT:-$K/in}
[ -s "$K/seal/filter.bpf" ] || { echo "no filter"; exit 91; }
B=(--ro-bind "$R" / --tmpfs /home --tmpfs /root --tmpfs /mnt --tmpfs /media --tmpfs /run --size 1073741824 --tmpfs /tmp
   --proc /proc --dev /dev --ro-bind "$T" /opt/tool --ro-bind "$INPUT" /in --bind "$OUT" /out)
[ -d "$SRC" ] && B+=(--ro-bind "$SRC" /krt); [ -n "${EXTRA_RO:-}" ] && B+=(--ro-bind "$EXTRA_RO" /extra)
[ -d "$K/seal/site" ] && B+=(--ro-bind "$K/seal/site" /site)
UNIT=krt-$NAME-$$
# 1. a scope of the user's own systemd: memory, processes and time. 2. a user namespace with its own, empty binfmt_misc, so
# that the kernel does not hand Windows programs to WSL. 3. bwrap.
systemd-run --user --scope --quiet --collect --unit="$UNIT" -p MemoryMax=$MEM -p MemorySwapMax=0 -p TasksMax=$TASKS \
   -p RuntimeMaxSec=$LIMIT -- env -i PATH=/usr/bin:/bin K="$K" prlimit --fsize=2147483648 --core=0 --nofile=4096 \
   unshare -Urm --kill-child --fork bash -c '
     mount -t binfmt_misc none /proc/sys/fs/binfmt_misc || { echo "SEAL: no private binfmt_misc"; exit 92; }
     [ -z "$(ls /proc/sys/fs/binfmt_misc | grep -v -e "^register$" -e "^status$")" ] || { echo "SEAL: binfmt not empty"; exit 93; }
     exec 9<"$K/seal/filter.bpf"
     exec bwrap --unshare-user --unshare-pid --unshare-net --unshare-ipc --unshare-uts --unshare-cgroup --disable-userns \
       --uid 1000 --gid 1000 --hostname sealed --cap-drop ALL --die-with-parent --new-session --clearenv --setenv PATH /opt/tool/bin:/usr/bin:/bin \
       --setenv HOME /tmp --setenv LANG C.UTF-8 --setenv PYTHONDONTWRITEBYTECODE 1 --seccomp 9 "$@"' \
   seal "${B[@]}" --chdir /out -- "$@" < /dev/null &
P=$!
while kill -0 $P 2>/dev/null; do   # the size of the output has no kernel limit without root: watch it
  if [ "$(du -sm "$OUT" 2>/dev/null | cut -f1)" -gt "$SIZE_MB" ]; then echo "SEAL: output over $SIZE_MB MB, stopped"; systemctl --user stop "$UNIT.scope"; fi
  sleep 3
done
wait $P
