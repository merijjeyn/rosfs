# RosFS rules

What RosFS must always do, whatever the code looks like. Changing a rule, or weakening one of its checks, needs a person's approval. `docs/DESIGN.md` says how the rules are kept, `docs/CHECKS.md` how each is checked.

**Checked by**

- **Model:** tries every order of events, in small cases.
- **Simulation:** the real code on a simulated disk, network and clock, with random failures that can be replayed exactly.
- **Compare:** the same operations on our mount and on a normal Linux folder. The results must match.
- **Traffic:** everything Linux and the mount say to each other is recorded and checked.
- **Services:** the real server on Cloudflare and a real bucket, with failures planted between the steps.
- **Lab:** real machines (Cubicle boxes), real programs, often two mounts at once.

**Words**

- **Server:** the one place that puts all changes of a filesystem in order.
- **Object store:** where file contents live, such as Tigris.
- **Client:** RosFS on a machine that has the folder mounted.
- **Push:** a group of changes a client sends to the server.
- **Revision:** the number the server gives to each accepted push. It only goes up.
- **Unsent:** changed on this machine, not yet accepted by the server.
- **Journal:** the client's record of unsent changes, on the machine's own disk.
- **History:** older versions, kept on the server.
- **Guard:** the small program that restarts a crashed mount and disconnects a stuck one.
- **Host program:** the application that uses RosFS.

## A. Work is never lost

| # | Rule | Checked by |
| --- | --- | --- |
| A1 | The server accepts a change only once all its contents are in the object store with the right checksum. After that, those bytes can't change: an upload link works only for the exact contents it was made for. | Model, Services |
| A2 | Once a program is told a change succeeded, it survives a crash of RosFS. Within about 1 second it also survives a restart of the machine. Within a few seconds, when online, it survives losing the machine. | Simulation, Lab |
| A3 | What comes back after a crash is everything up to some moment: never a later change without an earlier one, and never half of one. | Simulation, Lab |
| A4 | `fsync` succeeds only when everything written to that file before, by any program on the machine, is in the cloud, with the folders and renames needed to reach it. Synchronous writes and `msync` promise the same. On a folder, `fsync` covers its names. | Model, Simulation, Traffic |
| A5 | A host program can wait until everything written so far is in the cloud, including changes made through memory-mapped files. It gets the revision, or an error saying what is missing. | Model, Lab |
| A6 | Making room in the cache never removes anything an unsent change needs, unless the server has it and promises to keep it until that change arrives. | Model, Simulation |
| A7 | A change the server refuses for good, for example because access was revoked, stays on the machine with the reason in the status, until the host program sends it again or discards it. Until then, new writes fail. | Model, Simulation, Lab |
| A8 | When space runs out, a program hears it before its write succeeds, never after. What was accepted on the machine still gets into the cloud. The same goes for every other limit. | Model, Simulation |
| A9 | The server keeps every version for 30 days after it was replaced or deleted. A version that lost to another is kept for 30 days after it arrived. Only A12 can shorten that. | Model, Services |
| A10 | Any file or folder can be brought back as it was at any revision the history still reaches. That is a new change, and it touches nothing else. Above 20,000 files it takes several steps. | Model, Services |
| A11 | Contents are deleted only when no kept version, unfinished upload or reader can need them. The server decides this in the same transaction as changes, and contents marked for deletion can't be used by a new change. | Model, Services |
| A12 | The history never fills up. Before it reaches its limit, the server drops the oldest versions, as many as needed. No write is ever refused because of the history. Current files, and versions promised under A6, are never dropped. The status says how far back the history goes. | Model, Simulation, Services |

## B. Everyone sees changes in one order

| # | Rule | Checked by |
| --- | --- | --- |
| B1 | Each filesystem has one order of changes, given by its server. | Model, Services |
| B2 | The server applies a push in one step: all of it, with every decision about double changes, or nothing. | Model, Services |
| B3 | Changes from one client arrive in the order they were made. One exception: `fsync` may send its file ahead of earlier changes it doesn't depend on, so saving a small file doesn't wait for a huge upload. | Model |
| B4 | A push counts once, however often it's sent again and however late. Its id and exact contents are on disk before it is first sent, and the server remembers the last one of each client for as long as that client exists. | Model, Services |
| B5 | A client works from one server revision plus its own unsent changes. Linux hears of changes one name at a time, so for a moment a program can see one new file beside an old one. | Model |
| B6 | A program always sees what was written before on the same mount, unless a later change from elsewhere has replaced it. | Model, Compare |
| B7 | Nothing goes backwards: a late answer never replaces something newer. | Model, Lab |
| B8 | Once a client notices a sleep or a lost connection, it answers nothing from its cache until it has caught up. If that takes too long, programs get an error. It can't notice before the first instruction after a sleep, so a host program that needs that waits with B12 first. | Model, Lab |
| B9 | If the server can't say what changed since a client last looked, it says so. The client then finds out which of its pushes arrived, checks everything again and keeps the rest. | Model, Simulation |
| B10 | A server restored from a backup counts as a new one. No revision number is used twice, and changes it had accepted but no longer has are reported, not forgotten. | Model, Services |
| B11 | When everyone is online, stops writing and nothing was refused, all clients end up with the same tree as the server. | Model, Simulation, Lab |
| B12 | A host program can wait until a given revision is visible on a machine. Everything opened or read after that is at least as new. | Model, Lab |

## C. Two sides changed the same thing

The server settles all of this. Nothing new appears in the folder, and contents that lose go to the history. A permission, an owner or a time that loses is kept nowhere.

| # | Rule | Checked by |
| --- | --- | --- |
| C1 | Every pushed change names the file and the version it started from, so the server always knows when two sides changed the same thing. | Model |
| C2 | The last save to reach the server wins, as a whole file. It doesn't matter whether a program wrote into the file or replaced it. Two versions are never mixed. A program that goes on writing into a file that lost its name doesn't get the name back: what it writes goes to the history. | Model, Simulation |
| C3 | Old news doesn't win. If a change started from an old version, and the newer change or deletion has been on the server for more than 10 seconds, the newer one stays. So a machine that wakes up can't undo newer work. Only the server's clock counts. | Model, Lab |
| C4 | Otherwise, if one side deletes a file and the other edits it, the edit stays, with the folders it needs. If the file was moved, the edit follows it. Writing, moving and linking are edits; changing only permissions, owner or times isn't. | Model |
| C5 | Changes to different names in one folder never conflict. | Model |
| C6 | If both sides only added to the end of a file, each addition is kept once, in the order they arrived. | Model, Simulation |
| C7 | A file never replaces a folder, not even an empty one. | Model |
| C8 | No order of moves can put a folder inside itself or cut it off from the tree, on the server or in what a client shows. | Model, Simulation |
| C9 | A client never treats its own change, coming back from the server, as someone else's. | Model |

## D. It behaves like a normal folder

| # | Rule | Checked by |
| --- | --- | --- |
| D1 | When a rename replaces a file, its name always leads to the old file or the new one, never to nothing or to half a file. | Compare, Model |
| D2 | An open file stays usable until it's closed, even if it's replaced or deleted, here or elsewhere. If that happens elsewhere, parts not loaded yet stay available as long as the history has them. | Compare, Lab |
| D3 | RosFS publishes what it supports and its limits. What is on that list works as in a normal Linux folder. Anything else fails with a clear error. | Compare, Lab |
| D4 | A file keeps its inode number across restarts and machines. | Lab |
| D5 | Names, link targets, inode numbers and times come through every part exactly, down to the nanosecond, even when a name isn't valid text. | Compare, Services |
| D6 | Locks, shared memory and "create only if it doesn't exist" work between programs on one mount, not across machines. The documentation says so, and warns about databases and git repositories. | Compare, Lab |
| D7 | A read returns every byte asked for, up to the end of the file, or an error. | Compare, Traffic |
| D8 | While a folder is being listed, everything that doesn't change appears exactly once, and a name that is gone doesn't come back. | Traffic, Lab |

## E. Loading lazily

| # | Rule | Checked by |
| --- | --- | --- |
| E1 | Contents that aren't here yet are waited for, or give an error. Only real gaps in a file read as zeros. | Model, Simulation, Lab |
| E2 | Contents are checked against their checksum before a program sees them. | Simulation |
| E3 | A folder's listing comes from one revision, even when it loads in pieces. | Model, Simulation |
| E4 | The cache stays under its limit. If unsent changes alone fill it, writes slow down and then fail with "no space". Room to recover is always kept free. | Simulation, Lab |

## F. The mount stays alive

| # | Rule | Checked by |
| --- | --- | --- |
| F1 | Answering Linux never waits for a "forget this" message to be sent, or even queued. | Model, Traffic, Lab |
| F2 | Every request that needs an answer gets exactly one, or an error after a set time. | Traffic, Simulation |
| F3 | After a crash the mount is back within seconds, with every change it had accepted. Files that were open may give errors and need opening again. | Lab |
| F4 | A stuck mount is disconnected by the guard, and only that mount. | Lab |
| F5 | The status is always true: what is unsent, what was refused, whether the mount is healthy. When RosFS isn't sure, it says "unknown", never "all saved". | Simulation, Lab |
| F6 | A journal belongs to one mount. A second one can't open it. | Lab |
| F7 | Old and new versions of client, server and stored data work together, or refuse clearly. None ever drops a journal or a history it can't read. | Simulation, Lab |

## G. Access and safety

| # | Rule | Checked by |
| --- | --- | --- |
| G1 | The server checks permission in the same transaction as the change, and again after any wait for the object store. The host program decides, through one function it provides. | Services |
| G2 | The server treats every push as if the client were hostile. A client can only name files, contents and pushes of its own filesystem. | Simulation, Services |
| G3 | Once access is revoked, the server accepts and gives out nothing more. Links given out before work until they expire, which takes minutes. A client that hears of it drops its cache and sets its unsent changes aside. | Services, Lab |
| G4 | A link reaches only contents that its client may read, even when small files are packed together. | Services |
| G5 | Nothing in the folder gives a program extra rights on the machine, and no link in it can make RosFS itself read or write anywhere else. | Lab |

## H. Speed and cost

Measured on every step. The limits come after the first runs.

| # | Rule |
| --- | --- |
| H1 | Requests don't grow with the number of files when listing, checking, cloning, installing or deleting. Measured at 100, 1,000 and 10,000 files. |
| H2 | Reading what is cached is about as fast as in a normal folder and needs no network. |
| H3 | A change on one side is visible on the other within a set time, in 95 of 100 cases. |
| H4 | An idle filesystem costs nothing to keep connected. |

## Rules about the rules

1. Every rule in A to G has a check, and **a planted bug that the check must catch**. A check that never failed proves nothing.
2. The checks run the code we ship. The expected result always comes from somewhere else, never from the code being checked.
3. A bug found in real use first gets a check that fails, then the fix. If no rule covers it, it gets a rule too.
4. Agents may change any code. A change to a rule, or a weaker check, needs a person's approval.
