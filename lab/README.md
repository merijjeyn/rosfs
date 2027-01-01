# RosFS Lab

Independent verification and benchmark suite for RosFS on real Linux machines (Cubicle Debian 12, Linux 6.12, x86-64). Every tool takes any directory path and knows nothing about RosFS internals, so the same code judges ext4, JuiceFS, and RosFS alike.

- **Boot a box anew before you measure or test on it, if it was paused.** One that wakes with its saved memory can have a broken scheduler: three of seven boxes had it on 1 January 2027. Linux then counts no processor time, and no longer switches between programs on one processor. `run.sh` hung in `raced` because of that, as a killed process never got its turn to end. This should print about 1.0, and printed 0.0 there:

  ```sh
  python3 -c 'import time; t=time.monotonic()
  while time.monotonic()-t<1: pass
  print(int(open("/proc/self/schedstat").read().split()[0])/1e9)'
  ```

  Cure: `cubicle boxes pause BOX --no-memory`, then `cubicle boxes start BOX`. Files stay, `/tmp` is emptied. `lab/box pause` saves the memory.
- **Every box is a fresh copy of one template.** `lab/provision.sh` builds that from nothing, so a result never depends on what an earlier run left behind. Changed the script? `lab/box template` builds a new one; new boxes use it.
- `lab/box sync` copies your worktree, `lab/box sh` runs commands there. Build there: `tools/blood build ...`.
- The template has: clang 16, OpenSSL, SQLite, Node 24, pnpm, fio, strace, JuiceFS, Redis, pjdfstest (`/opt/pjdfstest`), qemu (nested KVM works), and the Linux 6.12 source as `~/material/linux-6.12.tar`.
- The box kernel lacks dm-flakey and netem. A newer kernel in qemu has both.
- Benchmarks: one job per box, compare versions on the same box in turns; two runs of the same thing differ by 4 to 16 %.
- `lab/disk` measures `pkg/disk` (`tools/blood build diskbench.main --release`; with `cache` or `paced` only that part). `lab/disk/failed-sync.sh` checks it on a disk whose writes really fail: a loop device on a tmpfs that is full. Such a write must begin in a page the tmpfs has no room for yet; otherwise the loop device drops the rest of it without an error.

All tools use Python 3 (standard library only) and bash. Benchmarks need a box to themselves; compare candidates in turns, at least 5 repeats.

## Tools

### `lab/compare` — differential correctness judge and `/opt/pjdfstest`

Runs identical operations on a test folder and a normal reference folder (ext4), comparing every return value, error (`errno`), program output, and the final tree (raw-byte names, kinds, modes, sizes, file `st_nlink`, hardlink equivalence classes, symlink targets, contents, and nanosecond `st_mtime_ns`, never inode numbers).

- `lab/compare suite TEST REF [--seed N] [--steps N] [--procs N]` — runs all Design §9 and `RULES.md` §D scenarios (D1 atomic rename race, D2 open files renamed/replaced/unlinked, D5 non-UTF-8 names/targets and nanosecond timestamps, D6 `flock`/`fcntl`/OFD locks, shared `mmap`+`msync`, `O_EXCL` race, D8 `getdents64` with 128 B buffer while names churn, `renameat2` `RENAME_NOREPLACE`/`RENAME_EXCHANGE`, concurrent `O_APPEND` and sparse holes, SQLite in `DELETE` and `WAL` mode, `git` workflow) plus the multi-process lockstep fuzzer.
- `lab/compare fuzz TEST REF [--seed N] [--steps N] [--procs N] [--save-repro FILE]` — deterministic seeded multi-process fuzzer; any mismatch is automatically delta-debugged to a minimal reproducer (`lab/compare replay REPRO.json TEST REF`).
- `lab/compare pjdfstest DIR [--out JSON]` — runs `/opt/pjdfstest` (`sudo prove -r`). See [pjdfstest_known.md](pjdfstest_known.md) for ext4/JuiceFS baselines and every expected RosFS 0.1 failure.

### `lab/bucket` — real mounts on any S3-compatible bucket

`rosfs serve` with contents in the bucket that the environment names, and two mounts. Mount, server and, if you say how to restart it, the bucket are killed 24 times during uploads. Then files are deleted and time passes. It reads every object past RosFS and compares it with the SHA-256 in its key. For a new service or version, after the point test in [SELFHOST.md](../docs/SELFHOST.md#which-bucket). How to run it is at the top of the file.

### `lab/work` — real-world workloads

Every workload separates **preparation**, **timed run**, and **content verification** (checking file contents/hashes/outputs, never just exit codes), and emits one JSONL record with wall time, workload CPU, mount daemon CPU, network requests, and network bytes.

- `lab/work prep-material` — creates deterministic offline materials in `~/material/` (`git-bare.git`, `c-proj`, `linux-50k.tar`, `npm-cache`, `pnpm-store`, `pip-wheels`) so timed runs have zero internet jitter.
- **Agent's day**: `agent_day` — replays all 12 recorded turns (245 file/shell steps) from the recording named by `ROSFS_TRACE` (`~/material/agent_trace.json.gz` if unset) (not in this repository: it holds the files of another product). Without it the workload is skipped.
- **Developer's day**: `dev_git_clone`, `dev_git_ops` (`status`, `commit`, `rebase`, `checkout` old rev), `dev_pnpm` (offline store + esbuild), `dev_python` (`venv` + local wheels), `dev_linux_unpack_50k`, `dev_linux_unpack_all`, `dev_rg`, `dev_rm_rf`, `dev_c_build_clean`, `dev_c_build_inc`, `dev_watch` (`inotify` dev server noticing 20 local edits).
- **Another writer** (`--writer-cmd` / `--other-dir`, e.g. a second mount): `other_new`, `other_replace`, `other_open_edit`, `other_1gb`, `other_list_10k`.
- **Two machines** (`--peer-cmd` on a second box, e.g. via `lab/work peer-server` + `peer-call` over `lab/trouble proxy`): `two_append`, `two_save`, `two_mkdir`, `two_rename_edit`.
- **Size**: `size_million` (stepped with `--time-limit`), `size_100k_dir`, `size_20gb` (20 GiB sparse file with random verified 64 KiB read/write + hole checks).
- **Time**: `soak` (`--hours` / `--seconds`) — mixed random operations against an independent local SQLite ledger, with full byte-for-byte comparison at the end.

### `lab/trouble` and `lab/guest` — fault injection

- `lab/trouble kill (--pid PID | --match PAT) [--after S] [--repeat N --every S]` — `SIGKILL`.
- `lab/trouble full-disk create|fill|free|destroy ...` — loop-mounted ext4 image in a file to induce real `ENOSPC` in a state/journal folder and verify recovery.
- `lab/trouble pause BOX SECONDS` — runs `cubicle boxes pause` / `start` from the Mac and reports wall, realtime, `CLOCK_BOOTTIME`, and `CLOCK_MONOTONIC` deltas.
- `lab/trouble proxy` / `proxy-ctl` / `ws-server` — asyncio TCP (and TCP-over-WebSocket) proxy with live controllable delay, jitter, bandwidth cap, blackhole/loss, and mid-stream TCP RST cuts, plus exact byte counters.
- `lab/trouble net-cut --host IP [--port P] [--dir in|out|both]` / `net-heal` — `iptables` rules in a dedicated `ROSFS_TROUBLE` chain.
- `lab/guest init|up|sh|put|get|powercut|boot|rm` — nested-KVM Debian 13 cloud guest (`6.12.122+deb13-cloud-amd64`, includes `dm-flakey` and `sch_netem`) for hard power cuts (`kill -9` on QEMU, then reboot and verify via `lab/trouble powercut NAME`).

### `lab/report`, `lab/jfs`, and `lab/bench` — measurements and JuiceFS baseline

- `lab/report RESULTS.jsonl [...]` — aggregates JSONL records into one Markdown table with median and `[min–max]` range, ratio vs ext4, CPU, network requests, network bytes, and pass/fail checks.
- `lab/jfs` — manages JuiceFS 1.4.2 (`s3://rosfs-lab.t3.storage.dev/juicefs-test/`), Prometheus + Redis metrics sampling, cold remounts, and safe prefix-scoped bucket cleanup.
- `lab/rosfs` — the same for RosFS: its own server, mounts, cold remounts, and what they cost, counted by Linux (systemd units with IP accounting), not by RosFS.
- `lab/bench` — runs workloads in interleaved turns across candidates (rotating candidate order each round).

## Cold vs warm methodology

- **ext4**:
  - *Cold*: `sync && echo 3 | sudo tee /proc/sys/vm/drop_caches` between preparation and the timed run.
  - *Warm*: kernel caches kept warm (with one untimed warmup pass for read-only workloads).
- **JuiceFS 1.4.2**:
  - *Cold*: `lab/jfs cold-remount` between preparation and the timed run — unmounts the volume, deletes and recreates `--cache-dir`, runs `sync && echo 3 > /proc/sys/vm/drop_caches`, and remounts fresh.
  - *Warm*: mount process, kernel VFS caches, and `--cache-dir` remain populated.
- **RosFS**:
  - *Cold*: `lab/rosfs cold-remount` — `rosfs sync`, unmount, delete the whole state folder (journal, the picture of the tree, cache), `drop_caches`, mount. The mount starts as on a machine that never saw this filesystem.
  - *Warm*: mount process, kernel caches, and state folder stay.
  - A write returns before it is in the cloud, so every record also has `settled_s`: how long after the timed run, the check included, until `rosfs sync` had returned. `lab/report` shows it as `+…`. Processor time and bytes count until then. Bytes are whole IP packets, with TLS and headers; JuiceFS counts its contents only. Requests can't be counted from outside.

## JuiceFS 1.4.2 candidate settings

All JuiceFS mounts store object data in Tigris Frankfurt (`s3://rosfs-lab.t3.storage.dev/juicefs-test/`) from Cubicle boxes in Strasbourg (~13 ms TCP / ~21 ms TTFB to Tigris). Because Cubicle blocks direct L2 traffic between boxes, remote Redis runs on a second Cubicle box reached over an authenticated Cubicle preview WebSocket tunnel (~20 ms steady-state RTT).

| Candidate | Redis location | Mount flags | Why |
| --- | --- | --- | --- |
| `jfs-local-default` | Same box (`127.0.0.1`) | Defaults (`--backup-meta 0 --no-usage-report`) | Best-case metadata baseline (sub-0.1 ms Redis RTT, real Frankfurt object store) |
| `jfs-local-writeback` | Same box (`127.0.0.1`) | `--writeback` | Uploads after `close` returns, like RosFS |
| `jfs-remote-default` | Second box (~20 ms RTT) | Defaults (`--backup-meta 0 --no-usage-report`) | Fair comparison with both metadata and object store over a network |
| `jfs-remote-writeback` | Second box (~20 ms RTT) | `--writeback` | Defers object-store PUTs via local staging directory (`rawstaging`) to eliminate synchronous S3 upload latency on small writes |
| `jfs-remote-tuned` | Second box (~20 ms RTT) | `--writeback --open-cache 60 --attr-cache 60 --entry-cache 60 --dir-entry-cache 60 --negative-entry-cache 10 --readdir-cache --cache-size 10240 --buffer-size 512 --prefetch 3 --max-fuse-io 1M` | **Our own choice**, see below: client-side open/slice caching (60 s), extended kernel attr/entry/dir-entry TTLs (60 s), negative `ENOENT` caching (10 s) for compilers and module resolvers, kernel `readdir` caching, 10 GiB local cache, 512 MiB buffer, parallel prefetch (3), and 1 MiB FUSE I/O |

**The tuned profile is our own.** Until 1 January 2027 this page called it the recommendation of JuiceFS's documentation. That was wrong. Its options are in the documentation, which says about two of them:

- `--writeback`: what isn't uploaded yet is lost with the disk of the machine. It is [recommended only for a while](https://juicefs.com/docs/community/guide/cache/#client-write-cache), to write many small files.
- `--open-cache`: off by default, because other machines' changes then show only when its time is up. It is [recommended](https://juicefs.com/docs/community/guide/cache/#client-memory-metadata-cache) where files are mostly or only read.

With this profile, and with no other, a file that the other machine had replaced (`other_replace`) or changed (`other_open_edit`) still had its old contents after 30 s, when the checks stop waiting. In `two_save` one machine didn't find the file that both had just saved. All three failed in 5 of 5 runs. The reason is probably our 60 s, for names and for open files. That is a guess: we haven't tried shorter times.

**Other settings that were ours:**

- Volumes were made with `--trash-days 0`. JuiceFS's default is one day.
- Redis on the same box ran with `--save "" --appendonly no`, so it kept nothing on disk. JuiceFS's documentation [recommends](https://juicefs.com/docs/community/redis_best_practices/) both, RDB and AOF. How the distant Redis was set we didn't write down.
- Redis [client-side caching](https://juicefs.com/docs/community/reference/redis-csc/), new in JuiceFS 1.4, was never on.

## RosFS candidates

Results so far, and what in them isn't equal: [rosfs.md](rosfs.md). No settings: both use what `rosfs mount` does by itself. Contents lie in the same Tigris bucket (`rosfs-bench/` for the local server).

| Candidate | Server | To compare with |
| --- | --- | --- |
| `rosfs-local` | `rosfs_serve` on the same box, plain WebSocket | `jfs-local-default`, `jfs-local-writeback` |
| `rosfs-remote` | the lab's Worker on Cloudflare (`worker/deploy`), one Durable Object | `jfs-remote-*` |

```sh
tools/blood build --release rosfs.main -o out/rosfs; tools/blood build --release rosfs_serve.main -o out/rosfs_serve
lab/bench --out rosfs.jsonl --candidates ext4,rosfs-local,rosfs-remote --rosfs-url wss://HOST --rosfs-token FILE ...
```
