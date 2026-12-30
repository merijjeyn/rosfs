# `/opt/pjdfstest` Reference and Known Failures

Run with `lab/compare pjdfstest DIR` (invokes `sudo prove -r /opt/pjdfstest/tests` on Debian 12, Linux 6.12.117).

## Observed baselines

| Filesystem | Files | Tests run | Failures | Wall time | Notes |
| --- | ---: | ---: | ---: | ---: | --- |
| **ext4** (reference) | 238 | 8,827 | 0 | 176.7 s | Reference; all 8,827 tests pass |
| **JuiceFS 1.4.2** (defaults, local Redis + Tigris) | 238 | 8,798 | 0 | 173.1 s | 0 failures (`chown/00.t` had `TODO passed`); 29 fewer tests than ext4 because `misc.sh` only enables `rename_ctime` for `EXT4`/`UFS`/`ZFS` (`df -PT` reports `FUSE.JUICEFS`) |
| **RosFS 0.1** (local `rosfs_serve`, commit `dd23edb`) | 238 | 8,792 | 38 files (all documented below) | 173.6 s | Verified 0 undocumented failures: all 38 failing files are solely `block`/`char` device tests (32 files, plus `mknod` cascades), directory `st_nlink=1` (`rename/24.t`), or `atime` (`utimensat/00,02,04,05,08.t`). Recording audit failed on 256-byte `FUSE_LOOKUP` names (see `lab/findings/audit_nametoolong.sh`). |

## Expected failures on RosFS 0.1

Per `docs/DESIGN.md` §§3, 9, 12 and `RULES.md` §D3 ("What is on that list works as in a normal Linux folder. Anything else fails with a clear error"), the following `/opt/pjdfstest` suites are expected to fail on RosFS 0.1. Any failure **outside** these categories is a real bug.

| Suite / Tests | Why expected on RosFS 0.1 | Contract reference |
| --- | --- | --- |
| **`mknod/*`** (block and char device cases in `00.t`–`11.t`) and **`block`/`char` loops** in `chmod/*`, `chown/*`, `link/*`, `open/*`, `rename/*`, `unlink/*`, `utimensat/*` | RosFS 0.1 does not support block or character device files (`mknod` for `S_IFBLK`/`S_IFCHR` returns `EPERM`/`ENOTSUP`). Regular files, directories, symlinks, FIFOs (`mkfifo/*`), and Unix sockets are supported. Also mounted with `nodev`. | `docs/DESIGN.md` §9 (`nodev`), §12 ("No ... device files (pipes and sockets work)") |
| **Directory `st_nlink` checks** in `mkdir/00.t`, `rename/00.t`–`10.t`, `rmdir/00.t` | POSIX/ext4 counts each subdirectory in its parent's `st_nlink` (`2 + subdirs`). RosFS sets directory `nlink = 1` (like btrfs) so moves and directory creations do not require updating parent link counts. Regular file `st_nlink` for hard links MUST pass. | `docs/DESIGN.md` §3 ("Folders have `nlink` 1, as on btrfs.") |
| **Access time (`atime`) checks** in `mkdir/00.t`, `mknod/00.t`, `mkfifo/00.t`, `open/00.t`, `symlink/00.t`, `utimensat/00.t`–`09.t` | RosFS 0.1 does not store or update access times (`atime`); only `mtime` and `ctime` are stored down to the nanosecond. Tests checking `st_atime` updates or setting `atime` via `utimensat` fail as expected; `mtime` nanosecond tests MUST pass. | `docs/DESIGN.md` §3 (schema stores `mtime_s/n`, `ctime_s/n`), §12 ("No ... access times") |
| **`setuid`/`setgid` execution & `nosuid` edge cases** (if any test inspects effective suid behavior; mode bits stored on `chmod`/`chown` still work unless cleared on write via `HANDLE_KILLPRIV_V2`) | Mounted with `nosuid,nodev,default_permissions,allow_other` and `FUSE_HANDLE_KILLPRIV_V2`. Clearing suid/sgid bits on `write`/`truncate`/`chown` per POSIX MUST still pass (`chmod/12.t`, `chown/00.t`, `truncate/*`). | `docs/DESIGN.md` §9, `RULES.md` §G5 |
| **Tests skipped automatically by `misc.sh` on Linux / FUSE** | `chflags/*` (FreeBSD only), `posix_fallocate/*` (FreeBSD only in pjdfstest `misc.sh`), `stat_st_birthtime` (Darwin/FreeBSD), `rename_ctime` (only enabled for `EXT4`/`UFS`/`ZFS` in `misc.sh`). Note: RosFS 0.1 also explicitly does not support extended attributes, ACLs, or hole punching (`FALLOC_FL_PUNCH_HOLE`), none of which fail pjdfstest because pjdfstest does not test xattrs/ACLs/punch-hole. | `docs/DESIGN.md` §9, §12 |
