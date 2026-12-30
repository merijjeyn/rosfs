#!/usr/bin/env bash
# Box only (Linux with FUSE): end-to-end test of `rosfs serve` (folder store) with two
# real `rosfs mount` mounts: git clone, a 100 MiB file, and `kill -9` of the server mid-flight.
# Usage: sudo [ROSFS=/path/to/rosfs] [ROSFS_SERVE=/path/to/rosfs_serve] lab/serve.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$(uname -s)" != "Linux" ]; then
  echo "lab/serve.sh must run on Linux (a Cubicle box), never macOS" >&2
  exit 1
fi

TMP=$(mktemp -d /tmp/rosfs-serve-e2e.XXXXXX)
SERVE_PID=""
GUARD_A=""
GUARD_B=""
MNT_A="$TMP/mnt-a"
MNT_B="$TMP/mnt-b"

cleanup() {
  set +e
  for m in "$MNT_A" "$MNT_B"; do
    if mountpoint -q "$m" 2>/dev/null; then umount -l "$m" 2>/dev/null || true; fi
  done
  for p in "$GUARD_A" "$GUARD_B" "$SERVE_PID"; do
    if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then kill -9 "$p" 2>/dev/null || true; wait "$p" 2>/dev/null || true; fi
  done
  rm -rf "$TMP"
}
trap cleanup EXIT

ROSFS_SERVE="${ROSFS_SERVE:-}"
if [ -z "$ROSFS_SERVE" ]; then
  ROSFS_SERVE="$TMP/rosfs_serve"
  tools/blood build --release rosfs_serve.main -o "$ROSFS_SERVE"
fi

ROSFS="${ROSFS:-}"
if [ -z "$ROSFS" ]; then
  if [ -f app/package.blood ]; then
    ROSFS="$TMP/rosfs"
    tools/blood build --release rosfs.main -o "$ROSFS"
  else
    echo "ROSFS not set and app/package.blood not present; pass ROSFS=/path/to/rosfs" >&2
    exit 1
  fi
fi

mkdir -p "$TMP/data" "$TMP/state-a" "$TMP/state-b" "$MNT_A" "$MNT_B"
cat > "$TMP/tokens" <<'EOF'
tok-e2e-write alice demo write
tok-e2e-admin root  *    admin
EOF
printf 'tok-e2e-write\n' > "$TMP/client.token"
chmod 600 "$TMP/tokens" "$TMP/client.token"

PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')
URL="ws://127.0.0.1:${PORT}/demo"

start_serve() {
  "$ROSFS_SERVE" --listen "127.0.0.1:${PORT}" --data "$TMP/data" --tokens "$TMP/tokens" > "$TMP/serve.out" 2> "$TMP/serve.err" &
  SERVE_PID=$!
  for _ in $(seq 100); do
    if grep -q "^listening ${PORT}$" "$TMP/serve.out" 2>/dev/null; then return 0; fi
    if ! kill -0 "$SERVE_PID" 2>/dev/null; then
      echo "rosfs serve exited early:" >&2; cat "$TMP/serve.err" >&2; exit 1
    fi
    sleep 0.05
  done
  echo "rosfs serve did not start listening on $PORT" >&2; cat "$TMP/serve.err" >&2; exit 1
}

wait_mount() {
  local m="$1" pid="$2" log="$3"
  for _ in $(seq 200); do
    if mountpoint -q "$m" 2>/dev/null; then
      if "$ROSFS" status "$m" 2>/dev/null | grep -q '"current":true'; then return 0; fi
    fi
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "mount $m died:" >&2; cat "$log" >&2; exit 1
    fi
    sleep 0.05
  done
  echo "mount $m did not become current:" >&2; cat "$log" >&2; exit 1
}

sync_rev() {
  local out
  out=$("$ROSFS" sync "$1")
  python3 -c 'import json,sys; d=json.loads(sys.argv[1]); assert "rev" in d, d; print(d["rev"])' "$out"
}

start_serve

"$ROSFS" mount "$URL" "$MNT_A" --state "$TMP/state-a" --token "$TMP/client.token" 2> "$TMP/a.log" &
GUARD_A=$!
"$ROSFS" mount "$URL" "$MNT_B" --state "$TMP/state-b" --token "$TMP/client.token" 2> "$TMP/b.log" &
GUARD_B=$!
wait_mount "$MNT_A" "$GUARD_A" "$TMP/a.log"
wait_mount "$MNT_B" "$GUARD_B" "$TMP/b.log"
echo "mounts ready on $URL (serve pid $SERVE_PID)"

# Build a local source git repo so git clone needs no external network.
SRC_REPO="$TMP/src-repo"
mkdir -p "$SRC_REPO"
cp -r pkg/serve docs "$SRC_REPO/"
git -C "$SRC_REPO" init -q
git -C "$SRC_REPO" config user.email "test@rosfs.local"
git -C "$SRC_REPO" config user.name "RosFS Test"
git -C "$SRC_REPO" add -A
git -C "$SRC_REPO" commit -q -m "initial import"
echo "second commit line" >> "$SRC_REPO/docs/SELFHOST.md"
git -C "$SRC_REPO" commit -q -am "second commit"

# Prepare a deterministic 100 MiB file outside the mount and record its SHA-256.
SRC_BIG="$TMP/big-100m.bin"
python3 -c '
import hashlib, os, sys
path = sys.argv[1]
chunk = bytes((i * 131 + 17) & 255 for i in range(1048576))
with open(path, "wb") as f:
    for k in range(100):
        f.write(bytes([(k * 73) & 255]) + chunk[1:])
' "$SRC_BIG"
WANT_SHA=$(sha256sum "$SRC_BIG" | awk '{print $1}')
WANT_SIZE=$(stat -c %s "$SRC_BIG")
[ "$WANT_SIZE" -eq 104857600 ]

# Start git clone + 100 MiB file copy on mount A, plus a concurrent file on mount B.
(
  git clone -q "$SRC_REPO" "$MNT_A/repo"
  cp "$SRC_BIG" "$MNT_A/big-100m.bin"
  printf 'from-a-after-big\n' > "$MNT_A/from-a.txt"
) &
WORK_A=$!
printf 'from-b-concurrent\n' > "$MNT_B/from-b.txt"

# Wait until packs are actively landing on disk, then kill -9 rosfs serve in the middle!
for _ in $(seq 200); do
  npacks=$(ls -1A "$TMP/data/packs/demo" 2>/dev/null | wc -l || true)
  if [ "${npacks:-0}" -ge 3 ]; then break; fi
  sleep 0.05
done
echo "killing rosfs serve (pid $SERVE_PID) with SIGKILL mid-transfer (packs seen: ${npacks:-0})"
kill -9 "$SERVE_PID"
wait "$SERVE_PID" 2>/dev/null || true
SERVE_PID=""
sleep 0.4
start_serve
echo "restarted rosfs serve on $PORT (pid $SERVE_PID)"

wait "$WORK_A"

# Wait for both mounts to sync and catch up after the server crash.
REV_A=$(sync_rev "$MNT_A")
"$ROSFS" wait "$MNT_B" "$REV_A" >/dev/null
REV_B=$(sync_rev "$MNT_B")
"$ROSFS" wait "$MNT_A" "$REV_B" >/dev/null

# Verify everything arrived intact on both mounts and no temp pack files remain.
GOT_A=$(sha256sum "$MNT_A/big-100m.bin" | awk '{print $1}')
GOT_B=$(sha256sum "$MNT_B/big-100m.bin" | awk '{print $1}')
[ "$GOT_A" = "$WANT_SHA" ] || { echo "mount A 100 MiB sha mismatch: $GOT_A != $WANT_SHA" >&2; exit 1; }
[ "$GOT_B" = "$WANT_SHA" ] || { echo "mount B 100 MiB sha mismatch: $GOT_B != $WANT_SHA" >&2; exit 1; }

git -C "$MNT_B/repo" fsck --full --strict >/dev/null
diff -rq --exclude=.git "$SRC_REPO" "$MNT_B/repo"
[ "$(cat "$MNT_B/from-a.txt")" = "from-a-after-big" ]
[ "$(cat "$MNT_A/from-b.txt")" = "from-b-concurrent" ]

LEFTOVER=$(find "$TMP/data/packs/demo" -name '.tmp-*' | wc -l)
[ "$LEFTOVER" -eq 0 ] || { echo "stale temp packs left after restart: $LEFTOVER" >&2; exit 1; }

echo "ok    serve e2e: git clone + 100 MiB file + SIGKILL mid-flight arrived intact on both mounts (rev $REV_B)"
