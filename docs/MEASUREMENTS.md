# Measurements

What was measured, on what, and how to do it again. A number that isn't here is a guess.

## The mount: talking to Linux

A memory tree behind the real FUSE code (`spec/memfs`), so no journal, no network and no server: what Linux and the loop cost by themselves. Cubicle box, 4 cores (AMD EPYC Rome), 8 GB, Linux 6.12, nothing else running. Two runs of the same thing differ by up to a third here, so small differences mean nothing.

### Speed (`bench.py`, one run)

| | RosFS loop | requests | ext4 | tmpfs |
|---|---|---|---|---|
| make 10,000 files of 1 KiB | 1.17 s | 40,003 | 0.28 s | 0.09 s |
| unpack 50,000 files of Linux | 15.0 s | 536,239 | 3.0 s | 1.2 s |
| `git status`, cold | 0.99 s | 66,620 | 0.29 s | 0.09 s |
| `git status`, warm | 0.47 s | 15,981 | 0.09 s | 0.07 s |
| `find` with sizes | 0.46 s | 13,821 | 0.13 s | 0.11 s |
| `rm -rf` | 3.1 s | 182,044 | 1.3 s | 0.41 s |
| write 1 GiB | 0.94 s | 1,030 | 0.60 s | 0.39 s |
| read 1 GiB, not in Linux's memory | 0.41 s | 8,192 | 2.5 s | 0.14 s |
| read it again | 0.14 s | 0 | 0.13 s | 0.11 s |

A new file is 4 requests, 117 us in all.

### What noting every answer costs (`bench.py saturation loop`, before and after in turns, 3 runs each, medians)

| | without notes, one notifier | with notes, eight notifiers |
|---|---|---|
| 100,000 lookups of missing names, 1 program | 2.76 s | 3.27 s |
| the same, 8 programs (the loop's core is full) | 0.86 s | 1.12 s |
| make 10,000 files | 1.22 s | 1.19 s |
| write 1 GiB | 1.22 s | 1.18 s |

So a full loop answers about 89,000 requests a second, and did 116,000 without notes. A note is one more `write` for each answer. Memory shared with the guard would do without it; not tried.

### One loop or several threads (before the notes; medians of 3 runs, lookups by 8 programs)

One loop 104,000 requests a second, one loop that reads in bursts 113,000, four reading threads with a lock around the tree 194,000 with 1.5 cores. We have one loop: the core has no lock. Of the work in the first table only reading 1 GiB keeps it busy (96 %).

### Telling Linux to forget (`notices.py`)

- While a notice waits for a page that takes 3 s to load, 200 lookups take 7 to 8 ms.
- While an `fsync` of 10 s holds one folder, news in 100 others is delivered within 0.4 ms each.
- 100,000 names forgotten in 0.2 to 0.5 s. A lookup meanwhile took at most 2 ms, once 7 ms.
- 3,195 KiB of notes never took more than 76 KiB of memory with a limit of 64 KiB.

### Crashes (`crash.py 200`)

200 times SIGKILL under eight writers: the mount answers again after at most 27.3 ms, 6 times before the old process was gone. 2,308 appends, none lost, none twice.

### `rosfs sync` and mapped files (`sync.py 60 s+q+c+q`)

One program changes mapped pages without a pause. Another asks for a sync, again and again, and looks whether everything changed before it had arrived. 60 seconds for each load:

| other programs meanwhile | syncs | missed | slowest |
|---|---|---|---|
| none | 79,596 | 0 | 5.2 ms |
| calling `sync` | 14,039 | 0 | 36 ms |
| `fsync` on the same file | 10,243 | 0 | 13 ms |
| the same, and 8 that fill the cores | 47,381 | 0 | 1.4 s |
| setting the file's size to what it is | 16,908 | 0 | 7.5 ms |
| the same, and 8 that fill the cores | 138,375 | 0 | 1.7 s |

`syncfs` and `fsync` alone, 6 seconds each: 52 of 2,383 syncs missed a change while another program called `fsync`, 447 of 2,781 while one truncated.

## The server: rows for each operation

Counted by `pkg/server/cost_tests.blood` ("what operations cost") at the `Sql` service, with 5 connected clients; the test fails when a number changes. Rows are what Cloudflare bills. It counts a few more for the index and for the pack that a push carries.

| | statements | rows read | rows written |
|---|---|---|---|
| a client connects | 5 | 1 | 2 |
| 10,000 new files in one push | 20,916 | 14 | 20,005 |
| one file is saved | 14 | 12 | 5 |
| a folder with 10,000 files is renamed | 17 | 14 | 8 |
| that folder is listed | 23 | 10,003 | 0 |
| `chmod` of 10,000 files | 30,007 | 10,011 | 20,003 |
| 10,000 files are deleted | 40,725 | 20,014 | 30,004 |
| a client catches up with two pushes | 5 | 6 | 2 |
| a month later, all that is dropped | 70,042 | 40,059 | 30,011 |

So a new file is 2.0 rows, a changed one 2 (itself and its old version), a deleted one 3 (its tombstone, its name, and the name's past). When its month is over, each old version, tombstone and past name is one more. A push that carries contents writes 3 more, for its pack and the counters. "no statement reads a table that grows" checks the plan of every statement that random runs use: only the clients, the one row of `rosfs_meta` and the dead packs are ever read as a whole.
