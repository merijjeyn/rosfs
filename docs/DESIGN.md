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
| `pkg/disk` | Journal and cache files | files, through `std.sys.Fs`, and reserving space for them |
| `pkg/fuse` | Linux's FUSE messages as bytes; traffic auditor | nothing |
| `pkg/net` | TLS (OpenSSL), HTTP/1.1, WebSocket client | network |
| `pkg/s3` | Request signing (SigV4) | nothing |
| `app` | The `rosfs` program: `mount` (guard and mount process, including the loop on `/dev/fuse`), `serve` (self-hosted server), control commands | everything |
| `pkg/cloud`, `worker` | Blood WebAssembly entry points and the JavaScript that runs them on Cloudflare | |
| `spec` | Models, simulation, planted bugs | tests only |
| `lab` | Scripts for real machines | |

**The two cores hold every decision.** They take one event, change their state, and return a list of actions. They have no clock, no lock, no thread and no I/O. Everything else is a shell that carries out actions and must be too simple to be wrong.

**The mount process is one loop on one thread.** It alone owns the core and the journal: it reads requests from `/dev/fuse` and messages from the other threads, gives them to the core one by one, appends to the journal, and answers. So there is no lock, and the journal's order is the core's order. Other threads do what may take long, and talk to the loop through queues: network, downloads and uploads, large reads from the cache, syncing the journal and the cache, and telling Linux to forget.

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
rosfs_meta      -- one row: schema, epoch, head, floor, the next number of each kind, sums, alarm
rosfs_node      (ino PRIMARY KEY, now, node, content)          -- now: the ino it is an alias of, or 0
rosfs_entry     (parent, name, ino, kind, born)                PRIMARY KEY (parent, name)
rosfs_old_node  (ino, died, lost, node, steps, front, back, free, content)  PRIMARY KEY (ino, died, lost)
rosfs_old_entry (parent, name, died, lost, ino, kind, born)    PRIMARY KEY (parent, name, died, lost, ino)
rosfs_log       (rev, part, last, at, client, push, clean, pack, lost, count, edits)  PRIMARY KEY (rev, part)
rosfs_client    (id PRIMARY KEY, who, session, before, live, push, hash, rev, credit, blocks, seen, origin)
rosfs_pack      (id PRIMARY KEY, live, size, hash, at)         -- live: NULL unused, 0 dead
rosfs_keep      (client, ino, packs)                           PRIMARY KEY (client, ino)
```

Exactly: `TABLES` in `pkg/server/sql.blood`. Tables with a key of several columns are `WITHOUT ROWID`; two small indexes hold the connected clients and the dead packs.

- **A node is one value** (`node`: kind, mode, owner, times, version, place and so on, as `wire` writes it). Nothing ever looks for a node by its size or its time, and every value costs on its way into SQLite.
- `born`: revision of the last change; `cborn`: of the last change of the content. More or fewer names and a new `ctime` alone are no change here: they make no old version.
- **A node knows its place** (`folder`, `place`): where it is, or was when it was removed. A folder has one. Of a file with several names it is the last one given, and folder 0 once that name is gone. So moves by another machine can be followed, and a folder's ancestors found, without an index by ino.
- **A removed node stays as a tombstone** (`nlink` 0, `died`) until the history drops it. So what a file was, where it was and when it went is one lookup by ino.
- **An old version is found without an extra index.** The version before the current one died at exactly the current `born`, so versions form a chain by `(ino, died)`. What a name pointed to within the last 10 seconds is a short range of `(parent, name, died)`. A tombstone that comes back leaves a version that died when it came back, so the chain has no gap. The log of a revision names everything that ended with it, which is how dropping finds the old rows.
- **The versions of a long file** (over 8 extents) are stored as the difference to the next one: how many extents at the front and at the end are the same, and what is between them. At least every 32nd is stored whole, so putting one together reads at most 32 rows.
- Names and link targets are bytes, not text. Times are two whole numbers, seconds and nanoseconds; the epoch is 8 bytes (D5).
- Folders have `nlink` 1, as on btrfs. A folder's old times aren't kept in the history.
- **A newer server opens what an older one stored** (F7): the same rows, the same answers. `schema` is 1 so far, and a server refuses any other. Databases that older servers wrote are in `pkg/server/stored`, and a test goes on with each of them.
- A row stays under 2 MB, the most that Cloudflare takes. News is split into parts of 1 MiB.
- **Rows are the cost.** Making a file is 1 node and 1 entry row, plus a share of the log. An event reads through what it has changed so far and writes every row once, at its end; so one that is refused has written nothing. What operations cost is checked in `pkg/server/cost_tests.blood`. Don't add indexes without a measurement.

`Sql.exec` takes one trusted statement with `?` parameters and returns all its rows (page long reads). Values are null, bytes or whole numbers strictly between −2^53 and 2^53: JavaScript cannot distinguish 2^53 from 2^53 + 1. Use INTEGER columns for numbers and BLOB for bytes. Both adapters bind numeric parameters as REAL (as `sql.exec` does); SQLite converts them on storage. Cast a parameter to INTEGER before integer arithmetic. Native callers wrap the event in `BEGIN IMMEDIATE` and `COMMIT`, rolling back on any error.

**History** is the tombstones, the two `old` tables and the log, from `floor` to `head`. One number, `floor`, says how far back it goes: any revision ≥ floor can be listed and restored completely (A10), and any client that saw a revision ≥ floor can catch up from the log (B9). The server drops revisions from the bottom when they are 30 days old (A9), or earlier when the history nears its size limit (A12). What is 30 days old goes in an alarm; what goes early goes inside the push that needs the room, always more than the push added.

A version that lost (section 5) is stored in `rosfs_old_node` with `lost = 1`, and in `rosfs_old_entry` under the name it was meant for. The log row names it too, so the lost ones of all files can be listed.

## 4. The connection: one stream in order

A client has one WebSocket to the server. **Everything the server sends is in the order of its own history:** the news of revision r goes out before any answer worked out at revision r or later. The server works out an answer in one transaction and hands it to the socket right after, with no waiting in between. So the client's picture always is the server's tree at the revision of the last message it handled, for every folder it has loaded, and a late answer can't exist (B5, B7).

Client to server:

| Message | Meaning |
| --- | --- |
| `Hello` | protocol version, client id, epoch and last session (0 when new), last revision handled, last push number and hash |
| `Load` | list this folder, from a name on; the server goes on with what is below it, up to `budget` names (at most 10,000) or 1 MiB |
| `Nodes` | these inos, by number |
| `Extents` | the extent list of a large file, for one version, from an index on. If it no longer has that version, the answer says so |
| `Links` | download links for these packs |
| `Slots` | upload links for packs of these sizes and SHA-256 |
| `Keep` | keep the contents of this file's version, too, until I let go (section 8) |
| `LetGo` | nothing unsent needs what is kept of these files any more, or of any file if none is named |
| `Push` | number, hash, changes, and up to 1 MiB of contents carried along |
| `Credit` | what may I write by now? With the number its next file would get, and whether it ran out and has nothing on its way that would bring more |
| `Ask` | a call of the host program's side (section 10), passed through |
| `Bye` | leaving with nothing unsent: gives back its credit and ends its keeps |

Server to client: `Welcome` (epoch, client id, session, head, last push applied with its hash and revision, credit, how far back the history goes) or `Reset` (with the reason and the same facts), `News`, an answer to each request, `Refused` (reason; for good or not).

- **`News` is a push and its acknowledgement in one**: revision, client and number of the push, clean or not, and the nodes, entries and aliases as they are after it. Everybody gets the same news in the same order; the client that made the push gets it without the changes if it was clean. A client that sees its own push in the news, even after a reconnect, moves those changes from unsent to the server's tree in one step (C9).
- News has every row the push changed once, as it is after all of it. News of over 1 MiB comes in parts, one right after the other; the client applies them together.
- Extent lists longer than 8 aren't sent along; the client asks with `Extents` when it needs them.
- `Credit` says how many bytes and files a client may write beyond its last applied push, and gives it more numbers for new files when less than half a block is left. It follows the news of a client's own push, and answers the request. The answer to a client that asked for more says so: a `Credit` that came with a push may still arrive after the question, and isn't the last word. `Failed` answers a request that can't be met.
- **The answer to `Load` goes the way programs go** (H1): the folder, then its first subfolder with everything below it, then the next one, in the order of our listings (`wire.listed_at`, section 9). It ends before the first folder that doesn't fit whole; only the folder that was asked for may come in parts. So `find` and `grep -r` find the next folder there already. No name comes twice. If a listing has to wait, and the last one that had to was for a folder next to this one or below one of those, the client takes it for such a walk and asks for the next 8 folders on the way that aren't loaded, too. A program that only goes down, or looks up names, costs no more than what it asks for (H4).
- Answers over 1 MiB are split. A folder in pieces: news between the pieces applies to what is loaded, so the finished listing is that of the last piece's revision (E3).
- `ping`/`pong` is text and answered without waking the server (H4).
- **Reconnect:** `Hello` with the last revision → the missing news, in order → everything else. Requests without an answer are sent again. If the client's revision is below `floor`, or the epoch differs, or more than 4 MiB of news were missed: `Reset`. If the client knows a revision, a push or a session that the server never had, the storage was put back and nobody said so: the server then does what `restored()` does. The client then loads everything anew, tells Linux to forget everything, and keeps its unsent changes. If nobody speaks of it, a file number may be given to a second file before such a client comes; what a machine had unsent for the first one then becomes a new version of the second, whose own contents go to the history. So the host has to say it.
- **A session number fences the past.** Every `Hello` names the last one and gets a new one, stored with the client and with the socket. An event of an older session, also one that waited for the bucket meanwhile, does nothing. After any wait, session, permission and duplicate are checked again. A failed send closes just that socket, never interrupting delivery to the others. The Worker also closes a socket rather than queue more than 8 MiB for it or 48 MiB across the object (`bufferedAmount`); a single synchronous burst counts too.

- **Which session a client may come with.** Its `Welcome` may have been lost, and an old `Hello` of its own may arrive after a newer one. So the server takes every session from the last one that the client has *used* on. Therefore a client puts a new session on its disk before it says anything in it, and says something at once (`Credit`, if there is nothing else).

**Two machines with one journal** (a copied VM). A session older than one that was used since, or a push number that was applied with another hash, gets `Refused: copied`. So does a client that missed two restores in a row: which of its pushes the server knows can't be told any more. A machine with nothing unsent takes a new client id by itself. One with unsent changes can't know which of them the other machine already sent: it stops taking writes, says so in the status, and waits for the host program's `retry` (send them as a new client) or `discard` (B4, A7).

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

`was` and `over` say which file: its ino, the version of its content, and whether this was its only name. No `over` means that nothing had the name. If the client itself removed what was there or moved it away, in a change that the server hasn't answered yet, `over` still says what that was, marked `gone`. For the server the name may never have been free: the removal did nothing because somebody had edited the file, or another file came there at once. What comes there now is a save over it (C2), and `gone` tells from when. The version matters as much as the ino: saving by rename over a file is a save like any other (C2). The only name matters because a file found at another name was moved only if it had no other name before.

**Fresh** (C3): the state that the change started from was still there at most 10 seconds ago, by the server's clock. If it isn't fresh, what is there stays, and what comes from the old state loses. What counts is when that state ended, not when the current one began: if one machine saves a file every 5 seconds for an hour, the hour-old edit of a machine that wakes up is old. The server finds the end by going back through the versions (or what the name pointed to), at most 10 seconds far. Only where a moved source once was it looks further back, through the last 1,000 changes of that name, to know whether the file ever was there. A state that only its own client ever saw has no end there, so the one it grew from counts: for a version with additions, any that has the first of them; for a rename whose source never had that name on the server, how long the file has been where it is. `now` tells the client that makes the change, the revision it becomes, and the first revision of the last 10 seconds.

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
| Attr | removed | stays removed; if a write or a rename of mine brings the file back, it has them (C4) | nothing |
| Rename | source moved elsewhere, once or several times | moves from where it is now | theirs stays; what counts is when it left the source |
| Rename | source is at my target already | nothing moves, also not the file that I meant to replace | the same |
| Rename | source removed | back, at my target | stays removed |
| Rename | source replaced by another file, also by removing and making it in one push | moves what is there now, and my next rename moves that on | theirs stays |
| Rename or Create, replacing X | content of X changed | mine takes the name, theirs → history (C2) | see below |
| Rename or Create, replacing X | X moved elsewhere | replaces X where it is now (C4) | the same |
| Rename or Create, replacing X | X lost this name, but it has others or is a folder | mine takes the name | see below |
| Rename or Create, where X was before I removed or moved it (`gone`) | X is still there, or another file was saved over it | mine takes the name, theirs → history (C2); a folder doesn't (C4) | theirs stays |
| Rename or Create, where X was before I removed or moved it (`gone`) | X lives on elsewhere, and another file is there | mine takes the name, theirs → history | theirs stays |
| Rename or Create, replacing X | X removed | mine takes the name that X had last | see below |
| Rename | target name taken by a file | mine takes it, theirs → history | see below |
| Rename | target is a folder, and it has something in it or mine is a file (C7) | nothing moves | the same |
| Rename | would put a folder inside itself (C8) | nothing moves | the same |
| Rename | target folder removed | folder comes back | nothing moves |
| Exchange | one of the two isn't there any more, or it would put a folder inside itself | nothing moves | the same |

- **A rename that loses its target name:** if it was replacing a file and this client alone wrote what it brings, under the name it had until now (a save), or if the file was made in the same push, that is a version for the target name → history, and its temporary name goes away. If not, nothing moves: also if somebody else gave the file that name after it was written, or added to it (C3).
- **Its last name may be taken by this very push:** somebody moved X there, and this client, not knowing that, put another file there. Then what follows X goes to the name that the change says, and the client's own file stays (C2). If another file has had that name for more than 10 seconds, it stays, too (C3).
- **A folder comes back** at its last place, with the folders above it. If a folder has that name now, it becomes an alias of that one, and what is in there counts from when it got there. If a file has it, the file → history.
- **What is removed or loses its last name** stays as a tombstone, with its content. What comes back takes its attributes from there. A file that was made but lost its name is one from the start, so a later change of the same client finds it.
- **→ history** always means: kept as an old version under the name it was meant for. Nothing is dropped silently, and nothing new appears in the folder.
- **A change that builds on one that lost** meets what won, and is judged like any other: what it started from ended when the winner came. A tombstone says if it is one because its change came too late (`late`). Then nothing brings it back, or an old file would return with the second write to it. But the file may have been in the tree until that change took its name away. For whoever edited it there, it was removed just now, so the edit brings it back, at the name the edit knows it by (C4). A write that loses only because its file is gone goes to the history and into the tombstone: if the same program gives the file another name next, that brings it back, with what was written.

An alias goes out with the news. Every client, and every later change of the client that made the folder, uses the folder that is there. A change that still calls it by the old number never saw it, so it doesn't remove, move or replace it if it has been there for more than 10 seconds (C3).

A folder's `mtime` and `ctime` are set by every change of its names, to the change's time. The last one counts, and they never conflict (C5).

**The client shows** its picture of the server's tree with its unsent changes applied on top by the same function, taking everything as fresh. So what a program sees is what the server will make of it, except when the 10 seconds have passed. When news touches something that unsent changes also touch, the client applies its unsent changes again from the start. While it has unsent changes, it keeps what news replaced, as the server does: a rename whose source was replaced needs to know by what.

## 6. The machine's disk

One folder per mount with nothing else in it, on ext4 or xfs. The guard locks the folder itself for as long as it runs (F6). It holds files of up to 64 MiB, each with a number that is never used twice: **journal files** hold unsent changes and must survive, **cache files** hold ranges of packs and may vanish, and **spare files** keep space in reserve. Five files are the least it works with, so `rosfs mount` refuses a `--space` below 320 MiB.

- A record is a header (version, kind, number of the file, place in it, lengths, two checksums), a head and data. The head of a change describes it, the data is what was written. So one file holds a change and its contents, and order on disk is order of events.
- **Records are chained.** The checksum of a header and head starts from that of the record before it. What comes back after a crash is the longest run of whole records (A3): what a power cut, a failed write or an earlier use of the file left behind never fits.
- **A reply goes to Linux only after its record was written** (not synced): it then survives a crash of RosFS (A2).
- The journal is synced once a second while dirty, after every 8 MiB, before each push is first sent (B4), and for `fsync`, by one thread that isn't the loop. Appending goes on meanwhile. The folder is synced when a journal file gets its name, a file joins the reserve, or one is removed.
- If a write to the journal or a sync fails, the mount process stops. Starting anew reads what the disk holds, not what Linux still has in memory.
- Records: writes and other changes, `Cut` (push number, hash, and the push's exact bytes without contents), `Done` (push number, revision) and `Identity` (epoch, client, session, ino block, credit). Each change also holds Linux's request number (section 9).
- **A journal file starts with a checkpoint**: identity, all unsent changes, the open push. Written data isn't copied: the checkpoint names the older file and place, and that file stays. The checkpoint is written into a spare file and synced; then the file gets its name and the folder is synced; only then may older files go. A new one is begun when the current one is nearly full, and **at every start**: a journal that was read is never written again. Recovery reads the newest one only, and never falls back to an older one.
- **A checkpoint always fits.** Up to 32 MiB it takes at most half a file, so a spare one is enough for it and for the records after it. The client keeps it below that: when all unsent changes and changed files without a name, without written data, take 24 MiB (about 100,000 changes), new files and writes wait and then fail with ENOSPC. Removing, renaming and attributes go on up to 25 MiB; the push that is on its way takes less than 6 MiB. Should it get larger all the same, it gets a longer file, also beyond the limit. If the disk has no space for that, the mount doesn't start until it has, and the journal stays as it is.
- **All files have their space allocated**, and one that isn't needed any more gets a new name and is used again. So it doesn't matter when other programs fill the disk. Space is given back only for a lower limit, or when the cache is dropped (G3). The first start takes the smallest set, 5 files (320 MiB), or refuses. A lower limit is an error.
- **The cache never waits for a sync**: the loop writes downloads, and a sync among them took up to 1.6 seconds. So a power cut may leave a cache file with another length or without its name. The next start gives such a file its space, or removes it, before anything counts on it; and a file is synced, with the folder, when it joins the reserve, a change needs it, or a checkpoint counts on it. After each range Linux is told to begin writing it: left alone it collects much more and then stops whoever writes next, for up to a second.
- **The journal can't run out of space (E4).** Written data is taken only while there are two spare files and the cache has two of its own (spare ones count for it, too). If not, writes wait for pushes, then fail with ENOSPC. Records without data are never refused: removing, renaming and sending are what makes room again. They can't use up the last spare, because a journal file stays only for the data in it, so the next checkpoint gets the one in use back. While the disk is full, the client asks for one when more bytes became useless than it has to write, or when nothing is unsent. Making files, and writing past the end, wait too.
- **Downloads always find a place (E1)**, also when unsent changes fill the disk: the cache keeps two files, and the one begun last goes last, so about the last 48 MiB are always there. The one exception: every file of the cache has something that an unsent change needs. Then a checkpoint may help, or the next push. The mount process tries one checkpoint; if that doesn't help, the log says so, and whoever waits for the contents tries again until its time is up.
- **The cache** keeps what was downloaded, and what was uploaded, as ranges: `pack, offset, length → file, place`. Journal files don't serve as cache: a piece made by several writes isn't in one place there, and after a restart nothing would know where it is. Uploaded bytes are therefore written a second time.
- At start only headers are read. A full cache file ends with an index of its ranges: 10 GiB in ranges of 32 KiB are found in 0.3 seconds instead of 49.
- A piece is checked against its hash before its first use in each run (E2). A bad one is forgotten.
- Making room takes whole cache files, the least recently used first, never one that an unsent change needs (A6). It loses its name before anything is written over it, so whoever reads it looks afterwards whether the name is still there (E2). A change may only count on a piece that is on disk, and that was checked in this run: one that a power cut tore looks good until then. The store knows of each file up to where it is synced, so what is written meanwhile doesn't make anybody wait again. The file stays until a checkpoint does without it.
- **Of each piece one copy counts (A6).** The parts of a pack that follow the first window bring also what is here already. What was checked, or what a change needs, stays where it is and isn't written again: the new copy wouldn't be on disk yet, and after a power cut the newest copy counts. A cache file that was read at a start is never written again, as with the journal: the same range has the same header each time, so what an earlier run left behind it could fit once more.
- **A failed sync ends the mount process**, whatever file it was. Linux tells only one caller, so the same thread syncs journal and cache files, one after the other: a late sync of a cache file could otherwise take the error of the journal file that it has become. Before the process stops, the store drops the file from Linux's memory, or the next start would find there what the disk doesn't have.
- An unknown version, record kind or file name: refuse to start, touch nothing (F7). In a cache file, what can't be understood just isn't cached.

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
- **`fsync`** cuts everything unsent if that has at most 1 MiB to upload. Otherwise it cuts what `tree.ahead` picks: the changes of that file, what made or moved the folders above it (A4), and everything these depend on. A node knows only its last name, so for a file with several names every rename of a folder goes along. Two changes depend on each other if they share an ino or a name, if one makes, removes or replaces a folder in which the other changes a name, or if both move a folder into another one. For a folder, the changes of the names in it count too. Sending these first gives the same tree, except that a folder's own time may be that of an overtaken change. It goes ahead of a cut that is still uploading (B3), and its own uploads don't wait for the ones that are running; only a cut without a number can be overtaken. Cuts that together have no more left to upload than itself stay in front, so a large file doesn't overtake a small one that somebody else is saving.
- Contents are uploaded first: up to 1 MiB travels inside the push, more goes to the bucket through upload links, 8 at a time. Uploading starts before the cut.
- Then the cut gets its number, the `Cut` record is synced, and the push is sent. **One push is open at a time.** It is sent again, byte for byte, until answered. If the answer is a refusal that isn't for good (a pack has died meanwhile), that number was not used and is taken for the repaired push.
- **`fsync` answers** when the news of every push that covers it has arrived. A version that went to history counts as saved. A file that was deleted is saved by definition, and never comes back for it (A4).
- **Refused for good** (access revoked, copied journal): everything stays in the journal, the reason goes into the status, new changes fail with EROFS, until the host program says `retry` or `discard` (A7). What is discarded isn't saved: every `fsync` and `sync` that waits for it fails, and so does the next `fsync` of each file that lost something.
- **A server of another version isn't a refusal** (F7). After a deployment the old one may go on answering for a while. The client keeps everything and asks again by itself, 0.2 to 10 seconds later like after a lost connection; meanwhile the status says why.
- **Space (A8)**: the server gives each client credit: how many bytes and files it may write beyond its last applied push. The client counts every accepted write against it before answering. The server reserves what it gave, and never takes back what the client may have used by now. Most machines need little, and many are thrown away without a word. So a client starts with 1 GiB and 20,000 files, and gets four times what its last push brought if that is more, but never more than 1/64 of what nobody has or was promised. Only when it asks because something doesn't fit, it gets a quarter of that. All this up to 64 GiB and 200,000 files. The host program's own writes get only what no client was promised. A client that is away keeps its reserve until somebody needs the space, and for 10 minutes in any case; what it brings later is accepted all the same. With its credit a client hears what else is free, which is what `df` shows. When it runs out, writes wait for the running push; if the server has nothing more to give, they fail with ENOSPC. So an accepted change always fits. All limits are the client's to keep, and the server accepts twice as much, so that two merged additions, and what conflicts bring back, always fit.
- **Extent lists stay short.** When a stretch of a file (1 MiB, or 1/1024 of it if that is more) has over 16 extents, or its end has 16 small ones, the client uploads that stretch again as one piece. It does so after a push of its own, one stretch at a time. Nobody waits for it and nothing is sent just for it: the next change of the file names the new piece, with the same bytes. At the end of a log only the last extents are joined, back to one that is larger than all after it, so a byte is sent again a few times and not with every line.

## 8. Contents in the bucket

- The server gives a pack its number, and no number is ever given out twice, not even after a restore (B10). Machines name contents by that number alone, so it counts from the clock, 1,024 for every millisecond since 1970: then it stands for nothing else even if the storage is put back and nobody says so (A1). The rest of the key keeps contents apart if the clock was wrong, too. The key is `<prefix>/<number>-<sha256>`. An upload link is signed for exactly that key, length and SHA-256, so the bucket refuses anything else (A1).
- **Contents that come with a push** are put there by the server itself. So that nothing has to be written before that upload, the server takes 2 packs ahead whenever it applies such a push, rows and all, from its second one on: a server that is woken for a single save would only leave them behind. Their keys have a random number in place of the SHA-256. A server uses only those that it took itself, and gives up those that an alarm or a restore got to first; what nobody used ends like any upload.
- A push may refer to a pack only once the server has seen it in the bucket with the right size (`HEAD`, tried again for a while since a bucket may be slow to show it). Then, in the transaction, session, permission, duplicate and pack state are checked again (G1).
- `live` counts what needs a pack: files, old versions that no later version of the file shares it with, and keeps. At 0 it is marked dead in the same transaction. Dead packs can't be used by new changes: the client is told and uploads again. No link to one is given any more, and the last one ran out long before the object goes. A day later an alarm deletes the object, then the row (A11). So whoever recovers the storage to an earlier state can undo that for a day, and nothing is missing, even if nobody told the server of either. Uploads that no push used die after a day. What isn't due when the alarm rings waits an hour at least, so that many small things end together, and no alarm is set when nothing is left.
- The hash of a pack is checked by the bucket, the hashes of the pieces in it are the client's word. A client that lies about them makes only its own file unreadable.
- **Keeping what an unsent change needs (A6).** An edit in the middle of a file still needs the rest of its old content. What of that is in the local cache is pinned there until the push is through. A change waits until that is checked and synced, as a request waits for a download: the loop goes on meanwhile. Reading and sending don't wait for a sync. If something is missing: files up to 4 MiB are loaded whole first; for larger ones the client sends `Keep` and accepts the edit once the server has answered. Another `Keep` adds to what is kept of the file, because older unsent changes may still need the older version; beyond 200,000 packs for one file it is refused. No push ends a keep, so a program can go on adding to a large file while its last addition is on the way. The client says `LetGo` when nothing unsent of the file is left. There is no answer, so it says it for all files, too, the first time that nothing is unsent after it connected. `Bye` ends all keeps, losing access none (A7). A client that never returns is forgotten by the host program.
- Download links last 15 minutes, and say so as a length of time, because the clocks of client and server may differ. They work for one pack and are given only for packs of this filesystem to a client that may read it (G3, G4). **Access is per filesystem, history included.** A download that finds nothing is tried again for a while.
- **Loading.** Files made together lie together. A piece that a program waits for brings its window of 1 MiB with it; a piece across the border of two windows comes alone. The second time that a pack is needed, the rest of it follows in parts of 4 MiB, which come when nobody waits for anything else. Windows and parts start at fixed places, whatever order a program reads in. A part may bring a window once more; waiting for the whole pack instead took longer. At most 16 loads run at once, what somebody waits for first.
- **Ahead of a program (H1).** One that reads a file from start to end is kept up to 32 MiB ahead of. One that reads file after file is kept 4 packs ahead of. The client sees that when a program first reads in a pack of which all is coming: if one of the 3 nearest files on one side, in the order of our listings, was read, the packs of the next files on the other side are loaded. It looks at every folder above the file, from below, up to the first in which this doesn't hold: a search in one folder doesn't load what is around it, and files read here and there bring nothing else along.
- **Loads of one pack that fail together are one failure**, or the pause before the next try would grow to 10 seconds at once.
- **A silent connection.** A program may wait for a download that somebody else began, so one that hangs would hold it up. After 2.5 seconds without a byte a download is given up, and the same thread asks for it at once over a connection that nobody has used. That second try has the usual patience of 30 seconds without a byte: if the bucket itself is slow, it costs 2.5 seconds and nothing more. The log says so, and also what a request has been waiting for after 3, 6, 12 seconds and so on.
- **After a restore from a backup** the history is cut to the last 30 days by age, since contents that died earlier may be gone from the bucket. Current files are safe unless the history had been shortened for space. Packs from before the restore are looked for in the bucket again before a new change may use them. All numbers go on from the clock as above, so a later restore has higher ones than an earlier one, unless the clock was set back between them. If it was set back to before the backup, a bit of luck keeps two restores of it apart. What a machine had unsent then never names something else, and is never refused for good (A7): if the storage doesn't know its contents, they are uploaded again. A file for a folder that this storage never had, or a save of such a file, is kept as a version that lost: `lost` lists it with as much of its path as is known, and `restore` brings it back by its number to another place. The restored state gets a revision of its own. Revisions between the backup's last one and that one never were, and asking for one of them is an error (B10).

## 9. Linux

Protocol 7.40 (Linux 6.9 or later; we test on 6.12). Mounted with `nosuid,nodev,default_permissions,allow_other`. Everything keeps its place in Linux's caches until we say otherwise.

- **Timeouts are a day.** A missing name is cached too.
- **News that overtakes an answer (B7, B12).** Between our answer and the moment the program that asked takes it, Linux may hear of a change. It compares most answers with what it was told since it asked, but not all:
  - Attributes in the answer to `LINK`. These are good for no time, so whoever wants them asks again.
  - Older versions: those to `SETATTR`, and any about a file that Linux drops between the answer and the program taking it, and with it what it knew about its age. Complete are 6.12.110, 6.15.5 and 6.16, each with what follows it in its series (`fuse.compares`). On all others, and if in doubt, all attributes but those from `GETATTR` are good for no time. That costs a request more for each file, never a wrong answer, so a fix that a distribution took over without a new version only costs time. The log says at the start which way it is, and the status has `careful`.
  - A file it doesn't know yet. A notice about that is lost (ENOENT). If an answer gave Linux the file (`Core.refers`), the notifier expires the names under which it did, as the notes have them, and then tells the file again. Expiring a name waits for the folder's lock, and the program holds that until it has taken the answer. For the same reason a file's notice comes after its name's when everything is forgotten.
  - A file opened by its number has no folder that is locked. But Linux opens only files that way which it knows already, because we don't set `EXPORT_SUPPORT`.
- Linux asks to make a file (`MKNOD`) only if it believes the name missing. If the name is there, because it just came from elsewhere, the answer is ESTALE: Linux then looks again, and `open(O_CREAT)` opens the file, or fails if the program insisted on a new one. EEXIST would reach the program.
- Answered ENOSYS, once each, and Linux then does without: `OPEN` (it opens by itself and keeps cached pages), `CREATE` (it uses `MKNOD` and opens), `FLUSH` (success), all xattr requests (not supported). **Never ENOSYS for `FSYNC` or `FSYNCDIR`:** Linux would report success for ever. Locks: the two lock flags aren't set at `INIT`, so locks work within the mount (D6).
- No write-back cache: a write reaches the journal before it succeeds (A2). `MAP_SHARED` works; its pages arrive as writes when Linux flushes them. If one can't be saved, for example because the disk is full, the program hears of it from `msync`, `fsync` or `close`, and the next `rosfs sync` fails once and says so (A5): a program that keeps the file open and calls none of them would never know. The note of it is in the memory file, so it outlives the mount process.
- **A page that comes back belongs to the version that Linux had** (C2). News may have replaced that before Linux was told. The client keeps each version until Linux has dropped its pages, and the page then makes a new version of the old one, never a mix with the new. Where the client can't know which one it was, because Linux read more since or the process was started anew, the write fails with EIO. After a new start that is every file that changed since the revision up to which Linux knew everything; it stands in the memory file that the guard holds.
- Flags: `EXPLICIT_INVAL_DATA`, `DO_READDIRPLUS`, `READDIRPLUS_AUTO`, `PARALLEL_DIROPS`, `ASYNC_READ`, `BIG_WRITES`, `MAX_PAGES` (1 MiB), `CACHE_SYMLINKS`, `HANDLE_KILLPRIV_V2` (which also stops a question per write), `NO_OPEN_SUPPORT`, `HAS_EXPIRE_ONLY`, `HAS_RESEND`. `max_background` is 65,535, so Linux never holds writes back on its side.
- **Listing (D8)**: `OPENDIR` is answered with `KEEP_CACHE` and nothing else. ENOSYS would also let Linux keep whole listings. It checks a kept one only when a program starts to read it, so a name removed meanwhile comes back. (Told to drop a folder's pages, it also drops a kept listing, but only one that has a page: ours always do, because they contain `.` and `..`.) Names and attributes stay cached. Entries are ordered by a hash of the name. The position is that hash (54 bits) and a number among names with the same hash (8 bits), so it is the same after a restart and on every machine. A name is looked up when the answer is made, never earlier.
- An `O_APPEND` write whose offset is the end of the file as Linux knew it, but not as it is now, goes to the end as it is now; Linux is then told to forget the file's pages.
- **Telling Linux to forget** (F1): eight threads take notices from a queue in memory (`fuse.Notices`) and owe Linux no answer. Delivering one waits for a lock that Linux may hold for long: a folder's during its `fsync`, a page's while it loads. So notices for one folder or file go in order, one at a time, and those for others pass them. "Delivered up to n" means that the lowest open one is above n. Nobody waits for that, except `wait` (B12). Until a notice is delivered, pages written back from a mapping belong to the version Linux still had, not to the new one. What a request itself causes in notices, the core says after its answer: Linux takes from the answer what became of a name, also of one that others have by now (B7).
- **Making Linux forget everything**: after a crash, a lost connection, a `Reset` or a revoked access. Linux has no call for that. `INVAL_ENTRY` on a folder drops what is below it, but not the names of open files and working folders; it also makes `getcwd()` fail in that folder and unmounts what is mounted inside. So before each answer, the shell notes the name (a missing one too) or file it lets Linux keep, in a memory file that the guard holds (`fuse.Notes`, `app/memory.blood`). To forget everything, each noted name expires (`FUSE_EXPIRE_ONLY`: Linux keeps it in place and asks before it uses it again) and each noted file loses its attributes and pages. A new mount process begins with that. The notes start anew once all is delivered, and at 64 MiB they are used up in the same way.
- An unlinked file stays usable while Linux refers to it (no `FORGET` for all its lookups yet): its content is pinned, and changes to it stay on the machine. If it was removed elsewhere, what isn't cached is loaded while the history has it, then reading fails with EIO (D2).
  - **Only the server says that a file has no name.** If just the unsent changes make it look so, because its own making hasn't arrived or others removed its folder, a write goes out like any other, and `fsync` waits for it. It stays here only if a program on this machine took the last name away, or the server said that it has none (A2, A4).
  - After a `Reset`, what the server said before doesn't count any more. The client asks for each open file without a name that programs wrote into; until the answer, `fsync` and `sync` wait, and a close forgets nothing.
  - **If it has a name again**, because a restore or somebody else brought it back, or our removal lost, what was written into it meanwhile becomes a normal change: an addition if programs only added to it, or else the whole file (C6).
- All threads share one heap. With one for each thread, as glibc has it, the threads that load kept 700 MB for ever. A second after the last pack went up or down, what is free goes back to Linux.
- Requests that wait (for a load, a download, a push) hold no thread. After 60 seconds without an answer they fail with EIO (F2), and so does a read whose contents are again and again not where they should be. `fsync` and `sync` wait as long as the connection is up.
- **An answer that Linux doesn't take** is a mistake of ours, and Linux says nothing more about it than EINVAL. `fuse.accept` knows what Linux 6.12 takes: sizes against the room asked for, modes, names, the entries of a listing. The shell asks it before each answer, and the auditor uses it too. If it or Linux refuses, the program gets EIO, the log gets a line with `BUG`, and everything else goes on (F2).
- **The auditor** (`fuse.Audit`) judges a recording of everything Linux and the mount said to each other: `rosfs mount --record FILE`, then `rosfs audit FILE` after unmounting. Every lab run does that. It checks that each request got one answer in time, that Linux takes it, reads up to the end of the file, listings, and what Linux still refers to. What others change it can't know, so the recording also says when the core decided to tell Linux of a change. From then on a name or size is unknown, until an answer shows it. An answer that differs from what the auditor knows is a fault: Linux wasn't told (B7). Messages to and from the server are recorded, not judged. What programs read and write is left out.
- **Lost connection (B8)**: noticed when the socket closes, when a ping stays unanswered for 10 seconds, or when the machine slept: the wall clock moved by more than half a second against `CLOCK_MONOTONIC` since we last looked. We look before each answer, once a second, and when Linux says that the clock was set (`timerfd`). `CLOCK_BOOTTIME` wouldn't do: while a virtual machine is paused from outside, it stands still too. The connection doesn't tell either: it survives such a pause, the server notices nothing, and what it sent meanwhile may come only with its next try, many seconds later. Somebody who sets the clock causes one new connection. From then on nothing is answered. If the client isn't caught up within 1 second, it also makes Linux forget all names, attributes and pages, so that programs come to us and wait. After 30 seconds they get EIO.

**All of a moment's work in the cloud (A5).** `rosfs sync` calls `syncfs` on the mount, which makes Linux write back every page changed through a mapping. It doesn't wait for those writes, and holds some of them back: while a write of the same page is under way, and while another program truncates or syncs the file, until that program runs again. No number of further requests shows whether there are any. What does: `close` takes the file's lock and returns only when every write of the file was answered. So the command

1. calls `syncfs`, then `statfs`: when that is answered, the loop has read everything Linux sent before;
2. asks the loop over the control socket for all files that had a write from a mapped page, a truncation or an `fsync` since the last sync, opens each by its number (`open_by_handle_at`) and closes it;
3. asks the loop to bring everything into the cloud, which answers with the revision.

It never calls `fsync` on the root: Linux would hold the root's lock until the push is through. What remains is a thread that Linux stops for the whole length of a sync within the few instructions between two locks of its own `fsync` or `truncate`; 307,000 syncs in 6 minutes, 4 of them under loads made to hit it, didn't.

**The guard (F3, F4).** `rosfs mount` opens `/dev/fuse`, locks the folder of section 6, mounts, opens this connection's `abort` file, and starts the mount process, which inherits the descriptor. It does nothing else, so it has nothing to crash on.
- **The mount process has ended when its loop has**, which the guard sees from a pipe. The process itself can last longer: one of its threads may wait for a folder's lock, whose owner waits for an answer from the next mount process. Not even SIGKILL ends such a thread, so the threads that tell Linux to forget let go of that pipe. When the folder was unmounted, and nothing is unsent, the loop says `Bye` to the server and waits up to a second for it to hang up. With something unsent it doesn't: that needs its keeps the next time (A6). Then it says on the pipe that it ends, as its last word; an end without it is a crash, whatever the exit status.
- If the mount process dies, Linux's connection stays, because the guard still holds the descriptor. The guard starts a new one, which reads the journal, makes Linux forget everything, and sends `FUSE_NOTIFY_RESEND`: Linux then sends every unanswered request again. Open files and working folders keep working.
- **The loop stays awake for a moment.** It takes up to 32 requests in a row, and goes to wait only after there was none for 10 µs: a program often asks again right after an answer, and falling asleep and being woken takes longer than that. Between reading a request and answering it, it looks whether the machine slept (B8).
- **Requests that waited are served one per step.** Whatever wakes them only notes that they are ready, and the loop hands in `Next` until none is left. So before each one it can look whether the journal has room for 1 MiB more, however many programs wrote while there was no connection, and it knows which request is being handled if the process ends.
- A request that is sent again (its number has the highest bit set) may already have been carried out. The numbers of the last 1,000 changes are in the journal, so the answer is worked out from what is there without doing it twice. Numbers count per connection, and a new mount starts a new count.
- **A request that ends the mount process** would come again and end the next one, for ever. So while a process handles a request that was sent again, the number of that request stands at the start of the memory file with the notes, also when it had to wait and is served later. A new process that is sent the request it finds there refuses it with EIO: two have ended on it (F2).
- **If no process lasts**: the first one that can't even start ends `rosfs mount` with an error and leaves the journal as it is (F7). Later, a new process follows every one that ends. Once none has lasted 10 seconds for a whole minute, a stand-in takes the mount. It makes Linux forget everything, answers every request with EIO (F2), and `status` says why the last process ended (F5). `rosfs retry` starts a real one again. The folder stays mounted all the time: otherwise programs would go on in the folder below it, where nobody sees what they write.
- The mount process reports once a second how long the oldest thing has been waiting that the network has no part in: a read that a disk thread owes, or a request older than the minute within which the core answers everything but `fsync`. The time a machine sleeps doesn't count. No report for 20 seconds, or an age over 20 seconds: the guard kills it. If three new ones in a minute don't help, it ends this one connection through the `abort` file it opened, never another, and mounts anew.

## 10. For the host program

**Server side**, as a library in the host's Durable Object: `new RosFS({storage, sockets, bucket, authorize, limits})` with `connect(socket, who)`, `message`, `close`, `alarm`, `restored()`, `forget(client)` and `call(who, request, data)` for files without a mount. `request.do` is `list`, `stat`, `read`, `write`, `remove`, `rename`, `mkdir`, `history`, `lost`, `restore` or `status`. Only the host itself calls with an empty `who`. All tables start with `rosfs_`. `authorize(who)` is synchronous, runs inside the transaction, and answers `read`, `write` or nothing. When access ends the host calls `revoke(who)`, which tells the clients (`Refused: revoked`) and closes the connections (G3).

**Calls without a mount** are worked out from the rows and applied as one push of client 0, so they always meet what they expect, and everybody gets the news. A write goes to the bucket first and is worked out anew after that. Requests and answers are JSON, with the bytes of names as the characters U+0000 to U+00FF. A machine passes the same calls on with `Ask`, except `write`.

- `list`, `stat` and `read` take `rev` to look at the past. `read` answers with stretches and links, not with bytes.
- `history` says what a path was, also through folders that were replaced since: which version from which revision until which. `lost` lists what lost, wherever it was meant to be.
- `restore` makes a path as it was at a revision, with all that is in it, and touches nothing else (A10). It changes only what differs, so doing it twice changes nothing. Folders above that are gone come back. With `to` it makes a copy instead; with `lost` and `ino` it brings back a version that lost. Files that had several names get them back. One call changes at most 20,000 files and folders and 500,000 extents, as much as a push, and compares at most 200,000 names, then and now: more would not surely fit into the memory of a Durable Object. A larger call is refused and changes nothing; the folders in it, or its files, come back one at a time.
- `status` tells the server's revision and the `floor` of the history, among others. Whoever wants the floor asks for it: it moves without news, so a machine never repeats an old one, and says "unknown" without an answer (A12, F5).

**One event is one transaction.** The server core handles an event inside `transactionSync`, and its messages go out after that has returned. If it fails, everything is undone, nothing is sent, and the WebAssembly instance is thrown away. It keeps nothing in memory that it can't lose, except pushes waiting for the bucket, which clients send again.

The host contract is in `worker/README.md`, the WebAssembly boundary in `worker/lab/LAB.md`. Session numbers are unique across clients within one filesystem, so a send can name a socket by session alone. The host accepts hibernating sockets, reserves their attachments for principal and session, supplies a way to enumerate them and arranges automatic `ping`/`pong`. After point-in-time recovery the host must run `restored()` **before** serving clients: restoring SQLite also restores its old epoch (B10).

**On the machine**: `rosfs mount`, `unmount`, `status` (JSON: healthy, connected, revision, unsent changes and bytes, refused and why, history floor, `careful`), `sync` (prints the revision), `wait REV`, `history`, `restore`, `retry`, `discard`. They talk to the mount process over a Unix socket, `/run/rosfs/HASH` with the hash of the folder's path: one line there, one line of JSON back. While one mount process follows another, a command waits up to 5 seconds for the next. If it doesn't answer within 5 seconds, the status is `unknown` (F5). `rosfs mount URL FOLDER --state FOLDER --token FILE [--space BYTES]` takes the token from a file, because every user of the machine sees a program's arguments. `rosfs serve` is the server in the same program (`pkg/serve`), and `rosfs --version` says version, protocol and commit. `rosfs_serve` (`app/serve`) is the server alone, for macOS, where the mount can't be built, and for tests.

- `history` and `restore` are the server's calls of the same names, passed on. `restore` first brings what this machine has written so far into the cloud: sent later, it would undo what was brought back. Then it waits until programs here see the result (A10). If the connection breaks meanwhile, the caller gets an error and doesn't know whether it was done; doing it again changes nothing.
- `status` asks the server for the floor, and says "unknown" if there is no answer within 2 seconds.
- Whoever hangs up is no longer waited for: once a second the mount process looks who is gone.

**Connecting again**: the client waits longer after each failed try, up to 10 seconds, and tries at once after the machine slept or got a new address or route (from Linux over netlink). The same reason for a lost connection is logged the 1st, 2nd, 4th, 8th time and so on.

## 11. How it is checked

- **The world** (`spec/world`): the real client cores and the real server core, with everything around them made up: programs, Linux's caches and locks, disks, connections, the bucket, a clock. Everything that can happen is an act, and nothing happens without one, so a run is a list of acts that can be done again exactly, made shorter and sent to somebody. The judge works from its own record of what programs were told, never from `tree.apply` or anything the cores say of themselves, and names the rule that broke. Whatever was accepted must be in the server's tree, in its history or in the client's status once all is calm.
  - **Random runs**: up to three machines, few names, tiny limits, all failures, everything from a seed. `world random FIRST COUNT STEPS` shows of every kind of failure the shortest run; `world seed SEED 'ACTS'` shows one act by act, `loud` in it also what happens by itself. A thousand short ones are part of `tools/check`, long ones run on a box.
  - **Every order** (`models.blood`): small worlds for the rules where order is everything, each with its bounds.
  - `known_tests.blood` lists runs that break a rule for a reason its owner knows. Each must fail until that is mended.
- **The SQL layer** must behave like the in-memory one: the same random events, the same answers.
- **Planted bugs** (`spec/bugs`): one or more small patches per rule. `tools/bugs` applies each, runs the check named for it, and demands that it fails.
- **Lab**: see `lab/README.md`.
- `docs/CHECKS.md` lists for every rule: where the code keeps it, its checks, its planted bugs.

## 12. Limits of 0.1

File 64 GiB; 20,000 extents a file; name 255 bytes; link target 4,095 bytes; 10 million files a filesystem (also bounded by the server's space); 50 connected clients; 20,000 changed files a call of the host program (section 10); Linux on x86-64 and arm64; mounting needs root. No extended attributes, ACLs, device files (pipes and sockets work), access times, or hole punching. One machine at a time should use a given database or git repository for writing. If machine B moves Y onto the name a, and machine A, which hasn't heard of it, puts a new file at a and then saves Y under its old name, that save follows Y to a and A's new file is only in the history; this can happen only if A's two changes go in two pushes, the second made before the answer to the first, and B's move is at most 10 seconds old.

A file that is open but has no name any more doesn't survive a crash of the mount process: programs that have it open get EIO or ESTALE from then on, and SIGBUS in a mapping (F3). Its changes are for nobody but them, so the journal doesn't have them, and only Linux knows whether somebody still uses it.
