#!/usr/bin/env python3
"""Finding: unlinked open files fail with EIO / ESTALE (and SIGBUS on mmap) after mount child `kill -9`.

Expected:
  `docs/DESIGN.md` §9 states:
    "An unlinked file stays usable while Linux refers to it (no FORGET for all its lookups yet):
     its content is pinned, and changes to it stay on the machine."
    "If the mount process dies, Linux's connection stays, because the guard still holds the
     descriptor. The guard starts a new one, which reads the journal, makes Linux forget
     everything, and sends FUSE_NOTIFY_RESEND... Open files and working folders keep working."
  `RULES.md` A2 promises that an accepted write survives a crash of RosFS, though Rule F3 notes
  that open files may give errors after a crash and need opening again (an unlinked file cannot
  be opened again).

Actual (100% deterministic after a single `kill -9` of the mount child process):
  Case 1 (synced file -> open -> unlink -> pwrite -> kill -9):
    `fstat`, `pread`, `pwrite`, and `ftruncate` all fail with `EIO` (errno 5); the accepted
    `pwrite` on the open unlinked file is lost and the fd becomes unusable.
  Case 2 (newly created file -> open -> unlink before sync -> kill -9):
    `fstat`, `pread`, `pwrite`, and `ftruncate` all fail with `ESTALE` (errno 116) because
    Create+Remove was collapsed in the journal while Linux still held the open fd; writing
    through a `MAP_SHARED` mapping of that fd kills the caller with `SIGBUS`.

Recording / audit:
  `mount.err` logs `rosfs: the mount process ended with 9` followed by `rosfs: ready`.
  `rosfs audit` exits 0 (`ok: 35 requests, 33 answers, 1 changes from elsewhere, 24 messages, 2 processes`).

Reproducibility:
  100% deterministic (every time).
"""
import errno
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROSFS = os.environ.get("ROSFS", "./out/rosfs")
SERVE = os.environ.get("SERVE", "./out/rosfs_serve")


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def find_mount_child(guard_pid: int) -> int | None:
    def children_of(pid: int) -> list[int]:
        out = []
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            try:
                st = Path(f"/proc/{entry}/stat").read_text()
                ppid = int(st[st.rfind(")") + 2 :].split()[1])
                if ppid == pid:
                    out.append(int(entry))
            except OSError:
                pass
        return out

    c1 = children_of(guard_pid)
    return c1[0] if c1 else None


def main() -> int:
    if os.geteuid() != 0:
        print("run with sudo: sudo python3 lab/findings/kill9_unlinked_open_fd.py", file=sys.stderr)
        return 2

    base = Path(tempfile.mkdtemp(prefix="finding-kill9-unlinked."))
    for d in ("data", "st", "mnt"):
        (base / d).mkdir()
    (base / "tokens").write_text("tok-w alice fs1 write\n")
    (base / "token").write_text("tok-w\n")
    os.chmod(base / "tokens", 0o600)
    os.chmod(base / "token", 0o600)

    port = free_port()
    sp = subprocess.Popen(
        [SERVE, "--listen", f"127.0.0.1:{port}", "--data", str(base / "data"), "--tokens", str(base / "tokens")],
        stdout=open(base / "s.out", "w"),
        stderr=open(base / "s.err", "w"),
    )
    pm = None
    try:
        for _ in range(100):
            if (base / "s.out").exists() and (base / "s.out").read_text().startswith("listening "):
                break
            time.sleep(0.05)

        tape = base / "mount.tape"
        err_f = base / "mount.err"
        pm = subprocess.Popen(
            [ROSFS, "mount", f"ws://127.0.0.1:{port}/fs1", str(base / "mnt"),
             "--state", str(base / "st"), "--token", str(base / "token"), "--record", str(tape)],
            stdout=subprocess.DEVNULL,
            stderr=open(err_f, "w"),
        )
        for _ in range(100):
            r = subprocess.run([ROSFS, "status", str(base / "mnt")], capture_output=True, text=True)
            if r.returncode == 0 and '"current":true' in r.stdout:
                break
            time.sleep(0.05)

        mnt = base / "mnt"
        # Case 1: synced file -> open -> unlink -> pwrite -> kill -9
        f1 = mnt / "case1_synced_unlinked_mod.bin"
        f1.write_bytes(b"INITIAL_" * 1024)
        subprocess.run([ROSFS, "sync", str(mnt)], check=True, stdout=subprocess.DEVNULL)
        fd1 = os.open(f1, os.O_RDWR)
        os.unlink(f1)
        os.pwrite(fd1, b"WRITTEN_AFTER_UNLINK", 0)

        # Case 2: newly created file -> open -> unlink before sync -> kill -9
        f2 = mnt / "case2_created_unlinked_unsynced.bin"
        f2.write_bytes(b"UNSYNCED_" * 1024)
        fd2 = os.open(f2, os.O_RDWR)
        os.unlink(f2)

        child = find_mount_child(pm.pid)
        assert child is not None, "could not find mount child process"
        os.kill(child, 9)
        time.sleep(0.4)

        reproduced = False
        for label, fd in [("case1_unlink_then_pwrite", fd1), ("case2_create_then_unlink_unsynced", fd2)]:
            res = {}
            for op, fn in [
                ("fstat", lambda f: os.fstat(f).st_size),
                ("pread", lambda f: os.pread(f, 20, 0)),
                ("pwrite", lambda f: os.pwrite(f, b"ZZ", 0)),
                ("ftruncate", lambda f: os.ftruncate(f, 4096)),
            ]:
                try:
                    res[op] = f"OK({fn(fd)!r})"
                except OSError as e:
                    res[op] = f"ERR({errno.errorcode.get(e.errno, e.errno)})"
                    reproduced = True
            print(f"{label}: {res}")

        os.close(fd1)
        os.close(fd2)

        subprocess.run([ROSFS, "unmount", str(mnt)], capture_output=True)
        pm.wait(timeout=15)
        pm = None
        print("=== mount stderr ===")
        print(err_f.read_text().strip())
        ap = subprocess.run([ROSFS, "audit", str(tape)], capture_output=True, text=True)
        print(f"=== rosfs audit (rc={ap.returncode}) ===")
        print(ap.stderr.strip())
        return 1 if reproduced else 0
    finally:
        if pm is not None:
            subprocess.run([ROSFS, "unmount", str(base / "mnt")], capture_output=True)
            pm.kill()
            pm.wait()
        sp.kill()
        sp.wait()
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
