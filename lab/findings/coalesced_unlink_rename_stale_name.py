#!/usr/bin/env python3
"""Finding: coalescing an uncut Create with Remove or Rename after remote News causes
`rosfs audit` to fail with `Fault.StaleName` (Rule B7 / notification ordering).

Rule / Design:
  - `RULES.md` B7: "Nothing goes backwards: a late answer never replaces something newer."
  - `docs/DESIGN.md` §7: joining an uncut `Create` with `Remove` (or same-folder `Rename`)
    "leaves alone what others have at a name that was only passed through."
  - `docs/DESIGN.md` §9: "What others change it can't know, so the recording also says when
    the core decided to tell Linux of a change. From then on a name or size is unknown,
    until an answer shows it. An answer that differs from what the auditor knows is a fault:
    Linux wasn't told (B7)."

Expected:
  When Mount B creates a new name `f` (uncut, within the ~200 ms push delay), Mount A creates
  the same name `f` and `fsync`s so `News` arrives at Mount B, and Mount B then calls
  `unlink(f)` or `rename(f, g)`:
  - Coalescing drops Mount B's `Create(f)` so `f` immediately reverts to Mount A's node.
  - Because `FUSE_UNLINK`/`FUSE_RENAME` replies `error 0` (telling Linux `f` was removed/moved),
    the client must invalidate `f` (`Heard.NewName`) AFTER that reply (not before it), so
    Linux and `rosfs audit` know `f` may now refer to another node and `rosfs audit` exits 0.

Actual (100% deterministic):
  Both Case 1 (`unlink`) and Case 2 (`rename`) emit `Heard.NewName 1 <name>` BEFORE
  `Heard.Reply(op 10 UNLINK / op 12 RENAME, error 0)`. Immediately after `unlink`/`rename`
  returns 0, `stat(<name>)` triggers `FUSE_LOOKUP` which returns Mount A's 16 KiB node
  without any intervening `Heard.NewName` after the reply. `rosfs audit` fails with exit 1:

    Fault.StaleName, at record 92:
      Heard.Request op 1 unique 52 node 1, ... "f_1.txt\\0"
      Heard.Reply unique 52 error 0, 144 bytes node 65539 size 4096
      Heard.Request op 10 unique 54 node 1, ... "f_1.txt\\0"
      Heard.NewName 1 f_1.txt
      Heard.NewFile 1
      Heard.NewFile 3
      Heard.NewFile 65539
      Heard.Reply unique 54 error 0, 16 bytes
      Heard.Request op 2 unique 56 node 65539, ...
      Heard.Request op 3 unique 58 node 1, ...
      Heard.Reply unique 58 error 0, 120 bytes
      Heard.Request op 1 unique 60 node 1, ... "f_1.txt\\0"
      Heard.Reply unique 60 error 0, 144 bytes node 3 size 16384

  (Exact same pattern on `op 12` `FUSE_RENAME` with `Heard.NewName 1 x_1.txt` before `Reply`.)

Reproducibility:
  100% deterministic (reproduced on every run; also hit 5 times in 29 chaotic 2/3-machine
  rounds against Cloudflare, including fault-free rounds).

Usage:
  # Against a live server (e.g. Cloudflare disposable lab-<uuid>):
  python3 lab/findings/coalesced_unlink_rename_stale_name.py --url wss://HOST/lab-UUID --token FILE
  # Or against a temporary local rosfs_serve:
  python3 lab/findings/coalesced_unlink_rename_stale_name.py
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROSFS = os.environ.get("ROSFS", "./out/rosfs")
SERVE = os.environ.get("SERVE", "./out/rosfs_serve")


def start_local_server(base: Path) -> tuple[subprocess.Popen, str, Path]:
    (base / "data").mkdir(parents=True)
    toks = base / "tokens"
    tok = base / "token"
    toks.write_text("tok alice fs1 write\n")
    tok.write_text("tok\n")
    os.chmod(toks, 0o600)
    os.chmod(tok, 0o600)
    sout = base / "serve.out"
    serr = base / "serve.err"
    p = subprocess.Popen(
        [SERVE, "--listen", "127.0.0.1:0", "--data", str(base / "data"), "--tokens", str(toks)],
        stdout=open(sout, "w"), stderr=open(serr, "w"),
    )
    port = None
    for _ in range(200):
        txt = sout.read_text() if sout.exists() else ""
        for line in txt.splitlines():
            if line.startswith("listening "):
                port = line.split()[1]
                break
        if port:
            break
        time.sleep(0.05)
    if not port:
        raise RuntimeError(f"rosfs_serve failed: {serr.read_text(errors='replace')}")
    return p, f"ws://127.0.0.1:{port}/fs1", tok


def mount_one(url: str, mnt: Path, state: Path, tok: Path, tape: Path, err_f: Path) -> subprocess.Popen:
    mnt.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["sudo", ROSFS, "mount", url, str(mnt), "--state", str(state), "--token", str(tok), "--record", str(tape)],
        stdout=subprocess.DEVNULL, stderr=open(err_f, "w"),
    )
    for _ in range(300):
        r = subprocess.run(["sudo", ROSFS, "status", str(mnt)], capture_output=True, text=True)
        if r.returncode == 0 and '"current":true' in r.stdout:
            return p
        time.sleep(0.1)
    raise RuntimeError(f"mount failed: {err_f.read_text(errors='replace')[-400:]}")


def unmount_one(mnt: Path, proc: subprocess.Popen | None) -> None:
    subprocess.run(["sudo", ROSFS, "unmount", str(mnt)], capture_output=True, timeout=30)
    if proc is not None:
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            subprocess.run(["sudo", "umount", "-l", str(mnt)], capture_output=True)
            proc.kill()
            proc.wait()


def run_case(url: str, tok: Path, base: Path, kind: str) -> tuple[bool, str]:
    cdir = base / kind
    ma, mb = cdir / "mnt_a", cdir / "mnt_b"
    ta, tb = cdir / "a.tape", cdir / "b.tape"
    pa = pb = None
    try:
        pa = mount_one(url, ma, cdir / "st_a", tok, ta, cdir / "a.err")
        pb = mount_one(url, mb, cdir / "st_b", tok, tb, cdir / "b.err")
        subprocess.run(["sudo", "chmod", "0777", str(ma)], check=True)
        r0 = json.loads(subprocess.check_output(["sudo", ROSFS, "sync", str(ma)], text=True))["rev"]
        subprocess.run(["sudo", ROSFS, "wait", str(mb), str(r0)], check=True, stdout=subprocess.DEVNULL)
        # Warm server/DO connection so subsequent fsyncs complete well inside the 200 ms cut window
        fd = os.open(ma / ".warm", os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
        try:
            os.write(fd, b"w"); os.fsync(fd)
        finally:
            os.close(fd)
        os.listdir(mb)

        reappeared = 0
        for i in range(10):
            src = f"{kind}_{i}.txt"
            dst = f"{kind}_dst_{i}.txt"
            # Mount B creates `src` (4 KiB, uncut within 200 ms push window)
            (mb / src).write_bytes(b"B" * 4096)
            # Mount A creates `src` (16 KiB) + fsync -> server broadcasts News to Mount B
            fd = os.open(ma / src, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
            try:
                os.write(fd, b"A" * 16384)
                os.fsync(fd)
            finally:
                os.close(fd)
            # Brief pause so News reaches Mount B before its ~200 ms cut timer fires
            time.sleep(0.03)
            if kind == "unlink":
                os.unlink(mb / src)
            else:
                os.rename(mb / src, mb / dst)
            if (mb / src).exists() and (mb / src).stat().st_size == 16384:
                reappeared += 1
                if reappeared >= 2:
                    break

        subprocess.run(["sudo", ROSFS, "sync", str(mb)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["sudo", ROSFS, "sync", str(ma)], check=True, stdout=subprocess.DEVNULL)
        unmount_one(ma, pa); pa = None
        unmount_one(mb, pb); pb = None

        aud_a = subprocess.run(["sudo", ROSFS, "audit", str(ta)], capture_output=True, text=True)
        aud_b = subprocess.run(["sudo", ROSFS, "audit", str(tb)], capture_output=True, text=True)
        print(f"[{kind}] reappeared={reappeared} audit_a_rc={aud_a.returncode} audit_b_rc={aud_b.returncode}")
        if aud_b.returncode != 0:
            print(aud_b.stderr.strip())
            return False, aud_b.stderr.strip()
        return True, aud_b.stderr.strip()
    finally:
        if pa is not None:
            unmount_one(ma, pa)
        if pb is not None:
            unmount_one(mb, pb)


def main() -> int:
    ap = argparse.ArgumentParser(description="Reproduce Fault.StaleName on coalesced Create+Unlink/Rename")
    ap.add_argument("--url", help="WebSocket URL (e.g. wss://HOST/lab-UUID); omit for local rosfs_serve")
    ap.add_argument("--token", help="Token file (required with --url)")
    args = ap.parse_args()

    base = Path(tempfile.mkdtemp(prefix="finding-stale-name-"))
    srv = None
    try:
        if args.url:
            if not args.token:
                ap.error("--token is required with --url")
            url, tok = args.url, Path(args.token)
        else:
            srv, url, tok = start_local_server(base)
        ok_u, _ = run_case(url, tok, base, "unlink")
        ok_r, _ = run_case(url, tok, base, "rename")
        return 0 if (ok_u and ok_r) else 1
    finally:
        if srv is not None:
            srv.terminate()
            try:
                srv.wait(timeout=5)
            except subprocess.TimeoutExpired:
                srv.kill()
        subprocess.run(["sudo", "rm", "-rf", str(base)], check=False)


if __name__ == "__main__":
    raise SystemExit(main())
