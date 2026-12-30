#!/usr/bin/env bash
# Finding: rosfs audit fails (Fault.BadRequest) on any lookup with a >255-byte name.
#
# Expected: stat() on a 256-byte component returns ENAMETOOLONG (which RosFS does),
#           and `rosfs audit` accepts the recording cleanly because Linux's FUSE VFS
#           legitimately sends >255-byte FUSE_LOOKUP names to the daemon.
# Actual:   Mount logs `rosfs: request 1 of 297 bytes: Invalid.Name` on every lookup,
#           and `rosfs audit` aborts with exit 1 (`Fault.BadRequest`) at that record,
#           preventing auditing the rest of the recording (e.g., all of pjdfstest).
# Reproducibility: 100% deterministic (every time).
set -euo pipefail
ROSFS="${ROSFS:-./out/rosfs}"
SERVE="${SERVE:-./out/rosfs_serve}"
BASE=$(mktemp -d /tmp/finding-nametoolong.XXXXXX)
mkdir -p "$BASE"/{data,state,mnt}
printf 'tok alice fs1 write\n' > "$BASE/tokens"
printf 'tok\n' > "$BASE/token"
chmod 600 "$BASE/tokens" "$BASE/token"

"$SERVE" --listen 127.0.0.1:0 --data "$BASE/data" --tokens "$BASE/tokens" > "$BASE/s.out" 2> "$BASE/s.err" &
SPID=$!
MPID=""
cleanup() {
  sudo "$ROSFS" unmount "$BASE/mnt" 2>/dev/null || sudo umount -l "$BASE/mnt" 2>/dev/null || true
  [ -n "$MPID" ] && wait "$MPID" 2>/dev/null || true
  kill "$SPID" 2>/dev/null || true
  rm -rf "$BASE"
}
trap cleanup EXIT

for _ in $(seq 100); do grep -q "^listening " "$BASE/s.out" && break; sleep 0.05; done
PORT=$(awk '/^listening /{print $2}' "$BASE/s.out")

sudo "$ROSFS" mount "ws://127.0.0.1:$PORT/fs1" "$BASE/mnt" \
  --state "$BASE/state" --token "$BASE/token" --record "$BASE/mount.tape" \
  2> "$BASE/m.err" &
MPID=$!
for _ in $(seq 200); do
  sudo "$ROSFS" status "$BASE/mnt" 2>/dev/null | grep -q '"current":true' && break
  sleep 0.05
done

python3 -c '
import errno, os, sys
try:
    os.stat(os.path.join(sys.argv[1], "a" * 256))
except OSError as e:
    print("stat(256B name):", errno.errorcode.get(e.errno, e.errno))
' "$BASE/mnt"

sudo "$ROSFS" unmount "$BASE/mnt"
wait "$MPID" || true
MPID=""
echo "=== mount stderr ==="
cat "$BASE/m.err"
echo "=== rosfs audit ==="
sudo "$ROSFS" audit "$BASE/mount.tape"
