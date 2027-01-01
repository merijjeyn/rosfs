# A RosFS server on Cloudflare

Each filesystem is one Durable Object: names, history and who has what are in its SQLite. File contents go straight between the machines and a bucket. RosFS is a library for your own Worker: you decide who may come in, it does the rest.

You need `rosfs.js`, `sql.js` and `cloud.wasm`, side by side. They are in the archive of a release, next to this file. (From the source: `worker/build` makes `cloud.wasm`.)

## Start the example

[`example/index.js`](example/index.js) is a whole server in 74 lines, and a good beginning for your own.

1. **A bucket** with a key that may read, write and delete objects in it. Put its name and address into [`example/wrangler.jsonc`](example/wrangler.jsonc).
2. **The secrets**, in a file `example/secrets.env`. Make each token with `openssl rand -hex 32`:

   ```sh
   TOKENS={"one long token":"admin","another one":"alice"}
   ACCESS_KEY=...
   SECRET_KEY=...
   ```

3. **Deploy it**, then delete that file:

   ```sh
   cd example && npx wrangler@4 deploy --secrets-file secrets.env
   ```

4. **Let alice into the filesystem `team`.** It exists from then on:

   ```sh
   curl https://rosfs-example.YOU.workers.dev/team -H "Authorization: Bearer ADMIN'S TOKEN" -d '{"allow":"alice","access":"write"}'
   ```

5. **Mount it** on a machine, with her token in a file:

   ```sh
   rosfs mount wss://rosfs-example.YOU.workers.dev/team /mnt/team --state /var/lib/rosfs-team --token /etc/rosfs/token
   ```

## In your own Worker

```js
this.fs = new RosFS({
  storage: ctx.storage,
  sockets: () => ctx.getWebSockets('rosfs'),
  authorize: who => ..., // 'write', 'read' or nothing
  bucket: { endpoint, bucket, aws_region, prefix, access, secret },
  limits: { bytes, files, history }, // may be left out
});
```

Make it in the constructor of the Durable Object, and pass on what comes in, as the example does:

| When | Call |
|---|---|
| A machine connects, and you know who it is | `ctx.acceptWebSocket(ws, ['rosfs'])`, then `fs.connect(ws, who)` |
| `webSocketMessage` | `await fs.message(ws, data)`. If it throws, close the socket: the machine connects again. |
| `webSocketClose`, `webSocketError` | `await fs.close(ws)` |
| `alarm` | `await fs.alarm()` |
| Somebody may do less than before, or more | `await fs.revoke(who)`, after `authorize` knows it: `write`, `read` or nothing. Their machines hear it at once |
| A machine never comes back | `await fs.forget(client)`, with its number from `status`. If it does come back with something unsent, it says `copied` and waits for `retry` or `discard`. |
| The storage was put back to an earlier time | `await fs.restored()`, see [below](#going-back-in-time) |

- **`who`** is a name of yours for a user or a machine, not empty and always the same. Check it before you accept the socket.
- **`authorize(who)` must answer at once**, without `await`. RosFS asks it for every change, inside the transaction. So keep who may do what in the storage of the object, as the example does, and not somewhere else.
- **It needs for itself:** the object's alarm, tables whose names begin with `rosfs_`, the sockets tagged `rosfs` with their attachments, and `ping`/`pong` as automatic answer (`setWebSocketAutoResponse`): a quiet machine then doesn't wake the object. The rest of the object is yours. Don't call RosFS inside a transaction.
- **`compatibility_date`** 2026-04-07 or later.
- **`prefix`** is what the keys in the bucket begin with: letters, digits, `-` and `_`, with a `/` at the end. No two filesystems may have the same, ever. The example takes the object's id.
- **The bucket** speaks S3 over HTTPS with its name in the path, and refuses an upload whose SHA-256 isn't the signed one. No CORS rules, no public access. With a Worker we have tested [Tigris](https://www.tigrisdata.com) only; [which others work with our own server](../docs/SELFHOST.md#which-bucket).
- **Never log links or signed requests.** Whoever has a link can read those contents for 15 minutes.

## Files without a mount

```js
await fs.call('', { do: 'write', path: 'notes/today.md' }, bytes)  // → { rev: 42 }
```

The first argument is who asks; `''` is you, who may do everything. Anybody else gets what `authorize` says. The answer is an object, `{ error }` if it wasn't done, and then nothing has changed. That is also the answer to an option that the call doesn't have.

| `do` | With | |
|---|---|---|
| `status` | | revision, how far back the history goes (`floor`), space, connected machines |
| `list` | `path`, `after`, `rev` | up to 1,000 names; `more` says to ask again with `after`: the last name |
| `stat` | `path`, `rev` | one of them |
| `read` | `path`, `from`, `rev` | where the contents are: stretches, each with a link |
| `write` | `path`, `mode` | the whole file, up to 16 MiB, as a `Uint8Array` |
| `mkdir` | `path`, `mode`, `all` | `all`: with the folders above it |
| `rename` | `path`, `to` | |
| `remove` | `path`, `all` | `all`: with everything in it |
| `history` | `path`, `before` | its versions, newest first |
| `lost` | `before` | versions that lost against another machine's, in all folders |
| `restore` | `path`, `rev`, `to`, `lost`, `ino` | as `rosfs restore` in [USE.md](../docs/USE.md#bringing-something-back) |

`rev` looks at the filesystem as it was at that revision. The root is `''`. Each byte of a name is one character from U+0000 to U+00FF, because names on Linux are bytes. So for names that aren't plain English letters:

```js
const path = String.fromCharCode(...new TextEncoder().encode('notes/März.md'));
```

To get the bytes of a file, go through the `stretches` of `read`. For each, fetch the bytes `at` to `at + size - 1` of `link`, compare the first 16 bytes of their SHA-256 with `sha256`, and take `len` bytes from `skip` on. Without a link it is `len` zeros. With `next`, ask again with `from: next`.

## Limits

- 20,000 files and folders for one `remove` or `restore`. More is refused, and nothing changes: take the folders in it one by one.
- 10 million files and 1 TiB for each filesystem, unless `limits` says otherwise. We have tried 50 connected machines, not more.
- The 1 TiB is for the files that are there now. What was replaced or removed stays in the bucket for up to 30 days on top of that, and no limit counts it.
- Cloudflare gives an object 10 GB of storage, 1 GB on the free plan. When the history reaches `limits.history` (2 GiB), the oldest versions go before their 30 days are over.

## What it costs

Nearly all of it is rows written, [$1 for a million](https://developers.cloudflare.com/durable-objects/platform/pricing/), with 50 million a month included in the paid plan. The bucket is extra.

| | rows |
|---|---|
| a file is saved | 9 |
| 10,000 small files at once, as `npm install` does | 20,000 |
| a folder is renamed, whatever is in it | 8 |
| 10,000 files are deleted | 30,000 |
| 30 days later, when what one of these left in the history is dropped | 2 to 5, or 1 to 3 for each file |

So a million saves are about $9, and $3 to $5 more a month later; an install of 10,000 files 2 cents. A mount that is connected and does nothing costs nothing by itself. One that saves a file every hour comes to about a cent a month, by our estimate from a run of three hours.

The free plan ends at 100,000 rows a day, and then nobody gets in until the next day.

## Going back in time

Cloudflare can put the storage of an object back to any moment of the last 30 days. The contents in the bucket are only sure to be there for a moment that the history still goes back to (`floor` in the status), and for about a day longer: when the history is full, it lets go of old versions early. RosFS must hear of the step back before anybody else gets in:

1. Close the door: deploy a version that turns everybody away, **in the Durable Object itself, not only in the Worker in front of it** (see the warning below).
2. `const undo = await ctx.storage.onNextSessionRestoreBookmark(bookmark)`, keep `undo` somewhere else (it leads back), then `ctx.abort()`.
3. In the new instance, first of all: `await fs.restored()`. Calling it twice does no harm.
4. Open the door again.

> **Warning: with 0.1.0, a change can be lost here without a word.** Cloudflare doesn't put a new version in place everywhere at once. For a while some requests still reach the old one, even if others are refused already. If any machine gets in that way after step 2 and before step 3, a new one or one where RosFS starts again, a change that was confirmed shortly before step 2 can be gone, while `rosfs status` on the machine that made it says `lost: 0` and `rosfs sync` succeeds. We made this happen on purpose, on 1 January 2027, with a new machine, the door closed only in the Worker, and both versions running side by side. The other way, one machine that starts again, we have only seen in our simulation.
>
> So, until a release changes this:
>
> - **Before step 1, stop the programs that write, let `rosfs sync` succeed on every machine, and copy what was written last out of the folder.** Once the door is closed, a mount may already be offline. Compare the copy after step 4.
> - **The object refuses everybody, too:** connections, messages on sockets that are still open, your own calls, alarms, and what is called when a socket closes or fails. Only the closed version has the calls for steps 2 and 3.
> - **Let those two calls say which version of the object ran them,** from `env.CF_VERSION_METADATA.id` ([version metadata](https://developers.cloudflare.com/workers/runtime-apis/bindings/version-metadata/)). One refusal from the Worker proves nothing. Don't use a gradual deployment for this. If anything is unclear or fails, keep the door closed.
>
> With the door closed in both places our own recovery went right: what was gone was counted in `lost`.

The machines then load everything anew, send what they still have unsent, and say in their status how many of their changes the server no longer has (`lost`). For a day you can still go back to before the recovery; after that, contents that only the abandoned state needs may be gone. **Going back to it drops everything that was changed since the recovery,** from the folder and from `rosfs history`, and with 0.1.0 the status of the machine that wrote it may not say so. So first stop the programs, and copy what was written since then out of the folder. Then the same four steps, with `undo` as the bookmark.

## Update

Deploy the new `rosfs.js`, `sql.js` and `cloud.wasm` together. The storage of an older version is read. An object may go on with the old code for a few minutes; from protocol 4 on it also serves machines whose protocol is one lower than its own. For any others the folder is then as without a connection, and nothing gets lost ([USE.md](../docs/USE.md#update)).

How we test it: `worker/lab/LAB.md` in the source.
