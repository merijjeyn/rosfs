# Blood inside a Durable Object

This is a counter, not the filesystem yet. `pkg/cloud/toy.blood` stands in for `pkg/server`.

- Build: `worker/build` (pinned Blood with clang and matching wasm-ld). On a Mac without that linker, `lab/box sync NAME`, `lab/box sh NAME worker/build`, `lab/box get NAME /home/cubicle/rosfs/worker/cloud.wasm worker/cloud.wasm`.
- Once: `npm --prefix worker ci --ignore-scripts` (Node 22+, Wrangler 4 on PATH).
- `worker/test` starts local workerd (via `npx` with Wrangler 4.177.0; older runtimes lack `bufferedAmount`) with private, temporary state and a random secret. The PUT waits for a test signal without contacting a bucket. Workerd has no point-in-time recovery (PITR) in local mode.
- `worker/deploy`, `worker/test cloud`, `worker/deploy delete` for live tests. Uses the lab account and `~/.config/rosfs/lab.env`, keeps the Worker name, token and URL under `~/.config/rosfs/cloud.*`. Only run on the lab account. The public example includes test controls and **every route**, including upgrades, requires `Authorization: Bearer <token>`. Never deploy the test controls for real users.
- To repeat just one test, append its name: `worker/test cloud sockets`, `pressure`, `hibernate`, `measure`, `restore` or `bucket`. Each takes a fresh object name. The S3 test alone uses `aws4fetch` instead of `pkg/s3`. It only makes random objects in `rosfs-lab/cloud-test/` and deletes each in `finally`.

## Host contract

See `worker/example/index.js`. The host owns acceptance and authentication, calls `ctx.acceptWebSocket(ws, ['rosfs'])` before `connect`, and supplies `sockets()` returning only those tagged sockets. Reserve their attachments for RosFS. Automatic `ping`/`pong` applies object-wide. Pass **binary** messages and forward close, error and alarm. On a failed event disconnect the caller; on a dropped bucket completion the client must retry. The host must coordinate its own alarms with RosFS (one alarm per object).

Use `new RosFS({storage: ctx.storage, sockets, authorize, bucket})` once per object instance, not per request. Do not wrap it in another transaction. `authorize(who, action)` is synchronous and returns `'read'`, `'write'`, or neither. `bucket(ask)` returns a promise for one result (1 ok, 2 missing, 0 failed). Throwing also means failure. The bucket adapter owns its bounded retries; the test callback just exercises the boundary. `call(who, jsonBytes, dataBytes)` returns a promise for `{json, data}` (two byte arrays); the toy uses command words instead of JSON. A later event can answer a call. A failed step rejects all outstanding calls and invalidates pending bucket tickets. Use `revoke(who)` and `forget(client)` for host controls. The example's host controls are not the library API. A host restoring storage must fence clients, call `restored()` on the new object before serving clients and propagate failures. A restore rolls back the epoch too: the database alone cannot detect it.

## ABI (between JavaScript and Blood, not the network protocol)

`rosfs_event(kind:i32, session:i64, now_ms:i64, ticket:i64, epoch_if_new:i64, who:bytes, meta:bytes, data:bytes) -> i32` runs synchronously; nonzero or throw means rollback. A `bytes` is `(ptr:i32,len:i32)` valid only during the call. Numbers carried by JS are nonnegative safe integers except `epoch_if_new`, a random nonzero u64 (BigInt) on the first step, then zero. First step opens the database inside the event's transaction. `who` is the host's UTF-8 principal. `session` is **globally unique within this filesystem**, zero until attached. Events:

1. Connect, before Hello. The toy accepts a binary `hello` as the first message and has one client per principal.
2. Message: data is a frame.
3. Close or socket error.
4. Alarm.
5. Bucket completion: original `who`, `session`, `ticket` and one byte per result in `data`, in request order. Never use a later socket's identity.
6. Host call: ticket = call id, meta = JSON bytes, data = file bytes.
7. Revoke `who`.
8. Forget client `ticket` (in the toy, a session).
9. Restored: `data` = fresh epoch, 8 bytes little-endian.

The core imports `rosfs_authorize(who:bytes,action:i32) -> i32` (1 read, 2 write, 0 denied) and `rosfs_action(kind:i32,id:i64,meta:bytes,data:bytes)`:

| kind | id | meta | data |
|---|---|---|---|
|0 abort|0| |UTF-8 error|
|1 send|0|target sessions, u64 little-endian (0 = event socket)|one message|
|2 close|session| | |
|3 issue preceding asks in parallel|ticket| | |
|4 alarm|absolute ms| | |
|5 answer|call id|JSON bytes|file bytes|
|6 attach|new session| | |
|7 ask PUT|0|UTF-8 key followed by 32-byte SHA-256|contents|
|8 ask HEAD|expected length|UTF-8 key| |
|9 ask DELETE|0|UTF-8 key| |

Actions are copied, then performed in order **after** `transactionSync` returns. Do not await anything between stepping the core and handing the last message to a socket. Sends are bounded by `bufferedAmount` (8 MiB per socket, 48 MiB total); even a healthy socket cannot drain during a single synchronous event. The real core needs bounded catch-up. SQL import ABI is in `pkg/sqlhost/worker.blood`. SQL statements use `?` (no semicolons), at most 100 parameters and 100,000 UTF-8 bytes. Use paged reads. The native layer (`provide { sqlhost.Sys, sqlhost.Open(path) }`) calls the dynamic SQLite library directly and caches 32 prepared statements per connection; Cloudflare exposes `sql.exec`, not a separate prepare call.

## Counter measurements (Cloudflare, 2026-12-30)

One `worker/test cloud` run, not limits. `ms` uses the calling Worker's clock around the whole Durable Object request, including storage sync. A no-op was 7 ms. `Date.now()` **inside** the object did not advance during reads, even after a timer. `roundTripMs` includes the additional network trip to the Worker.

- Wasm 71,635 bytes (25,275 compressed with `gzip -n`). 1,000 fresh instances including schema open and one read each took 3,039 ms; 100,000 warm read events took 1,950 ms (0.0195 ms/event). This is not a Worker cold-start measurement.
- The current wasm linear memory was 1,114,112 bytes before and after those events, and after 1,000 traps followed by a successful read. Not a measurement of total isolate memory.
- 10,000 rows in one event (two numbers and a 128-byte BLOB per row), alternating single inserts and 20 rows per insert: 171/116/158/153/166 ms versus 72/77/81/68/74 ms. The cursor counted 10,000 writes in both cases, plus two on table creation. Database size: 20,480 → 14,708,736 bytes.
- 30,000 individual indexed SQL lookups in one event: 243 ms. 100,000 rows read in pages of 1,000: 82 ms. The cursors reported 30,000 and 100,000 reads respectively.
- Signed bucket times in ms, medians of three requests per cell (`worker/test cloud bucket bucket bucket`), including signing and body transfer. Three samples do not estimate tail latency: even the 1 KiB PUTs ranged from 52 to 311 ms.

| bytes | PUT | HEAD | GET |
|---:|---:|---:|---:|
|1,024|253|37|26|
|102,400|82|22|53|
|1,048,576|131|25|90|

`ROSFS_HAS=cloud tools/bugs cloud- D5-sql` runs the planted bugs in scratch copies using **local** workerd and native SQLite. It needs the wasm build tools and npm, not credentials. The `pressure` test injects errors and a queue reading; it does not fill a real connection's buffers to exhaustion.
