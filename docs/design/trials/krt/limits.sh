#!/bin/bash
# Proof of the limits of the seal, one sealed run each.
cd ~/krt_test; mkdir -p out/probe; S=kit/seal.sh; PY=/usr/bin/python3
echo "== memory: ask for 3 GB with a limit of 1 GB (must be killed)"; MEM=1G LIMIT=60 bash $S mem out/probe $PY -c "b=bytearray(3<<30); print('NOT LIMITED')"; echo "exit $?"
echo "== processes: 100 children with a limit of 40 (must fail)"; TASKS=40 LIMIT=60 bash $S tasks out/probe $PY -c "
import os,time
n=0
try:
  for i in range(100):
    if os.fork()==0: time.sleep(5); os._exit(0)
    n+=1
  print('NOT LIMITED')
except OSError as e: print('stopped after',n,e)"; echo "exit $?"
echo "== time: sleep 60 with a limit of 5 s"; a=$(date +%s); LIMIT=5 bash $S time out/probe sleep 60; echo "exit $? after $(( $(date +%s)-a )) s"
echo "== file size: 3 GB in one file (limit 2 GB)"; LIMIT=120 bash $S fsize out/probe $PY -c "
f=open('/out/big','wb')
try:
  for i in range(3072): f.write(bytes(1<<20))
  print('NOT LIMITED')
except OSError as e: print('stopped',e)"; echo "exit $?"; ls -la out/probe; rm -f out/probe/big
echo "== output size: many files with a limit of 300 MB"; SIZE_MB=300 LIMIT=120 bash $S osize out/probe $PY -c "
import time
for i in range(400): open(f'/out/f{i}','wb').write(bytes(20<<20)); time.sleep(.05)
print('NOT LIMITED')"; echo "exit $?"; du -sm out/probe; rm -rf out/probe/f*
echo "== left over processes"; systemctl --user list-units 'krt-*' --no-legend; pgrep -af "bwrap|krt-" | grep -v pgrep
