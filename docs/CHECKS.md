# What checks each rule

For every rule: where the code keeps it, what checks it, and what no check covers yet. The planted bugs of a rule are in `spec/bugs`; `tools/bugs --list` shows them with their rule, and each names the check that must catch it. Add to this file in the same commit as a check. The commit numbers named here are from before the publication: the published history has others.

- **world** is `spec/world` (DESIGN, section 11): the real client and server cores in every order (small models) and in long random runs. Its judge never uses what the cores compute. The words after it say what the judge compares. What must be made again after a restore it works out itself (`restored.blood`), and compares it with what the machine showed at each path (`after.blood`). Accepted odd ends have names (`kinds.blood`, DESIGN section 12).
- **server**, **tree**, **client**, **disk**, **fuse**, **net**, **wire**, **serve**, **s3** are the tests of those packages, with words from the test's name.
- **app** is `app/tests` (real mounts on a box), **worker** is `worker/test`, **memfs** is `spec/memfs/tests` (what Linux does).

## A. Nothing gets lost

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| A1 | `server/bucket`, `server/server`, `s3/s3`, `serve/server` | world: contents of every applied push are in the bucket, byte for byte. server: any order, every order of four, no key twice, a recovery undone. s3: binds the exact. serve: A1. worker: bucket. net: what RosFS needs from a bucket (live: a real one, each point by its name; which ones and when: SELFHOST). By hand, with real mounts: `lab/bucket` | a bucket that stores bytes with another SHA-256: nobody notices before they are read. For 0.2: the server tries that once with a small object when it starts, and refuses such a bucket |
| A2 | `client/linux`, `disk/journal` | world: an answered change has a record, and one older than a second is on the disk. A crash closes no file: what was written into one without a name arrives if it gets one again. One machine alone leaves exactly its programs' names on the server. disk: a mount stopped at every step. client: whatever breaks; taken (an open file whose name others took: seven ways, before and after the news, with a crash, and closed right after the write). app: killed, burst, twins. server: a recovery undone | world assumes that a finished sync is kept; disk checks that |
| A3 | `disk/format` | world: after a power cut at any record, nothing arrives that no program did, and nothing before something it needs. disk: failed appends. client: whatever breaks, whatever others | |
| A4 | `client/sending`, `client/core` | world: whoever waits while the host program discards is told, and so is the next `fsync` of each file. When `fsync` answers, content, names and folders are in the server's tree or lost to a later change, and after a restore that cost pushes, the first one of the root fails. In the end every open file can still be written and saved. tree: ahead. client: cases; taken; whoever waits or asks next (after a restore); whatever others do: nothing in or about it from before the call is still unsent | `msync` and synchronous writes: app only. After a restore, `fsync` of a folder other than the root: client only |
| A5 | `client/core` | world: `sync` answers with a revision that has all, fails once after a loss, and never without a reason that the status shows. client: cases; whoever waits or asks next (after a restore). app: mapped, full, old. server: any order | |
| A6 | `client/stock`, `client/loading`, `server/push`, `disk/cache` | world: contents of an unsent change are never gone. server: any order. disk: a mount stopped at every step. app: raced, leaving | |
| A7 | `client/core`, `client/sending`, `server/push` | world: refused changes stay, new writes fail, `retry` sends them, `discard` ends them, each at any time. client: cases. server: a recovery undone. app (on Linux): reader | |
| A8 | `client/linux`, `client/outbox`, `server/push`, `server/calls` | world: the server refuses nothing that was accepted, also with room for a few files only. Whoever may only read is told so when it comes and whenever that changes, and from then on changes fail with EROFS and aren't in the journal. What a client shows because something is gone for good is compared with what the server then has. server: space runs out, a thousand machines, whoever may only read. client: whoever may only read (each kind of change), whatever others do (its rights change meanwhile). serve: a changed token file. worker: example. app (on Linux): leaving, full, reader. disk: full of unsent | world doesn't judge an error that comes too early |
| A9 | `server/tx` | server: any order, a folder that a restore took away. serve: what is due after a restart | world: only that what lost is in the history |
| A10 | `server/plan` | world: `rosfs restore` of a file or folder, in its place or under another name, while another machine changes it: in every order (the small models `brought` and `brought-to`) and in random runs. server: A10. app: past. tree: every pair | |
| A11 | `server/bucket`, `server/rows`, `client/loading` | world: no pack is deleted that a version needs. server: any order, every order of four. serve: what is due after a restart, also where the database couldn't be opened at first | |
| A12 | `server/push` | world: the history stays under its limit once nothing is promised, and no write is refused. server: any order; a file that lost its name takes hardly more than any other | |

## B. Everybody sees the same

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| B1 | `server/push` | world: revisions rise by one, news come in order. server: any order. client: cases, a file that is closed | |
| B2 | `server/push`, `serve/fs` | world: a push is applied whole or not at all, and touches nothing else. serve: B2. worker: sockets | |
| B3 | `client/sending`, `client/outbox`, `tree/ahead` | world: nothing arrives before an earlier change that it needs. client: whatever breaks. tree: ahead. server: any order | |
| B4 | `client/record`, `client/sending`, `server/bucket` | world: no push applied twice, none that wasn't sent, across crashes and restores. server: any order, who was forgotten. client: whatever breaks. worker: replay. serve: 50 concurrent clients | |
| B5 | `client/picture` | world: every answer is the server's tree with the unsent changes on top. client: whatever others | |
| B6 | `client/picture`, `client/linux` | world: the same, with Linux's caches between. client: a normal folder | |
| B7 | `client/linux`, `client/loading`, `client/news`, `fuse/reply`, `server/server` | world: what Linux keeps is right, or a notice about it is on its way, also if a program comes late to an answer that has the attributes of a file (ten small models, from `linked` to `linked-dies`). client: no notice before the answer that it belongs behind, a rename of two names of one file. app: raced, twice, untouched, overdue (a program comes late to the answer to its `ln` or `mknod`). fuse: good for no time, the last file that an answer made. worker: pressure, sockets. serve: slow client | memory-mapped files: app |
| B8 | `client/news`, `client/core`, `fuse/notes` | world: a second after a connection ends Linux keeps nothing, and nothing is answered before all was heard. app: late, hopeless, slept, jumps, filled. fuse: everything is forgotten. memfs: notices | |
| B9 | `client/news`, `server/server` | world: whoever comes back late sees the same in the end (B11). client: cases | |
| B10 | `server/server`, `client/news`, `serve/fs` | world: numbers aren't used again, the status counts lost pushes, unsent changes win over what was put back. server: a recovery undone, nobody spoke of it, said several times while others join, nobody taken for a copy. serve: B10. worker: restore. tree: cases by hand. client: a machine that came after the backup, with something unsent or not, and then a storage that knows it again | a file number given out twice after a restore nobody speaks of isn't counted (DESIGN, section 4) |
| B11 | all | world: once all is calm, everything is sent and all machines show the server's tree. client: cases (written into a new file whose folder was gone) | |
| B12 | `client/news`, `fuse/notes` | world: when a revision is said to be visible, Linux has nothing older, also if programs wait for other revisions and hang up. client: cases. app: mapped, raced, filled | |

## C. When two change the same

`tree/apply` decides, `client/picture` predicts it. **tree** tries every pair and every triple of changes against a table. The world compares contents, names and modes with what programs did, whoever computed them.

| Rule | Checks beyond that | Not covered |
| --- | --- | --- |
| C1 | world: nothing arrives that no program did. client: restore | |
| C2 | world: the last save has the name, and what lost is in the history. So is what is written into it after that, unless a program on the same machine removed the file. After a restore, what a machine showed wins. app: old, dropped (a page that comes after Linux has dropped its version), flipped (contents that were away and are back). client: cases | owner and group; the time of a file only as far as programs see it; the case that stays open before Linux 6.16 (DESIGN, section 9). It is real: on 6.12 a file was mixed in 4 of 4 tries, when the program with the `fsync` or the new size got no processor until another machine had saved |
| C3 | world: what others did over 10 seconds ago stays. client: after every event, what is shown is what the server's tree, the unsent changes and `fresh` make of it | |
| C4 | world: only what its remover saw is removed, an edit brings a file back. client: cases | |
| C5 | world: names nobody else touched are as their program left them. client: restore | |
| C6 | world: joined additions, each once, in order. client: cases | |
| C7, C8 | world: full folders stay; no loops, as every name has a way to the root. client: restore (C8) | |
| C9 | world, with B11: a client never keeps what it only predicted. server: any order | |

## D. Like a normal folder

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| D1 | `client/linux` | world: a name that is there is never missing. client: whatever breaks | |
| D2 | `client/linux`, `client/news` | world: an open file without a name stays as it was, and a program gets EIO or ESTALE only for a reason that README, USE.md or DESIGN names (`world errors FIRST COUNT STEPS` counts them). client: cases, nameless, taken. memfs: notices | |
| D3 | `client/linux` | client: cost. server: files in very many pieces. memfs: notices | |
| D4 | `client/linux` | client: cases | |
| D5 | `sql/sql`, `server/calls` | wire. tree: a normal folder. sqlhost. fuse: names that are too long | |
| D6 | `fuse/reply` (Linux keeps the locks) | app: locks | |
| D7 | `client/linux` | world: reads give all bytes up to the end. client: cost. memfs | |
| D8 | `client/names`, `fuse/reply` | world: a listing in pieces has each lasting name once. client: list. memfs: listing | |

## E, F. Loading, and staying alive

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| E1 | `client/linux`, `disk/files` | world: reads give the right bytes or an error. disk: with a disk full | |
| E2 | `disk/cache`, `net/http` | disk: a piece is compared, a check that comes late. net: adversarial server | world's cache can turn bad in a power cut only |
| E3 | `client/linux` | world: a listing fits one revision. client: whatever others. server: any order | |
| E4 | `disk/files`, `disk/journal`, `client/linux` | disk: full, the reserve, a mount stopped at every step. client: cases. app: full | world has no full disk |
| F1 | `client/event`, `fuse/notes` | fuse. client: cases. memfs: notices. app: announced | |
| F2 | `client/line`, `client/core`, `serve/server` | world: one answer for each request within the limit, no circles. fuse. client: cases (loads that fail together), restore (numbers of a folder that was made anew never lead back to themselves). app: unreadable, faulty, away, stuck, hung, hopeless, woken, quiet, lost (contents that are never found). net: a peer that reads nothing | |
| F3, F4 | `app/guard`, `app/owner` | app: stuck, killed, faults, bereft; both.py by hand. memfs: crash. client: restore | |
| F5 | `client/core`, `app/guard` | world: the status is asked whenever time passes, and at the end. client: cases. app: status, announced, brimful, filled. serve: each trouble once a minute | the number of unsent bytes: client only |
| F6 | `app/owner`, `disk/files` | app: bereft. memfs: crash | |
| F7 | `disk/format`, `wire/wire`, `client/record` | disk: F7. client: a server of another version, journals that older versions left. server: a Hello from before, what older servers stored, options nobody knows. wire: room for later. client and server: every second machine meets a later version. app: unreadable | |

## G, H. Access and cost

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| G1 | `server/server`, `serve/tokens` | server: any order. serve: G1. worker: sockets | |
| G2 | `server/push`, `serve/tokens` | server: any order, links only. wire. serve: G2. worker: bucket. client: every simulation, no new file has a number that another client was given | more new files than numbers after a real copy: 9 and 11 files with blocks of 8, never 65,536 |
| G3 | `client/core`, `disk/cache`, `server/server`, `serve/tokens` | world: who may still read stays connected when its rights change. client: cases. server: any order. serve: a changed token file. net: TLS | |
| G4 | `server/server`, `serve/store` | server: links only. serve: G4. worker: host | |
| G5 | `server/calls`, mount options | app: rights, untouched | |
| H1 | `server/read`, `client/loading`, `app/work` | server: any order. client: cases (packs before a program needs them, both ways). app: quiet. lab: measurements | loading ahead from file to file: world hardly gets there, 1 run in 3,000 |
| H2 | `fuse/reply`, `disk/cache` | app: cached (3,000 small files and a large one: nothing goes to the server or the bucket the second time, nothing to the bucket after a new mount, and less than 3 times as long as ext4) | |
| H3 | `client/sending` | app: seen (300 changes of five kinds, contents included, against the times in DESIGN, section 7; stricter with a server on the same machine) | against a server that is far away: by hand only, with `two.py URL TOKEN-FILE seen` |
| H4 | `server/server` | server: soon sleeps. client: who may only read | |

## Open, rare

Runs of the world that still break a rule. An accepted write that is gone from everywhere without the status saying so, a false "saved", or wrong contents shown as current stops a release; such lines say so. What needs a restore of the server first stops it only if it comes up more often than about once in 500,000 runs. The rest is worked off for 0.2. `spec/world/open.txt` has the shortened events of each (steps, seed, rule, events): `world check SEED 'EVENTS; settle'` shows it, and `world seed` step by step. **Take a line out here and there when these events are clean**, and only then: another client makes other steps of the same seed, so a clean seed shows nothing.

**Which runs count.** Seeds that somebody has run before show only that nothing came back: everything found there has been mended. How often a run fails is said only of seeds that nobody has run. Look at the ranges below before you choose some, and write yours down before the run.

**The final series for 0.1.** Five of them so far, each on seeds that nobody had run, but for one part. In each, main and the commit of an earlier state had the same judge, that of main. "Failing" counts known kinds too.

| Main | Before | Seeds | Steps | Runs | Failing before | Failing on main | Of these known kinds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 9d7eb17 | f422571 | from 300,000,000 | 100 | 600,000 | 15 | 14 | 0 |
| 9d7eb17 | f422571 | from 310,000,000 | 300 | 400,000 | 166 | 163 | 11 |
| 9d7eb17 | f422571 | from 75,000,000 (restores that nobody announces, and two in a row) | 300 | 200,000 | 81 | 79 | 2 |
| b8375cf | 9d7eb17 | from 400,000,000 | 100 | 600,000 | 738 | 18 | 5 |
| b8375cf | 9d7eb17 | from 450,000,000 | 300 | 400,000 | 7,173 | 146 | 8 |
| b8375cf | 9d7eb17 | from 73,000,000 (the same restores) | 300 | 200,000 | 3,673 | 85 | 8 |
| 9b31da4 | 0eb7db9 | from 520,000,000 | 100 | 600,000 | 23 | 23 | 7 |
| 9b31da4 | 0eb7db9 | from 550,000,000 | 300 | 400,000 | 158 | 155 | 12 |
| 9b31da4 | 0eb7db9 | from 72,000,000 (the same restores) | 300 | 200,000 | 81 | 81 | 5 |
| 233ce3aa | 9b31da4 | from 580,000,000 | 100 | 600,000 | 74 | 21 | 2 |
| 233ce3aa | 9b31da4 | from 590,000,000 | 300 | 400,000 | 378 | 166 | 16 |
| 233ce3aa | 9b31da4 | from 77,100,000 (the same restores) | 300 | 200,000 | 204 | 90 | 6 |
| 233ce3aa | 9b31da4 | from 84,000,000 (changes without a mount, `rosfs restore`) | 150 | 150,000 | 53 | 28 | 0 |
| 233ce3aa | 9b31da4 | from 94,000,000 (back to what a restore replaced) | 150 | 150,000 | 54 | 23 | 2 |
| 233ce3aa | 9b31da4 | from 104,000,000 (`wait`, Ctrl-C) | 150 | 100,000 | 33 | 10 | 0 |
| b704c8ee | 4216abba | from 581,000,000 | 100 | 600,000 | 14 | 14 | 2 |
| b704c8ee | 4216abba | from 591,000,000 | 300 | 400,000 | 157 | 157 | 8 |
| b704c8ee | 4216abba | from 79,200,000 (the same restores) | 300 | 200,000 | 93 | 93 | 3 |
| b704c8ee | 4216abba | from 86,000,000 (changes without a mount, `rosfs restore`) | 150 | 150,000 | 20 | 20 | 2 |
| b704c8ee | 4216abba | from 96,000,000 (back to what a restore replaced) | 150 | 150,000 | 24 | 24 | 1 |
| b704c8ee | 4216abba | from 105,000,000 (`wait`, Ctrl-C) | 150 | 100,000 | 9 | 9 | 1 |
| b704c8ee | 4216abba | from 620,000,000 (from here on machines come and go) | 150 | 200,000 | 17 | 17 | 1 |
| b704c8ee | 4216abba | from 621,000,000 | 300 | 100,000 | 27 | 27 | 3 |
| b704c8ee | 4216abba | from 674,000,000 (the same restores) | 300 | 100,000 | 32 | 32 | 7 |
| b704c8ee | 4216abba | from 684,000,000 (changes without a mount) | 150 | 100,000 | 13 | 13 | 0 |
| b704c8ee | 4216abba | from 694,000,000 (back to what a restore replaced) | 150 | 100,000 | 196 | 14 | 0 |
| b704c8ee | 4216abba | from 704,000,000 (`wait`, Ctrl-C) | 150 | 50,000 | 2 | 2 | 0 |

**Each series found something, and each time there was something that its judge couldn't see.** What it couldn't see is why a clean series says less than it seems to:

| Series | What it found on main | What its judge couldn't see, and how that came out |
| --- | --- | --- |
| First | Single runs after a restore, in the table of open ones | After a restore `sync` and `fsync` said that all is well, though pushes were gone. That `lost` counted them was enough for the judge |
| Second | More of these. Nothing without a restore | It let every error from a file pass, and let go of what was written into open files without a name when RosFS died. Seen when its runs were read |
| Third | Two errors without a restore, B7 and A2, below | What `discard` does at any other time than after the server refused something. Seen in newer kinds of runs: four errors of the client |
| Fourth | Three false "saved" with `discard` and a crash | That a machine which comes to the folder after the backup can't make files any more when that is put back. In no run did a machine come later. Now they do from 600 million on |
| Fifth | Nothing without a restore that the judge names by itself. Two new causes after one, below | **Writes into an open file that had lost its name to another machine were nowhere, without a word and without a restore** (C2, A4). If two machines had used the name, the judge asked for nothing. Three of its runs showed it all the same, and came out when they were read: 620029494, 620073814, 621051842 |

- **First series:** the first 100,000 of the second range weren't fresh: they had been run before with 100 steps, but nothing was mended because of them. Without them it is 136 and 135 of 300,000. The one run that fails only on main (310066967) fails on both with its shortened events.
- **Second series:** nearly all failures of 9d7eb17 are one thing, in 720, 7,035 and 3,595 runs: after a restore `sync` or `fsync` said that all is well, though pushes that had arrived were gone. The status counted them in `lost`, and that was enough for the judge of the first series, so none of its figures has it. On b8375cf no run does that. Of the 228 runs that fail on b8375cf and aren't known kinds, 213 fail on 9d7eb17 with the same message, and the other 15 break the same rule there with their shortened events.

- **Third series:** no run fails only on main. It had two findings that don't need a restore, and both are mended since:
  - **An old answer to `ln`, or to making a file, came over newer contents (B7).** 520156126 itself was an error of the world: it let a program write into a file while another one on the same machine linked it, and Linux doesn't. But another machine can. On real mounts, in a group of programs with a CPU limit, 100 of 1,204 appends of the other machine left zeros where its last bytes should be. Without a limit it was none of 767.
  - **What was written into an open file without a name was gone after a crash of RosFS, if another machine then brought the file back (A2):** 72189211, one run in 1.2 million.

- **Fifth series:** 604 runs fail on 4216abba and 422 on b704c8ee. What is gone is BadNumber, in 182 runs. None fails only on b704c8ee. 28 of the 422 are known kinds, and the other 394 are read: 139 without a restore and 255 with one.
  - **Without a restore** it was the writes that are nowhere, above, and nothing else that stops 0.1.
  - **Contents gone from the folder and the history after a restore, without a word:** only in files that were deleted when they were written and have no name in the end (591085878, 591202475, 79264944, 79310830). In 10 more runs the machine is `refused`, because contents that it needs went with the restore, and the status says so.
  - **Two machines added to one file, and one wrote on at its own old place,** all unsent when the server was put back (591187421, 591085988, 96036097; once in 750,000). The additions are joined, and the last write lands inside the joined file, over a part of the program's own addition. All versions before that are in the history. For 0.2.
  - **Going back to what the restore had replaced,** soon after it: what a machine had added to a file, and sent again in between, is in the file twice (96134627, once). SELFHOST.md says so.
  - In no run was a name, a size, contents or a mode wrong in the end. 591114891 looked like it, but there the world gave Linux a notice too early.

**How often the fifth series' gap comes up** with a judge that sees it: on the cores of b704c8ee, 277 of 50,000 ordinary runs of 150 steps lost such a write, and in 1,022 more a program had such a file open in the end. These runs have three file names and up to four programs, so that says how well they find it, not how often it happens. Seven ways lead there, and each is a small model now (`lost-…` in `spec/world/models.blood`), also with a crash and with a program that closes the file right after its write. Since then a program's writes go to the history, as versions of that file (DESIGN, section 5). One more model, `lost-forgotten`, has the server forget the file: that is the only one of them that fails, see "`fsync` says Ok too early" below.

**Without a restore of the server** the first two series had no silent loss, a false "saved" or something wrong that lasted. This is what that rests on, for all 471 runs of these two that failed on main and aren't known kinds:

- Two checks that don't use what the judge expects: whether every byte that a program wrote has been at the server, and whether Linux has the server's names, sizes and pages in the end. In the second series also its modes and times.
- At the end of each run every machine was asked for a `sync`. In 52 runs one said Ok though the judge misses something. Those were read one by one, and so were the runs in which a byte had never been at the server. Without a restore, what is missing had been replaced or removed by a program itself, or is in the history, or was written into a file after its machine knew that it had no name any more.

**Three holes that the judge had in the first three series,** closed after the third:

- It let every EIO and ESTALE pass. In 40,000 runs with the new check there were about 160,000 of them, and each has a documented reason.
- After a crash of RosFS it let go of what programs had written into open files without a name. It did find 72189211, but only because a program there wrote once more.
- It took Linux for more careful than it is with the answer to making a file, and let programs write into a file that was being linked.

**A fourth hole: `discard`.** In the first three series the host program said `discard` only after the server had refused something, and nobody looked at what `sync` and `fsync` said to those who were waiting just then. Now it comes at any time. That showed four errors of the client, none of which needs a restore of the server, and all are mended:

- After a `discard` while a push was on its way, the server could still take it, and the machine went on showing the old state (B7, 13294).
- Or the server took the machine for a copy, and refused all that came after (163542).
- An `fsync` that was still loading its folder said Ok, though what it waited for was discarded (A4, 41028).
- After a crash the next `fsync` didn't say that something had been discarded (A4, 37015).

**After a restore, `sync` or `fsync` said that everything is saved, though something had been given up or undone and nothing had arrived in its place:** 16 times in about 6.6 million fresh runs, 600,000 of them from 530 million, after the second series. Counted by cause it is 5, 4, 4, 2 and 1, so the most frequent one comes up about once in 1.3 million runs. All together that is once in 412,000. Eight are mended, and these are left:

- **A removal is undone** (230001656, 310101816, 73055367, 72090260): what a program removed is there again, `sync` succeeds, and `lost` is 0.
- **75053933:** after a power loss, too, `fsync` of a folder succeeds. `sync` fails.
- **531006530:** a new folder had arrived, and the restore takes it. The process dies while it hears of that, and the one started after it doesn't make the folder again. `lost` is 1, but the next `sync` says Ok.
- **310397580, 72159815:** `mv --exchange b a; rm b`, and the server is restored before that is sent. The exchange is sent twice and cancels itself, so `rm b` removes the wrong file. The one that should have stayed is only in the history, `sync` succeeds, and `lost` is 0. With files that the server knew before the exchange it is right.

The one mended last, 73151167, was worse than a wrong answer, and the judge of the second series couldn't see that: see below.

In 5 more runs, found before the second series, the status says after a restore that nothing is unsent, and the judge misses a name (F5). In 4 of them `lost` was above 0 on that machine. In the other, 350116721, the machine that had made the file removed it.

**After a restore, a file that another machine saved may be gone from its place; it is in `rosfs history`.** This came up in 63 of the 5.2 million runs of the four series, about once in 83,000. A program had made a file and removed it, the server had only heard of the first, and is restored to before that. Then the machine makes the file again only to remove it, and meanwhile somebody else has put another one there. That one is only in the history, and nobody is told. It doesn't stop 0.1, since nothing is lost and nothing false is said, and it is the first thing to mend in 0.2, before the hard links: what is removed anyway needn't be made again (2068963, 5127011, 520121510). The users read of it in SELFHOST.md.

**Not found by these runs: a hard link to a file that the restored server doesn't know can cost writes, without a word.** In the client's simulation every sequence of three moves, exchanges, links, removals and new files over four names was tried, all unsent when the server is restored, with each file still open. In 12 of 3,695, what a program writes into one of them after the restore never arrives. The write succeeds, and `fsync` says Ok. If another machine had made the unknown file, `lost` is 0 and `sync` succeeds, too.

- **Which ones:** all 12 begin with such a link. After it come an exchange and one more move or removal, or two moves. For example, b is newer than the backup, k isn't, and the changes are `ln b a; mv k a; mv b k`. The usual way to keep a backup, `ln b a`, then a new file moved to b, isn't among them.
- **Cause:** b has two names, but is made anew with only one, and the changes that follow go by both (`tree/rebase`). To be mended for 0.2, with all cases of the tree.

**Programs that keep a file open over a restore.** In 73151167 a program lost, without a word, what it wrote after the restore into a file that it still had open. Saving a file twice was enough for that. Nothing in the two series could show it, because no program there wrote anything after the end of a run. So the judge now does two things more:

- **At the end of every run, each program that has a file open writes into it once more and calls `fsync`.** These bytes must be at the server if the program is told that the file still has a name, or if only its own machine ever used that name. For the second, the judge keeps its own list of names in the root, made from what programs were answered. It uses nothing that the cores or the rest of the judge work out.
- **One machine alone in the folder, without a restore or a crash:** in the end the server must have exactly the names that the programs left.

That it sees the loss: with the cores before the mend (0eb7db9) 73151167 fails, and `A4-client-moves-what-came-later` brings it back. With a core that leaves out some removals the second check fails in 16 of 201 runs, with the right one in none.

| Runs on 3016460 | Number | An open file has lost its name, and what is written into it then is nowhere |
| --- | --- | --- |
| ordinary, up to three machines (from 530 and 531 million) | 600,000 | 0 |
| ordinary, one machine (from 66 million) | 800,000 | 1 |
| files kept open and moved about a lot, nearly every run with a restore (from 64 and 65 million) | 600,000 | 53 |

**Without a restore it never happened.** With one, `fsync` says Ok, while `lost` is above 0 and the program is told that its file has no name. These are the causes, sorted by a script over the shortened runs, of which about ten were read in full. The cores before the last mend (0eb7db9) have it about as often. None is mended for 0.1, so programs that keep files open should be started anew after a restore (USE.md, SELFHOST.md):

- **An exchange alone (19):** `a` and `d` are in the backup. `mv a d` has arrived, a new `a` and `mv --exchange d a` haven't. In the end the new file is at `a` and the former `d` at `d`. The old `a` should be there, and is only in the history (64186449, and the ordinary run 66168272).
- **A hard link, then an exchange (17):** `a` and `d` are in the backup. `ln d b` has arrived, `mv --exchange a b; rm a` hasn't, and the server is restored. In the end there is only `b`, the old `a`. The client moved `d` to the other name instead of linking it again. So `d`, which nobody touched, is only in the history (64249499).
- **A write while the removal is on its way (13):** `rm c` has reached the server, and the machine doesn't know yet. A program writes into `c`, which it still has open. Then the server is restored, which brings `c` back, and that write goes into it. After that `mv a c` loses to it, and the file that was `a` is only in the history (65196277).
- **Others (5):** 65018261, 65041579, 65079599, 65124373 and 65163035. Each is another one, and why isn't known yet.

What these two checks don't see: files in other folders, names that two machines used, and what a program writes between the restore and the end. And without the `rm a` in the example with the link the judge says nothing, though `d` is gone there, too: what was in it is still there under `a`, and the judge lets a file with several names come back under any of them.

**What these checks can't see:** files without a name in the end, link counts, mapped pages, a full disk of the server, and the mount itself (`app/mount`, `pkg/fuse`), which the world doesn't run.

**What the random runs try, and what they don't.** "Every" means in any run, whatever its seed. Each of the 53 small models has only a few calls and one or two failures. 35 of the 37 that are older than the gap of the fifth series were tried in every order and are clean: 32 on 233ce3aa, and the three with a machine that joins later. `joined` and `state-deleted` are clean with the mend for the file numbers; before it `joined` finds BadNumber. `joined-name` is clean on d81886e0: a folder takes the name of a new file before that is sent, and then the server is put back. Without either half of that commit's mend it fails. The random runs never met that error: 250,000 from 607, 656, 676 and 696 million fail alike with the mend and without it. Two are too large for that, and were clean as far as they went: `made-moved` and `linked-dies`, up to 25,000,000 states each.

| What happens | In the random runs |
| --- | --- |
| Programs on up to three machines make, write, read, list, move, exchange, link and remove files and folders, and call `fsync` | every |
| `rosfs sync` | every |
| `rosfs discard` and `rosfs retry`, at any time | every |
| A connection breaks, a machine sleeps, a month goes by | every |
| The mount process is killed, or the power goes | every |
| The server is stopped or killed, and starts again | every |
| A token is taken away, may only read for a while, and is given back | every |
| The server is restored from its last backup, as often as chance wants | every |
| Nobody says so until later (`--restored`), or the same backup is put back twice | seeds from 70 to 80 million |
| Changes without a mount, and `rosfs restore` of a file or folder, with `--to` or `--lost`, too | seeds from 80 to 90 million |
| One goes back to what a restore replaced (`rosfs-before`), or says `--restored` when there was no restore | seeds from 90 to 100 million |
| `rosfs wait` for an older revision, or for one that doesn't exist yet, and Ctrl-C during `sync` and `wait` | seeds from 100 to 110 million |
| A machine has no network for seconds or minutes, and its programs go on | seeds from 110 to 120 million |
| A machine comes to the folder for the first time, whenever that is. One goes for good, and what it hadn't sent goes with it. Two machines have one user | seeds from 600 million: there are all the kinds of runs above once more, 600 million higher |
| A file is to have a name that is a folder's, and the other way round (C7) | seeds from 600 million. In the others files are called a to c (one machine alone: a to d), and folders d and e |
| All comes to rest for 1 or 20 seconds, and then it goes on | seeds from 600 million. In the others only before the first step and at the end |
| Uploads and the server's disk fail | single failures only, no disk that stays full |
| `rosfs status` | asked by the judge after each jump in time, not by programs |
| `rosfs unmount`, and a new mount after it | only as a loss of power |
| One chooses between several backups | no: it is always the last one |
| The disk of a machine is full, or too small a `--space` | no: app (full), disk |
| A state folder is copied | no: client and server |
| A state folder is deleted | as a machine that goes for good, and another one of the same user that comes |
| A machine and a server whose versions don't match | no: see F7 |
| Clocks that differ from each other, or go back | no: server and app have checks of it |
| `--space` or the server's limits change with a restart | no: they stay what they were at the start |
| A right is taken away for good, and the run ends so | no: before the end everybody may write again, and every machine gets a `retry` |
| Mapped memory, locks, owner and group | no: app |

**The newer kinds of runs** are from after the third series. Here they are with 150 steps, on the cores of af96ff82 and of 4386b80, which doesn't have the mends for `discard` yet. The judge is the same. No run fails only on af96ff82.

| Seeds | Runs | Failing on 4386b80 | Failing on af96ff82 | Of these known kinds |
| --- | --- | --- | --- | --- |
| from 83,000,000 (changes without a mount) | 150,000 | 48 | 24 | 3 |
| from 93,000,000 (back to what a restore replaced) | 100,000 | 46 | 21 | 2 |
| from 103,000,000 (`wait`, Ctrl-C) | 150,000 | 48 | 13 | 1 |
| from 3,000,000 (ordinary) | 100,000 | 27 | 11 | 5 |

The five checks that don't ask what the judge expects were run over the 58 shortened runs of af96ff82 that fail and aren't known kinds, and over 65 more from 700,000 runs that served to find the judge's own errors. Without a restore of the server, no byte that a program wrote is gone without a word, but for what the host program discarded, and what was written into a file after its machine knew that it had no name any more. Twice, `sync` says Ok though a change wasn't made: 83075393 and 83032375 in the table below. After a restore of the server, `sync` says Ok in 9 runs though something was undone. They are in the table below, too, and only one of them has been looked into.

**The fourth final series** (233ce3aa). It is the first one with `discard` at any time, and with the newer kinds of runs. So its figures can't be compared with those of the older series, only the two columns with each other. 796 runs fail on 9b31da4 and 338 on 233ce3aa. What is gone are mostly the errors of `discard`.

- **Three runs fail only on 233ce3aa:** 580308186 is a known kind, 590090849 fails on both with its shortened events, and in 77195914 the judge is wrong.
- **590178082 wasn't judged:** the judge called itself without end, on both sides. With today's judge the run is clean.
- **The mend for `ln` doesn't show here.** It is in the mount, which the world plays itself, and it does so with the mend on both sides.

Five checks that don't ask what the judge expects went over 310 of the 311 other runs that fail on 233ce3aa and aren't known kinds. The last one, 84094919, couldn't be shortened at first and was read by itself.

- **In no run does Linux keep something wrong in the end:** not one of 136 names, 578 sizes, 758 pages, and 752 modes and times. In 11 runs a machine was left out of this, because something was still under way there.
- **In 12 runs, bytes that a program wrote were never at the server and nobody was told.** They were read one by one. Either programs had replaced, cut or removed them themselves, or the host program had discarded them, or the world's history of 600 bytes was full, or they were written into a file after its machine knew that it had no name any more.
- **`sync` says Ok though the judge misses something in 21 runs with a restore of the server and 10 without one.** In 4 of the 31, bytes are gone: 590184084 with a restore, 590066926, 590381139 and 77290199 without. All four are of the last kind above. In the rest, every byte is in the folder or in the history.

**A false "saved" without a restore of the server: 3 runs, all with `discard` and a crash.** Decided: it doesn't hold 0.1, since somebody has ordered just these changes to be thrown away, and a program must be waiting in `fsync` over a crash at that moment. It is in USE.md, and to be mended in 0.2:

- **590350013, 77197838:** a program waits in `fsync`, the mount process dies, a new one starts, the host program says `discard`, and that process dies before it has answered. The third one knows nothing of the `discard`, and `fsync` says Ok. The mark for such a file would have to be in the journal.
- **590299370:** the same with `fsync` of the folder in which a file was just made, and here one crash is enough. `discard` marks only files that were written.

**The 21 with a restore, by cause.** In 16 the judge is wrong: what the programs asked for is there, or `lost` counts it on the machine that made the change. The other five, together with the runs of the third series whose shortened events still fail on 233ce3aa:

| | Third series | Fourth series | Together, in 2.8 million runs |
| --- | --- | --- | --- |
| **A name undone by a restore:** a `mv` or a removal is undone, `lost` is 0, and `sync` says Ok. No contents are gone | 550041503, 550277911, 72199631 | 77192268, 590289866, 94062260 | 6, each in a way of its own |
| A file is made again twice. The contents are only in the history, and the file in the folder is empty | 520390209 | 94025053 | 2 |
| Bytes are gone that were written into a file after its machine knew that it had no name. The restore gives it one for a moment | 72189468 | 590184084 | 2 |

Counted as one thing, the first line is about once in 470,000 runs. Counted by cause, each way came up once in 2.8 million, and that is what was decided by. **They should be looked at together in 0.2,** with 230001656, 310101816, 73055367 and 72090260 above, where a removal is undone:

- **77192268:** `rm b`. The restore undoes `mv a b` of another machine, and the file is there again as a.
- **550041503:** `mkdir e; mv e d; rmdir d`, all unsent, and another machine has made a d. e is there again, empty.
- **550277911:** `mv b a`. Another machine had made b, too, and b stays.
- **72199631:** `mv a b`. Another machine had made a new a and written into it. Afterwards there is that a, and an empty b.
- **590289866:** `mv b a`. What a program here still wrote into the file that b had been before is there as b.
- **94062260:** two restores, the second one back to what the first replaced. After `mv c b` the contents are in c, and b is empty.

This only counts runs that the judge calls failing. Where it excuses too much, nothing shows up.

**With rest in between, both of the first two causes come up more often.** These runs are closer to life, where a folder is at rest most of the time. README, USE.md and SELFHOST.md say what to do after a restore. From seeds over 600 million, before the fifth series, where machines join and there is rest:

| | 210,000 runs | 340,000 runs in which files and folders are after the same names, too | Together |
| --- | --- | --- | --- |
| A move or removal undone by the restore | 3 | 4 | once in 79,000 |
| A file made again twice | 2 | 4 | once in 92,000 |
| Bytes gone that were written into a file that was deleted by then | 0 | 3 | once in 183,000 |

**In the last line nobody lost anything that a file system would have kept.** In 676046179, 696023589 and 671013718 another machine had deleted the file, and the writing machine had heard of that when it took the bytes from a program that still had the file open. (In the first two the program had called `write` before the `rm`, and the call had to wait.) The restore brought the file back, and before the machine could send those bytes, the file was replaced, deleted again, or gone with a second restore. It has no name in the end, `lost` is 0, and `sync` says Ok.

**All 24 runs of the 210,000 that fail both with the mend for the file numbers and without it are read.** Two are known kinds. Six have no restore of the server: 606001732 is `wait` right after `discard`, in 606003843, 606023808 and 675003563 a move comes too late or takes a file along, in 685002606 the world's history of 600 bytes is full, and 695028477 is for 0.2 (below). The 16 with a restore:

| Cause | Runs | Where the contents are |
| --- | --- | --- |
| A move or removal undone by the restore, as above. 685016842 is `rm` of one of two names, while another machine writes to the file | 655013501, 606013868, 685016842 | in the folder |
| A file made again twice | 606002329, 675028750 | in the history |
| Contents that only the lost part of the server had, in something unsent: the machine is `refused`, or the file gives EIO | 655001616, 655005681, 655016367 | gone, and said so |
| The server goes back to what the restore had replaced, and doesn't know a file that is open and was made again in between: "Stale file handle". SELFHOST.md says to start such programs anew | 695014648, 695010936, 695015600 | gone with what was replaced |
| The server goes back, and a new file that isn't sent yet loses its name to the old one put back there (C3) | 695006574 | in the history |
| A process that died had known the file's mode, and the next one makes the file again as 0600 | 675029248 | in the folder |
| An unsent `rm d/a` makes the folder `d` again, empty, after the restore took it | 675014993 | none were lost |
| **An error of the client, for 0.2:** 655019684, below | 655019684 | in the history |
| The judge is wrong: it takes the last of two equal moves for the first | 675027406 | in the folder |

**655019684: after a restore, the last save can lose to an earlier one of another machine (C2).** It needs a program that goes on writing into a file that it has removed. A machine writes into `b`, removes `b`, and has sent neither when the server is put back. The program still has the file open and writes more into it. Another machine's earlier write brings `b` back. Then the folder has that one, and the last save is only in the history, though `fsync` said Ok. If the program's machine has heard of that earlier write before the program writes again, the last save stays, in every case that the client's builder tried. The open file without a name keeps the version it was based on before the restore, and names it when it is sent. The server doesn't know that version. There are two ways to get there, both on 4216abba and on d81886e0:

- **The restored server still knows the machine.** Its unsent changes get new numbers, and the open file keeps the old number of its last change. Shown by `world check 655019684 'do 1 open+ b; rest 20000; do 2 open b; rest 1000; backup; do 1 write 2 3; do 1 rm b; do 2 write 6 1; restore; do 1 add 2; settle'`. Branch `versions` (62a1a40f) has a mend for this way, and with it these events are clean.
- **The restored server takes the machine in as a new client.** Then the open file keeps the old client's number, too. That mend doesn't cover it. Shown by `world check 676090293 'join 2; do 0 open+ b; rest 20000; do 3 open b; rest 1000; backup; join 1; rest 1000; do 1 open b; rest 1000; do 3 write 6 1; rest 1; do 1 write 2 3; rest 1; do 1 rm b; rest 1; restore; do 1 add 2; settle'`.

**All 70 runs of the 340,000 that fail are read, too** (seeds from 601, 607, 651, 656, 671, 676, 681, 691 and 696 million, the client of d81886e0; they fail alike without its last mend). In 30 of them the judge is wrong: what is there is what DESIGN wants. Most often it doesn't know that a folder made by two machines at once is one, or looks for a name where a move has gone on. Two are known kinds. The other 38:

| Cause | Runs | Where the contents are |
| --- | --- | --- |
| A move or removal undone by the restore | 671006418, 676031094, 676056717, 676067583 | in the folder |
| A file made again twice | 656025524, 676066220, 676089869, 691006449 | in the folder or in the history. In 676066220 the world's history of 600 bytes was full |
| **Two ways in which a swap of two names (`mv --exchange`) goes wrong after a restore, for 0.2,** below | 676033124, 681006111 | in the history |
| Written into a file that was deleted by then, see above | 671013718, 676046179, 696023589 | gone |
| Contents that only the lost part of the server had: `refused` or EIO | 656003886, 676005203 | gone, and said so |
| The server goes back to what the restore had replaced, and a new file that isn't sent yet loses its name to the old one put back there (C3) | 696004443, 696012990, 696028013, 696037109 | in the history |
| The same, and a file that is open was made again in between: "Stale file handle" | 696008886, 696028233, 696029847, 696042470, 696058210 | gone with what was replaced |
| The same without an error, which SELFHOST.md calls rare | 691018126 | gone with what was replaced |
| A new file in a folder that nobody knows any more since the restore | 601103676 | in the history |
| No restore: a folder takes the name of a file that is being written (C7) | 601103766, 607013810, 676025414, 676042164 | in the history. In 676025414 not what was written after that: the gap that came out with the fifth series, above |
| No restore: other moves at the same moment take a file's name, or give it another one | 601011121, 656008001, 676070406, 681001936 | in the folder or in the history |
| No restore: two names were to be swapped, and another machine had deleted both files | 601010428 | deleted |
| No restore: `wait` right after `discard`; EIO from a file that is open when `discard` and a crash come together | 651007762, 676028114 | none were lost |
| **No restore: a `chmod` of a folder is undone, for 0.2,** below | 676090293 | none were lost |
| **No restore: `fsync` says Ok too early, for 0.1.1.** A machine with something unsent in an open file was away for more than 30 days. Meanwhile somebody removed the file, and the server has forgotten it. When the machine is back, `fsync` doesn't wait until the write has arrived | `world every lost-forgotten 3000000` | in the history, seconds later. Gone if the machine breaks before that |

**676090293: a folder that somebody has just closed can be open again (C2, C4).** One machine sets the mode of an empty folder, say to 600, and makes a file in it. Within seconds another machine removes the folder. It comes back for the new file, as it should, but with the mode it had before, and nobody is told. For a file the new mode is kept. For a folder it isn't: `Draft.attr` in `pkg/tree/apply.blood` passes over a folder that is removed. Shown by `world check 676090293 'join 1; do 1 mkdir d; rest 20000; do 0 stat d; rest 20000; do 0 rmdir d; do 1 chmod d 384; rest 1; do 2 open+ d/c; settle'`.

**The two with a swap,** both with what wasn't sent yet when the server was put back:

- **681006111:** a file and a folder change places. The client makes the folder again under its new name, and the file under its old one, which is the same name. The folder stays (C7), and the file is only in the history. Shown by `world check 681006111 'backup; do 0 mkdir d; rest 1000; do 1 open+> d/b; rest 1000; do 0 open+ a; rest 1000; do 1 write 0 2; rest 1; do 0 write 0 3; rest 1; do 0 swap d a; rest 1; restore; settle'`.
- **676033124:** the client sends the swap twice, so nothing is swapped, and the `rm` that came after it removes the wrong one of the two files.

**Seeds from 600 million give other runs since files and folders are after the same names there.** Older runs from that range can only be played by their events, with `world check SEED 'EVENTS; settle'`.

**What stops 0.1, as decided before the fifth series, and after the 550,000 runs above.** Without a restore of the server: silent loss, a false "saved" or lasting wrong contents, but for what README, USE.md or DESIGN, section 12, name. After one: contents that are gone from the folder and from the history without a word, more often than once in 500,000 runs by cause, unless the file was deleted when they were written, and has no name in the end either; any cause that isn't in this file yet and isn't the judge's error; and anything that comes up more often on the new commit than on the one before. What is known and leaves the contents in the folder or in the history doesn't.

**Mended since: after going back to what a restore replaced, a machine couldn't make new files any more** (94109909). The status said `refused` (`BadNumber`), also after `retry`, `discard` and a new start of the mount. The server took the machine on as new, since the backup didn't know it, and the machine went on with the block of file numbers that it got before (`Core.meet`). It hit every machine that came to the folder for the first time after the backup, and from the second round on also one that the backup knew, if it had made something since. **These runs could hardly find it:** in them all machines are connected before the first step, so every backup knows them, and it takes two rounds: `backup; do 2 mkdir d; settle; restore 2; settle; restore 4; settle; restore 2; settle; restore 4; settle; do 1 mkdir b`. That a machine comes later is missing in all four series. The runs from 600 million on have it, and find this on 4216abba in one of 1,000 runs that go back (from 690 million); with the mend in none.

**Errors that no document names, each in 1 to 3 of the 1.6 million runs:** a folder that is just being removed gives ESTALE and not ENOENT to `ls`, or to making a file in it (580298598, 580447463, 590082689). While a machine's rights are taken away, a change that is waiting can get EIO or "No space left on device" and not "Read-only file system" (590191836, 590044729). In 9 more runs a file whose contents are gone since a restore gives EIO a moment before the status says so (580257143 and others).

**Used so far**, in millions of seeds: 

| By | With 100 steps | With 300 steps |
| --- | --- | --- |
| The world's builder | 2 to 2.2, 5 to 5.2, 70 to 70.04, 200.1 to 200.16, 220 to 220.3, 240 to 240.2, 260 to 260.2, 280 to 280.2, 300 to 300.6, 320 to 320.4, 340 to 340.15, 400 to 400.6, 450 to 450.3, 520 to 520.6, 530 to 530.4, 580 to 580.6, 581 to 581.6, **582 to 582.6** | 0.5 to 0.52, 0.7 to 0.72, 71 to 71.04, 72 to 72.2, 73 to 73.2, 74 to 74.06, 75 to 75.2, 77 to 77.05, 77.1 to 77.3, 78 to 78.05, 79 to 79.1, 200 to 200.02, 210 to 210.02, 230 to 230.3, 250 to 250.2, 270 to 270.2, 290 to 290.2, 310 to 310.4, 330 to 330.25, 331 to 331.25, 350 to 350.12, 450 to 450.4, 531 to 531.2, 550 to 550.4, 590 to 590.4, 591 to 591.4, 79.2 to 79.4, 601.1 to 601.11, 602.1 to 602.12, 603.1 to 603.13, 600.5 to 600.5015, 606 to 606.03, 651 to 651.01, 653 to 653.02, 655 to 655.02, 656 to 656.03, 661 to 661.01, 667 to 667.02, 671 to 671.01, 673 to 673.03, 675 to 675.03, 676 to 676.1, 71.1 to 71.11, 78.5 to 78.51, 621 to 621.1, 674 to 674.1, **593 to 593.4**, **79.4 to 79.6**, **623 to 623.1**, **677 to 677.1** |
| The server's builder | 7 to 7.2, 240 to 240.3, 260 to 260.15, 280 to 280.3, 310 to 310.1, 410 to 410.3, 430 to 430.015, 470 to 470.15 | 230 to 230.3, 250 to 250.3, 270 to 270.2, 290 to 290.3, 320 to 320.15, 420 to 420.3, 440 to 440.008, 460 to 460.15, 592 to 592.1, 612 to 612.1 |
| The client's builder | 0.6 to 0.6015, 30 to 30.1, 121 to 121.3 | 0 to 0.02, 71 to 71.02, 76 to 76.04, 120 to 120.2 |
| The tree's builder | 100 to 100.64, 500 to 500.48 | 62 to 62.12, 65.04 to 65.1, 510 to 510.4 |

What is in bold is for the sixth final series. It was written down before anybody ran it.

From 60 to 70 million, programs keep their files open and move names about a lot, in every second one on a machine alone. From 66 million these are ordinary runs on one machine. Used there, with 100 steps: 60 to 60.01, 60.1 to 60.3, 62 to 62.04, 64 to 64.4, 66 to 66.6. With 300: 61 to 61.06, 63 to 63.01, 65 to 65.2, 66.6 to 66.8.

With 150 steps the world's builder has run 0 to 0.1, 3 to 3.1, 80 to 80.2, 83 to 83.15, 84 to 84.15, 90 to 90.2, 93 to 93.1, 94 to 94.15, 95 to 95.02, 100 to 100.3, 103 to 103.15, 104 to 104.1, 600 to 600.003, 601 to 601.02, 602 to 602.02, 603 to 603.05, 605 to 605.05, 607 to 607.06, 631 to 631.02, 681 to 681.01, 683 to 683.02, 685 to 685.03, 690 to 690.004, 691 to 691.02, 692 to 692.02, 693 to 693.05, 695 to 695.03, 696 to 696.06, 705 to 705.02, 86 to 86.15, 96 to 96.15, 105 to 105.1, 620 to 620.2, 684 to 684.1, 694 to 694.1, 704 to 704.05, 110 to 110.05, 710 to 710.05, 600 to 600.05, **87 to 87.15**, **97 to 97.15**, **106 to 106.1**, **112 to 112.1**, **622 to 622.2**, **687 to 687.1**, **698 to 698.1**, **706 to 706.05** and **712 to 712.1**. The client's builder has also run 0 to 0.04 with 150 steps, 0.6 to 0.6015 with 600, about 82 to 82.02, 88 to 88.1, 122.3 to 122.33, 122.4 to 122.41, 124 to 124.2 and 125 to 125.3, and some by hand around 40, 50 and 100 million, without exact limits. The server's builder has run 697 to 697.1 with 150 and 6 to 6.0015 with 1,000.

**No broken rule, but to be better in 0.2** (one that is broken, C2 before Linux 6.16, has its plan in DESIGN, section 12):

- After a restore of the server, one unsent file whose contents are gone holds up everything else that the machine hasn't sent (DESIGN, section 12). Only that file should wait.
- What old versions, removed files and files without a name take in the bucket counts toward no limit, and `status` doesn't say how much it is (DESIGN, section 3). The server knows the size of every pack, so it could.
- `--state` with a folder that has something else in it, if only `lost+found`: the mount refuses, which is right, but says "the journal is of another version". It should name what is in the way.
- Whoever writes more than 1 GiB in one go writes at the speed of the upload from there on (A8). The client should ask for more room in time, also while something is on its way. The same mend is for a file that grows by more than 1 GiB in one step while another program writes all the time: the client never gets to ask, and after a minute the step fails with "No space left on device". On a real mount with 50 ms to the server and back, a write every 20 ms was enough for that, one every 100 ms wasn't.
- `stuck` goes on naming an old upload error after `revoked`, also when uploads would work again, until `retry`. With `refused` it should say nothing.
- After a restore, something that a program had moved or removed may be back in its old place without `lost` counting it: "a name undone by a restore" above, with its ten runs.
- After `retry` on a copied journal a machine is a new client, and doesn't know any more how many pushes of the old one had arrived. If an older backup is put back later, `lost` counts only those of the new one (B10, F5): 2 instead of 5 in a trial.
- Two restores within seconds could give the same file numbers out twice (B10). After a restore the server counts on from the clock, 1,024 numbers for every millisecond, and each machine that the backup doesn't know gets 65,536 of them at once. So if 100 such machines come, and a backup is put back again within 6.4 seconds of the first restore, the new numbers begin among those that they have. The world has seen numbers go back like that (branch `model-j`, 690003177), but no file number used twice.
- A `chmod` or `chown` of a folder is lost if another machine removes the folder at the same moment and something new brings it back (676090293 above). Its place is `Draft.attr` in the tree.
- After a restore, a swap of two names can go wrong in two ways (676033124 and 681006111 above). To be looked at together with the names undone by a restore.
- After a restore, the last save into a file that was removed here can lose to an earlier one of another machine. There are two ways to it, and one has a mend already (655019684 above).
- `rm` of one of several names of a file does nothing if another machine has just written to the file, so the name comes back (C4, as DESIGN has it). The write would be safe under the other name.
- `ln a b` can fail with "No such file", if another program has asked for the attributes of `a` just as `rm` of another of its names ended. Linux then counts one name too few until somebody asks again. Seen only with a program that asks all the time.
- After a restore, a client before 94cba80 could come to have a name that leads to a file that isn't there, and a trap in `tree.Draft.unname` ended its process (66480358, 65053339). Since then no run of the world has ended so. `tree-trap` makes an error of the trap and lands after 0.1. Then the world should look for such names after every event.
- A program that writes into an open file after it was deleted keeps a whole file of the journal (64 MiB) in use until it closes that file, however little it wrote. With the smallest `--space` (320 MiB) one such file is enough, with 384 MiB two, with 512 MiB four: then every write and every new file here fails with "No space left on device", with nothing unsent (E4). With 10 GiB it takes more than 150. Measured on a real mount, with at least 100 MiB written between them. What such files need should move on into the newest journal file when it is small.
- An open file that was deleted gives errors after a crash of the mount process (DESIGN, section 12). It could go on. Three things are missing, and none is tried yet. **What was written into it after it was deleted** is in the journal already, and the new process keeps it until Linux lets go of the file: it would only have to serve it instead of answering EIO. **What was never sent before it was deleted** is nowhere: the client would have to write it down when the file is deleted, one more record for each such file. **If a process dies just as Linux lets go of a file**, the next one never hears of that. It can ask: Linux answers a notice about a file that it doesn't have with ENOENT.
- A version that lost is in the history under the name that its file was meant for last. If somebody moves `b` to `a` and writes into it, while another machine puts a file of its own at `b`, that can be `b`: then `rosfs history a` doesn't show what was saved as `a` (695028477). `lost` has all of them.
- `rosfs restore` doesn't take `--lost` together with `--to`. The server can do it, and with `curl` it works (SELFHOST).
- A folder that a program has open, though it is removed, can keep its old mode after a restore: `fchmod` says Ok, and `fstat` goes on showing the old one. Seen on real mounts (b704c8ee): this machine makes `d` and opens it, another one makes `d`, too, a backup is taken, this machine removes `d`, and the server is restored before that is sent.


| Seed | Steps | Rule | What happens | Whose |
| --- | --- | --- | --- | --- |
| 302642 | 300 | C2 | After a restore, the second addition to a file loses to a version without the first. In the history | client |
| 462075 | 300 | C5 | A new file loses its name to one that others had moved there before. In the history | client |
| 50225969 | 100 | B11 | After a restore, a move into a folder that went with it isn't done: the file stays under its old name. The status counts it | client |
| 2068963, 5127011, 520121510 | 100 | C4 | After a restore, a file is made again only to be removed, and throws out what others have put there since. In the history | client |
| 5160748 | 100 | C4 | The same, by a file that is made again under a name and moved away from it. In the history | client |
| 79874 | 150 | C2 | A write brings a removed file back under a name where another one is by now, which the same program then moves: the move finds nothing. In the history. **Not to be mended by bringing back the file that was to replace the other**: then a file that a program has removed is there again and throws out what others put there (B6: 100002480, 100264441 and 100444506, each x300; rows in "table: a move the other way brings nothing back") | tree |
| 600557 | 600 | C5 | A machine moves files over ones that others have exchanged meanwhile, and then makes and exchanges new ones: a new file ends without a name. In the history. Seen with the cores of 4721486 | tree |
| 100254683 | 300 | C4, B10 | After an exchange, a crash and three restores, the client removes a file that no program removed. In the history | client |
| 100169875 | 300 | B6 | Not looked at on its own yet: a name is there again that should be gone | client |
| 230272760 | 300 | A6, A7 | After a restore a machine with unsent changes hears of nothing for 31 days. Then what they need is gone from the bucket, and the server refuses them (`Packs`), also after `retry`. The status says that, and that they are unsent | client, server |
| 230037512 | 300 | E3, F5 | After a restore, a file that had two names is removed under one of them, and the other isn't made again: the file is only in the history. No program removed it | client |
| 220214113 | 100 | B11 | After a restore, a file that a program had moved and removed is there again. `sync` fails once. Nothing that was written is missing | client |
| 230001656 | 300 | A5, B11, E3 | The same with one of two names of a file, and there `sync` says that everything is saved | client |
| 310101816, 73055367, 72090260 | 300 | F5, B11, B3 | The same with a folder, and with a file that a program had moved and removed. `sync` says that everything is saved, if it is asked | client |
| 331025158 | 300 | B11 | After a restore, a name that a program gave with `mv` isn't there in the end. The status counts a loss, and the next `sync` and `fsync` of the folder fail once. The file that was moved is in the history. Why isn't known yet | client |
| 75053933 | 300 | A4 | After a restore and then a power loss, the first `fsync` of a folder says Ok, though a name in it is gone. The new process can't know which folders that concerns (DESIGN, section 5). The status counts it, and the next `sync` fails once | client |
| 310397580, 72159815 | 300 | B3 | An exchange (`mv --exchange`) that isn't sent yet when the server is restored is sent twice, and a removal after it takes the wrong file. In the history. Perhaps the same as 100254683 | client |
| 310260796 | 300 | B11 | After a restore, a file that others had made is made again under its old name, though a program here has moved it away and put a new one there. The old one wins, and the new one is in the history. The status counts a loss, and the next `sync` fails once, but the one after that succeeds | client |
| 120081746 | 300 | C4 | After a restore and a power loss, a second name (`ln`) in a folder that the restore took away isn't there. The status counts it | client |
| 120197744 | 300 | C4 | After a restore, a new file takes the place of one that another machine has made again there | client or world |
| 76008866 | 300 | C2 | After two restores in a row, a file that a machine showed isn't there any more | client or world |
| 120103827 | 300 | B6 | A write that arrives after a month loses, and a later removal of the file names the version of that write. The server doesn't take it: the file is there again | client |
| 270189422 | 300 | C1 | An exchange loses. A `mv` that a program made after it then moves the file of another machine that has the name by now, instead of the one that the program saw there. Nothing is lost | client |
| 230230282 | 300 | F5 | After a restore Linux has an old name while the status says "current". Not looked into yet | client |
| 26098 | 300 | B11 | The judge's own error: it misses a step of a file that its program has removed since. The end is right | world |
| 500041 | 300 | B11 | The judge's own error: after a restore it asks for what was written into a file that had no name any more, as the server had said | world |
| 800474, 802916 | 600 | B6, C1 | The judge's own error: what is gone for good (C3) decides what a name shows, and it doesn't see which unsent change that is about. In the end the server's tree is as the client showed it | world |
| 702625 | 300 | C5 | A folder isn't removed, because a file of another machine is in it. The judge says that nobody else touched it | world |
| 600551 | 600 | C2 | The judge's own error: a move arrives a month late, after a restore, and others had moved the file before. Theirs stays (C3), and the judge misses it at the other name | world |
| 716684, 79029889, 330113502, 331131486, 75107770 | 300 | F5 | The judge's own error: contents of a push that was prepared but not sent yet were refused; it is sent, refused, and then the status says so | world |
| 230135962, 230127821 | 300 | B11 | The judge's own error: a program writes into a file that its machine knew to be removed, a restore brings the file back, and the removal is made again. The judge asks for what was written | world |
| 290005226, 310264154, 400078312, 520390209 | 100 to 300 | A2 | The judge's own error: `mv` from one name of a file to another name of it does nothing, so it is in no record | world |
| 330194904 | 300 | E1 | The judge's own error: another machine writes into a file and removes it in one push. Who has it open sees what was written last, and the judge wants what was there before | world |
| 331001279, 331174533 | 300 | B11, B6 | The judge's own error: a program writes into a file that its machine knew to be gone, others bring the file back and lose it again. The judge asks for what was written | world |
| 310046064, 310196129, 310360619, 75098146, 350014840, 400416440, 73023607, 66101661, 66750019, 531175624 | 100 to 300 | A5, B11, F5 | The judge's own error: a program writes into an open file whose name others have taken, or that it has removed itself. The judge asks for what was written, mostly after a restore | world |
| 310015488 | 300 | A2 | The judge's own error, after a restore: it asks for contents that a newer write replaced, or whose file this machine removed | world |
| 66617442 | 300 | A4 | The judge's own error: a power loss takes the record of a removal. An earlier move that had arrived empties the same name, and so the judge takes the removal for arrived | world |
| 66674391 | 300 | A5 | The judge's own error: after a restore it asks for the state between `mv c d` and `mv b c` | world |
| 531126817 | 300 | A5 | The judge's own error: another machine's new file has the name by then, and the exchange goes with that one | world |
| 310244315 | 300 | A5 | The judge's own error: `mkdir e; mv d e` leaves the former `d`, and after a restore the judge asks for the new `e` | world |
| 310066967 | 300 | C1 | The judge's own error: a removal loses, so what was written into the file after it is sent. The judge doesn't expect that | world |
| 73130760 | 300 | A4 | The judge's own error: `mv b a; rm a`, and after a restore the judge asks for `b` | world |
| 73089935 | 300 | B11 | The judge's own error: a program replaces a file with `mv` and then changes the size of the old one, which it still has open. The judge asks for that | world |
| 73164523 | 300 | F5 | The judge's own error: two exchanges with the same file in a row. The judge takes half of the second one for sent with the first, and what Linux shows for wrong | world |
| 450020465 | 300 | B11 | The judge's own error: it expects the mode that a file had before a `chmod`. The server and Linux have the new one | world |
| 64249499 | 100 | A4 | After a restore, `mv --exchange` after a hard link that had arrived moves the linked file away from its first name. Then that name is gone, and what a program writes into the file, which it has open, is nowhere. 16 more of the kind | client |
| 64186449, 66168272 | 100 | A4 | After a restore, `mv --exchange` with a new file, after a move that had arrived: the older file is only in the history, though it should have a name. What a program writes into it is nowhere. 17 more of the kind | client |
| 65196277 | 300 | A4 | After a restore, a file whose removal was on its way is back, with what a program wrote into it meanwhile, and it wins over one that is moved there then. That one is only in the history. 12 more of the kind | client |
| 65018261, 65041579, 65079599, 65124373, 65163035 | 300 | A4 | After a restore, a file that a program has open has no name in the end, though it should. Why isn't known yet | client |
| 531006530 | 300 | A5 | After a restore, the process dies while it hears of that. A folder that the restore took isn't made again, and the next `sync` says Ok. The status counts it | client |
| 300214718 | 100 | B11 | `mv --exchange` with a file that has just lost its name to another machine's: the judge asks for it under the other name. Nothing was in the files. Not decided yet who is right | client or world |
| 72189468 | 300 | F5 | A program writes into an open file that another machine has removed. A restore brings the file back, and that machine removes it again. What was written is nowhere, and the status says that nothing is unsent | client |
| 83075393 | 150 | C1, B11 | Others remove `d/b`, and `rosfs restore` brings it back under a new number, while `mv d/b a` isn't sent here. Then the program does the same `mv` again, and it falls away together with the first. No file is missing, but one is still at `d/b`, and `sync` says Ok. The second `mv` names the old file as what it replaces. On the server that never was at `a`, and it was removed over 10 seconds ago, so the whole change counts as too late (C3). Either the client names what the server will really have there, or `Draft.settle` takes it for a step of the same client, as `Draft.left` does | client, tree |
| 83032375 | 150 | B11 | A program changes the size of an open file that its machine knows to be removed, and the power goes. Then another machine's write brings the file back, without the new size | client |
| 90179248 | 150 | A5 | After three restores within a second, a file that is made again gets another number, and what a program writes after that into the one that it has open is nowhere. `sync` says Ok, and `lost` is 0 | client |
| 3055253, 83093663, 93023523, 103072867, 80098813, 80147877, 100086491, 100271000 | 150 | B3, B11, C1 | After a restore, names aren't where the programs left them: a `mv`, a removal or a new folder is undone, or comes in another order. All contents are there or in the history. `sync` says Ok, and `lost` is 0. Not looked into yet | client or world |
| 80167153 | 150 | A4 | The judge's own error: another folder takes the name of a new one that isn't sent yet, just when the server is restored. What is in the new one goes to the history, and then `fsync` of a file in it may say Ok | world |
| 80197435 | 150 | D2 | The judge's own error: after a restore, contents that the machine hadn't loaded are gone, so reading fails. The status says it, but only a moment later | world |
| 3029143, 90096163 | 150 | A2, B6 | The judge's own error: another machine's file has taken the name, and Linux hasn't heard of it yet when a program moves that name. The judge goes by what Linux shows, the client by what the server has | world |
| 93002797 | 150 | B6 | The judge's own error: another machine had written into a file before a program here removed it, so it is there again (C4). The judge expects that it stays removed | world |
| 80137460 | 150 | B6 | The judge's own error: how long an open file without a name is after a `discard` | world |
| 83041218 | 150 | C1 | The judge's own error: a program writes behind the end of a file that it still sees as it was shown last, and the judge expects the contents that the others saw | world |
| 550114912 | 300 | B10 | After a restore and a power loss, `lost` is 0, though a push was lost. What was in it arrives after all | client or world |
| 72013826 | 300 | A5 | The judge's own error: another machine removes the file under both of its names, and the judge asks for one of them | world |
| 72061298 | 300 | C1, B11 | The judge's own error: a file is cut back to what it was before and then added to. The judge counts the part between twice | world |
| 77192268, 550041503, 550277911, 72199631, 590289866, 94062260 | 150, 300 | B11, B3, C1 | A name undone by a restore, see above | client |
| 94025053 | 150 | C1 | Back to what a restore replaced: the machine is refused as a copy, and after `retry` it sends its own file a second time. The contents are in the history, the file in the folder is empty | client, server |
| 590184084 | 300 | B11 | Like 72189468, with a file that another machine has replaced | client |
| 590350013, 77197838, 590299370 | 300 | A4 | `fsync` says Ok after a crash and a `discard`, see above | client |
| 590322490, 77214169, 77143977 | 300 | B12 | `wait` answers a moment before Linux has heard of it, after a `discard` or a `mv` of its own | client |
| 580298598, 580447463, 590082689 | 100, 300 | D2 | ESTALE and not ENOENT from a folder that is just being removed | client |
| 590191836, 590044729 | 300 | D2, A8 | The wrong error while a machine's rights are taken away | client |
| 590090849 | 300 | C1 | Not looked into: after a `discard` a push has contents in a way that no program made them | client or world |
| 580257143, 590002988, 590056901, 590062943, 590297960, 590382159, 590385501, 77162174, 77285584 | 100, 300 | D2 | Like 80197435: the contents are gone, and the status says so a moment later | client, world |
| 590185986, 580510186, 590003060, 590008272, 590019010, 590124103, 590129873, 590263793, 590362119, 590379211, 77112377, 77269627, 77273474, 94016670, 94057056 | 100 to 300 | various | The judge's own errors after a restore: 15 of the 16 above | world |
| 77195914, 77141092, 84134259, 590051866, 77143783, 77278518, 590001237 | 150, 300 | C3, A2, D2, A4 | The judge's own errors: it doesn't know what a `discard`, a crash or a short history allow | world |


**What else failed in the final series**, by what the judge says, with an example. N is a number, F/x a name in a folder. 31 + 9 means 31 runs without a restore of the server and 9 with one. Runs named above are counted here, too, except those of A2, A4, A5, A8, B12 and D2, and 520156126. Most of these haven't been looked at one by one beyond the checks above: some are errors of the judge, most are about who wins, or about what a machine sees of its own changes for a moment. Three of the examples don't fail any more with today's judge and cores, so `open.txt` doesn't have them: 75160723, 310364933 and 310140675.

| Rule | The judge says | First series | Second series | Third series | Fourth series | Example |
| --- | --- | --- | --- | --- | --- | --- |
| B3 | contents of N = [..] arrived before F/x = N, which it needs | 1 + 3 | 0 + 7 | 3 + 6 | 0 + 3 | 310109744 |
| B3 | F/x = N arrived before F/x = N, which it needs | 1 + 5 | 0 + 1 | 2 + 6 | 2 + 9 | 310087850 |
| B3 | mode of N = N arrived before contents of N = [..], which it needs | 1 + 0 | 0 + 1 | 0 + 1 | 0 + 1 | 300426117 |
| B3 | F/x = N arrived before mode of N = N, which it needs | 2 + 0 | 0 + 0 | 0 + 0 | 0 + 1 | 310199443 |
| B3 | mode of N = N arrived before F/x = N, which it needs | 0 + 0 | 0 + 0 | 1 + 0 | 0 + 0 | 550340667 |
| B3 | F/x = N arrived before contents of N = [..], which it needs | 0 + 0 | 0 + 0 | 0 + 0 | 0 + 3 | 84033966 |
| B6 | lookup of F/x gave N instead of N | 31 + 9 | 14 + 2 | 25 + 7 | 24 + 9 | 73087174 |
| B6 | N is said to have N bytes, not N | 0 + 2 | 4 + 2 | 2 + 5 | 4 + 4 | 450172629 |
| B6 | the mode of N is said to be N, not N | 3 + 1 | 1 + 0 | 1 + 0 | 2 + 2 | 75160723 |
| B6 | F/x was removed here, and N is there again, as it was before | 1 + 1 | 2 + 0 | 2 + 0 | 2 + 0 | 73037589 |
| B6 | machine N showed N as F/x because of what is gone for good, and it is N | 2 + 0 | 2 + 0 | 1 + 0 | 2 + 0 | 310371325 |
| B6 | the time of N is said to be T, not T | 1 + 0 | 0 + 0 | 0 + 0 | 0 + 0 | 75035762 |
| B6 | link of F/x gave N instead of N | 0 + 0 | 0 + 0 | 0 + 1 | 0 + 0 | 550276562 |
| B7 | Linux still has N as F/x, which is N, and nobody tells it | 8 + 1 | 3 + 0 | 8 + 1 | 6 + 3 | 75174757 |
| B7 | Linux still has [..] at N of N, which is [..], and nobody tells it | 1 + 1 | 1 + 1 | 0 + 1 | 0 + 1 | 310191060 |
| B7 | read of N gave [..] instead of [..] | 0 + 0 | 1 + 0 | 0 + 1 | 0 + 0 | 73091164 |
| B7 | Linux still has old attributes of N, and nobody tells it | 0 + 0 | 0 + 0 | 0 + 0 | 1 + 0 | 590235263 |
| B10 | the status says that N pushes were lost in a restore, but N were | 0 + 3 | 0 + 1 | 0 + 1 | 0 + 5 | 310210811 |
| B11 | never sent: F/x = N | 1 + 21 | 0 + 22 | 0 + 28 | 0 + 23 | 300214718 |
| B11 | never sent: contents of N = [..] | 0 + 1 | 1 + 4 | 0 + 2 | 2 + 2 | 73089935 |
| B11 | never sent: mode of N = N | 0 + 1 | 0 + 0 | 0 + 0 | 0 + 0 | 310259255 |
| C1 | machine N sent something that no program did there: F/x = N | 5 + 23 | 0 + 31 | 2 + 19 | 2 + 28 | 75085380 |
| C1 | machine N sent something that no program did there: mode of N = N | 0 + 6 | 0 + 3 | 0 + 2 | 0 + 7 | 400064084 |
| C1 | machine N sent something that no program did there: contents of N = [..] | 3 + 2 | 0 + 1 | 2 + 5 | 1 + 13 | 310186370 |
| C1 | machine N sent something that no program did there: time of N = T | 0 + 0 | 0 + 0 | 0 + 1 | 0 + 0 | 550281305 |
| C1 | machine N sent something that no program did there: contents of N = [..] with additions from N | 0 + 0 | 0 + 0 | 1 + 0 | 3 + 2 | 72189211 |
| C2 | machine N showed nothing at /x when it heard of the restore, and now N is there | 0 + 4 | 0 + 8 | 0 + 4 | 0 + 8 | 400354667 |
| C2 | read of N gave [..] instead of [..] | 3 + 0 | 2 + 4 | 6 + 1 | 2 + 1 | 73092391 |
| C2 | F/x is N instead of N, the last save | 5 + 0 | 2 + 0 | 4 + 0 | 4 + 0 | 75066522 |
| C2 | N is [..], and the last save was [..] | 1 + 0 | 1 + 3 | 0 + 0 | 1 + 0 | 73137883 |
| C2 | machine N showed [..] in /x when it heard of the restore, and now that is [..] | 0 + 1 | 0 + 2 | 0 + 0 | 0 + 3 | 310084441 |
| C2 | nobody else wrote N, and it is [..] instead of [..] | 1 + 1 | 0 + 0 | 0 + 0 | 0 + 1 | 310326875 |
| C2 | machine N showed a folder at /x when it heard of the restore, and now nothing is there | 0 + 1 | 0 + 0 | 0 + 0 | 0 + 1 | 75076111 |
| C2 | machine N showed a file at /x when it heard of the restore, and now nothing is there | 0 + 0 | 0 + 1 | 0 + 2 | 0 + 1 | 450213609 |
| C2 | machine N showed a file at /x when it heard of the restore, and now N is there | 0 + 0 | 0 + 1 | 0 + 0 | 0 + 1 | 73078583 |
| C2 | machine N showed mode N of /x when it heard of the restore, and now that is N | 0 + 0 | 0 + 0 | 0 + 0 | 0 + 1 | 580241252 |
| C3 | N was changed by others long ago, and is [..] instead of [..] | 6 + 0 | 2 + 1 | 0 + 0 | 6 + 0 | 310269864 |
| C3 | others set the mode of N to N long ago, and it is N | 0 + 0 | 2 + 0 | 1 + 0 | 0 + 0 | 450159161 |
| C3 | F/x was given to N long ago, and is N | 1 + 0 | 0 + 0 | 3 + 0 | 1 + 1 | 310309407 |
| C4 | others put N there after the restore, no program here touched it, and F/x = N threw it out | 0 + 12 | 0 + 14 | 0 + 16 | 0 + 21 | 310390429 |
| C4 | N was edited here and removed there, and stays removed | 4 + 0 | 8 + 0 | 5 + 0 | 11 + 0 | 75025158 |
| C4 | F/x and F/x were to be exchanged, and are N and N instead of N and N | 4 + 0 | 3 + 3 | 2 + 0 | 8 + 0 | 310122323 |
| C4 | N was edited since its remover saw it, and is gone | 1 + 0 | 0 + 1 | 0 + 1 | 0 + 3 | 310289328 |
| C4 | F/x was N, which its remover never saw, and is gone | 1 + 0 | 0 + 0 | 0 + 0 | 0 + 0 | 310340230 |
| C4 | N isn't where it was put: nobody knows its folder N since a restore | 0 + 0 | 0 + 1 | 0 + 5 | 0 + 1 | 450273738 |
| C4 | N is back as [..] instead of [..] | 0 + 0 | 0 + 0 | 0 + 0 | 1 + 0 | 590043610 |
| C5 | nobody else touched F/x, and it is N instead of N | 13 + 4 | 12 + 0 | 8 + 0 | 12 + 0 | 75098162 |
| D1 | F/x is said to be missing | 14 + 1 | 16 + 0 | 10 + 2 | 1 + 0 | 310364933 |
| D1 | F/x is said to be missing, but it is N | 1 + 4 | 0 + 1 | 2 + 2 | 2 + 2 | 310361111 |
| E1 | the end of N was said to be at N, not at N | 1 + 0 | 0 + 1 | 1 + 0 | 0 + 0 | 310140675 |
| E3 | the list of N has N as F/x instead of N | 2 + 2 | 9 + 4 | 7 + 1 | 6 + 2 | 450385794 |
| F5 | nothing is unsent, says the status, but F/x = N is | 0 + 5 | 0 + 3 | 0 + 2 | 0 + 3 | 73130775 |
| F5 | the status doesn't say that the server refuses | 1 + 0 | 4 + 3 | 4 + 0 | 1 + 0 | 450015771 |
| F5 | nothing is unsent, says the status, but contents of N = [..] is | 0 + 0 | 0 + 2 | 0 + 1 | 2 + 1 | 400416440 |
| F5 | Linux still has N as F/x, which is N, though the status says current | 0 + 0 | 1 + 1 | 1 + 1 | 0 + 0 | 73164523 |
