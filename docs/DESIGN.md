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
| `pkg/sql` | The `Sql` service. The native SQLite and Durable Object adapters are in `pkg/sqlhost` and `worker` | nothing; adapters use FFI |
| `pkg/client` | Client core: events in, actions out | nothing |
| `pkg/disk` | Journal and cache files | `std.sys.Fs`, plus `std.os.preallocate` for native files only |
| `pkg/fuse` | Linux's FUSE messages as bytes; the loop on `/dev/fuse` | `/dev/fuse` |
| `pkg/net` | TLS (OpenSSL), HTTP/1.1, WebSocket client | network |
| `pkg/s3` | Request signing (SigV4) | nothing |
| `app` | The `rosfs` program: `mount` (guard and mount process), `serve` (self-hosted server), control commands | everything |
| `worker` | JavaScript that starts the server core on Cloudflare | |
| `spec` | Models, simulation, planted bugs | tests only |
| `lab` | Scripts for real machines | |

**The two cores hold every decision.** They take one event, change their state, and return a list of actions. They have no clock, no lock, no thread and no I/O. Everything else is a shell that carries out actions and must be too simple to be wrong.

**The mount process is one loop on one thread.** It alone owns the core and the journal: it reads requests from `/dev/fuse` and messages from the other threads, gives them to the core one by one, appends to the journal, and answers. So there is no lock, and the journal's order is the core's order. Other threads do what may take long, and talk to the loop through queues: network, downloads and uploads, large reads from the cache, syncing the journal, and telling Linux to forget.

## 2. Names for things

- **epoch**: random 64-bit number. New when a filesystem is made, and after every restore from a backup (B10).
- **change id**: `(client, seq)`, seq counted per client over all its changes.
- **version** of a content: `full`, the id of the change that last wrote it as a whole, and `adds`, for each client that only added at the end since then, the seq of its last addition.
- **rev**: revision. +1 for each accepted push. The empty filesystem is revision 0.
- **ino**: file identity, used as the inode number everywhere (D4). Never reused. The root is 1. The server hands clients blocks of 65,536 numbers, so a client names a new file without asking. All numbers stay below 2^53, because JavaScript may carry them.
- **client**: number the server gives a client on its first hello. Kept in the journal.
- **push**: number of a push, counted per client from 1, without gaps.
- **pack**: one object in the bucket, up to 16 MiB, holding pieces of files back to back. Never changed once written.
- **piece**: up to 1 MiB (4 MiB in files over 1 GiB) of one file: `pack, offset in pack, length, hash`. The hash is the first 16 bytes of SHA-256. In a push, pack 0 means the contents it carries along.

## 3. A file on the server

`content` is an ordered list of extents: a hole, or a stretch of a piece (all of it is needed to check it): `length, piece, offset in it`. Extents have any length, so adding to a file never rewrites what is there. Only holes read as zeros (E1). The client keeps lists short (section 7).

```sql
rosfs_meta     (key PRIMARY KEY, value)           -- epoch, head, floor, counters, limits, schema
rosfs_node     (ino PRIMARY KEY, kind, mode, uid, gid, nlink, size, mtime_s, mtime_n, ctime_s, ctime_n,
                target, content, version, born, cborn, died, late, folder, place)
rosfs_entry    (parent, name, ino, kind, born, PRIMARY KEY (parent, name)) WITHOUT ROWID
rosfs_old_node (died, ino, seq, ...all of node, why, PRIMARY KEY (died, ino, seq)) WITHOUT ROWID
rosfs_old_entry(parent, died, name, ...all of entry, PRIMARY KEY (parent, died, name)) WITHOUT ROWID
rosfs_log      (rev, part, at, client, push, clean, changes, PRIMARY KEY (rev, part)) WITHOUT ROWID
rosfs_client   (id PRIMARY KEY, who, session, push, push_hash, push_rev, credit columns, seen_at)
rosfs_pack     (id PRIMARY KEY, state, size, hash, live, at)
rosfs_keep     (client, pack, PRIMARY KEY (client, pack)) WITHOUT ROWID
rosfs_alias    (ino PRIMARY KEY, now)
```

- `born`: revision of the last change; `cborn`: of the last change of the content. More or fewer names and a new `ctime` alone are no change here: they make no old version.
- **A node knows its place** (`folder`, `place`): where it is, or was when it was removed. A folder has one. Of a file with several names it is the last one given, and folder 0 once that name is gone. So moves by another machine can be followed, and a folder's ancestors found, without an index by ino.
- **A removed node stays as a tombstone** (`nlink` 0, `died`) until the history drops it. So what a file was, where it was and when it went is one lookup by ino.
- **An old version is found without an extra index.** The version before the current one died at exactly the current `born`, so versions form a chain by `(died, ino)`. What a name pointed to within the last 10 seconds is a short range of `(parent, died, name)`. A tombstone that comes back leaves a version that died when it came back, so the chain has no gap. What died at a revision is listed in that revision's log row, which is how dropping finds the old entries.
- Names and link targets are bytes, not text. Times are two whole numbers, seconds and nanoseconds; the epoch is 8 bytes (D5).
- Folders have `nlink` 1, as on btrfs. A folder's old times aren't kept in the history.
- A row stays under 1 MB; a longer log entry is split into parts.
- **Rows are the cost.** Making a file is 1 node and 1 entry row, plus a share of the log. Don't add indexes without a measurement.

`Sql.exec` takes one trusted statement with `?` parameters and returns all its rows (page long reads). Values are null, bytes or whole numbers strictly between −2^53 and 2^53: JavaScript cannot distinguish 2^53 from 2^53 + 1. Use INTEGER columns for numbers and BLOB for bytes. Both adapters bind numeric parameters as REAL (as `sql.exec` does); SQLite converts them on storage. Cast a parameter to INTEGER before integer arithmetic. Native callers wrap the event in `BEGIN IMMEDIATE` and `COMMIT`, rolling back on any error.

**History** is the tombstones, the two `old` tables and the log, from `floor` to `head`. One number, `floor`, says how far back it goes: any revision ≥ floor can be listed and restored completely (A10), and any client that saw a revision ≥ floor can catch up from the log (B9). The server drops revisions from the bottom when they are 30 days old (A9), or earlier when the history nears its size limit (A12). Dropping happens inside pushes, always more than the push added, and in an alarm.

A version that lost (section 5) is stored in `rosfs_old_node` with `why = lost`, together with the name it was meant for.

## 4. The connection: one stream in order

A client has one WebSocket to the server. **Everything the server sends is in the order of its own history:** the news of revision r goes out before any answer worked out at revision r or later. The server works out an answer in one transaction and hands it to the socket right after, with no waiting in between. So the client's picture always is the server's tree at the revision of the last message it handled, for every folder it has loaded, and a late answer can't exist (B5, B7).

Client to server:

| Message | Meaning |
| --- | --- |
| `Hello` | protocol version, client id, epoch and last session (0 when new), last revision handled, last push number and hash |
| `Load` | list this folder, from a name on; `budget` lets the server add folders below it |
| `Nodes` | these inos, by number |
| `Extents` | the extent list of a large file, for one version, from an index on. If it no longer has that version, the answer says so |
| `Links` | download links for these packs |
| `Slots` | upload links for packs of these sizes and SHA-256 |
| `Keep` | keep the contents of this file's version until I let go (section 8) |
| `Push` | number, hash, changes, and up to 1 MiB of contents carried along |
| `Credit` | what may I write by now? For a client that ran out and has nothing to push. With the number its next file would get |
| `Ask` | a call of the host program's side (section 10), passed through |
| `Bye` | leaving with nothing unsent |

Server to client: `Welcome` (epoch, client id, session, head, last push applied with its hash and revision, credit, how far back the history goes) or `Reset` (with the reason and the same facts), `News`, an answer to each request, `Refused` (reason; for good or not).

- **`News` is a push and its acknowledgement in one**: revision, client and number of the push, clean or not, and the nodes, entries and aliases as they are after it. Everybody gets the same news in the same order; the client that made the push gets it without the changes if it was clean. A client that sees its own push in the news, even after a reconnect, moves those changes from unsent to the server's tree in one step (C9).
- News has every row the push changed once, as it is after all of it. News of over 1 MiB comes in parts, one right after the other; the client applies them together.
- Extent lists longer than 8 aren't sent along; the client asks with `Extents` when it needs them.
- `Credit` says how many bytes and files a client may write beyond its last applied push, and gives it more numbers for new files. It follows the news of a client's own push, and answers the request. `Failed` answers a request that can't be met.
- Answers over 1 MiB are split. A folder in pieces: news between the pieces applies to what is loaded, so the finished listing is that of the last piece's revision (E3).
- `ping`/`pong` is text and answered without waking the server (H4).
- **Reconnect:** `Hello` with the last revision → the missing news, in order → everything else. Requests without an answer are sent again. If the client's revision is below `floor`, or the epoch differs, or the client knows a revision above `head` (the server was restored and didn't notice): `Reset`. The client then loads everything anew, tells Linux to forget everything, and keeps its unsent changes.
- **A session number fences the past.** Every `Hello` names the last one and gets a new one, stored with the client and with the socket. An event of an older session, also one that waited for the bucket meanwhile, does nothing. After any wait, session, permission and duplicate are checked again. A failed send closes just that socket, never interrupting delivery to the others. The Worker also closes a socket rather than queue more than 8 MiB for it or 48 MiB across the object (`bufferedAmount`); a single synchronous burst counts too.

**Two machines with one journal** (a copied VM). The older session, or a push number that was applied with another hash, gets `Refused: copied`. A machine with nothing unsent takes a new client id by itself. One with unsent changes can't know which of them the other machine already sent: it stops taking writes, says so in the status, and waits for the host program's `retry` (send them as a new client) or `discard` (B4, A7).

## 5. Changes, and what happens when two sides change the same thing

`tree.apply(change, now)` is the only code that decides how a change alters a tree. It reads the tree through a small service and returns **edits**: the rows as they are afterwards. Whoever called it carries them out, so nothing is ever half done, and the same edits are the news. The server runs it on SQLite, the client on its own picture, the model on small vectors.

**Every change names exactly what it replaces** (C1). If that is what is there, there is no conflict and it is applied as asked.

| Change | Carries | Names what it replaces by |
| --- | --- | --- |
| `Create` | place, ino, kind, mode, uid, gid, times, target, content | `over` |
| `Write` | ino, its place, mtime, the complete extent list, `tail` | the version it was made from. `tail` is where the additions start, if all it did was add at the end |
| `Attr` | ino, and those of mode, uid, gid, mtime that changed | the old values of those |
| `Link` | ino, place | `over` |
| `Remove` | place | `was` |
| `Rename` | from place, to place | the ino at the source, and whether that was its only name; `over` at the target |
| `Exchange` | two places | the two inos |

`was` and `over` say which file: its ino, the version of its content, and whether this was its only name. No `over` means that nothing had the name. The version matters as much as the ino: saving by rename over a file is a save like any other (C2). The only name matters because a file found at another name was moved only if it had no other name before.

**Fresh** (C3): the state that the change started from was still there at most 10 seconds ago, by the server's clock. If it isn't fresh, what is there stays, and what comes from the old state loses. What counts is when that state ended, not when the current one began: if one machine saves a file every 5 seconds for an hour, the hour-old edit of a machine that wakes up is old. The server finds the end by going back through the versions (or what the name pointed to), at most 10 seconds far. `now` tells the client that makes the change, the revision it becomes, and the first revision of the last 10 seconds.

**Versions.** An applied `Write` makes the version that its writer already gave it: `full` is the change itself, or with `tail` the `full` it was made from and one more entry in `adds`. So a client's next change matches, whether the one before met a conflict or not (C9).

| Mine | Theirs | Fresh | Not fresh |
| --- | --- | --- | --- |
| Write | Write | mine as a whole, theirs → history | theirs stays, mine → history |
| Write, only added | Write, only added | mine added after theirs (C6) | the same |
| Write | removed | back, at its last name, with the folders it needs (C4) | stays removed, mine → history |
| Write | another file took its name | the name points to my file again, theirs → history (C2) | theirs stays, mine → history |
| Write | removed, and a folder took its name | folder stays, mine → history (C7) | the same |
| Write | moved | applies to the file where it is now (C4) | the same |
| Create or Link | name taken by a file | mine takes the name, theirs → history | theirs stays, mine → history |
| Create folder | folder made there | one folder: my ino becomes an alias of theirs | the same |
| Create file or link | folder made there | folder stays, mine → history (C7) | the same |
| Create folder | file made there | mine takes the name, theirs → history | theirs stays; what I put in my folder → history |
| Create or Link | folder removed | folder comes back | mine → history |
| Remove | content changed, or name points elsewhere | nothing is removed (C4) | the same |
| Remove folder | something in it | nothing is removed | the same |
| Attr | same fields changed | mine | theirs |
| Attr | removed | nothing | the same |
| Rename | source moved elsewhere | moves from where it is now | theirs stays |
| Rename | source removed | back, at my target | stays removed |
| Rename | source replaced by another file, also by removing and making it in one push | moves what is there now | theirs stays |
| Rename or Create, replacing X | content of X changed | mine takes the name, theirs → history (C2) | see below |
| Rename or Create, replacing X | X moved elsewhere | replaces X where it is now (C4) | the same |
| Rename or Create, replacing X | X lost this name, but it has others or is a folder | mine takes the name | see below |
| Rename or Create, replacing X | X removed | mine takes the name that X had last | see below |
| Rename | target name taken by a file | mine takes it, theirs → history | see below |
| Rename | target is a folder, and it has something in it or mine is a file (C7) | nothing moves | the same |
| Rename | would put a folder inside itself (C8) | nothing moves | the same |
| Rename | target folder removed | folder comes back | nothing moves |
| Exchange | one of the two isn't there any more, or it would put a folder inside itself | nothing moves | the same |

- **A rename that loses its target name:** if it was replacing a file and this client wrote what it brings (a save), or if the file was made in the same push, that is a version for the target name → history, and its temporary name goes away. If not, nothing moves.
- **A folder comes back** at its last place, with the folders above it. If a folder has that name now, it becomes an alias of that one, and what is in there counts from when it got there. If a file has it, the file → history.
- **What is removed or loses its last name** stays as a tombstone, with its content. What comes back takes its attributes from there. A file that was made but lost its name is one from the start, so a later change of the same client finds it.
- **→ history** always means: kept as an old version under the name it was meant for. Nothing is dropped silently, and nothing new appears in the folder.
- **A change that builds on one that lost** meets what won, and is judged like any other: what it started from ended when the winner came. A tombstone says if it is one because its change came too late (`late`). Then nothing brings it back, or an old file would return with the second write to it.

An alias goes out with the news. Every client, and every later change of the client that made the folder, uses the folder that is there. A change that still calls it by the old number never saw it, so it doesn't remove, move or replace it if it has been there for more than 10 seconds (C3).

A folder's `mtime` and `ctime` are set by every change of its names, to the change's time. The last one counts, and they never conflict (C5).

**The client shows** its picture of the server's tree with its unsent changes applied on top by the same function, taking everything as fresh. So what a program sees is what the server will make of it, except when the 10 seconds have passed. When news touches something that unsent changes also touch, the client applies its unsent changes again from the start. While it has unsent changes, it keeps what news replaced, as the server does: a rename whose source was replaced needs to know by what.

## 6. The machine's disk

One folder per mount, locked by the guard for as long as it runs (F6). Two kinds of append-only files of up to 64 MiB: **journal files** hold unsent changes and must survive; **cache files** hold downloaded ranges and may vanish.

- A journal record is a header (length, kind, sequence number, CRC) and its payload. Written bytes are in the record itself, so one file holds a change and its data, and order on disk is order of events.
- Each header is 48 bytes. Its file number and byte offset are the sequence. One CRC-32 covers the header and small head (including the checksum of the data), another the data alone: cache indexing need not read file contents. The offset and length on a location refer to the data only.
- **Nothing is ever overwritten.** What comes back after a crash is the longest run of whole records with the right sequence numbers (A3).
- **A reply goes to Linux only after its record was written** (not synced): it then survives a crash of RosFS (A2).
- Journal files have odd numbers and cache files even ones. A mount uses a private, already durable directory. Blood’s `Fs` lacks allocation: `disk.Allocation` uses `std.os.preallocate` with a native `Fs` descriptor and `Fs.truncate` (charged against simulated space) on `SimFs`.
- A journal file is allocated in full when it is made, so writing into it can't run out of space. A record that was written only in part is cut off before anything else is accepted. If that fails, or a sync fails, the mount process stops: what the disk holds is then unknown, and starting anew reads it.
- An empty header is not proof of a clean end: later writes may have landed first. On finding a damaged tail, recovery reports the stop position and reason. Before appending again it zeros the whole tail and syncs it so a shorter replacement cannot bring later records back.
- The journal is synced once a second while dirty, before each push is first sent (B4), and for `fsync`. The folder is synced when a file is made or removed.
- Records: writes and other changes, `Cut` (push number, hash, and the push's exact bytes without contents), `Done` (push number, revision), `Identity` (epoch, client, session, ino block, credit), `Told` (the revision up to which Linux has been told what to forget). Each change also holds Linux's request number (section 9).
- **A new journal file starts with a checkpoint**: identity, all unsent changes, the open push. Written data isn't copied: the checkpoint names the older file and place, and that file stays. A file counts as started once its checkpoint is synced; only then may older ones go. Sync the old writer, rename one clean spare to `pending`, sync the directory, write and sync the checkpoint (including its list of retained file numbers), rename to `jN` and sync the directory again. Only then release older files not listed. Read the highest numbered journal; never fall back if its checkpoint is corrupt. A crash can leave `pending` but never a half-written published checkpoint.
- A journal file that no unsent change refers to becomes cache: its data already is the content of the pieces that were uploaded from it.
- A cached range is `pack, offset, length → file, offset`. Downloaded ranges are indexed from their headers. Uploaded ranges may point into old journal files: their pack numbers, assigned after the write, are in-memory hints only. A worker checks the requested piece against its trusted hash on every use (E2).
- Making room drops whole files, the least recently used first, never one that holds data of an unsent change (A6). A temporary pin lasts through a worker read. Before appending a change depending on a cached file, protect the file and sync it. The client restores such dependencies from replay before starting the writer. Only a new synced checkpoint omitting that file releases the hold. At start the headers are read to find what is there.
- If unsent changes fill the space: writes wait for pushes, then fail with ENOSPC (E4). Charge entire files, including two empty journal files kept allocated for recovery and for removing files. A checkpoint can spend a spare; until both are replenished no new changes or downloads are admitted. Control records can still drain outstanding work.
- An unknown version or record kind: refuse to start, touch nothing (F7). Recovery is read-only until the caller has also checked the payload versions. New kinds or incompatible payloads require a new checkpoint with a bumped file version.

## 7. Sending changes

- Unsent changes stand in order. A new one is joined with the last one that isn't cut yet and shares an ino or a name with it, if nobody could tell the difference (`tree.merge`, `tree.takes_write`):
  - contents and attributes into the `Create` of the same file;
  - contents into a `Write` of the same file. If that one only added at the end, only what was added right after it: once news brought the additions of others, joining would add them twice;
  - a rename within one folder into the `Create` of the file, also over another file: a save becomes one change;
  - `Create` and `Remove` of a file into setting the folder's time, which programs saw move;
  - attributes into attributes. If the folder's or file's time is among them, the joined change stands where the later one was.
  - Never for folders: one may turn out to be a folder that others made too, and then what comes after counts for that one.
  - The joined change leaves alone what others have at a name that was only passed through. This is the one difference to sending all steps, and to their advantage.
- **Cut**: a set of changes that will be one push. It is taken when the oldest unsent change is 1 second old, when 0.2 seconds passed without a change, at 10,000 changes, at 32 MiB, or at once for `fsync` and `sync`. Normally it is everything unsent.
- **`fsync`** cuts everything unsent if that has at most 8 MiB to upload. Otherwise it cuts what `tree.ahead` picks: the changes of that file, what made or moved the folders above it (A4), and everything these depend on. Two changes depend on each other if they share an ino or a name, if one makes, removes or replaces a folder in which the other changes a name, or if both move a folder into another one. For a folder, the changes of the names in it count too. Sending these first gives the same tree, except that a folder's own time may be that of an overtaken change. It goes ahead of a cut that is still uploading (B3); only a cut without a number can be overtaken.
- Contents are uploaded first: up to 1 MiB travels inside the push, more goes to the bucket through upload links, 8 at a time. Uploading starts before the cut.
- Then the cut gets its number, the `Cut` record is synced, and the push is sent. **One push is open at a time.** It is sent again, byte for byte, until answered. If the answer is a refusal that isn't for good (a pack has died meanwhile), that number was not used and is taken for the repaired push.
- **`fsync` answers** when the news of every push that covers it has arrived. A version that went to history counts as saved. A file that was deleted is saved by definition, and never comes back for it (A4).
- **Refused for good** (access revoked, copied journal): everything stays in the journal, the reason goes into the status, new changes fail with EROFS, until the host program says `retry` or `discard` (A7).
- **Space (A8)**: the server gives each client credit: how many bytes and files it may ever write, as running totals. The client counts every accepted write against it before answering. The server reserves what it gave and didn't yet get. Credit is renewed with every push. When it runs out, writes wait for the running push; if the server has nothing more to give, they fail with ENOSPC. So an accepted change always fits. Limits per file are the client's to keep, and the server accepts twice as much, so that two merged additions always fit.
- **Extent lists stay short.** When a stretch of a file (1 MiB, or 1/1024 of it if that is more) has over 16 extents, or its end has 16 small ones, the client uploads that stretch again as one piece.

## 8. Contents in the bucket

- The server gives a pack its number and key, `<prefix>/<number>-<sha256>`. An upload link is signed for exactly that key, length and SHA-256, so the bucket refuses anything else (A1). Contents that come with a push are put there by the server itself.
- A push may refer to a pack only once the server has seen it in the bucket with the right size (`HEAD`, tried again for a while since a bucket may be slow to show it). Then, in the transaction, session, permission, duplicate and pack state are checked again (G1).
- `live` counts the versions, current and old, and the keeps, that use a pack. At 0 it is marked dead in the same transaction. Dead packs can't be used by new changes: the client is told and uploads again. An hour later an alarm deletes the object, then the row (A11). Uploads that no push used die after a day.
- The hash of a pack is checked by the bucket, the hashes of the pieces in it are the client's word. A client that lies about them makes only its own file unreadable.
- **Keeping what an unsent change needs (A6).** An edit in the middle of a file still needs the rest of its old content. What of that is in the local cache is pinned there until the push is through. If something is missing: files up to 4 MiB are loaded whole first; for larger ones the client sends `Keep` and accepts the edit once the server has answered. The push that carries the file's new version ends the keep, and so does `Bye`. A client that never returns is forgotten by the host program.
- Download links last 15 minutes, work for one pack, and are given only for packs of this filesystem to a client that may read it (G3, G4). **Access is per filesystem, history included.** A download that finds nothing is tried again for a while.
- The client reads ahead inside packs: files made together lie together.
- **After a restore from a backup** the history is cut to the last 30 days by age, since contents that died earlier may be gone from the bucket. Current files are safe unless the history had been shortened for space.

## 9. Linux

Protocol 7.40 (Linux 6.9 or later; we test on 6.12). Mounted with `nosuid,nodev,default_permissions,allow_other`. Everything keeps its place in Linux's caches until we say otherwise.

- **Timeouts are a day.** A missing name is cached too.
- Answered ENOSYS, once each, and Linux then does without: `OPEN` and `OPENDIR` (it opens by itself and keeps cached pages), `CREATE` (it uses `MKNOD` and opens), `FLUSH` (success), all xattr requests (not supported). **Never ENOSYS for `FSYNC` or `FSYNCDIR`:** Linux would report success for ever. Locks: the two lock flags aren't set at `INIT`, so locks work within the mount (D6).
- No write-back cache: a write reaches the journal before it succeeds (A2). `MAP_SHARED` works; its pages arrive as writes when Linux flushes them. If there is no space for them, `msync` or `fsync` says so.
- Flags: `EXPLICIT_INVAL_DATA`, `DO_READDIRPLUS`, `READDIRPLUS_AUTO`, `PARALLEL_DIROPS`, `ASYNC_READ`, `BIG_WRITES`, `MAX_PAGES` (1 MiB), `CACHE_SYMLINKS`, `HANDLE_KILLPRIV_V2` (which also stops a question per write), `NO_OPEN_SUPPORT`, `NO_OPENDIR_SUPPORT`, `HAS_EXPIRE_ONLY`, `HAS_RESEND`. `max_background` is 65,535, so Linux never holds writes back on its side.
- **Listing (D8)**: entries are ordered by a hash of the name. The position is that hash (54 bits) and a number among names with the same hash (8 bits), so it is the same after a restart and on every machine. A name is looked up when the answer is made, never earlier.
- An `O_APPEND` write whose offset is the end of the file as Linux knew it, but not as it is now, goes to the end as it is now; Linux is then told to forget the file's pages.
- **Telling Linux to forget** (F1): a thread of its own takes from an unbounded queue in memory, holds no lock, and owes Linux no answer. The core queues it with the change; nobody waits for it, except `wait` (B12), which answers after everything queued before it was delivered. While it isn't delivered, pages written back from a mapping belong to the version Linux still had, not to the new one.
- An unlinked file stays usable while Linux refers to it (no `FORGET` for all its lookups yet): its content is pinned, and changes to it stay on the machine. If it was removed elsewhere, what isn't cached is loaded while the history has it, then reading fails with EIO (D2).
- Requests that wait (for a load, a download, a push) hold no thread. After 60 seconds without an answer they fail with EIO (F2). `fsync` and `sync` wait as long as the connection is up.
- **Lost connection (B8)**: noticed when the socket closes, when a ping stays unanswered for 10 seconds, or when `CLOCK_BOOTTIME` ran ahead of `CLOCK_MONOTONIC`. From then on nothing is answered. If the client isn't caught up within 1 second, it also makes Linux forget all names, attributes and pages, so that programs come to us and wait. After 30 seconds they get EIO.

**All of a moment's work in the cloud (A5).** `rosfs sync` calls `syncfs` on the mount, which makes Linux send every page changed through a mapping. FUSE doesn't wait for those writes, but it sends requests in order. So the program then does an `fsync` of the root folder: when the loop reads that request, it has read all writes before it, and waits for the push that covers them.

**The guard (F3, F4).** `rosfs mount` opens `/dev/fuse`, locks the folder of section 6, mounts, opens this connection's `abort` file, and starts the mount process, which inherits the descriptor. It does nothing else, so it has nothing to crash on.
- If the mount process dies, Linux's connection stays, because the guard still holds the descriptor. The guard starts a new one, which reads the journal, connects, catches up, and sends `FUSE_NOTIFY_RESEND`: Linux then sends every unanswered request again. Open files and working folders keep working.
- A request that is sent again (its number has the highest bit set) may already have been carried out. The numbers of the last 1,000 changes are in the journal, so the answer is worked out from what is there without doing it twice. Numbers count per connection, and a new mount starts a new count.
- Linux may hold names and pages from before: everything after the last `Told` record is passed on as things to forget, loaded or not. If the server can't say what changed, the guard ends the connection and mounts anew.
- The mount process reports once a second the age of the oldest request it owes an answer that isn't waiting for the network. No report for 20 seconds, or an age over 20 seconds: the guard kills it. If three new ones in a minute don't help, it ends this one connection through the `abort` file it opened, never another, and mounts anew.

## 10. For the host program

**Server side**, as a library in the host's Durable Object: `RosFS({storage, bucket, authorize, limits})` with `connect(socket, who)`, `message`, `close`, `alarm`, `restored()`, and files without a mount: `list`, `stat`, `read`, `write`, `remove`, `rename`, `mkdir`, `history`, `restore`, `forget(client)`. All tables start with `rosfs_`. `authorize(who, action)` is synchronous, runs inside the transaction, and answers `read`, `write` or nothing. When access ends the host calls `revoke(who)`, which tells the clients (`Refused: revoked`) and closes the connections (G3).

**One event is one transaction.** The server core handles an event inside `transactionSync`, and its messages go out after that has returned. If it fails, everything is undone, nothing is sent, and the WebAssembly instance is thrown away. It keeps nothing in memory that it can't lose, except pushes waiting for the bucket, which clients send again.

The WebAssembly boundary is in `worker/README.md`. Session numbers are unique across clients within one filesystem, so a send can name a socket by session alone. The host accepts hibernating sockets, reserves their attachments for principal and session, supplies a way to enumerate them and arranges automatic `ping`/`pong`. After point-in-time recovery the host must run `restored()` **before** serving clients: restoring SQLite also restores its old epoch (B10).

**On the machine**: `rosfs mount`, `unmount`, `status` (JSON: healthy, connected, revision, unsent changes and bytes, refused and why, history floor), `sync` (prints the revision), `wait REV`, `history`, `restore`, `retry`, `discard`. They talk to the mount process over a Unix socket. If it doesn't answer, the status is `unknown` (F5).

## 11. How it is checked

- **Model** (`spec/model`): the real client core and the real server core with in-memory `Rows`, two clients, one or two files, in every order, with crashes (losing the journal's unsynced end), lost and repeated messages, refusals, sleep, restore and cleanup. Split into several small models, each for a few rules, because memory grows fast.
- **The SQL layer** must behave like the in-memory one: the same random events, the same answers.
- **Simulation** (`spec/sim`): several whole clients on simulated disks, a server, a bucket and a simple stand-in for Linux's cache, with failures drawn at random. The expected result comes from a separate, simpler description of the rules, not from `apply`.
- **Planted bugs** (`spec/bugs`): one or more small patches per rule. `tools/bugs` applies each, runs the check named for it, and demands that it fails.
- **Lab**: see `lab/README.md`.
- `docs/CHECKS.md` lists for every rule: where the code keeps it, its checks, its planted bugs.

## 12. Limits of 0.1

File 64 GiB; 20,000 extents a file; name 255 bytes; link target 4,095 bytes; 10 million files a filesystem (also bounded by the server's space); 50 connected clients; Linux on x86-64 and arm64; mounting needs root. No extended attributes, ACLs, device files (pipes and sockets work), access times, or hole punching. One machine at a time should use a given database or git repository for writing.
