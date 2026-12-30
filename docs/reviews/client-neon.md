# Client-side review by Gemini 4 Neon, 30 December 2026

Scope: `pkg/client`, `pkg/disk`, `pkg/fuse`, `pkg/net`, and `app/` at `main` (`9d9968b`).
Reproducers live in `pkg/client/review_tests.blood`, `pkg/disk/review_tests.blood`, and `pkg/fuse/review_tests.blood` on branch `review-client` (`BLOOD_JOBS=2 tools/blood test pkg/client pkg/disk pkg/fuse -k "review "` -> 16 executed, 16 failed on the asserted properties, 0 refused).

---

## Findings (most serious first)

### 1. Full disk crashes the mount and deadlocks draining (`pkg/client` vs `pkg/disk` `.Change` mismatch)
- **Rules broken:** **E4** ("Room to recover is always kept free"), **A8** ("What was accepted on the machine still gets into the cloud"), **A2/F3**.
- **Where:** `pkg/disk/journal.blood:149`, `pkg/client/sending.blood:27,263`, `pkg/client/linux.blood:305,319,536`, `app/mount.blood:270-276`.
- **Shortest sequence:**
  1. Unsent changes leave only 1 spare file (`Store.ready() == false`); `Mount.settle` posts `Event.Room { ok: false }`.
  2. To push and drain the loose changes, `Core.cut` appends `Step.Cut` using **`client.Kind.Change`** (`sending.blood:27`).
  3. `Mount.append` maps `client.Kind.Change` to `disk.Kind.Change` (`app/mount.blood:270`) and calls `Store.append(.Change, ..)`.
  4. `Store.append` rejects **every** `.Change` when `!s.ready()` with `disk.Error.Full` (`pkg/disk/journal.blood:149`), even with empty data.
  5. `Mount.append` catches `disk.Error.Full` and raises `Stop` (`app/mount.blood:276`), killing the mount process. On restart, `open_journal` recovers the same loose changes with `Store.ready() == false`; the next cut crashes again until the guard unmounts/aborts.
  6. Independently, while `!Store.ready()`, `Core.remove` (`linux.blood:305`), `Core.rename` (`linux.blood:319`), `Core.set_orphan` (`linux.blood:536`), and `Core.push_refused` (`Step.Back`, `sending.blood:263`) also emit `Kind.Change` without checking `c.journal.room`, crashing the mount instead of working or returning `ENOSPC`.
- **Why checks missed it:** `pkg/client/sim_tests.blood` records appends in a `Vec` without `disk.Store`; `pkg/disk/model_tests.blood` drains using only `disk.Kind.Done`, never `disk.Kind.Change`.
- **How verified:** Failing tests `client.review 1 (E4, A8)` and `disk.review 1 (E4)` (`"Full" != "ok"`).

### 2. Revocation check is unreachable (30 s hang + `EIO`), and `refused` is lost across restarts
- **Rules broken:** **A7** ("stays on the machine with the reason in the status... Until then, new writes fail"), **G3** (revoked client denies access), **F5**.
- **Where:** `pkg/client/linux.blood:60-64`, `pkg/client/core.blood:247,356-455`, `pkg/client/sending.blood:242-256`, `pkg/client/record.blood:34`.
- **Shortest sequences:**
  - **(a) Unreachable `EACCES`:** Server sends `Refused { push: 0, why: .Revoked, for_good: true }`. `Core.push_refused` calls `c.go_down` (`link.state = .Down`) and sets `link.barred = true`. `Core.revoked()` requires `c.link.barred && c.refused is .Some(.Revoked)`, so whenever `c.revoked()` is true, `link.state` is guaranteed to be `.Down` forever. In `Core.answer` (`linux.blood:62`), `if c.link.state != .Up { fail Stop.Wait { need: .Up } }` runs **before** line 64 (`if c.revoked() { fail Stop.Error { code: EACCES } }`). Line 64 is dead code: every request hangs 30 s until `fail_after`, then returns `EIO` (same 30 s hang + `EIO` for `Copied`/`Protocol`).
  - **(b) Lost across restart:** `c.refused` and `c.link.barred` are not persisted in `Identity` or `Checkpoint`. When a client downgraded to read-only gets `Refused { push: 1, why: .Revoked, for_good: true }` and the mount process crashes and restarts, `Core.recover` resets `refused = .None`. `Hello` succeeds (client still has read access), `status()` reports `refused: null`, and new writes (`Make`) succeed before the retried push fails again.
- **How verified:** Failing tests `client.review 2a (G3, A7)` and `client.review 2b (A7, F5)`.

### 3. `fsync` and `rosfs sync` report false success on `Discard`, hang forever after `Reset`/`Welcome(rev=0)`, miss `MAP_SHARED` errors and `fsync`-queued pages, and mishandle `cut_ahead`
- **Rules broken:** **A4**, **A5**, **B3**, **F5**.
- **Where:** `pkg/client/core.blood:305-315`, `pkg/client/news.blood:81,94`, `pkg/client/sending.blood:291`, `pkg/tree/ahead.blood:40-48`, `app/mount.blood:116`, `app/control.blood:120-133`.
- **Shortest sequences:**
  - **(a) False success on `Discard` (A4, A5):** Write `/a`; issue `fsync(/a)` and `Command.Sync`; before push reaches the server, issue `Command.Discard`. `Core.discard` (`core.blood:313-314`) empties `outbox.all` and calls `finish_syncs` and `wake(.Push, false)`, answering `Outcome.Synced` and `Answer.Ok` even though nothing reached the cloud.
  - **(b) `Sync` hangs forever after `Reset` or `Welcome(rev=0)` (A5):** Write `/b`, call `Command.Sync`; push #1 lands on the server, connection drops before `News`, server advances `floor` and sends `Reset(.TooOld)` (or after restart with `rev == 0`, `Welcome` with `f.push == 1`). `Core.reset` (`news.blood:94`) and `Core.welcome` (`news.blood:81`) call `push_arrived`, emptying `outbox.all`, but never call `finish_syncs`; `Command.Sync` hangs indefinitely with `unsent == 0`.
  - **(c) `settle` misses `fsync`-queued pages and `MAP_SHARED` writeback errors (A5, F5):** `Mount.take` (`app/mount.blood:116`) records `Write(paged)` and `Setattr(size)` in `m.unsettled`, omitting `Fsync` even though Linux `fuse_fsync` sets `fi->writectr = -1` (just like truncate) and stalls dirty mapped pages in `fi->queued_writes` before any `FUSE_WRITE` reaches RosFS. Also, `settle()` (`app/control.blood:123-132`) calls `syncfs(fd)` (which returns 0 immediately before background `fuse_writepage_end` sets `s_wb_err`), then `open_by_handle_at` + `close` (which ignores `i_mapping->wb_err` since `FLUSH -> ENOSYS`). A `MAP_SHARED` writeback that fails with `ENOSPC`/`EIO`/`EROFS` leaves `outbox` empty, so `rosfs sync` exits 0 with `{"rev": ...}`.
  - **(d) `fsync` fails to overtake already-uploading cuts (B3):** `Core.fsync` (`sending.blood:291`) branches on `total(c.missing(waiting)) <= c.limits.all_bytes`. `c.missing` excludes bytes already being uploaded (`coming`). Once a 50 MiB upload has started (via `push_on` or the 16 MiB pre-upload in `core.blood:166`), `missing` is 0, so `fsync(/small)` calls `cut_rest` and waits behind the entire 50 MiB upload.
  - **(e) `tree.ahead` misses ancestor renames of hard-linked files (A4):** `tree.ahead` (`pkg/tree/ahead.blood:41-47`) walks only `node.place.folder` (last-added link, or `0` once that link is removed). With `> all_bytes` pending: create `/d1/f`, `link /g -> /d1/f`, `rename /d1 -> /d2`, edit `f`, `fsync(f)`. `f.place` is `(/, "g")`, so `rename /d1 -> /d2` is omitted; `fsync(f)` returns `Ok` before `/d2/f` exists in the cloud.
- **How verified:** Failing tests `client.review 3a (A4, A5)`, `client.review 3b (A5)`, `client.review 3c (B3)`, `client.review 3d (A4)`, plus code inspection of `app/mount.blood:116` and `app/control.blood:120-133` against Linux 6.12 `fs/fuse/file.c` / `fs/sync.c`.

### 4. `Remove`, `Rename`, and orphan writes bypass `limits.weight` and can permanently brick the journal (> 32 MiB checkpoint)
- **Rules broken:** **A8**, **A2/F3/F7**, **E4**.
- **Where:** `pkg/client/linux.blood:305,319,517`, `pkg/client/core.blood:356-389`, `pkg/disk/journal.blood:99`, `app/mount.blood:288,304,335`.
- **Shortest sequence:**
  1. A folder has 100k–150k files (or a single unlinked file receives 1M small orphan writes, adding 40 bytes/blob in `app/mount.blood:288`). While uploads are slow/stalled, `rm -rf` removes them.
  2. `Core.remove`, `Core.rename`, and `Core.write_orphan` never check `c.outbox.weight < c.limits.weight`, so `outbox.weight` and `Core.checkpoint().head.len()` grow past `FILE_BYTES / 2` (32 MiB).
  3. At `store.left() < RESERVE`, `Mount.checkpoint()` -> `publish` fails `disk.Error.Invalid` (`pkg/disk/journal.blood:99`), crashing the mount.
  4. On restart, `open_journal` replays the same records, builds the same > 32 MiB checkpoint, and fails `disk.Error.Invalid` again -> 3 unfit starts -> guard unmounts -> journal is permanently unrecoverable.
- **How verified:** Failing test `client.review 4 (A8, F7)` (`outbox.weight` reaches `10081 > 4000` under `weight: 2000`) and inspection of `pkg/disk/journal.blood:99`.

### 5. Overlapping `Mount.forget_all()` hole-punches notes still being read, dropping invalidations and spinning forever
- **Rules broken:** **B8**, **B12**, **F2/F4**.
- **Where:** `app/mount.blood:428-460,488`, `pkg/fuse/notes.blood:57-73`.
- **Shortest sequence:**
  1. Notes fill `[16..upto1)` where `(upto1 - 16) % 17 != 0` (e.g. three 20-byte notes -> `upto1 = 76`).
  2. `ForgetAll` #1 finishes enqueueing `[16..76)` -> `m.forget = .None`, `m.forgot = .Some((seq1, 76))`. New live note (`ino = 99`) is written at `[76..97)`.
  3. Before `seq1` finishes delivering, `ForgetAll` #2 runs (e.g. `Reset` after >1 s disconnect): `Mount.forget_all` sets `m.forget = .Some((16, 97))` **without clearing `m.forgot`**.
  4. `seq1` finishes -> `Mount.forget_more` (`app/mount.blood:453-459`) executes `fallocate(FALLOC_FL_PUNCH_HOLE | FALLOC_FL_KEEP_SIZE, 16, 60)`, zeroing `[16..76)` while `m.forget` still starts at `16`.
  5. Next `Mount.forget_more` passes `[16..97)` to `Notices.undo`. Each 17 zero bytes parses as an empty note (`ino=0, dir=0, len=0`), stepping by 17 bytes (`16 -> 33 -> 50 -> 67 -> 84`), landing misaligned inside the live note at `76`: `ino = 99` and `"live"` are **never invalidated** (B8), and only 13 bytes remain (`[84..97) < 17`), so `Notices.undo` returns `0` on every subsequent iteration. `m.forget` stays `Some`, `Mount.serve` spins on a 1 ms timeout forever (`app/mount.blood:488`), `m.passed()` never stamps `m.marks`, and `rosfs wait` hangs forever (B12).
- **How verified:** Failing test `fuse.review 5 (B8, B12)`.

### 6. Guard's `deadly`-request protection is cleared before any resent request runs in `Core`
- **Rules broken:** **F2**, **DESIGN.md §9** ("A new process that is sent the request it finds there refuses it with EIO: two have ended on it").
- **Where:** `app/mount.blood:535-545,611-615`, `pkg/client/linux.blood:62`, `app/tests/faults.py:16`.
- **Shortest sequence:**
  1. Process 1 crashes inside `Core` (or `Mount.act`) on request `U`.
  2. Guard starts Process 2 (`again = true`). `attend` sends `FUSE_NOTIFY_RESEND` immediately while `Core.link.state == .Down` (`app/mount.blood:611-615`).
  3. Linux resends `U | RESENT`. `Mount.listen` writes `U | RESENT` via `m.hand(unique)` (`app/mount.blood:541`), calls `m.take(got)`.
  4. `Core.answer` sees `link.state != .Up` and parks `U | RESENT` in `c.line`; `m.take` returns normally.
  5. `Mount.listen` line 543 immediately executes `m.hand(0)?`, wiping the `deadly` slot before `U` ever ran.
  6. `Welcome` arrives -> `Mount.brought` wakes `U | RESENT` -> Process 2 crashes with `m.held[8..16] == 0`. Process 3 reads `deadly == 0` and crashes again in an infinite loop (if a 1 s heartbeat fired before `Welcome`, `guard.blood:76` counts it as `.Crash`, never `.Unfit`, restarting forever).
- **Why the check passed:** `app/tests/faults.py:16` plants `std.os.exit(3)` at the top of `Mount.take` *before* `Core` runs, so the crash fires synchronously before `m.hand(0)`. Any crash inside `Core` or any parked request completely bypasses the protection.
- **How verified:** Code trace of `app/mount.blood:535-545,611-615` and `app/tests/faults.py:12-18`.

### 7. `Core.catch_page` reverts a file on a failed write, pins the wrong server version under A6, and fails `EIO` on long files
- **Rules broken:** **A6**, **C2**, **A2/A8**.
- **Where:** `pkg/client/linux.blood:444,488-505`, `pkg/client/loading.blood:271-283`, `pkg/client/news.blood:195-204`.
- **Shortest sequences:**
  - **(a) Failed write corrupts file:** Remote client replaces `/f` (`"old content"` -> `"new content"`); `News` saves `"old content"` in `linux.stale[f]`. Linux flushes a paged write that fails `EFBIG` (or `ENOSPC` / `Wait(.Room)`). `Core.write` calls `c.catch_page` at line 444 *before* checking limits: `catch_page` commits and journals a `Write` reverting `/f` to `"old content"` and deletes `stale[f]`, then `Core.write` returns `EFBIG` — permanently overwriting `"new content"` with `"old content"`.
  - **(b) Wrong version pinned (A6):** Same setup on a file `> limits.whole` (4 MiB) with uncached pieces: `catch_page` calls `c.hold(ino, old_extents)` (`linux.blood:501`), but `Core.hold` (`loading.blood:275`) reads `c.node(ino).version` — which is the **new** server version `V2`, not `old_extents`'s `V1` — sending `Request.Keep(ino, V2)` and leaving `V1`'s packs unpinned on the server.
  - **(c) Long files (`> 8` extents):** If `/f` had `Body.Unknown` when `News` arrived, `keep_stale` stores `Body.Unknown`, and `catch_page` (`linux.blood:493`) fails with `EIO` instead of loading `V1`'s extents.
- **How verified:** Failing tests `client.review 7a (A2, C2)` (`"old content" != "new content"`) and `client.review 7b (A6)`.

### 8. `Event.Lost` on a post-restart re-gathered open push is silently dropped, permanently wedging the outbox
- **Rules broken:** **B4**, **A7**, **F5**.
- **Where:** `pkg/client/sending.blood:160-165,224-237`, `pkg/client/news.blood:247`.
- **Shortest sequence:**
  1. Client cuts a carried open push (written via `.Cut`) and crashes.
  2. After recovery (`open.job == 0, open.push.carried == []`), `Core.send_push` allocates `job = J` without inserting `J` into `c.stock.jobs`, sets `open.job = J`, and emits `Action.Gather { job: J, carried: true }`.
  3. `Gather` fails -> `Event.Lost { job: J }`. `Core.lost` (`sending.blood:161`) checks `if !c.stock.jobs.has(job) { return }` and silently ignores it.
  4. `open.job` remains `J != 0`, `open.push.carried` stays empty, `refused` stays `.None`: the outbox never retries `Gather`, never pushes, and never reports a refusal in status. (Also, if `Reset` confirms that push, `Core.push_arrived` (`news.blood:247`) checks `c.stock.jobs.has(open.job)` and leaks `Mount.gathered[J]`.)
- **How verified:** Failing test `client.review 8 (B4, A7, F5)`.

### 9. `O_APPEND` writes after remote growth corrupt Linux's page cache and hide newly written bytes on the same mount
- **Rules broken:** **B6** ("A program always sees what was written before on the same mount"), **D3**.
- **Where:** `pkg/client/linux.blood:450,482`, `app/words.blood:43`.
- **Shortest sequence:** `/f` is 4096 bytes cached in Linux; remote client appends 4096 bytes (`News` queues async `INVAL_INODE`, which on Linux 6.12 does not update `i_size`). Local program writes 4096 bytes on an `O_APPEND` fd: `fuse_cache_write_iter` (without `writeback_cache`) uses stale `i_size = 4096`, puts the new bytes in page 1 (`[4096..8192)`), and sends `FUSE_WRITE(offset=4096, open_flags=O_APPEND)`. `Core.write` redirects to `to = 8192`, queues *async* `INVAL_INODE`, and returns `Written(4096)`. Linux marks page 1 `PageUptodate` with the new bytes and sets `i_size = 8192` before the async notifier runs; immediate `pread`/`fstat` returns the wrong bytes at 4096, EOF at 8192, and size 8192. (Also, `pwritev2(..., RWF_NOAPPEND)` on an `O_APPEND` fd still has `O_APPEND` in `open_flags` and gets redirected to EOF. Note: flagged in `design-neon.md` #6 and still unfixed in code.)
- **How verified:** Code trace against Linux 6.12 `fs/fuse/file.c` (`fuse_cache_write_iter`, `fuse_write_update_attr`) and `fs/fuse/inode.c` (`fuse_reverse_inval_inode`).

### 10. Cold reads fail with `EIO` when the local cache is full OR when the client's wall clock is ≥ 14 min ahead of the server
- **Rules broken:** **E1**, **D7**, **E4**.
- **Where:** `app/mount.blood:374-383`, `pkg/disk/cache.blood:8`, `pkg/client/loading.blood:231`.
- **Shortest sequences:**
  - **(a) Full cache / minimum `--space`:** `Mount.brought(.Fetched)` (`app/mount.blood:374`) requires `m.keep(pack, at, b, false)` to succeed before posting `Loaded { ok: true }`. When `!Store.ready()` (unsent changes fill disk) or `--space` is at `recover`'s minimum (`3 * 64 MiB` = 1 journal + 2 spares), `Store.keep` fails `disk.Error.Full`. Valid downloaded bytes are discarded, `Loaded { ok: false }` fires, and `Core` re-downloads in a backoff loop until the 60 s timeout returns `EIO`.
  - **(b) Wall-clock skew:** Server sets `Link.until = (server_now + 900_000) / 1000` (`pkg/server/server.blood:354`). `Core.load_more` (`loading.blood:231`) compares `l.until` against the **client's** `CLOCK_REALTIME` (`now.wall.s + 60`). If client wall clock is ≥ 840 s ahead of the server, every newly fetched link immediately looks expired -> tight `Request.Links` storm, zero `Action.Load`s issued, every cold read fails `EIO`.
- **How verified:** Failing tests `disk.review 10a (E1, E4)` (`"Full" != "ok"`) and `client.review 10b (E1, D7)`.

### 11. Extent compaction is unimplemented — files fail permanently with `EFBIG` after 20,000 small pushed writes
- **Rules / contract broken:** **DESIGN.md §7** ("When a stretch of a file ... has over 16 extents, or its end has 16 small ones, the client uploads that stretch again as one piece"), **D3**, **A8**.
- **Where:** `pkg/client/linux.blood:467,474`, `pkg/client/content.blood:88-96`.
- **Shortest sequence:** Append 10 bytes and push (1 `Stored` extent per push) 20,000 times -> file is 200 KB. `packed_len` only coalesces `.Local` extents, never `.Stored` extents; the 20,001st 1-byte write fails permanently with `EFBIG` (and any file grown past 20,000 extents via server C6 merge becomes unwritable without truncating to 0). In addition, line 467 (`seq != 0`) uses `>=` instead of `>`, rejecting a merged write at 20,000 extents even if it coalesces into the trailing `.Local` extent or overwrites existing extents.
- **How verified:** Failing test `client.review 11 (DESIGN §7, D3)` (`"Answer.Error { code: 27 }" != "Answer.Written { len: 1 }"`).

### 12. Long-run memory growth, hash-collision DoS, and thread/burst hazards in `pkg/client`, `app/`, and `pkg/net`
- **Unbounded memory & algorithmic DoS:**
  - `pkg/client/picture.blood:45-60`, `linux.blood:613`: `Picture.rows`, `folders`, `aliases`, and `never` are never evicted on `FORGET` for live files (`fade` only removes `nlink == 0`); traversing a 10M-file tree retains all metadata in RAM forever, and `Core.tell` / `tell_other_numbers` allocate and linearly scan `aliases.keys()` on every notice/dir op (`news.blood:316`).
  - `pkg/client/stock.blood:10,24-25`, `core.blood:388`: expired presigned URLs in `Stock.links` are never pruned (only on download failure); dead packs in `Stock.spoiled` and `Stock.placed[>= SPOILED]` are never removed (`core.blood:388` only cleans `key < SPOILED`).
  - `app/mount.blood:48,50`: `Mount.unsettled` grows forever until `rosfs sync` runs (never pruned on `FORGET`); killed `rosfs wait` callers leak open Unix socket FDs in `Mount.callers` and entries in `Core.waits`.
  - `pkg/client/names.blood:22,41-49`: `wyhash(name, 0)` uses fixed seed 0 and permanent `spilled = true`; 257 colliding names in one folder permanently degrade every miss/insert/delete to `O(N log N)` (`O(N^2 log N)` for 100k names), wedging the single-threaded loop past the 20 s watchdog.
- **Thread races, bursts, and swallowed errors:**
  - **Stale dial poisons next connection (`app/connection.blood:57,27`):** `listen` pushes `sender` into `l.senders` without checking `o.phone.wants(number)`. A timed-out dial completing late leaves a closed `sender` at `l.senders[0]`; `Phone.send` always sends to `l.senders[0]`, immediately tearing down the next healthy connection.
  - **Waking > 16 MiB of parked writes in one step crashes on `NeedCheckpoint` (`app/mount.blood:79-85,276`):** `Mount.settle` checks `store.left() < RESERVE (16 MiB)` only *after* `Mount.step` runs all actions. Waking > 16 MiB of concurrent 1 MiB writes on `Core.up` overflows `RESERVE` and hits `disk.Error.NeedCheckpoint` -> `Stop`.
  - **Unbounded read retry resets F2 60 s deadline (`app/mount.blood:179,356`, `app/work.blood:55-78`):** A non-checksum `IoError` on a cached read or corrupt journal blob doesn't evict the entry; `Mount.again` re-injects `Event.Linux`, resetting `due = now.ms + 60_000` on every retry forever (violates **F2**).
  - **Notifier `unshare(CLONE_FILES)` race & 20 ms unmount wait (`app/notifier.blood:46`, `app/mount.blood:558`, `app/guard.blood:71`):** `prepare` spawns notifier threads and immediately opens the journal and control socket without waiting for `unshare(0x400)` to complete, so notifier threads can copy and hold those FDs; `watch()` waits only 20 ms (`4 * 5 ms`) in `waitpid(WNOHANG)` after `ENDED`, treating a slower clean unmount as `.Crash` and spawning 3 unfit children against `ENODEV`.
  - **`WsConn` bypasses `max_queued_bytes` (`pkg/net/ws.blood:24-32,136-148`):** `drain_outgoing_into_tx` zeroes `q.queued_bytes` when copying frames into `conn.tx_buf` even when `try_flush_tx` hits `.WantWrite`, letting `conn.tx_buf` grow without bound on a stalled TCP peer.
  - **Swallowed bucket errors & duplicate uploads:** `app/work.blood:139-143` turns all `net.Error`s and non-200/206 HTTP statuses into `0` with zero logging; `pkg/client/sending.blood:47-55` (`Core.missing`) does not deduplicate shared blobs across multiple changes in one cut (`Write + Attr + Write` uploads the same blob repeatedly).
- **More complicated than needed:** Keeping `FUSE_NOTIFY_RESEND` + `linux.served` (1,000 remembered requests) + `Core.answer_again` + `m.held` `deadly` tracking spans `app/`, `pkg/fuse/`, and `pkg/client/` yet still breaks on parked crashes (Finding 6), drops pre-crash `refs` (risking premature `orphan` deletion in `Core.forget`, `linux.blood:613`), and returns `ESTALE` on replaced creates — whereas F3 explicitly permits open files to error across a crash and remounting/aborting cleanly would remove all of it.

---

## What we checked and found right

The core architecture — a pure, lock-free `caps: []` client state machine (`pkg/client`) driven by one event loop owning the journal (`app/mount.blood`), with blocking I/O and FUSE invalidations offloaded to worker pools (`app/work.blood`, `app/notifier.blood`) — is clean, readable, and avoids lock-inversion deadlocks. `pkg/disk` gets the hard crash-recovery details right: chained CRC32 records (`pkg/disk/format.blood`) cleanly separate torn tails from valid prefixes (A3), `publish` syncs the checkpoint file before atomic rename and `sync_dir` before releasing older needed files (A2, A6), `Files.start` never falls back to older journals and refuses unknown versions/kinds untouched (F7), and `Store.keep` / `read_piece` verify SHA-256 hashes before trusting cached bytes across restarts (E2). `pkg/fuse` accurately matches Linux 6.12 UAPI layouts and `FLAGS`/`FLAGS2` (verified against `spec/memfs/tests/uapi.c`), `fuse.Notices` strictly serializes invalidations per inode/folder while allowing unrelated ones to pass (F1), `fuse.accept` and `fuse.Audit` catch malformed replies without trapping, and `pkg/net`'s sans-I/O HTTP/1.1 and RFC 6455 parsers (`http_proto.blood`, `ws_proto.blood`) enforce framing, UTF-8, and header/chunk/frame bounds cleanly alongside proper OpenSSL 3 TLS hostname/IP verification (`ssl.blood`).
