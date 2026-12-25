#!/bin/bash
# Our own code (trusted): the GPU and the network, but no Windows drive and no other file of the home folder.
#   ours.sh [--net] CMD...
K=$HOME/krt_test; NET=--unshare-net; [ "$1" = --net ] && { NET=; shift; }
RES=$(readlink -f /etc/resolv.conf)
A=(--ro-bind / / --tmpfs /mnt --tmpfs /home --tmpfs /root --tmpfs /run --bind "$K" "$K" --dev /dev --dev-bind /dev/dxg /dev/dxg --proc /proc --tmpfs /tmp)
[ -e "$RES" ] && A+=(--ro-bind "$RES" "$RES")
exec env -u WSL_INTEROP -u WSLENV -u SSH_CONNECTION -u SSH_CLIENT -u DBUS_SESSION_BUS_ADDRESS PATH=/usr/bin:/bin:/usr/lib/wsl/lib \
  TMPDIR="$K/tmp" XDG_CACHE_HOME="$K/tmp/cache" PIP_CACHE_DIR="$K/tmp/pipcache" COPPERWAY_KICAD_CLI="$K/kit/kicad-cli" CUPY_CACHE_DIR="$K/tmp/cupy" \
  bwrap "${A[@]}" --unshare-pid --unshare-ipc $NET --die-with-parent --new-session --chdir "$K" -- "$@"
