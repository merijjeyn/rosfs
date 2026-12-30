#!/usr/bin/env bash
# On a box: a sync that fails. The disk is a file on a tmpfs that is filled up halfway through, so
# Linux gets errors when it writes back. Recovery must show what the disk has, not what memory has.
set -euo pipefail
cd "$(dirname "$0")/../.."
tools/blood build diskbench.main --release -o /tmp/diskbench
t=$(mktemp -d); mkdir "$t/ram" "$t/disk"
trap 'exec 3>&-; sudo umount "$t/disk" "$t/ram" 2>/dev/null || true; rm -rf "$t"' EXIT
sudo mount -t tmpfs -o size=64m tmpfs "$t/ram"
sudo truncate -s 1g "$t/ram/image"
sudo mkfs.ext4 -q -O ^has_journal "$t/ram/image"
sudo mount -o loop "$t/ram/image" "$t/disk"
sudo mkdir "$t/disk/mount"
mkfifo "$t/go"
sudo /tmp/diskbench "$t/disk/mount" < "$t/go" 2> "$t/log" & pid=$!
exec 3> "$t/go"
until grep -q synced "$t/log"; do sleep 0.1; kill -0 $pid; done
sudo dd if=/dev/zero of="$t/ram/filler" bs=1M 2>/dev/null || true
echo go >&3
wait $pid && r=0 || r=$?
cat "$t/log"
exit $r
