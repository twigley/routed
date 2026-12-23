#!/bin/bash
# Stop the queue at once and everything that it started. Remove all: rm -rf ~/krt_test
cd ~/krt_test; touch STOP; [ -f runq.pid ] && kill -TERM -- -"$(cat runq.pid)" 2>/dev/null
systemctl --user stop 'krt-*.scope' 2>/dev/null; sleep 2; pgrep -u "$(id -u)" -af 'krt_test' | cut -c1-120; echo "stopped (remove STOP before a new start)"
