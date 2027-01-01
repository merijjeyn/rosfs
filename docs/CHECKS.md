# What checks each rule

For every rule: where the code keeps it, what checks it, and what no check covers yet. The planted bugs of a rule are in `spec/bugs`; `tools/bugs --list` shows them with their rule, and each names the check that must catch it. Add to this file in the same commit as a check. The commit numbers named here are from before the publication: the published history has others.

**What the world's judge lets pass stands line by line in [spec/world/EXCUSES.md](../spec/world/EXCUSES.md),** with how often, and whether a user is told. A clean run says only that nothing happened but what stands there.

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
| A7 | `client/core`, `client/sending`, `server/push` | world: refused changes stay, new writes fail, `retry` sends them, `discard` ends them, each at any time. client: cases; gone (contents that are nowhere hold up only their file, also after an update from 0.1.0, and `discard` throws away what the status has named or nothing). tree: what can't go holds up nothing that doesn't need it. server: a recovery undone. app (on Linux): reader | |
| A8 | `client/linux`, `client/outbox`, `server/push`, `server/calls` | world: the server refuses nothing that was accepted, also with room for a few files only. Whoever may only read is told so when it comes and whenever that changes, and from then on changes fail with EROFS and aren't in the journal. What a client shows because something is gone for good is compared with what the server then has. server: space runs out, a thousand machines, whoever may only read. client: whoever may only read (each kind of change), whatever others do (its rights change meanwhile). serve: a changed token file. worker: example. app (on Linux): leaving, full, reader. disk: full of unsent | world doesn't judge an error that comes too early |
| A9 | `server/tx` | server: any order, a folder that a restore took away. serve: what is due after a restart | world: only that what lost is in the history |
| A10 | `server/plan` | world: `rosfs restore` of a file or folder, in its place or under another name, while another machine changes it: in every order (the small models `brought` and `brought-to`) and in random runs. server: A10. app: past. tree: every pair | |
| A11 | `server/bucket`, `server/rows`, `client/loading` | world: no pack is deleted that a version needs. server: any order, every order of four; several backups and storages that were left, all with one bucket, and each still has everything for 30 days if the restores were announced, or for a day if not; an upload of a day ago counts for no push, and a delete that the server before a restore asked for comes late. serve: what is due after a restart, also where the database couldn't be opened at first | |
| A12 | `server/push` | world: the history stays under its limit once nothing is promised, and no write is refused. server: any order; a file that lost its name takes hardly more than any other | |

## B. Everybody sees the same

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| B1 | `server/push` | world: revisions rise by one, news come in order. server: any order. client: cases, a file that is closed | |
| B2 | `server/push`, `serve/fs` | world: a push is applied whole or not at all, and touches nothing else. serve: B2. worker: sockets | |
| B3 | `client/sending`, `client/outbox`, `tree/ahead` | world: nothing arrives before an earlier change that it needs. client: whatever breaks. tree: ahead. server: any order | |
| B4 | `client/record`, `client/sending`, `server/bucket` | world: no push applied twice, none that wasn't sent, across crashes and restores. server: any order, who was forgotten. client: whatever breaks. worker: replay. serve: 50 concurrent clients; a server killed with `kill -9` during a push and an upload, and then every acknowledged file read back byte for byte | |
| B5 | `client/picture` | world: every answer is the server's tree with the unsent changes on top. client: whatever others | |
| B6 | `client/picture`, `client/linux` | world: the same, with Linux's caches between. client: a normal folder | |
| B7 | `client/linux`, `client/loading`, `client/news`, `fuse/reply`, `server/server` | world: what Linux keeps is right, or a notice about it is on its way, also if a program comes late to an answer that has the attributes of a file (ten small models, from `linked` to `linked-dies`). client: no notice before the answer that it belongs behind, a rename of two names of one file. app: raced, twice, untouched, overdue (a program comes late to the answer to its `ln` or `mknod`). fuse: good for no time, the last file that an answer made. worker: pressure, sockets. serve: slow client | memory-mapped files: app |
| B8 | `client/news`, `client/core`, `fuse/notes` | world: a second after a connection ends Linux keeps nothing, and nothing is answered before all was heard. app: late, hopeless, slept, jumps, filled. fuse: everything is forgotten. memfs: notices | |
| B9 | `client/news`, `server/server` | world: whoever comes back late sees the same in the end (B11). client: cases | |
| B10 | `server/server`, `client/news`, `serve/fs` | world: numbers aren't used again, the status counts lost pushes, unsent changes win over what was put back. server: a recovery undone, nobody spoke of it, said several times while others join, nobody taken for a copy; others come in first, and it is said then or never; no number of a client twice, whatever the clock does. serve: B10. worker: restore. tree: cases by hand. client: a machine that came after the backup, with something unsent or not, and then a storage that knows it again; fewer pushes than had arrived, and nobody says so; as many, but others; an ordinary restore that took nothing, whatever was on its way; taken for a copy after a restore, or after one was undone; without a restore nobody makes the server say that there was one, whatever becomes of state folders and tokens | a file number given out twice after a restore nobody speaks of isn't counted (DESIGN, section 4) |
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
| D5 | `sql/sql`, `server/calls` | wire. tree: a normal folder. sqlhost. fuse: names that are too long. app: times (35 ways to change a file, next to a normal folder, on both machines, after a kill and a new mount), tools (rsync, tar, cp, git and make go by the times) | machines whose clocks differ |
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

Runs of the world that still break a rule. **No line loses contents without a word in normal use,** which means: the server wasn't restored from a backup, and nobody said `rosfs discard`. In one such line `sync` says Ok although a `mv` is missing (83075393). Where a restore or a `discard` comes first, the lines say what goes wrong. What a user has to know of it is in README, USE.md and SELFHOST.md.

`spec/world/open.txt` has the shortened events (steps, seed, rule, events) of every line but 600557 and 695028477, and one example for each message of the judge that came up in the first four series. `world check SEED 'EVENTS; settle'` shows one, and `world seed` shows it step by step. **Take a line out here and there when these events are clean**, and only then: another client makes other steps of the same seed, so a clean seed shows nothing.

**With 0.1.1 the events had to be found anew.** A machine's number decides how long it waits before it comes back, and these numbers count from the clock now. 59 lines were clean only for that, and not mended. With a pause somewhere else nearly all fail as before, and those events are in the list now. Seven lines couldn't be found again, and nobody knows why: 302642, 230230282, 300214718, 310397580, 450020465, 450273738 and 590003060. They aren't in the table any more, and may still be true.

**The six final series for 0.1.** Each had seeds that nobody had run, but for 100,000 runs of the first, and ran on the commit named and on an earlier one, with the same judge on both. How often a run fails is said only of such seeds: everything found in older ones has been mended.

| Series | Commit | Before | Runs on each | Failing before | Failing on the commit | Of these known kinds |
| --- | --- | --- | --- | --- | --- | --- |
| First | 9d7eb17 | f422571 | 1,200,000 | 262 | 256 | 13 |
| Second | b8375cf | 9d7eb17 | 1,200,000 | 11,584 | 249 | 21 |
| Third | 9b31da4 | 0eb7db9 | 1,200,000 | 262 | 259 | 24 |
| Fourth | 233ce3aa | 9b31da4 | 1,600,000 | 796 | 338 | 26 |
| Fifth | b704c8ee | 4216abba | 2,250,000 | 604 | 422 | 28 |
| **Sixth, the cores of 0.1.0** | 6ae4185e | 773e8ba8 | 2,450,000 | 153,075 | 709 | 31 |

"Failing" means that the judge misses something, and that isn't how often something is lost: most of these runs are about which of two changes at the same moment wins, or are errors of the judge. The figures of two series can't be compared, since the judge and the kinds of runs changed in between.

**Each series found something, and each time there was something that its judge couldn't see.** What it couldn't see is why a clean series says less than it seems to:

| Series | What it found on its commit | What its judge couldn't see, and how that came out |
| --- | --- | --- |
| First | Single runs after a restore | After a restore `sync` and `fsync` said that all is well, though pushes were gone. That `lost` counted them was enough for the judge |
| Second | More of these. Nothing without a restore | It let every error from a file pass, and let go of what was written into open files without a name when RosFS died. Seen when its runs were read |
| Third | Two errors without a restore, both mended: an old answer to `ln` came over newer contents (B7), and a write into an open file without a name was gone after a crash (A2) | What `discard` does at any other time than after the server refused something. Seen in newer kinds of runs: four errors of the client, all mended |
| Fourth | Three false "saved" with `discard` and a crash | That a machine which comes to the folder after the backup can't make files any more when that is put back. In no run did a machine come later. Now they do from 600 million on |
| Fifth | Nothing without a restore that the judge names by itself | **Writes into an open file that had lost its name to another machine were nowhere, without a word and without a restore** (C2, A4). If two machines had used the name, the judge asked for nothing. It came out when three of its runs were read |
| Sixth | Two things without a restore, both in the list below: a later save that only the history shows (at least six runs), and a machine that is `refused` after a long time without a connection (one run) | What a program wrote between a restart of the mount and the first news from the server. Asked for since then, 127,500 runs found nothing more |

**The sixth series in detail.** Nearly all of the 153,075 failing runs on the old cores are the error that came out with the fifth series. 709 runs fail on the cores of 0.1.0: 31 are known kinds, 344 need a restore or a `discard`, and 334 need neither.

- **Of these 334, 80 were errors of the judge**, and are mended. It still finds the errors that are put in on purpose, and the lost writes of the old cores. The other 254 by rule: B6 62, C1 47, C4 28, C2 24, C5 16, B11 13, E3 11, and 53 more in 14 rules. 158 of the 254 fail on the old cores with the same message.
- **They weren't all read.** Checks that don't ask what the judge expects went over all 334: whether every byte that a program wrote has been at the server, whether a `sync` that said Ok was right, whether anything is in a file twice, and whether Linux shows the server's names, sizes and modes in the end. Where these missed contents, the run was read. The bytes that never got to the server (13 runs) had been overwritten, cut or removed by a program on the same machine, or there was nothing new to send. In about 80 runs the last check left out a machine that was still busy or refused.
- **77 runs fail only on the new cores.** 22 were errors of the judge, and 22 fail on the old cores with the same shortened events. Of the other 33, all but one have a write into a file without a name, which the old cores don't send. Nine were read: in three, a later save is only in the history, and in the others the files are right and the judge isn't. The rest was only gone over by the checks, which found nothing.
- **The 344 with a restore or a `discard`** were gone over by the same checks, and where these or the judge saw a false "saved" for contents, the runs were read. In 29 more `sync` says Ok though the judge misses a name; only two of those were read. In 13 runs, contents that had arrived went with the restore, and `lost` is above 0 on the machine that wrote them. In five, `fsync` says Ok after a crash and a `discard`, as in the fourth series.

**The hardest kind of runs was missing in the sixth series,** and nobody had said so: seeds from 60 to 66 million, in which programs keep their files open and move names about all the time. In the sixth series about 1 run in 3,500 fails, of these 1 in 90. They were run afterwards on the cores of 0.1.0, 114,000 of them, and 1,237 failed.

- **62 runs fail without a restore, and none of them loses contents** (four are of 30,000 ordinary runs that ran with them). The same independent checks went over all 62, and where they missed bytes or doubted a `sync`, the runs were read.
- More than half of the 62 were two errors of the judge, both mended. It mixed up two changes of the same moment if a name got the same file twice, and the world let Linux keep a page that Linux cuts off. The other 28 still fail. Two of them are read to the end and in the list below: a move is undone when somebody makes its first target at the same moment (60615476), and an `fsync` fails though nothing is gone (60609784).

**How often something goes wrong after a restore,** in 550,000 runs in which machines join and everything rests now and then, which is closer to life:

| | Once in | Where the contents are |
| --- | --- | --- |
| A move or a removal is undone, and `sync` says Ok | 79,000 runs | in the folder |
| A file is made again twice | 92,000 runs | in the folder or the history |
| What was written into a file after another machine had deleted it is gone | 183,000 runs | nowhere |

**What the world can't see:** times and owners (`app` looks at them), link counts, mapped pages, a full disk of the server, and the mount itself (`app/mount`, `pkg/fuse`), which it doesn't run. Its folders are small: a few files, up to four programs. And this only counts runs that the judge calls failing. Where it excuses too much, nothing shows up.

**What the world does in one step, though it takes time in life:** putting the storage back. The old server doesn't go on beside the new one, and only its deletes arrive late. Not tried at all, and open for 0.1.2: a backup of a whole machine, with the server and its clients on it, that is put back.

**Small models:** 53 for 0.1.0, each with a few calls and one or two failures, tried in every order. All of them ran on the cores of 0.1.0, and none found anything. 40 ran to their end. 13 are too large for that and stopped at their limit: seven of the 16 for writes into a file that lost its name (`lost-…`) at 12,000,000 states, six older ones at 3,000,000. What lies beyond isn't checked there. On the cores before the mend, one of the `lost-…` models shows the lost write in under a second.

**Seven more for 0.1.1:** a file with several names that a restore takes (`restored-names`), one whose name somebody gives back (`lost-given-back`), one that the server forgets while it is open (`lost-packs`), somebody who gets in before the host says that the storage was put back (`door-numbers`, `door-behind`, `door-again`), and a delete of the old server that arrives after that (`late-delete`). On the cores of 0.1.0 all but `lost-packs` and `late-delete` find the fault that they were made for. Those two show theirs only with events by hand, and no order that was tried found it by itself. None ran to its end.

**What the random runs try, and what they don't.** "Every" means in any run, whatever its seed.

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
| After a restore somebody gets in before the host program says so, in every second run it never does | seeds from 720 to 730 million |
| A state folder is copied, or a whole machine is put back to an older disk | seeds from 730 to 740 million. From then on only the server is judged: it never takes itself for a storage that was put back. What such a machine shows: client and server, in part |
| A delete that the server asked for before a restore arrives after it | wherever it falls so, and the small model `late-delete` |
| A state folder is deleted | as a machine that goes for good, and another one of the same user that comes |
| A machine and a server whose versions don't match | no: see F7 |
| Clocks that differ from each other, or go back | no: server and app have checks of it |
| `--space` or the server's limits change with a restart | no: they stay what they were at the start |
| A right is taken away for good, and the run ends so | no: before the end everybody may write again, and every machine gets a `retry` |
| Mapped memory, locks, owner and group | no: app |

**Used so far**, in millions of seeds: 

| By | With 100 steps | With 300 steps |
| --- | --- | --- |
| The world's builder | 2 to 2.2, 5 to 5.2, 70 to 70.04, 200.1 to 200.16, 220 to 220.3, 240 to 240.2, 260 to 260.2, 280 to 280.2, 300 to 300.6, 320 to 320.4, 340 to 340.15, 400 to 400.6, 450 to 450.3, 520 to 520.6, 530 to 530.4, 580 to 580.6, 581 to 581.6, 582 to 582.6 | 0.5 to 0.52, 0.7 to 0.72, 71 to 71.04, 72 to 72.2, 73 to 73.2, 74 to 74.06, 75 to 75.2, 77 to 77.05, 77.1 to 77.3, 78 to 78.05, 79 to 79.1, 200 to 200.02, 210 to 210.02, 230 to 230.3, 250 to 250.2, 270 to 270.2, 290 to 290.2, 310 to 310.4, 330 to 330.25, 331 to 331.25, 350 to 350.12, 450 to 450.4, 531 to 531.2, 550 to 550.4, 590 to 590.4, 591 to 591.4, 79.2 to 79.4, 601.1 to 601.11, 602.1 to 602.12, 603.1 to 603.13, 600.5 to 600.5015, 606 to 606.03, 651 to 651.01, 653 to 653.02, 655 to 655.02, 656 to 656.03, 661 to 661.01, 667 to 667.02, 671 to 671.01, 673 to 673.03, 675 to 675.03, 676 to 676.1, 71.1 to 71.11, 78.5 to 78.51, 621 to 621.1, 674 to 674.1, 593 to 593.4, 79.4 to 79.6, 623 to 623.1, 677 to 677.1 |
| The server's builder | 7 to 7.2, 240 to 240.3, 260 to 260.15, 280 to 280.3, 310 to 310.1, 410 to 410.3, 430 to 430.015, 470 to 470.15 | 230 to 230.3, 250 to 250.3, 270 to 270.2, 290 to 290.3, 320 to 320.15, 420 to 420.3, 440 to 440.008, 460 to 460.15, 592 to 592.1, 612 to 612.1 |
| The client's builder | 0.6 to 0.6015, 30 to 30.1, 121 to 121.3 | 0 to 0.02, 71 to 71.02, 76 to 76.04, 120 to 120.2, 125.4 to 125.5 |
| The tree's builder | 100 to 100.64, 500 to 500.48 | 62 to 62.12, 65.04 to 65.1, 510 to 510.4 |

From 60 to 70 million, programs keep their files open and move names about a lot, in every second one on a machine alone. From 66 million these are ordinary runs on one machine. Used there, with 100 steps: 60 to 60.01, 60.1 to 60.3, 62 to 62.04, 64 to 64.4, 66 to 66.6. With 300: 61 to 61.06, 63 to 63.01, 65 to 65.2, 66.6 to 66.8.

With 150 steps the world's builder has run 0 to 0.1, 3 to 3.1, 80 to 80.2, 83 to 83.15, 84 to 84.15, 90 to 90.2, 93 to 93.1, 94 to 94.15, 95 to 95.02, 100 to 100.3, 103 to 103.15, 104 to 104.1, 600 to 600.003, 601 to 601.02, 602 to 602.02, 603 to 603.05, 605 to 605.05, 607 to 607.06, 631 to 631.02, 681 to 681.01, 683 to 683.02, 685 to 685.03, 690 to 690.004, 691 to 691.02, 692 to 692.02, 693 to 693.05, 695 to 695.03, 696 to 696.06, 705 to 705.02, 86 to 86.15, 96 to 96.15, 105 to 105.1, 620 to 620.2, 684 to 684.1, 694 to 694.1, 704 to 704.05, 110 to 110.05, 710 to 710.05, 600 to 600.05, 87 to 87.15, 97 to 97.15, 106 to 106.1, 112 to 112.1, 622 to 622.2, 687 to 687.1, 698 to 698.1, 706 to 706.05 and 712 to 712.1. The client's builder has also run 0 to 0.04 with 150 steps, 0.6 to 0.6015 with 600, about 82 to 82.02, 88 to 88.1, 122.3 to 122.33, 122.4 to 122.41, 124 to 124.2 and 125 to 125.3, and some by hand around 40, 50 and 100 million, without exact limits. The server's builder has run 697 to 697.1 with 150 and 6 to 6.0015 with 1,000.

**No broken rule, but to be better after 0.1** (one that is broken, C2 before Linux 6.16, has its plan in DESIGN, section 12):

- After a restore, `fsync` can fail for a file that is there with all that was written, if `mv --exchange` and `rm` of its names weren't sent yet. And such an exchange may be undone without `lost` counting it, so `rm` finds nothing under that name (seen on real mounts; no contents are lost).
- A save over a file that had lost its name and has it back could lose to an older one in 0.1.0, and nobody was told. A client of 0.1.0 still does that, whatever the server is.
- The same save, if 0.1.0 had left it in the journal unsent together with the write before it, still goes to the history after the update. Saves made after the update don't.
- What old versions, removed files and files without a name take in the bucket counts toward no limit, and `status` doesn't say how much it is (DESIGN, section 3). The server knows the size of every pack, so it could.
- `--state` with a folder that has something else in it, if only `lost+found`: the mount refuses, which is right, but says "the journal is of another version". It should name what is in the way.
- Whoever writes more than 1 GiB in one go writes at the speed of the upload from there on (A8). The client should ask for more room in time, also while something is on its way. The same mend is for a file that grows by more than 1 GiB in one step while another program writes all the time: the client never gets to ask, and after a minute the step fails with "No space left on device". On a real mount with 50 ms to the server and back, a write every 20 ms was enough for that, one every 100 ms wasn't.
- `stuck` goes on naming an old upload error after `revoked`, also when uploads would work again, until `retry`. With `refused` it should say nothing.
- After a restore, something that a program had moved or removed may be back in its old place without `lost` counting it: five runs in the table below, and 230001656, 310101816, 73055367 and 72090260.
- After `retry` on a copied journal a machine is a new client, and doesn't know any more how many pushes of the old one had arrived. If an older backup is put back later, `lost` counts only those of the new one (B10, F5): 2 instead of 5 in a trial.
- Two restores within seconds could give the same file numbers out twice (B10). After a restore the server counts on from the clock, 1,024 numbers for every millisecond, and each machine that the backup doesn't know gets 65,536 of them at once. So if 100 such machines come, and a backup is put back again within 6.4 seconds of the first restore, the new numbers begin among those that they have. The world has seen numbers go back like that (branch `model-j`, 690003177), but no file number used twice.
- **The same happens for sure, not only within seconds, if the clock was behind at an earlier restore** (B10, since 0.1.0). Numbers are then up to 17 minutes ahead of the clock. A backup that is made in that time and put back later in it counts on from its own last number, and so did the storage that was left: a file number means two files, and what a machine from there has unsent for one is taken for a new version of the other. That takes a wrong clock, a restore, a backup and another restore, all within minutes. More luck there was tried and taken back: it put numbers ahead of a clock that is right, as soon as somebody ran `--restored` twice, and a machine from that line was refused for good when the restore was undone (A7). `lines_tests` leaves out exactly this case; it was found there.
- **Whoever has a token that is valid can make the server believe that it was restored, as often as he likes**, also if he may only read: with a revision, a client number, a session or a push that the server never had. All four tried on the server of 0.1.0, which does the same. By mistake no client does that (B10). On purpose, every machine then loses its connection and loads everything anew, each time. What is stored stays as it is. For open files and for what is unsent at that moment it is as after any restore, with the rare faults named here. In 0.1.1 the bucket also deletes nothing from before that moment for 30 days. G1 and G2 speak of changes and pushes, not of this. **Proposal for 0.1.2, not tried:** only who may write makes the server do that. Who may only read gets a `Reset` for himself alone. Who may write could remove every file anyway.
- A `chmod` or `chown` of a folder is lost if another machine removes the folder at the same moment and something new brings it back (676090293 below). Its place is `Draft.attr` in the tree.
- After a restore, a swap of two names can go wrong in two ways (676033124 and 681006111 below). To be looked at together with the names undone by a restore.
- After a restore, the last save into a file that was removed here can lose to an earlier one of another machine. There are two ways to it, and one has a mend already (655019684 below).
- `rm` of one of several names of a file does nothing if another machine has just written to the file, so the name comes back (C4, as DESIGN has it). The write would be safe under the other name.
- `ln a b` can fail with "No such file", if another program has asked for the attributes of `a` just as `rm` of another of its names ended. Linux then counts one name too few until somebody asks again. Seen only with a program that asks all the time.
- After a restore, a client before 94cba80 could come to have a name that leads to a file that isn't there, and a trap in `tree.Draft.unname` ended its process (66480358, 65053339). Since then no run of the world has ended so. `tree-trap` makes an error of the trap and lands after 0.1. Then the world should look for such names after every event.
- A program that writes into an open file after it was deleted keeps a whole file of the journal (64 MiB) in use until it closes that file, however little it wrote. With the smallest `--space` (320 MiB) one such file is enough, with 384 MiB two, with 512 MiB four: then every write and every new file here fails with "No space left on device", with nothing unsent (E4). With 10 GiB it takes more than 150. Measured on a real mount, with at least 100 MiB written between them. What such files need should move on into the newest journal file when it is small.
- An open file that was deleted gives errors after a crash of the mount process (DESIGN, section 12). It could go on. Three things are missing, and none is tried yet. **What was written into it after it was deleted** is in the journal already, and the new process keeps it until Linux lets go of the file: it would only have to serve it instead of answering EIO. **What was never sent before it was deleted** is nowhere: the client would have to write it down when the file is deleted, one more record for each such file. **If a process dies just as Linux lets go of a file**, the next one never hears of that. It can ask: Linux answers a notice about a file that it doesn't have with ENOENT.
- A version that lost is in the history under the name that its file was meant for last. If somebody moves `b` to `a` and writes into it, while another machine puts a file of its own at `b`, that can be `b`: then `rosfs history a` doesn't show what was saved as `a` (695028477). `lost` has all of them.
- `rosfs restore` doesn't take `--lost` together with `--to`. The server can do it, and with `curl` it works (SELFHOST).
- A folder that a program has open, though it is removed, can keep its old mode after a restore: `fchmod` says Ok, and `fstat` goes on showing the old one. Seen on real mounts (b704c8ee): this machine makes `d` and opens it, another one makes `d`, too, a backup is taken, this machine removes `d`, and the server is restored before that is sent.
- **After a restore, a mount with a small `--space` can refuse every new file with "No space left on device" until it is started anew.** Nothing is unsent then, and the status gives no hint (E4). Seen on real mounts, also with 0.1.0, by what the machine had written since the backup: with 320 MiB after 100 MB, with 512 MiB after 240 MB, with 768 MiB after 600 MB; not with 1 GiB after 240 MB. The cause isn't proven. Perhaps the checkpoint at the restore still needs what was in the cache then, and the client asks for the next one only once something in the journal was freed.
- **If a restore is undone, `refused` can go on saying `contents are gone`, though the server has them again** (694037869). `discard` then throws away what could be sent. Without it nothing is lost: everything else goes on. To be mended by forgetting, at each restore, which contents were missing before (A7, F5).
- **A program that has a file open while a restore is undone may get ESTALE**, although the file is there again. After the restore its file was made again under another number, and that number is what the undone storage doesn't know. Nothing is lost without a word: the status counts it, and whoever opens the file again reads what is there (D2; 694000525, 694007353 with the server of 0.1.1).
- **A time that is set while a mapping still has changes is lost (D5).** A program changes a file through a mapping and sets its time before it closes the file. Linux hands the pages over only after that, and then they count as a new write: the file has the time of the closing. In a normal folder it has the time that was set. If the file is closed first, all is well, and so it is with `cp -p`, `tar` and `rsync`, which don't use mappings. The time is too new, never too old, so at worst something is copied or built once more.
- **The time of a folder can go back (D5).** A program sets it while something large made in there before is still on its way, then a new file is made in there, and an `fsync` sends that ahead. Afterwards the folder has the time that was set, on all machines. `tree.ahead` leaves it so on purpose, or an `fsync` would wait for the large file.
- **Set-user-ID and set-group-ID bits stay in two cases where ext4 clears them (D5).** `chown` that names neither an owner nor a group leaves both. And when another user writes into a file, its set-group-ID bit stays if the group may not execute it. On the mount neither bit gives anybody rights (G5: `nosuid`).
- **A hard link to a file that the restored server doesn't know can cost writes, without a word.** In the client's simulation every sequence of three moves, exchanges, links, removals and new files over four names was tried, all unsent when the server is restored. In 12 of 3,695, what a program writes afterwards into a file that it has open never arrives, and `fsync` says Ok. All 12 begin with such a link, for example `ln b a; mv k a; mv b k`, where the backup has b and not k. The file is made again with only one of its two names (`tree/rebase`). The random runs never met it.
- Errors that no document names: ESTALE and not ENOENT from a folder that is just being removed; while a machine's rights are taken away, EIO or "No space left on device" and not "Read-only file system"; and after a restore, EIO from a file whose contents are gone, a moment before the status says so. Each came up in 1 to 9 of 1.6 million runs.

| Seed | Steps | Rule | What happens | Whose |
| --- | --- | --- | --- | --- |
| 462075 | 300 | C5 | A new file loses its name to one that others had moved there before. In the history | client |
| 50225969 | 100 | B11 | After a restore, a move into a folder that went with it isn't done: the file stays under its old name. The status counts it | client |
| 2068963, 5127011, 520121510 | 100 | C4 | After a restore, a file is made again only to be removed, and throws out what others have put there since. In the history | client |
| 5160748 | 100 | C4 | The same, by a file that is made again under a name and moved away from it. In the history | client |
| 79874 | 150 | C2 | A write brings a removed file back under a name where another one is by now, which the same program then moves: the move finds nothing. In the history. **Not to be mended by bringing back the file that was to replace the other**: then a file that a program has removed is there again and throws out what others put there (B6: 100002480, 100264441 and 100444506, each x300; rows in "table: a move the other way brings nothing back") | tree |
| 600557 | 600 | C5 | A machine moves files over ones that others have exchanged meanwhile, and then makes and exchanges new ones: a new file ends without a name. In the history. Seen with the cores of 4721486 | tree |
| 100254683 | 300 | C4, B10 | After an exchange, a crash and three restores, the client removes a file that no program removed. In the history | client |
| 100169875 | 300 | B6 | Not looked at on its own yet: a name is there again that should be gone | client |
| 220214113 | 100 | B11 | After a restore, a file that a program had moved and removed is there again. `sync` fails once. Nothing that was written is missing | client |
| 230001656 | 300 | A5, B11, E3 | The same with one of two names of a file, and there `sync` says that everything is saved | client |
| 310101816, 73055367, 72090260 | 300 | F5, B11, B3 | The same with a folder, and with a file that a program had moved and removed. `sync` says that everything is saved, if it is asked | client |
| 331025158 | 300 | B11 | After a restore, a name that a program gave with `mv` isn't there in the end. The status counts a loss, and the next `sync` and `fsync` of the folder fail once. The file that was moved is in the history. Why isn't known yet | client |
| 75053933 | 300 | A4 | After a restore and then a power loss, the first `fsync` of a folder says Ok, though a name in it is gone. The new process can't know which folders that concerns (DESIGN, section 5). The status counts it, and the next `sync` fails once | client |
| 72159815 | 300 | B3 | An exchange (`mv --exchange`) that isn't sent yet when the server is restored is sent twice, and a removal after it takes the wrong file. In the history. Perhaps the same as 100254683 | client |
| 310260796 | 300 | B11 | After a restore, a file that others had made is made again under its old name, though a program here has moved it away and put a new one there. The old one wins, and the new one is in the history. The status counts a loss, and the next `sync` fails once, but the one after that succeeds | client |
| 120081746 | 300 | C4 | After a restore and a power loss, a second name (`ln`) in a folder that the restore took away isn't there. The status counts it | client |
| 120197744 | 300 | C4 | After a restore, a new file takes the place of one that another machine has made again there | client or world |
| 76008866 | 300 | C2 | After two restores in a row, a file that a machine showed isn't there any more | client or world |
| 120103827 | 300 | B6 | A write that arrives after a month loses, and a later removal of the file names the version of that write. The server doesn't take it: the file is there again | client |
| 270189422 | 300 | C1 | An exchange loses. A `mv` that a program made after it then moves the file of another machine that has the name by now, instead of the one that the program saw there. Nothing is lost | client |
| 26098 | 300 | B11 | The judge's own error: it misses a step of a file that its program has removed since. The end is right | world |
| 500041 | 300 | B11 | The judge's own error: after a restore it asks for what was written into a file that had no name any more, as the server had said | world |
| 800474, 802916 | 600 | B6, C1 | The judge's own error: what is gone for good (C3) decides what a name shows, and it doesn't see which unsent change that is about. In the end the server's tree is as the client showed it | world |
| 702625 | 300 | C5 | A folder isn't removed, because a file of another machine is in it. The judge says that nobody else touched it | world |
| 600551 | 600 | C2 | The judge's own error: a move arrives a month late, after a restore, and others had moved the file before. Theirs stays (C3), and the judge misses it at the other name | world |
| 716684, 79029889, 330113502, 331131486, 75107770 | 300 | F5 | The judge's own error: contents of a push that was prepared but not sent yet were refused; it is sent, refused, and then the status says so | world |
| 230135962 | 300 | B3 | The judge's own error: a program writes into a file that its machine knew to be removed, a restore brings the file back, and the removal is made again. The judge asks for what was written | world |
| 290005226, 310264154, 400078312, 520390209 | 100 to 300 | A2 | The judge's own error: `mv` from one name of a file to another name of it does nothing, so it is in no record | world |
| 330194904 | 300 | E1 | The judge's own error: another machine writes into a file and removes it in one push. Who has it open sees what was written last, and the judge wants what was there before | world |
| 310046064, 310196129, 75098146 | 100 to 300 | A5, B11, F5 | The judge's own error: a program writes into an open file whose name others have taken, or that it has removed itself. The judge asks for what was written, mostly after a restore | world |
| 310015488 | 300 | A2 | The judge's own error, after a restore: it asks for contents that a newer write replaced, or whose file this machine removed | world |
| 66617442 | 300 | A4 | The judge's own error: a power loss takes the record of a removal. An earlier move that had arrived empties the same name, and so the judge takes the removal for arrived | world |
| 531126817 | 300 | A5 | The judge's own error: another machine's new file has the name by then, and the exchange goes with that one | world |
| 310244315 | 300 | A5 | The judge's own error: `mkdir e; mv d e` leaves the former `d`, and after a restore the judge asks for the new `e` | world |
| 310066967 | 300 | C1 | The judge's own error: a removal loses, so what was written into the file after it is sent. The judge doesn't expect that | world |
| 73089935 | 300 | B11 | The judge's own error: a program replaces a file with `mv` and then changes the size of the old one, which it still has open. The judge asks for that | world |
| 64249499 | 100 | A4 | After a restore, `mv --exchange` after a hard link that had arrived moves the linked file away from its first name. Then that name is gone. What a program writes into the file, which it has open, is only in the history. 16 more of the kind | client |
| 64186449, 66168272 | 100 | A4 | After a restore, `mv --exchange` with a new file, after a move that had arrived: the older file is only in the history, though it should have a name. So is what a program writes into it. 17 more of the kind | client |
| 65196277 | 300 | A4 | After a restore, a file whose removal was on its way is back, with what a program wrote into it meanwhile, and it wins over one that is moved there then. That one is only in the history. 12 more of the kind | client |
| 65041579, 65124373, 65163035 | 300 | A4 | After a restore, a file that a program has open has no name in the end, though it should. What is written into it then is in the history in 65041579 and 65124373; why isn't known yet. In 65163035 it is nowhere, and `fsync` says Ok, because a program here had removed the file under the name that the folder showed: a second restore had undone a `mv`, so the file was there under its old name. `lost` is above 0 | client |
| 531006530 | 300 | A5 | After a restore, the process dies while it hears of that. A folder that the restore took isn't made again, and the next `sync` says Ok. The status counts it | client |
| 83075393 | 150 | C1, B11 | Others remove `d/b`, and `rosfs restore` brings it back under a new number, while `mv d/b a` isn't sent here. Then the program does the same `mv` again, and it falls away together with the first. No file is missing, but one is still at `d/b`, and `sync` says Ok. The second `mv` names the old file as what it replaces. On the server that never was at `a`, and it was removed over 10 seconds ago, so the whole change counts as too late (C3). Either the client names what the server will really have there, or `Draft.settle` takes it for a step of the same client, as `Draft.left` does | client, tree |
| 90179248 | 150 | C1 | After three restores within a second, a file that is made again gets another number, and what a program writes after that into the one that it has open is only in the history. The status counts it | client |
| 694001721 | 300 | C1, A4 | A restore is undone while a file that is open, and that the client had made again after the restore, has something unsent. The server has the old file again, and the client puts what it makes again in its place. But what programs have open now leads to the old one: from then on what they write is only in the history, and `fsync` says Ok. The client would have to remember that the two numbers were one file. So start programs anew after that (SELFHOST) | client |
| 60609784 | 300 | D2 | `fsync` fails with EIO, though nothing is gone: a program here removes `a` and makes `b`, another one shortens the open `a`, and meanwhile another machine gives `a` the second name `b` | client |
| 694003214, 694003723 | 300 | B3, C4 | Two restores in a row, and a file in a folder that another machine had made. After the second one the client doesn't know any more what that folder was called, so the file comes without its name, and is only in the history with all that is written into it. `lost` counts | client |
| 60615476 | 300 | C5 | `mv a b; mv b d/a`, and meanwhile another machine makes a `b`: then neither move is done, and the file stays at `a`. Nothing is lost | tree |
| 725018117 | 300 | C1 | After a restore that took a new folder, a file with two names in it is made again, and one of them arrives a second time. The contents are in the history | client |
| 725013327 | 300 | C4 | An exchange with a file that others have just moved: what somebody wrote into it meanwhile is only in the history | client or tree |
| 720310236, 720322500, 721913346 | 300 | B11 | The storage is put back three times or more, and machines get in before the host program says so. A program goes on writing into an open file that was deleted here, and a restore has brought that file back. This machine then shows what was written, and the server never gets it, until the mount starts anew. Not seen without the open door | client |
| 694037869 | 300 | A7, F5 | After a restore is undone, `refused` goes on saying `contents are gone`, though the server has them again, see the list above. `retry` doesn't help, a new start of the mount does (both tried) | client |
| 74007361 | 300 | B10 | `lost` counts one and an `fsync` fails, though nothing is gone: others took one of two names of a file, a program here the other, and a third one writes into it. That is in the history | client |
| 3055253, 83093663, 93023523, 103072867, 80098813, 80147877, 100086491, 100271000 | 150 | B3, B11, C1 | After a restore, names aren't where the programs left them: a `mv`, a removal or a new folder is undone, or comes in another order. All contents are there or in the history. `sync` says Ok, and `lost` is 0. Not looked into yet | client or world |
| 80197435 | 150 | D2 | The judge's own error: after a restore, contents that the machine hadn't loaded are gone, so reading fails. The status says it, but only a moment later | world |
| 3029143, 90096163 | 150 | A2, B6 | The judge's own error: another machine's file has taken the name, and Linux hasn't heard of it yet when a program moves that name. The judge goes by what Linux shows, the client by what the server has | world |
| 93002797 | 150 | B6 | The judge's own error: another machine had written into a file before a program here removed it, so it is there again (C4). The judge expects that it stays removed | world |
| 80137460 | 150 | B6 | The judge's own error: how long an open file without a name is after a `discard` | world |
| 550114912 | 300 | B10 | After a restore and a power loss, `lost` is 0, though a push was lost. What was in it arrives after all | client or world |
| 72013826 | 300 | A5 | The judge's own error: another machine removes the file under both of its names, and the judge asks for one of them | world |
| 72061298 | 300 | C1, B11 | The judge's own error: a file is cut back to what it was before and then added to. The judge counts the part between twice | world |
| 77192268, 550041503, 550277911, 72199631, 94062260 | 150, 300 | B11, B3, C1 | After a restore, a `mv` or a removal is undone, each time in another way. `sync` says Ok, and `lost` is 0. No contents are gone | client |
| 94025053 | 150 | C1 | Back to what a restore replaced: the machine is refused as a copy, and after `retry` it sends its own file a second time. The contents are in the history, the file in the folder is empty | client, server |
| 590350013, 77197838, 590299370 | 300 | A4 | `fsync` says Ok, though what it waited for was discarded. A program waits in it, the mount process dies, a new one starts, and then comes `discard`. In the first two that one dies as well. The mark for such a file would have to be in the journal | client |
| 590322490, 77214169, 77143977 | 300 | B12 | `wait` answers a moment before Linux has heard of it, after a `discard` or a `mv` of its own | client |
| 580298598, 580447463, 590082689 | 100, 300 | D2 | ESTALE and not ENOENT from a folder that is just being removed | client |
| 590191836, 590044729 | 300 | D2, A8 | The wrong error while a machine's rights are taken away | client |
| 590090849 | 300 | C1 | Not looked into: after a `discard` a push has contents in a way that no program made them | client or world |
| 580257143, 590002988, 590056901, 590062943, 590297960, 590382159, 590385501, 77162174, 77285584 | 100, 300 | D2 | Like 80197435: the contents are gone, and the status says so a moment later | client, world |
| 590185986, 580510186, 590008272, 590019010, 590124103, 590129873, 590263793, 590362119, 590379211, 77112377, 77269627, 77273474, 94016670, 94057056 | 100 to 300 | various | The judge's own errors after a restore | world |
| 77195914, 77141092, 84134259, 590051866, 77143783, 77278518, 590001237 | 150, 300 | C3, A2, D2, A4 | The judge's own errors: it doesn't know what a `discard`, a crash or a short history allow | world |
| by hand | - | C2 | After a restore to a moment when an open file had no name: others had removed it, a program here wrote into it, another machine's save gave it its name back, and then the program here saved once more. If neither of its two writes was sent when the restore came, the file isn't made again, and what was saved last is only in the history. Without the first of the two it is made again. Cause: in `Rebase` the first one makes it look as if the file had been removed after the restore (`Rebase.lacks`). So in 0.1.0 too | tree |
| by hand | - | C2 | **Without a restore:** as in the line before, but then a program here removes the file itself and goes on writing into what it has open. If another machine's save, which knows nothing of the removal, brings the file back within 10 seconds, then that older save stays, and what was written here is in the history. Cause: the file without a name keeps the version of the write for the history (`Core.orphan`), and `Core.write_again` starts from that. So in 0.1.0 too | client |
| 122028207 | 300 | B3 | After a restore, contents arrive before the name that they need | client |
| 655019684 | 300 | C2 | After a restore, a program goes on writing into a file that it has removed, and the last save loses to an earlier one of another machine. The open file keeps the version from before the restore, which the server doesn't know. Branch `versions` has a mend | client |
| 676090293 | 300 | C2 | The same, if the restored server takes the machine in as a new one. That mend doesn't cover it | client |
| 676090293 | 300 | C2, C4 | Without a restore: a `chmod` of a folder is undone, if another machine removes the folder at the same moment and a new file in it brings it back. So a folder that somebody has just closed can be open again. `Draft.attr` passes over removed folders | tree |
| 681006111 | 150 | C1 | After a restore, a file and a folder that change places: both are made again under the same name, the folder stays, and the file is only in the history | client |
| 676033124 | 300 | B3 | After a restore, a swap is sent twice, so nothing is swapped, and the `rm` after it takes the wrong file. In the history | client |
| 695028477 | 150 | - | What was saved as `a` is in the history as `b`, see the list above | tree |

**Not of the world: a silent loss when a Durable Object is put back in time and somebody gets in before `restored()`.** Seen on 0.1.0 on Cloudflare, made on purpose: the door was closed only in the Worker, and both versions ran side by side. B's file was confirmed as revision 4. After the step back, C got in through the old version and was given the same client number, the same revision 4 and the same inode. Then came `restored()`. B's status said `lost: 0`, its `sync` succeeded, and its file was neither in the folder nor in the history (A4, B10, F5). [worker/README.md](../worker/README.md#going-back-in-time) warns of it. `rosfs serve --restored` runs before the server starts, so nobody can get in there. **Mended on the server since:** it gives no number twice, so B hears that none of its pushes is there, and a `rosfs` of 0.1.0 counts that, too. Tried with real mounts on `rosfs serve`, put back without a word until somebody had come in. **And in the client:** a machine that was there before the backup, and gets in itself before anybody says it, compares its last push with what the server knows of it, and makes the server do what `restored()` does. Rehearsed on real Cloudflare with real mounts, ten cases for each pair of versions: with the new client none is silent, whatever the server has; with a client of 0.1.0 five are, whatever the server has, and with both of 0.1.0 six. Of 30,000 random runs with somebody in the door (`world failing 720100000 30000 100`) 36 failed on the cores of 0.1.0, and 2 do now. In both nobody ever spoke of the restore (next paragraph).

**Not of the world: whoever isn't told of a restore may show what no longer exists.** If nobody calls `restored()`, and others make as many revisions again as were undone, a machine that had seen the old ones and lost nothing itself can't know that they were others. Seen on real mounts with 0.1.0, and it can still happen: it showed a file as it had been after the backup, and missed a new one, with `healthy` and `current` true. It ended when that machine was mounted anew. Had somebody said it, or come with a number that the server never gave out, it would have loaded everything anew (B1, B10). Since 0.1.1 it is also enough that a machine comes back that did lose something. **In the world** such runs are the odd seeds from 720 to 730 million. Four were read in which something goes wrong only because nobody says it: in the end a machine misses a file that the server has, shows one that the server hasn't, or shows an old version (720001057, 720003003, 720304997, 721902455). [SELFHOST.md](SELFHOST.md#back-up-and-restore) and [worker/README.md](../worker/README.md#going-back-in-time) say that it must never be left out.

**A silent loss when a restore is undone.** Seen on 0.1.0 in the world (720000006, with its new judge): the storage is put back, a program writes a file and `fsync` succeeds, then somebody goes back to the state before the restore. The file is gone, as the guides say, but `lost` doesn't count it and `sync` succeeds (B10, F5). That state knows more pushes of the machine than it has sent since, so the server takes it for a copy. The world has gone back like this for a long time. Its judge wrongly allowed it. **Mended in the client since:** a machine that is taken for a copy remembers the epoch and its last revision until the server has greeted it. If either doesn't fit, it counts one loss, and one `sync` fails. It found a second way to the same loss (720401010), when 0.1.1 was nearly done: if the machine had made just as many pushes since as the first restore took, and the next one was on its way, both states gave the last one the same number. The client now compares the hash, too. The large judge had missed that, since it counted by numbers as the client did.

**Not of the world: a backup loses contents in the bucket if an older one was put back in between** (A9, A11). Seen on 0.1.0 on real mounts with Tigris, with the time passed in the databases: backup 1, then small files, then backup 2. Backup 1 is put back, and the server runs on it for 3 days. Then backup 2 is put back: 2 of 21 files give "Input/output error". After 20 hours all were there. Backup 1 knows two packs as given out and unused, which the live server has filled since. The server that runs on it deletes them as uploads that nobody used. **Mended since:** the server that hears of a restore deletes nothing from before it until 30 days later. Seen on real mounts with the time of a real clock: after 20 days the newer backup was whole, and the state that was left was whole after 29 days. The random test of recoveries finds the fault within ten runs, now that it goes back to backups of any line. For a server that never hears of the restore it is as before.

**Not of the world: with a full history a backup is good for less than 30 days** (A9, A12). Tried on real mounts with Tigris, with the time passed in the databases and a history of only 400,000 bytes, so that it was thinned at once: the backup put back after 18 hours was whole, after 26 hours 13 of 21 files were gone. The live server deletes what its history has let go of a day later, also if a backup still needs it. The guides say how to see it. **Open, for 0.1.2:** should `rosfs serve backup` print the revision that the backup holds, so that one can compare it with `floor`? And should `rosfs serve --restored` look whether the bucket still has all contents, and say what is missing? Today nobody hears of it before a file can't be read.

**Not of the world: a first run of `tools/check` may fail in the `kill -9` test of `pkg/serve`.** Seen once, on 0.1.0, as `returned error std.sys.Nonzero`: the build of the server inside that test failed, before any server ran. What the compiler said wasn't kept, and the cause isn't known. 27 such builds afterwards all worked, ten of them while another program was built again and again in the same cache, with 1 to 3 GB of memory free. The test now shows what the compiler says.
