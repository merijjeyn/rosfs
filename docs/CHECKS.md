# What checks each rule

For every rule: where the code keeps it, what checks it, and what no check covers yet. The planted bugs of a rule are in `spec/bugs`; `tools/bugs --list` shows them with their rule, and each names the check that must catch it. Add to this file in the same commit as a check.

- **world** is `spec/world` (DESIGN, section 11): the real client and server cores in every order (small models) and in long random runs. Its judge never uses what the cores compute. The words after it say what the judge compares. What must be made again after a restore it works out itself (`restored.blood`), and compares it with what the machine showed at each path (`after.blood`). Accepted odd ends have names (`kinds.blood`, DESIGN section 12).
- **server**, **tree**, **client**, **disk**, **fuse**, **net**, **wire**, **serve**, **s3** are the tests of those packages, with words from the test's name.
- **app** is `app/tests` (real mounts on a box), **worker** is `worker/test`, **memfs** is `spec/memfs/tests` (what Linux does).

## A. Nothing gets lost

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| A1 | `server/bucket`, `server/server`, `s3/s3`, `serve/server` | world: contents of every applied push are in the bucket, byte for byte. server: any order, every order of four, no key twice, a recovery undone. s3: binds the exact. serve: A1. worker: bucket. net: what RosFS needs from a bucket (live: a real one, each point by its name; which ones and when: SELFHOST). By hand, with real mounts: `lab/bucket` | a bucket that stores bytes with another SHA-256: nobody notices before they are read. For 0.2: the server tries that once with a small object when it starts, and refuses such a bucket |
| A2 | `client/linux`, `disk/journal` | world: an answered change has a record, and one older than a second is on the disk. disk: a mount stopped at every step. client: whatever breaks. app: burst | world assumes that a finished sync is kept; disk checks that |
| A3 | `disk/format` | world: after a power cut at any record, nothing arrives that no program did, and nothing before something it needs. disk: failed appends | |
| A4 | `client/sending`, `client/core` | world: when `fsync` answers, content, names and folders are in the server's tree or lost to a later change. tree: ahead. client: cases; whatever others do: nothing in or about it from before the call is still unsent | `msync` and synchronous writes: app only |
| A5 | `client/core` | world: `sync` answers with a revision that has all. client: cases | |
| A6 | `client/stock`, `client/loading`, `server/push`, `disk/cache` | world: contents of an unsent change are never gone. server: any order. disk: a mount stopped at every step | |
| A7 | `client/core`, `client/sending`, `server/push` | world: refused changes stay, new writes fail, `retry` sends them, `discard` ends them. client: cases. server: a recovery undone. app (on Linux): reader | |
| A8 | `client/linux`, `client/outbox`, `server/push`, `server/calls` | world: the server refuses nothing that was accepted, also with room for a few files only. Whoever may only read is told so when it comes and whenever that changes, and from then on changes fail with EROFS and aren't in the journal. What a client shows because something is gone for good is compared with what the server then has. server: space runs out, a thousand machines, whoever may only read. client: whoever may only read (each kind of change), whatever others do (its rights change meanwhile). serve: a changed token file. worker: example. app (on Linux): reader | world doesn't judge an error that comes too early |
| A9 | `server/tx` | server: any order, a folder that a restore took away | world: only that what lost is in the history |
| A10 | `server/plan` | server: A10. app: past | |
| A11 | `server/bucket`, `server/rows`, `client/loading` | world: no pack is deleted that a version needs. server: any order, every order of four. serve: what is due after a restart, also where the database couldn't be opened at first | |
| A12 | `server/push` | world: the history stays under its limit once nothing is promised, and no write is refused. server: any order | |

## B. Everybody sees the same

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| B1 | `server/push` | world: revisions rise by one, news come in order. server: any order | |
| B2 | `server/push`, `serve/fs` | world: a push is applied whole or not at all, and touches nothing else. serve: B2. worker: sockets | |
| B3 | `client/sending`, `client/outbox`, `tree/ahead` | world: nothing arrives before an earlier change that it needs. client: whatever breaks. tree: ahead | |
| B4 | `client/record`, `client/sending`, `server/bucket` | world: no push applied twice, none that wasn't sent, across crashes and restores. server: any order, who was forgotten. client: whatever breaks | |
| B5 | `client/picture` | world: every answer is the server's tree with the unsent changes on top. client: whatever others | |
| B6 | `client/picture`, `client/linux` | world: the same, with Linux's caches between. client: a normal folder | |
| B7 | `client/linux`, `client/loading`, `client/news`, `fuse/reply`, `server/server` | world: what Linux keeps is right, or a notice about it is on its way. client: no notice before the answer that it belongs behind, a rename of two names of one file. app: raced, twice, untouched. fuse: good for no time | memory-mapped files: app |
| B8 | `client/news`, `client/core`, `fuse/notes` | world: a second after a connection ends Linux keeps nothing, and nothing is answered before all was heard. app: slept, jumps, filled. fuse: everything is forgotten | |
| B9 | `client/news`, `server/server` | world: whoever comes back late sees the same in the end (B11). client: cases | |
| B10 | `server/server`, `client/news`, `serve/fs` | world: numbers aren't used again, the status counts lost pushes, unsent changes win over what was put back. server: a recovery undone, nobody spoke of it, said several times while others join, nobody taken for a copy. serve: B10. worker: restore | a file number given out twice after a restore nobody speaks of isn't counted (DESIGN, section 4) |
| B11 | all | world: once all is calm, everything is sent and all machines show the server's tree | |
| B12 | `client/news`, `fuse/notes` | world: when a revision is said to be visible, Linux has nothing older. client: cases. app: filled | |

## C. When two change the same

`tree/apply` decides, `client/picture` predicts it. **tree** tries every pair and every triple of changes against a table. The world compares contents, names and modes with what programs did, whoever computed them.

| Rule | Checks beyond that | Not covered |
| --- | --- | --- |
| C1 | world: nothing arrives that no program did | |
| C2 | world: the last save has the name, and what lost is in the history. After a restore, what a machine showed wins. app: dropped (a page that comes after Linux has dropped its version) | owner and group; the time of a file only as far as programs see it |
| C3 | world: what others did over 10 seconds ago stays. client: after every event, what is shown is what the server's tree, the unsent changes and `fresh` make of it | |
| C4 | world: only what its remover saw is removed, an edit brings a file back | |
| C5 | world: names nobody else touched are as their program left them | |
| C6 | world: joined additions, each once, in order | |
| C7, C8 | world: full folders stay; no loops, as every name has a way to the root | |
| C9 | world, with B11: a client never keeps what it only predicted | |

## D. Like a normal folder

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| D1 | `client/linux` | world: a name that is there is never missing. client: whatever breaks | |
| D2 | `client/linux`, `client/news` | world: an open file without a name stays as it was. client: cases. memfs: notices | |
| D3 | `client/linux` | client: cost. server: files in very many pieces | |
| D4 | `client/linux` | client: cases | |
| D5 | `sql/sql`, `server/calls` | wire. tree: a normal folder. sqlhost | |
| D6 | (Linux) | none | no planted bug |
| D7 | `client/linux` | world: reads give all bytes up to the end. client: cost. memfs | |
| D8 | `client/names`, `fuse/reply` | world: a listing in pieces has each lasting name once. client: list. memfs: listing | |

## E, F. Loading, and staying alive

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| E1 | `client/linux`, `disk/files` | world: reads give the right bytes or an error. disk: with a disk full | |
| E2 | `disk/cache`, `net/http` | disk: a piece is compared, a check that comes late. net: adversarial server | world's cache can turn bad in a power cut only |
| E3 | `client/linux` | world: a listing fits one revision. client: whatever others | |
| E4 | `disk/files`, `disk/journal`, `client/linux` | disk: full, the reserve, a mount stopped at every step. client: cases | world has no full disk |
| F1 | `client/event`, `fuse/notes` | fuse. client: cases. memfs: notices | |
| F2 | `client/line`, `client/core`, `serve/server` | world: one answer for each request within the limit, no circles. fuse. client: cases (loads that fail together), restore (numbers of a folder that was made anew never lead back to themselves). app: hung, hopeless, woken, quiet | |
| F3, F4 | `app/guard`, `app/owner` | app: faults, bereft; both.py by hand. memfs: crash | |
| F5 | `client/core`, `app/guard` | world: the status is asked whenever time passes, and at the end. client: cases. app: status, announced, brimful, filled. serve: each trouble once a minute | the number of unsent bytes: client only |
| F6 | `app/owner`, `disk/files` | app: bereft. memfs: crash | |
| F7 | `disk/format`, `wire/wire`, `client/record` | disk: F7. client: a protocol mismatch, journals that older versions left. server: a Hello from before, what older servers stored, options nobody knows. wire: room for later. client and server: every second machine meets a later version | |

## G, H. Access and cost

| Rule | Kept in | Checks | Not covered |
| --- | --- | --- | --- |
| G1 | `server/server`, `serve/tokens` | server: any order. serve: G1. worker: sockets | |
| G2 | `server/push`, `serve/tokens` | server: any order, links only. wire. serve: G2 | |
| G3 | `client/core`, `disk/cache`, `server/server`, `serve/tokens` | world: who may still read stays connected when its rights change. client: cases. server: any order. serve: a changed token file. net: TLS | |
| G4 | `server/server`, `serve/store` | server: links only. serve: G4. worker: host | |
| G5 | `server/calls`, mount options | app: rights, untouched | |
| H1 | `server/read`, `client/loading`, `app/work` | server: any order. client: cases (packs before a program needs them, both ways). app: quiet. lab: measurements | loading ahead from file to file: world hardly gets there, 1 run in 3,000 |
| H2 | `fuse/reply`, `disk/cache` | app: cached (3,000 small files and a large one: nothing goes to the server or the bucket the second time, nothing to the bucket after a new mount, and less than 3 times as long as ext4) | |
| H3 | `client/sending` | app: seen (300 changes of five kinds, contents included, against the times in DESIGN, section 7; stricter with a server on the same machine) | against a server that is far away: by hand only, with `two.py URL TOKEN-FILE seen` |
| H4 | `server/server` | server: soon sleeps | |

## Open, rare

Runs of the world that still break a rule. An accepted write that is gone from everywhere without the status saying so, a false "saved", or wrong contents shown as current stops a release; such lines say so. What needs a restore of the server first stops it only if it comes up more often than about once in 500,000 runs. The rest is worked off for 0.2. `world random SEED 1 STEPS` shows one, shortened. **Take a line out when these shortened events are clean** (`world check SEED 'EVENTS; settle'`), and only then: another client makes other steps of the same seed, so a clean seed shows nothing.

**Which runs count.** Seeds that somebody has run before show only that nothing came back: everything found there has been mended. How often a run fails is said only of seeds that nobody has run. For 0.1 they are, written down before the run, `main` against the last release candidate:

- 300,000,000 to 300,599,999 with 100 steps
- 310,000,000 to 310,399,999 with 300 steps
- 75,000,000 to 75,199,999 with 300 steps (restores that nobody announces, and two in a row)


| Seed | Steps | Rule | What happens | Whose |
| --- | --- | --- | --- | --- |
| 290106621, 290177070 | 300 | A2, B11 | **Stops 0.1.** A program writes into a file that was removed on its machine, and closes it. Another machine had moved the file, so the removal loses, but a new file of this machine has the same name and hides that. What was written is gone, and the status doesn't say so | client |
| 230107510 | 300 | A2, B11 | **Stops 0.1.** The same with a file that the server hasn't heard of yet: it is made and replaced by a `mv` without a connection, and the server's answer that it doesn't know the file is taken for the end of it. Then the `mv` loses | client |
| 290097597 | 300 | B7 | **Stops 0.1.** `mv e d` onto an empty folder loses, because another machine has put a file into `d` meanwhile. If the mount process was started again before, Linux isn't told, and `d` leads to the other folder until Linux forgets it by itself | client |
| 280105566 | 100 | A2, F5 | After a restore the client makes an open file again under another number. What the program wrote into it just before that is gone. The status counts only what was lost earlier | client |
| 302642 | 300 | C2 | After a restore, the second addition to a file loses to a version without the first. In the history | client |
| 462075 | 300 | C5 | A new file loses its name to one that others had moved there before. In the history | client |
| 50225969 | 100 | B11 | After a restore, a move into a folder that went with it isn't done: the file stays under its old name. The status counts it | client |
| 2068963, 5127011 | 100 | C4 | After a restore, a file is made again only to be removed, and throws out what others have put there since. In the history | client |
| 5160748 | 100 | C4 | The same, by a file that is made again under a name and moved away from it. In the history | client |
| 79874 | 150 | C2 | A write brings a removed file back under a name where another one is by now, which the same program then moves: the move finds nothing. In the history. **Not to be mended by bringing back the file that was to replace the other**: then a file that a program has removed is there again and throws out what others put there (B6: 100002480, 100264441 and 100444506, each x300; rows in "table: a move the other way brings nothing back") | tree |
| 600557 | 600 | C5 | A machine moves files over ones that others have exchanged meanwhile, and then makes and exchanges new ones: a new file ends without a name. In the history. Seen with the cores of 4721486 | tree |
| 100254683 | 300 | C4, B10 | After an exchange, a crash and three restores, the client removes a file that no program removed. In the history | client |
| 100104337, 100501332, 100169875 | 300 | A7 | After a restore a push is refused (`Packs`) and stays so, also after `retry`. The status says it, and what was written is still in the journal | client |
| 230039094, 230272760 | 300 | A2, A6, A7 | The same. The judge also says that contents are missing | client |
| 230037512 | 300 | E3, F5 | After a restore, a file that had two names is removed under one of them, and the other isn't made again: the file is only in the history. No program removed it | client |
| 220214113 | 100 | A5, E3 | After a restore, a file that a program had moved and removed is there again, and `sync` says that everything is saved. Nothing that was written is missing | client |
| 230001656 | 300 | A5, E3 | The same with one of two names of a file | client |
| 290059353, 230250836 | 300 | A5 | After a restore and a power loss, `sync` says that everything is saved, though something was given up. The status counts it, and it is in the history | client |
| 330014198, 331025158 | 300 | A4 | After a restore, `fsync` of a folder says Ok, though a name in it that was given up isn't there. The status counts it | client |
| 120103827 | 300 | B6 | A write that arrives after a month loses, and a later removal of the file names the version of that write. The server doesn't take it: the file is there again | client |
| 270189422 | 300 | C1 | An exchange loses. A `mv` that a program made after it then moves the file of another machine that has the name by now, instead of the one that the program saw there. Nothing is lost | client |
| 290110003 | 300 | C1, B7 | Another machine makes a new `a` over a file that was moved from `a` here and isn't sent yet: the move takes the new one along. Both are there in the end | client |
| 230230282 | 300 | F5 | After a restore Linux has an old name while the status says "current". Not looked into yet | client |
| 26098 | 300 | B11 | The judge's own error: it misses a step of a file that its program has removed since. The end is right | world |
| 500041 | 300 | B11 | The judge's own error: after a restore it asks for what was written into a file that had no name any more, as the server had said | world |
| 800474, 802916 | 600 | B6, C1 | The judge's own error: what is gone for good (C3) decides what a name shows, and it doesn't see which unsent change that is about. In the end the server's tree is as the client showed it | world |
| 702625 | 300 | C5 | A folder isn't removed, because a file of another machine is in it. The judge says that nobody else touched it | world |
| 600551 | 600 | C2 | The judge's own error: a move arrives a month late, after a restore, and others had moved the file before. Theirs stays (C3), and the judge misses it at the other name | world |
| 716684, 79029889, 330113502, 331131486 | 300 | F5 | The judge's own error: contents of a push that was prepared but not sent yet were refused; it is sent, refused, and then the status says so | world |
| 230135962, 230127821 | 300 | B11 | The judge's own error: a program writes into a file that its machine knew to be removed, a restore brings the file back, and the removal is made again. The judge asks for what was written | world |
| 290005226 | 300 | A2 | The judge's own error: `mv` from one name of a file to another name of it does nothing, so it is in no record | world |
| 230064924 | 300 | F5 | The judge's own error: after a restore it waits here for a move that the other machine makes again | world |
| 330149957 | 300 | A4 | The judge's own error: `fsync` of a folder that a program of the same machine has removed says Ok, though the removals in it aren't sent yet | world |
| 330194904 | 300 | E1 | The judge's own error: another machine writes into a file and removes it in one push. Who has it open sees what was written last, and the judge wants what was there before | world |
| 331001279, 331174533 | 300 | B11, B6 | The judge's own error: a program writes into a file that its machine knew to be gone, others bring the file back and lose it again. The judge asks for what was written | world |
