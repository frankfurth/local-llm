#!/usr/bin/env bash
# Keeps the page cache small while a model loads.
#
# Why this matters on GB10 (DGX Spark): CPU and GPU share one memory pool. While a large checkpoint is
# read, the page cache grows with it and the NVIDIA driver can no longer serve its allocations. The
# result is not a clean container kill but `NVRM: NV_ERR_NO_MEMORY` and a hard host hang (no answer on
# any interface, not even ping) that needs a power cycle. One `drop_caches` before the start is not
# enough: the cache builds up again during loading.
#
# Start on BOTH nodes before the container comes up:
#   LIMIT_GIB=20 RUNTIME_S=2400 nohup ./cache-flusher.sh > cache-flusher.log 2>&1 &
# Needs passwordless `sudo -n` for writing /proc/sys/vm/drop_caches.
set -u
LIMIT_GIB="${LIMIT_GIB:-20}"     # flush above this many GiB of "Cached"
RUNTIME_S="${RUNTIME_S:-2400}"   # 40 min; loading is done by then
end=$((SECONDS + RUNTIME_S))

while [ $SECONDS -lt $end ]; do
  c=$(awk '/^Cached:/{print int($2/1048576)}' /proc/meminfo)
  if [ "${c:-0}" -gt "$LIMIT_GIB" ]; then
    sync
    echo 3 | sudo -n tee /proc/sys/vm/drop_caches >/dev/null 2>&1
    echo "$(date '+%H:%M:%S') cache was ${c} GiB, flushed"
  fi
  sleep 5
done
echo "$(date '+%H:%M:%S') runtime over, flusher stopped"
