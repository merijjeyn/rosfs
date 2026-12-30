#!/usr/bin/env python3
"""Finding: clean `rosfs unmount` leaks server byte-credit reserve, causing ENOSPC on an empty 1 TiB fs.

Expected:
  Mounting, writing+deleting, syncing (`rosfs sync`), and cleanly unmounting (`rosfs unmount`)
  ephemeral clients on an empty 1 TiB filesystem (0 bytes stored, 0 other active mounts)
  should not exhaust space. `docs/DESIGN.md` §7-§8 describes `Bye` releasing client state.

Actual:
  `rosfs unmount` leaves the client registered on the server (`connected: false`) holding its
  byte-credit reserve (`min(64 GiB, 25% of unpromised bytes)`) for 24 hours. After 56 clean
  mount/unmount cycles on an empty 1 TiB filesystem (`bytes=0`, `files=0`), client #57 receives
  `ENOSPC` on a 256 KiB write (`256 GiB * 0.75^44 * 0.25 = 218,453 B < 262,140 B`), and by
  client #71 even a 4 KiB write fails with `ENOSPC`.

Recording / audit:
  `rosfs audit` passes on client #71's recording (`ok: 23 requests, 21 answers, 0 changes from elsewhere, 23 messages, 1 processes`),
  because the mount cleanly answers `FUSE_WRITE` with `-ENOSPC`.

Reproducibility:
  100% deterministic (every time, exact client #57 for 256 KiB and #71 for 4 KiB).
"""
import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROSFS = os.environ.get("ROSFS", "./out/rosfs")
SERVE = os.environ.get("SERVE", "./out/rosfs_serve")


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main() -> int:
    if os.geteuid() != 0:
        print("run with sudo: sudo python3 lab/findings/unmount_credit_leak.py", file=sys.stderr)
        return 2

    base = Path(tempfile.mkdtemp(prefix="finding-credit-leak."))
    (base / "data").mkdir()
    (base / "tokens").write_text("tok-w alice fs1 write\ntok-a root * admin\n")
    (base / "token").write_text("tok-w\n")
    os.chmod(base / "tokens", 0o600)
    os.chmod(base / "token", 0o600)

    port = free_port()
    sp = subprocess.Popen(
        [SERVE, "--listen", f"127.0.0.1:{port}", "--data", str(base / "data"), "--tokens", str(base / "tokens")],
        stdout=open(base / "s.out", "w"),
        stderr=open(base / "s.err", "w"),
    )
    try:
        for _ in range(100):
            if (base / "s.out").exists() and (base / "s.out").read_text().startswith("listening "):
                break
            time.sleep(0.05)

        hit_256k = None
        hit_4k = None
        for i in range(1, 80):
            rd = base / f"c_{i}"
            (rd / "st").mkdir(parents=True)
            (rd / "mnt").mkdir(parents=True)
            tape = rd / "mount.tape"
            cmd = [ROSFS, "mount", f"ws://127.0.0.1:{port}/fs1", str(rd / "mnt"),
                   "--state", str(rd / "st"), "--token", str(base / "token")]
            if i >= 70:
                cmd += ["--record", str(tape)]
            pm = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=open(rd / "err", "w"))
            for _ in range(100):
                r = subprocess.run([ROSFS, "status", str(rd / "mnt")], capture_output=True, text=True)
                if r.returncode == 0 and '"current":true' in r.stdout:
                    break
                time.sleep(0.05)

            err_256k = err_4k = None
            try:
                fd = os.open(rd / "mnt" / f"f_{i}", os.O_CREAT | os.O_RDWR | os.O_TRUNC, 0o644)
                try:
                    os.pwrite(fd, b"X", 262140)
                finally:
                    os.close(fd)
                os.unlink(rd / "mnt" / f"f_{i}")
            except OSError as e:
                err_256k = errno.errorcode.get(e.errno, str(e.errno))
                if hit_256k is None:
                    hit_256k = i
                try:
                    os.unlink(rd / "mnt" / f"f_{i}")
                except OSError:
                    pass

            if err_256k:
                try:
                    fd = os.open(rd / "mnt" / f"s_{i}", os.O_CREAT | os.O_RDWR | os.O_TRUNC, 0o644)
                    try:
                        os.write(fd, b"X" * 4096)
                    finally:
                        os.close(fd)
                    os.unlink(rd / "mnt" / f"s_{i}")
                except OSError as e:
                    err_4k = errno.errorcode.get(e.errno, str(e.errno))
                    hit_4k = i
                    try:
                        os.unlink(rd / "mnt" / f"s_{i}")
                    except OSError:
                        pass

            subprocess.run([ROSFS, "sync", str(rd / "mnt")], capture_output=True)
            subprocess.run([ROSFS, "unmount", str(rd / "mnt")], capture_output=True)
            pm.wait(timeout=15)

            if i in (1, 56, 57) or err_4k:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/fs1",
                    data=b'{"do":"status"}',
                    headers={"Authorization": "Bearer tok-a", "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    st = json.loads(resp.read().decode())
                print(
                    f"client #{i:02d}: 256KiB={err_256k or 'OK':6s} 4KiB={err_4k or 'OK':6s} "
                    f"server_bytes={st['bytes']} server_files={st['files']} "
                    f"most_bytes={st['most_bytes']} remembered_clients={len(st['clients'])}"
                )
                if err_4k and tape.exists():
                    ap = subprocess.run([ROSFS, "audit", str(tape)], capture_output=True, text=True)
                    print(f"audit(client #{i}): rc={ap.returncode} {ap.stderr.strip()}")
            shutil.rmtree(rd, ignore_errors=True)
            if hit_4k is not None:
                break

        print(f"REPRODUCED: first 256KiB ENOSPC at client #{hit_256k}, first 4KiB ENOSPC at client #{hit_4k}")
        return 1 if hit_256k is not None else 0
    finally:
        sp.kill()
        sp.wait()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
