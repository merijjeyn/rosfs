#!/usr/bin/env python3
"""Finding: pausing/resuming a VM (Cubicle pause) leaves RosFS serving stale cached data for ~10s+.

Expected (RULES.md B8, F5; docs/DESIGN.md §9):
  After a machine pause/sleep, once RosFS notices the pause or lost connection it must stop
  answering from cache until caught up (and report `"current":false` in `rosfs status` while
  unsure). `docs/DESIGN.md` §9 detects sleep only via `CLOCK_BOOTTIME - CLOCK_MONOTONIC`.

Actual:
  On a memory-saved VM pause/resume (`cubicle boxes pause` / `start`), the hypervisor freezes
  both `CLOCK_MONOTONIC` and `CLOCK_BOOTTIME` (`boot_delta == mono_delta`, `sleep_jump == 0.00s`),
  while only `CLOCK_REALTIME` jumps (e.g. +28.15s on a 15s pause, +51.33s on a 45s pause).
  Because `CLOCK_BOOTTIME` does not advance relative to `CLOCK_MONOTONIC`, RosFS misses the VM
  pause entirely. After resume:
    - Cached reads return stale content (`V1_BEFORE_...`) and new files return `ENOENT`
      (`MISSING`) for ~9-12 seconds (until TCP retransmission delivers queued News or the
      ~25s silent-blackhole ping timeout fires).
    - During that entire window, `rosfs status` times out asking the server for `floor`
      (`"floor":"unknown"`), yet still reports `"current":true` (Rule F5).
  Calling `rosfs wait <rev>` (Rule B12) does work and returns fresh data.

Recording / audit:
  `mount.err` logs no disconnect (`rosfs: ready` only). `rosfs audit` exits 0
  (`ok: 2739 requests, 2396 answers, 1284 changes from elsewhere, 255 messages, 1 processes`).

Reproducibility:
  100% deterministic (reproduced on both 15s and 45s Cubicle VM pauses).

Usage (from Mac with two boxes running, e.g. `rosfs-judge-1` and `rosfs-judge-2`):
  python3 lab/findings/vm_pause_stale_cache.py YOUR_ORG/rosfs-judge-1 YOUR_ORG/rosfs-judge-2
"""
import json
import subprocess
import sys
import time
from pathlib import Path


def sh(box: str, cmd: str, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["cubicle", "exec", box, "--timeout", str(timeout), "--", "bash", "-lc", f"cd ~/rosfs && {cmd}"],
        capture_output=True, text=True, check=True,
    )


def clocks(box: str) -> dict:
    out = sh(
        box,
        "python3 -c \"import time,json; print(json.dumps({'m':time.clock_gettime(time.CLOCK_MONOTONIC),'b':time.clock_gettime(time.CLOCK_BOOTTIME),'w':time.time()}))\"",
        timeout=30,
    ).stdout.strip()
    return json.loads(out)


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: python3 lab/findings/vm_pause_stale_cache.py CLIENT_BOX SERVER_BOX", file=sys.stderr)
        return 2
    box_client, box_server = sys.argv[1], sys.argv[2]
    try:
        sh(box_server, r'''
set -euo pipefail
sudo rm -rf /tmp/f_pause && mkdir -p /tmp/f_pause/{data,st_b,mnt_b}
printf "tok alice fs1 write\n" > /tmp/f_pause/tokens
printf "tok\n" > /tmp/f_pause/token
chmod 600 /tmp/f_pause/tokens /tmp/f_pause/token
nohup ./out/rosfs_serve --listen 127.0.0.1:18600 --data /tmp/f_pause/data --tokens /tmp/f_pause/tokens --public-url http://127.0.0.1:18600 </dev/null >/tmp/f_pause/s.out 2>/tmp/f_pause/s.err &
for i in $(seq 1 100); do grep -q "^listening " /tmp/f_pause/s.out && break; sleep 0.05; done
nohup ./lab/trouble ws-server --listen 0.0.0.0:18601 --upstream 127.0.0.1:18600 </dev/null >/tmp/f_pause/ws.out 2>/tmp/f_pause/ws.err &
sudo sh -c 'nohup ./out/rosfs mount ws://127.0.0.1:18600/fs1 /tmp/f_pause/mnt_b --state /tmp/f_pause/st_b --token /tmp/f_pause/token </dev/null >/dev/null 2>/tmp/f_pause/b.err &'
for i in $(seq 1 150); do sudo ./out/rosfs status /tmp/f_pause/mnt_b 2>/dev/null | grep -q '"current":true' && break; sleep 0.1; done
sudo bash -c 'printf V1_BEFORE > /tmp/f_pause/mnt_b/f.txt'
sudo ./out/rosfs sync /tmp/f_pause/mnt_b >/dev/null
''')
        p = json.loads(subprocess.check_output(
            ["cubicle", "boxes", "previews", "create", box_server, "18601", "--json"], text=True
        ))
        url, tok = p["url"], p["token"]
        env_f = Path("/tmp/f_pause_env.tmp")
        env_f.write_text(f"U={url}\nT={tok}\n")
        env_f.chmod(0o600)
        subprocess.run(["cubicle", "files", "put", box_client, str(env_f), "/tmp/f_pause_env"], check=True, stdout=subprocess.DEVNULL)
        env_f.unlink(missing_ok=True)

        sh(box_client, r'''
set -euo pipefail
sudo rm -rf /tmp/f_pause && mkdir -p /tmp/f_pause/{st_a,mnt_a}
chmod 600 /tmp/f_pause_env; set -a; source /tmp/f_pause_env; set +a; rm -f /tmp/f_pause_env
printf "tok\n" > /tmp/f_pause/token; chmod 600 /tmp/f_pause/token
nohup ./lab/trouble proxy --listen 127.0.0.1:18600 --ws-url "$U" --ws-token "$T" </dev/null >/tmp/f_pause/p.out 2>/tmp/f_pause/p.err &
sleep 1
sudo sh -c 'nohup ./out/rosfs mount ws://127.0.0.1:18600/fs1 /tmp/f_pause/mnt_a --state /tmp/f_pause/st_a --token /tmp/f_pause/token --record /tmp/f_pause/a.tape </dev/null >/dev/null 2>/tmp/f_pause/a.err &'
for i in $(seq 1 150); do sudo ./out/rosfs status /tmp/f_pause/mnt_a 2>/dev/null | grep -q '"current":true' && break; sleep 0.1; done
cat /tmp/f_pause/mnt_a/f.txt >/dev/null
''')
        c0 = clocks(box_client)
        subprocess.run(["cubicle", "boxes", "pause", box_client, "--wait"], check=True)
        sh(box_server, "sudo bash -c 'printf V2_WHILE_PAUSED > /tmp/f_pause/mnt_b/f.txt'; sudo ./out/rosfs sync /tmp/f_pause/mnt_b >/dev/null")
        time.sleep(15)
        subprocess.run(["cubicle", "boxes", "start", box_client, "--wait"], check=True)
        for _ in range(30):
            try:
                c1 = clocks(box_client)
                break
            except Exception:
                time.sleep(1)
        print(f"clocks: real_delta={c1['w']-c0['w']:.2f}s boot_delta={c1['b']-c0['b']:.2f}s mono_delta={c1['m']-c0['m']:.2f}s")
        out = sh(box_client, r'''python3 -c '
import subprocess, time
from pathlib import Path
t0 = time.monotonic()
for i in range(5):
    st = subprocess.run(["sudo", "./out/rosfs", "status", "/tmp/f_pause/mnt_a"], capture_output=True, text=True).stdout.strip()
    val = Path("/tmp/f_pause/mnt_a/f.txt").read_text()
    print(f"t+{time.monotonic()-t0:4.1f}s read={val!r} status={st}")
    time.sleep(1.0)
' ''').stdout
        print(out.strip())
        return 1 if "V1_BEFORE" in out else 0
    finally:
        subprocess.run(["cubicle", "boxes", "previews", "rm", box_server, "18601"], capture_output=True)
        for bx in (box_client, box_server):
            subprocess.run(
                ["cubicle", "exec", bx, "--timeout", "30", "--", "bash", "-lc",
                 "sudo ./out/rosfs unmount /tmp/f_pause/mnt_a 2>/dev/null || true; "
                 "sudo ./out/rosfs unmount /tmp/f_pause/mnt_b 2>/dev/null || true; "
                 "sudo rm -rf /tmp/f_pause"],
                capture_output=True,
            )


if __name__ == "__main__":
    raise SystemExit(main())
