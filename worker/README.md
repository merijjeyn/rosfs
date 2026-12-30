# RosFS in a Durable Object

One SQLite Durable Object per filesystem. Build `worker/cloud.wasm` with `worker/build` (pinned Blood, clang and matching wasm-ld). Bundle it with `worker/rosfs.js` and `worker/sql.js` in the host Worker. Use a runtime with `WebSocket.bufferedAmount` and compatibility date ≥ 2026-04-07 (automatic reply to close). See `worker/example/index.js` for the handlers.

```js
// In the Durable Object constructor, once per instance:
this.fs = new RosFS({
  storage: ctx.storage,
  sockets: () => ctx.getWebSockets('rosfs'),
  authorize: who => this.access(who), // synchronous; 'write', 'read' or nothing
  bucket: { endpoint: env.S3_ENDPOINT, bucket: env.BUCKET, aws_region: env.REGION,
    prefix: `packs/${ctx.id}/`, access: env.ACCESS_KEY, secret: env.SECRET_KEY },
  // optional limits: { bytes, files, history } (history in bytes)
});
ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
```

- Give each filesystem a **permanent, unique** prefix (`letters`, digits, `_` or `-` per segment, trailing `/`). Use HTTPS path-style S3 with SigV4 and checksum enforcement. Keep credentials in Worker secrets. Never log signed requests or links.
- Authenticate before upgrading. `ctx.acceptWebSocket(ws, ['rosfs'])`, then `this.fs.connect(ws, who)` with a nonempty, stable principal. RosFS owns the attachment. Forward binary messages to `fs.message(ws, data)`, close and error to `fs.close(ws)`, alarms to `fs.alarm()`. Await each; disconnect on message failure. Reserve the object's alarm and tables starting `rosfs_`.
- After a deployment a Durable Object may still speak the old protocol for a while; protocol 3 mounts report the mismatch in `rosfs status` and retry automatically until the versions match.
- `authorize` runs inside `transactionSync`, including after bucket waits. Don't wrap RosFS in another transaction. Keep permission changes durable; on losing access call `await fs.revoke(who)`. `await fs.forget(client)` retires a journal permanently. For point-in-time recovery fence **all** callers and sockets, restore storage, then `await fs.restored()` on the new instance before serving anyone (B10). Undoing a recovery is safe for a day; after that, contents that only the abandoned storage needed may be deleted.
- `await fs.call(who, {do: 'write', path: 'a/b'}, bytes)` accepts a `Uint8Array` (≤16 MiB). Only the trusted host itself may use `who = ''`. Also: `status`, `list`, `stat`, `read`, `mkdir`, `remove`, `rename` (pass `to`), `history`, `lost`, `restore` (pass `rev`). Names encode each byte as U+0000…U+00FF. Replies are objects or `{error}`. `read` returns stretches and signed links, not the bytes: fetch and check each piece before use. See `pkg/server/calls.blood`.

**Lab only.** `worker/deploy` prints the workers.dev URL and the path to the tokens. Use `Authorization: Bearer …` with `TOKEN` on `wss://HOST/FILESYSTEM` or `ADMIN` on `POST https://HOST/FILESYSTEM` (JSON on one line; for a write append LF and the raw bytes). Names: 1–128 ASCII letters, digits, `_` or `-`. Reserve `lab-<uuid>` for disposable tests. Never ship the example's test controls or shared grants to users. [Checks, measurements and ABI](LAB.md).
