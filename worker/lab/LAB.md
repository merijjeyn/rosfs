# Running the Worker checks

From the root of this worktree: `worker/build`, `npm --prefix worker ci --ignore-scripts`, `worker/test`. Use Node 22+; the test runs its own workerd via Wrangler 4.177.0, with temporary state, random secrets and a simulated bucket. Older workerd lacks `WebSocket.bufferedAmount`. If the Mac lacks a matching wasm linker, run `lab/box sync NAME`, `lab/box sh NAME worker/build`, `lab/box get NAME /home/cubicle/rosfs/worker/cloud.wasm worker/cloud.wasm` instead of the local build.

Only in the lab account: `worker/deploy` (Wrangler 4 on PATH, the account's ID in `~/.config/rosfs/cloud.account`), wait for propagation, `worker/test cloud`. The deploy script keeps the Worker name, tokens and URL in `~/.config/rosfs/cloud.*` and uses the Tigris bucket in `~/.config/rosfs/lab.env`. The tests use disposable `lab-<uuid>` names. At the end of each test they mark all its packs dead, run the server's alarm to delete them and check for leftover rows before deleting the database. `worker/deploy delete` removes the **whole** example, not one filesystem.

Before a release, run `worker/test cloud expiry` in addition to `worker/test cloud`. It revokes a reader, waits just over 15 minutes for its real Tigris link to expire and checks the same pack with a fresh link (G3). This wait is not part of the default suite.

To repeat a subset, e.g. `worker/test local sockets pressure` or `worker/test cloud restore bucket`:

- `version`: a client from before `Was.gone` and one from the future both get a permanent protocol refusal before close. The current client sends a removal and a replacement in the same push. On **every wire format change**, raise `PROTOCOL` in `pkg/wire/wire.blood` and `worker/lab/wire-tests.js` together. Keep the refusal readable by old clients. Check stored log, node, extent and open journal push compatibility before deploying.
- `sockets`, `pressure`, `replay`, `hibernate`, `restore`: order during PUTs, interleaved calls, rollback and instance replacement, permission and session fences, backpressure, exact SQL values, reconnects, hibernation, alarms, backup restoration. On Cloudflare, `restore` rewinds to the same bookmark twice. The second rewind is unannounced: a client that joined between recoveries must be able to send its pending file with the same inode and bytes. Local tests exercise `restored()` and the resulting Reset without rewinding storage.
  `restore` prints the head, epoch and Cloudflare versions for each Hello, also on failure. On these admin-only `?test=restore` sockets the front end identifies itself at upgrade (`X-RosFS-Front`), the Durable Object in a text frame just before handling Hello. The `restored()` call reports both versions separately, since that is where the first head is chosen. Compare `front` and `object` separately during deployment; `null` means no value was received.
- `gap` (live, A4, B10): rewind, and a new client gets in and pushes before `restored()`. The client whose confirmed push is gone must get a Reset that says so. 0.1.0 fails this.
- `worker/test cloud split` (explicit only): the same double restore, but pauses before the second rewind. Use two instrumented builds with the same protocol on a disposable Worker. Deploy the second build separately, then press Enter within three minutes. The test checks that `restored()` and the unannounced Hello ran on different **object** versions. A new front end alone is not enough. Each run starts on fresh storage.
- `worker/test cloud upgrade` (explicit only, F7): on a **disposable** Worker running `301264f` (protocol 2), run the new test driver. After the prompt deploy the current build including the lab probes to the same Worker and press Enter within three minutes, allowing for rollout. Checks a client returning with its previous session and push hash, two additions, a second file, history, restore, an old keep and an upload awaiting its push. Never roll the shared Worker back for this test.
- `retention` (live, A11): age the history and packs, never their reference counts. Run the server alarm while a PUT waits for its answer. Read Tigris through both old and newly requested links, and check the SHA-256 of every file after rewinding to before the deletion.
- `keeps` (live, A6, D2): keep two versions of one file and one of another. Replace or unlink them, expire their history and run the alarm. Check each pack in Tigris before and after `LetGo` for the first inode, then `Bye` for the rest.
- `historyLimit` (A12): open the lab object with 4 KiB for history. Overwrite a file 32 times and check every revision back to the floor. Then remove 64 files in one change larger than the limit. Check the current files and a `Keep` after the alarm.
- `space` (A8): ask for more credit, close 100 clients without `Bye`, and check the reserves under pressure at nine and eleven minutes by aging only their last-seen times. Fill the filesystem, then finish a vanished client's promised push and free space again.
- `host`, `bucket`, `large`: host calls, distinct prefixes, private links, mixed PUT and HEAD results, missing and wrong-length uploads, large binary WebSocket frames. Cloud tests also check the contents via signed GETs and try to change a signed upload. `latency` (live) times PUT, HEAD and GET from inside the object.
- `memory`, `measure`, `install`, `fanout`, `listing`: cold and warm steps, traps, pushes, a simulated package install (live, one pre-uploaded pack), news, first listings and a reconnect after an hour's edits (60 real pushes, log timestamps aged in SQL instead of sleeping). `memory` is wasm linear memory only. The SQL cursor gives reads and writes. `rtt` includes the client network and reading replies. `ms` measures the Worker → Durable Object round trip including synchronization: `Date.now()` can stand still through a whole synchronous event. The timed message probe dispatches the binary request to a real connected socket inside `fetch` to get this second clock. Untimed tests use the WebSocket directly.
  `listing` also reads 50,000 names while a name crosses the page boundary in each direction between pages. Apply actual `News` to the prefix already loaded and compare every final name and inode to the writes (E3).
- `ROSFS_HAS=cloud tools/bugs cloud- D5-sql` on a machine with the wasm build tools runs the planted bugs against local workerd and native SQLite.

## Internal ABI

`pkg/cloud/cloud.blood` and `worker/rosfs.js` share the numbers below. A slice is `(ptr:i32, len:i32)`, borrowed until return. Integers are little endian. Handles, bucket tickets and randomness are opaque `i64` (BigInt), other IDs are exact JS integers.

`rosfs_start(settingsJSON)` opens the tables in the first transaction and returns the handle to the instance's `server.Server` and signer. `rosfs_event(handle, kind, session, now_ms, ticket, who, meta, data)` returns 1 on success. Zero or throw aborts the transaction and loses the instance. Events: 2 Message (data), 3 Closed, 4 Alarm, 5 Bucket (original session, ticket and one byte per result: 0 failed, 1 OK, 2 missing), 6 Call (ticket = call ID, meta = JSON, data = file), 7 Revoke, 8 Forget (ticket = client), 9 Restored. Connect only attaches the principal with session 0.

Imports: `rosfs_random()`, `rosfs_authorize(who)` (0 none, 1 read, 2 write), `rosfs_sql_*` in `worker/sql.js` and `rosfs_action(kind, id, meta, data)`. Actions: 0 abort (data = error), 1 send (meta = session IDs as u64s, data = frame), 2 close, 3 bucket ticket, 4 alarm (ms), 5 answer (data = JSON), 6 attach. Actions 7/8/9 before a bucket ticket are its PUT/HEAD/DELETE requests in order (meta = JSON array of URL then alternating header names and values, data = PUT body, id = expected HEAD length). No view of wasm memory survives the call.

## One run on Cloudflare

Server `20ad6cb`, Tigris in Frankfurt. These are samples, not latency guarantees or CPU times. `ms` and `rtt` as above; empty Worker → object call 9 ms. Small file pushes use one carried pack per push. The install used a separate signed PUT of 10,000 KiB (348 ms client round trip, not counted in the table), then created 100 folders and 100 files per folder with one HEAD. The first push on a socket updates its session fence too.

| Operation | ms | rtt | Rows read | Rows written |
| --- | ---: | ---: | ---: | ---: |
| 1 × 64 B | 120 | 164 | 22 | 12 |
| 100 × 64 B | 125 | 157 | 218 | 208 |
| 2,000 × 64 B | 227 | 319 | 4,019 | 4,008 |
| 1 × 100 KiB | 132 | 146 | 22 | 10 |
| 10,000 × 80 B | 441 | 491 | 20,021 | 20,009 |
| Install, after upload | 426 | 460 | 20,216 | 20,207 |
| 100 empty files, news to 1 / 10 / 50 others | 43 / 26 / 25 | 69 / 39 / 43 | 214 / 232 / 313 | 205 each |
| List 10,000 names (2 requests) | 75 | 231 | 20,007 | — |
| List 50,000 names (6 requests) | 331 | 614 | 100,019 | — |

For 10,000 small files that's 2.0009 billed writes per file ($0.020009 total at $1/million). A WebSocket reconnect, Hello and 3,294,113 bytes of missed news took 357 ms end to end. With 1 KiB / 100 KiB / 1 MiB objects the object's PUTs took 42 / 85 / 164 ms, HEADs 37 / 24 / 23 ms and GETs 27 / 54 / 67 ms.

Wasm: 696,137 bytes (233,998 gzip). A fresh instance opening existing tables and reading status averaged 2.947 ms across 1,000 calls. A warm status averaged 0.03182 ms. Linear memory was 1,179,648 bytes before and after 100,000 warm steps and after 1,000 traps and replacements. It was 25,034,752 bytes after the 10,000-file push and 45,350,912 after a 4,421,601-byte WebSocket push with long names. These sizes exclude JS, socket buffers and SQLite.
