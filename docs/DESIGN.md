# RosFS design

How the parts work together. `RULES.md` says what must hold and wins over this file. This file says how, and it is the contract between the packages: change it in the same commit as the code that departs from it.

## 1. Shape

```
program → Linux → [mount process]  fuse → client core → disk (journal, cache)
                        ↑ guard              ↕ one WebSocket        ↕ HTTPS
                                        [server core] in a host   [bucket]
                                         SQLite                    packs
```

| Package | What | May do |
| --- | --- | --- |
| `pkg/tree` | Types, and `apply`: how one change alters a tree, and how double changes are settled. Shared by server and client | nothing (`caps: []`) |
| `pkg/wire` | Messages between client and server, as bytes | nothing |
| `pkg/server` | Server core: events in, actions out, over a `Rows` service. In-memory and SQL layers of `Rows` | nothing; the SQL layer uses a `Sql` service |
| `pkg/client` | Client core: events in, actions out | nothing |
| `pkg/disk` | Journal and cache files | files, through `std.sys.Fs` only |
| `pkg/fuse` | Linux's FUSE messages as bytes; the loop on `/dev/fuse` | `/dev/fuse` |
| `pkg/net` | TLS (OpenSSL), HTTP/1.1, WebSocket client | network |
| `pkg/s3` | Request signing (SigV4) | nothing |
| `app` | The `rosfs` program: `mount` (guard and mount process), `serve` (self-hosted server), control commands | everything |
| `worker` | JavaScript that starts the server core on Cloudflare | |
| `spec` | Models, simulation, planted bugs | tests only |
| `lab` | Scripts for real machines | |

**The two cores hold every decision.** They take one event, change their state, and return a list of actions. They have no clock, no lock, no thread and no I/O. Everything else is a shell that carries out actions and must be too simple to be wrong. A shell never holds a lock while it carries out an action, with one exception: journal appends (section 6).

## 2. Names for things

- **epoch**: random 64-bit number. New when a filesystem is made, and after every restore from a backup (B10).
- **rev**: revision. +1 for each accepted push. The empty filesystem is revision 0.
- **ino**: file identity, used as the inode number everywhere (D4). Never reused. The root is 1. The server hands clients blocks of 65,536 numbers, so a client names a new file without asking. All numbers stay below 2^53, because JavaScript may carry them.
- **client**: number the server gives a client on its first hello. Kept in the journal.
- **push**: number of a push, counted per client from 1, without gaps.
- **pack**: one object in the bucket, up to 16 MiB, holding pieces of files back to back. Never changed once written.
- **piece**: up to 1 MiB (4 MiB in files over 1 GiB) of one file: `pack, offset in pack, length, hash`. The hash is the first 16 bytes of SHA-256.

## 3. A file on the server

`content` is an ordered list of extents: `length, piece` or `length, hole`. Extents have any length, so adding to a file never rewrites what is there. Only holes read as zeros (E1). Up to 20,000 extents a file; the client merges small neighbours before that matters (section 7).

```sql
rosfs_meta     (key PRIMARY KEY, value)           -- epoch, head, floor, counters, limits, schema
rosfs_node     (ino PRIMARY KEY, kind, mode, uid, gid, nlink, size, mtime_s, mtime_n, ctime_s, ctime_n,
                target, rdev, content, born, by, cborn, cby, extra)
rosfs_entry    (parent, name, ino, kind, born, by, over, PRIMARY KEY (parent, name)) WITHOUT ROWID
rosfs_old_node (died, ino, seq, ...all of node, why, PRIMARY KEY (died, ino, seq)) WITHOUT ROWID
rosfs_old_entry(parent, died, name, ...all of entry, PRIMARY KEY (parent, died, name)) WITHOUT ROWID
rosfs_log      (rev PRIMARY KEY, at, client, push, changes)
rosfs_client   (id PRIMARY KEY, who, push, push_hash, rev, hold, credit columns, seen_at)
rosfs_pack     (id PRIMARY KEY, state, size, hash, live, at)
rosfs_alias    (ino PRIMARY KEY, now)
```

- `born`/`by`: revision and client of the last change of a node or entry. `cborn`/`cby`: the same for content only, so a `chmod` doesn't collide with an edit.
- `over`: the ino that this name pointed to before, if it was replaced.
- **An old version is found without an extra index.** The version before the current one died at exactly the current `born`, so versions form a chain by `(died, ino)`.
- Names and link targets are bytes, not text. Times are two whole numbers, seconds and nanoseconds (D5).
- Folders have `nlink` 1, as on btrfs. A folder's old times aren't kept in the history.
- **Rows are the cost.** Making a file is 1 node and 1 entry row, plus a share of the log. Don't add indexes without a measurement.

**History** is the two `old` tables plus the log, from `floor` to `head`. One number, `floor`, says how far back it goes: any revision ≥ floor can be listed and restored completely (A10), and any client that saw a revision ≥ floor can catch up from the log (B9). The server drops revisions from the bottom when they are 30 days old (A9), or earlier when the history nears its size limit (A12). It never drops a version that died after the lowest **hold** (section 8). Dropping happens inside pushes, always more than the push added, and in an alarm.

A version that lost (section 5) is stored in `rosfs_old_node` with `why = lost`, together with the name it was meant for.

## 4. The connection: one stream in order

A client has one WebSocket to the server. **Everything the server sends is in the order of its own history:** the news of revision r goes out before any answer worked out at revision r or later. The server works out an answer and sends it in one step, with no waiting in between. So the client's picture always is the server's tree at the revision of the last message it handled, for every folder it has loaded, and a late answer can't exist (B5, B7).

Client to server:

| Message | Meaning |
| --- | --- |
| `Hello` | protocol version, client id and epoch (0 when new), last revision handled, last push number acknowledged, whether it holds unsent changes |
| `Load` | list this folder, from a name on; `depth budget` lets the server add folders below it |
| `Nodes` | these inos, by number |
| `Extents` | the extent list of a large file, from an index on |
| `Links` | download links for these packs |
| `Slots` | upload links for packs of these sizes and SHA-256 |
| `Push` | number, hash, changes, and up to 1 MiB of contents carried along |
| `Seen` | revision handled and whether anything is unsent; sent rarely |
| `Bye` | leaving with nothing unsent |

Server to client: `Welcome` (epoch, client id, head, last push applied, ino block, credit, limits) or `Reset` (with the reason), `News` (revision, changes), an answer to each request, `Ack` (section 7), `Refused` (reason, for good or not), `Report` (asks for a `Seen`).

- News carries nodes and entries as they are after the change. Extent lists longer than 8 aren't sent along; the client asks with `Extents` when it needs them.
- Answers over 1 MiB are split. A folder in pieces: news between the pieces applies to what is loaded, so the finished listing is that of the last piece's revision (E3).
- `ping`/`pong` is text and answered without waking the server (H4).
- **Reconnect:** `Hello` with the last revision → the missing news, in order → everything else. Requests without an answer are sent again. If the client's revision is below `floor`, or the epoch differs, or the client knows a revision above `head` (the server was restored and didn't notice): `Reset`.
- One connection per client. A second `Hello` for the same client closes the first.

**Two machines with one journal** (a copied VM): the server keeps the hash of a client's last push. The same number with another hash is refused as `NotYou`: the client takes a new id and sends its unsent changes again under it (B4).

## 5. Changes, and what happens when two sides change the same thing

`tree.apply(tree, change, by, now, rev)` is the only code that alters a tree. The server runs it on SQLite, the client on its own picture, the model on small vectors.

| Change | Carries |
| --- | --- |
| `Create` | parent, name, ino, kind, mode, uid, gid, times, target, extents |
| `Content` | ino, size, times, splices: `offset, extents` |
| `Attr` | ino, and those of mode, uid, gid, mtime that changed |
| `Link` | parent, name, ino |
| `Remove` | parent, name, ino |
| `Rename` | from parent/name, to parent/name, ino, ino it replaces or 0, exchange or not |

Every change also carries `seen`: the last server revision its writer knew (C1).

**Unseen**: a thing (content of a node, or an entry) has an unseen change if its `born > seen` and its `by` is another client. A client's own earlier pushes are never unseen to it, so changes needn't be rewritten after an acknowledgement (C9).

**Fresh**: an unseen change or deletion is fresh if the server accepted it at most 10 seconds ago, by the server's clock. If it isn't fresh, it stays, and what comes from the old version loses (C3).

If there is no unseen change, the change is applied as asked. Otherwise:

| Mine | Theirs, unseen | Fresh | Not fresh |
| --- | --- | --- | --- |
| Content | Content | mine: the version I started from plus my splices. Theirs → history | theirs stays, mine → history |
| Content, only added at the end | Content, only added at the end | mine added after theirs (C6) | the same |
| Content | deleted | back, at its last name, with the folders it needs (C4) | stays deleted, mine → history |
| Content | another file took its name | the name points to my file again, theirs → history (C2) | theirs stays, mine → history |
| Content | moved | applies to the file where it is now (C4) | the same |
| Create or Link | name taken by a file | mine takes the name, theirs → history | theirs stays, mine → history |
| Create folder | folder made there | one folder: my ino becomes an alias of theirs | the same |
| Create file or link | folder made there | folder stays, mine → history (C7) | the same |
| Create folder | file made there | mine takes the name, theirs → history | theirs stays; what I put in my folder → history |
| Create or Link | folder deleted | folder comes back | mine → history |
| Remove | content changed, or name points elsewhere | nothing is removed (C4) | the same |
| Remove folder | something in it | nothing is removed | the same |
| Attr | same fields changed | mine | theirs |
| Rename | source moved elsewhere | moves from where it is now | theirs stays |
| Rename | source deleted | back, at my target | stays deleted |
| Rename | source replaced by another file | moves what is there now | the same |
| Rename, replacing X | X moved elsewhere, target name free | replaces X where it is now | the same |
| Rename | target name taken | mine takes it, theirs → history | see below |
| Rename | would put a folder inside itself (C8) | nothing moves | the same |
| Rename | target folder deleted | folder comes back | nothing moves |

A rename that loses its target name: if it was replacing a file (a save), what it brings is a version of that file → history, and its temporary name goes away. If it wasn't, nothing moves.

"→ history" always means: kept as an old version under the name it was meant for. Nothing is dropped silently, and nothing new appears in the folder.

`apply` returns the entries and nodes as they are afterwards, and `clean` if every change was applied as asked.

**The client shows** its picture of the server's tree with its unsent changes applied on top by the same function, taking every unseen change as fresh. So what a program sees is what the server will make of it, except when the 10 seconds have passed. When news touches something that unsent changes also touch, the client applies its unsent changes again from the start.

## 6. The machine's disk

One folder per mount, locked by the process that owns it (F6). Two kinds of append-only files of up to 64 MiB: **journal files** hold unsent changes and must survive; **cache files** hold downloaded ranges and may vanish.

- A journal record is a header (length, kind, sequence number, CRC) and its payload. Written bytes are in the record itself, so one file holds a change and its data, and order on disk is order of events.
- **Nothing is ever overwritten.** What comes back after a crash is the longest run of whole records with the right sequence numbers (A3).
- **A reply goes to Linux only after its record was written** (not synced): it then survives a crash of RosFS (A2). Appending happens under the core's lock, so the file's order is the core's order.
- The journal is synced once a second while dirty, before each push is first sent (B4), and for `fsync`.
- Records: changes with their data, `Cut` (push number, which changes, hash), `Acked`, `Seen` (revision handled), `Identity` (epoch, client, ino block, credit), and the FUSE request number with each change (section 9).
- A new journal file starts with a snapshot of what is still unsent. Older files whose changes are all acknowledged become cache: their data already is the content of the pieces that were uploaded from them.
- A cached range is `pack, offset, length → file, offset`. Contents are checked against the piece's hash before their first use in each run (E2).
- Making room drops whole files, the least recently used first, never one that holds data of an unsent change (A6). At start the headers are read to find what is there.
- If unsent changes fill the space: writes wait for pushes, then fail with ENOSPC (E4). A reserve of 64 MiB is kept for recovery and for removing files.
- An unknown version or record kind: refuse to start, touch nothing (F7).

## 7. Sending changes

- Unsent changes stand in order. A new one is merged into an earlier one that isn't cut yet if nobody could tell the difference: contents and attributes into the `Create` of the same file, contents into contents, a rename of a file that was only created into its `Create`, and create plus remove into nothing.
- **Cut**: a set of changes that will be one push. It is taken when the oldest unsent change is 1 second old, when 0.2 seconds passed without a change, at 2,000 changes, at 32 MiB, or at once for `fsync` and `sync`. Normally it is everything unsent.
- **`fsync`** cuts everything unsent if that has at most 8 MiB to upload. Otherwise it cuts the changes of that file and those they depend on: changes sharing an ino or a name, and the creation of their folders, repeatedly. It goes ahead of a cut that is still uploading (B3).
- Contents are uploaded first: up to 1 MiB travels inside the push, more goes to the bucket through upload links, 8 at a time. Uploading starts before the cut.
- Then the `Cut` record is synced, then the push is sent. **One push is open at a time.** It is sent again, byte for byte, until answered.
- **`Ack`**: revision, clean or not, and if not, the nodes and entries as they are now. The client moves the pushed changes into its picture of the server's tree, and drops them from the unsent ones.
- **`fsync` answers** when every change it covers is acknowledged. A version that went to history counts as saved. A file that was deleted is saved by definition (A4).
- **Refused for good** (access revoked): everything stays in the journal, the reason goes into the status, new changes fail with EROFS, until the host program says `retry` or `discard` (A7).
- **Space (A8)**: the server gives each client credit: how many bytes and files it may still write, as running totals. The client counts every accepted write against it before answering. The server reserves what it gave. Credit is renewed in every `Ack`. When it runs out, writes wait for the running push; if the server has nothing more to give, they fail with ENOSPC (EDQUOT is not used). So an accepted change always fits.
- Small neighbours: when a file's last 16 extents together are under 1 MiB, the client uploads them again as one.

## 8. Contents in the bucket

- The server gives a pack its number and key, `<prefix>/<number>-<sha256>`. An upload link is signed for exactly that key, length and SHA-256, so the bucket refuses anything else (A1). Contents that come with a push are put there by the server itself.
- A push may refer to a pack only once the server has seen it in the bucket with the right size (`HEAD`, tried again for a while since a bucket may be slow to show it). Then, in the transaction, permission, duplicate and pack state are checked again (G1).
- `live` counts the versions, current and old, that use a pack. At 0 it is marked dead in the same transaction. Dead packs can't be used by new changes: the client is told and uploads again. An hour later an alarm deletes the object, then the row (A11). Uploads that no push used die after a day.
- **Holds (A6)**: while a client has unsent changes, versions that died after the revision it last saw are never dropped. The server notes it at `Hello` and with every push, and forgets it on `Bye` or a `Seen` that says nothing is unsent. Clients that never return are forgotten by the host program.
- Download links last 15 minutes, work for one pack, and are given only for packs of this filesystem to a client that may read it (G3, G4). **Access is per filesystem, history included.**
- The client reads ahead inside packs: files made together lie together.

## 9. Linux

Protocol 7.40 (Linux 6.9 or later; we test on 6.12). Everything keeps its place in Linux's caches until we say otherwise.

- **Timeouts are a day.** A missing name is cached too.
- `OPEN`, `OPENDIR`, `FLUSH`, `CREATE`, all xattr and lock requests are answered ENOSYS. Linux then opens files itself, keeps its cached pages, makes files with `MKNOD`, and never asks again. Locks work within the mount (D6). Extended attributes aren't supported in 0.1.
- No write-back cache: a write reaches the journal before it succeeds (A2). `MAP_SHARED` works; its pages arrive as writes when Linux flushes them.
- Flags: `EXPLICIT_INVAL_DATA`, `DO_READDIRPLUS`, `READDIRPLUS_AUTO`, `PARALLEL_DIROPS`, `ASYNC_READ`, `BIG_WRITES`, `MAX_PAGES` (1 MiB), `CACHE_SYMLINKS`, `HANDLE_KILLPRIV_V2` (which also stops a question per write), `NO_OPEN_SUPPORT`, `NO_OPENDIR_SUPPORT`, `HAS_EXPIRE_ONLY`, `HAS_RESEND`.
- **Listing (D8)**: entries are ordered by a 62-bit hash of the name, and that hash is the position. Names with the same hash go out together. A name is looked up when the answer is made, never earlier.
- An `O_APPEND` write goes to the end of the file as the client sees it, whatever offset Linux sent.
- **Telling Linux to forget** (F1): a thread of its own takes from an unbounded queue in memory, holds no lock, and owes Linux no answer. The core queues it with the change; nobody waits for it, except `wait` (B12), which answers after everything queued before it was delivered.
- An unlinked file stays readable while Linux refers to it (`FORGET` not yet received): its extents and unsent data are kept. If it was removed elsewhere, what isn't cached is loaded while the history has it, then reading fails with EIO (D2).
- Requests that wait (for a load, a download, a push) hold no thread. After 60 seconds without an answer they fail with EIO (F2). `fsync` and `sync` wait as long as the connection is up.
- **Lost connection (B8)**: noticed when the socket closes, when a ping stays unanswered for 10 seconds, or when `CLOCK_BOOTTIME` ran ahead of `CLOCK_MONOTONIC`. From then on nothing is answered. If the client isn't caught up within 1 second, it also makes Linux forget all names and attributes, so that programs come to us and wait. After 30 seconds they get EIO.

**The guard (F3, F4).** `rosfs mount` opens `/dev/fuse`, mounts, and starts the mount process, which inherits the descriptor. It does nothing else, so it has nothing to crash on.
- If the mount process dies, Linux's connection stays, because the guard still holds the descriptor. The guard starts a new one, which reads the journal, connects, catches up, and sends `FUSE_NOTIFY_RESEND`: Linux then sends every unanswered request again. Open files and working folders keep working.
- A request that is sent again may already have been carried out. Its number is in the journal with the change, so the answer is given without doing it twice.
- Linux may hold names and pages from before: the news since the last `Seen` record is passed on as things to forget, loaded or not. If the server can't say what changed, the guard disconnects and mounts anew.
- The mount process reports the age of its oldest unanswered request every second. If there is no report for 20 seconds, the guard kills the process; if three new ones in a minute don't help, it ends this one connection with `umount2(MNT_FORCE)`, never any other.

## 10. For the host program

**Server side**, as a library in the host's Durable Object: `RosFS({storage, bucket, authorize, limits})` with `connect(socket, who)`, `message`, `close`, `alarm`, `restored()`, and files without a mount: `list`, `stat`, `read`, `write`, `remove`, `rename`, `mkdir`, `history`, `restore`, `forget(client)`. All tables start with `rosfs_`. `authorize(who, action)` is synchronous, runs inside the transaction, and answers `read`, `write` or nothing. When access ends the host calls `revoke(who)`, which closes the connections (G3).

**One event is one transaction.** The server core handles an event inside `transactionSync`; if it fails, everything is undone and the WebAssembly instance is thrown away. It keeps nothing in memory that it can't lose, except pushes waiting for the bucket, which clients send again.

**On the machine**: `rosfs mount`, `unmount`, `status` (JSON: healthy, connected, revision, unsent changes and bytes, refused and why, history floor), `sync` (flushes mapped files with `syncfs`, then waits for the cloud; prints the revision), `wait REV`, `history`, `restore`, `retry`, `discard`. They talk to the mount process over a Unix socket. If it doesn't answer, the status is `unknown` (F5).

## 11. How it is checked

- **Model** (`spec/model`): the real client core and the real server core with in-memory `Rows`, two clients, one or two files, in every order, with crashes (losing the journal's unsynced end), lost and repeated messages, refusals, sleep, restore and cleanup. Split into several small models, each for a few rules, because memory grows fast.
- **The SQL layer** must behave like the in-memory one: the same random events, the same answers.
- **Simulation** (`spec/sim`): several whole clients on simulated disks, a server, a bucket and a simple stand-in for Linux's cache, with failures drawn at random. The expected result comes from a separate, simpler description of the rules, not from `apply`.
- **Planted bugs** (`spec/bugs`): one or more small patches per rule. `tools/bugs` applies each, runs the check named for it, and demands that it fails.
- **Lab**: see `lab/README.md`.
- `docs/CHECKS.md` lists for every rule: where the code keeps it, its checks, its planted bugs.

## 12. Limits of 0.1

File 64 GiB; 20,000 extents a file; name 255 bytes; link target 4,095 bytes; 10 million files a filesystem (also bounded by the server's space); 50 connected clients; Linux on x86-64 and arm64; mounting needs root. No extended attributes, ACLs, device files, access times, or hole punching. One machine at a time should use a given database or git repository for writing.
