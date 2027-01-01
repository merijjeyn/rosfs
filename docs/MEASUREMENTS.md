# Measurements

What was measured, on what, and how to do it again. A number that isn't here is a guess. The commit numbers named here are from before the publication: the published history has others.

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

## The whole mount: a day's work (`app/tests/work.py`)

Two mounts on one box (4 cores, 8 GB, Linux 6.12.117) against the live server on Cloudflare, protocol 2, one run each. ext4 is the disk of the same box. "Second" is the other mount, which had none of it before. Everything was compared afterwards, both mounts with ext4 and with each other: no difference, and `rosfs audit` found every answer right (3.1 million requests). In brackets an earlier run, before the loop stayed awake and before `find` went depth first.

| | ext4 | mount | second |
|---|---|---|---|
| unpack Linux 6.12 (86,680 files) | 4.7 s | 37.7 s (47.6) | |
| until the server has it, then until the second knows | | 21.8 s (11.7) | 0.3 s |
| `find` | 0.33 s | 0.85 s (1.05) | 7.3 s (22.8) |
| `grep -r` | 16.9 s | 13.1 s (13.2) | 63.6 s (70.1) |
| `find` again | 0.47 s | 1.61 s (2.08) | 1.53 s (2.06) |
| `grep -r` again | 5.4 s | 9.8 s (11.5) | 13.2 s (13.6) |
| `git clone` of git | 23.3 s | 38.6 s (33.4) | |
| `git status`, first and again | 0.18 / 0.01 s | 0.16 / 0.04 s | 9.1 / 0.03 s (2.06 / 0.04) |
| `git checkout v2.30.0` | 0.35 s | 1.18 s (1.18) | |
| `git status` after that | 0.12 s | 0.22 s | 11.0 s |
| `git fsck` | 35.1 s | 35.6 s (35.3) | 58.0 s (40.0) |
| `make` | 24.4 s | 33.1 s (29.5) | |
| `make`, nothing to do | 0.10 s | 0.17 s (0.16) | 17.9 s (6.3) |
| `pnpm install` | 4.3 s | 8.4 s (7.5) | |
| `find` in `node_modules` | 0.11 s | 0.37 s (0.46) | 5.0 s (6.0) |
| node loads typescript | 0.20 s | 0.20 s (0.19) | 1.5 s (1.9) |
| `rm -rf` of Linux | 2.8 s | 6.6 s (8.6) | |

- Single runs differ a lot: it depends on what Linux still has in memory, and on the network.
- The first mount used 106 s of processor (88 before: it stays awake now) and had 199 MB of memory at the end, the second 64 s and 142 MB.

### How much else an `fsync` may take along (`all_bytes`)

Taking everything unsent along saves a push later, but whoever waits then waits for its upload, too. Limits of 8 MiB and 1 MiB in turns, each time a new mount, server on the box, bucket in Frankfurt. Messages to the server and packs uploaded are the sums of all runs, from the recording of the mount:

| | runs each | 8 MiB, median (range) | 1 MiB | messages | packs |
|---|---|---|---|---|---|
| `dev_python` | 12 | 7.48 s (6.25 to 8.66) | **6.09 s** (5.53 to 6.62) | 392 → 400 | 71 → 55 |
| `agent_day` | 12 | 9.34 s (7.93 to 10.59) | 9.44 s (8.31 to 10.35) | 229 → 235 | 60 → 60 |
| `dev_pnpm` | 4 | 1.42 s | 1.42 s | 35 → 35 | 19 → 19 |
| `dev_git_clone`, `dev_git_ops`, `dev_c_build_clean` | 4 | 0.30, 0.18, 1.93 s | 0.30, 0.17, 1.91 s | 21 → 20 | 0 |

So 1 MiB: `dev_python` was faster in each of the twelve pairs, and there are 2 % more messages and 11 % fewer packs. In `agent_day` 1 MiB lost seven pairs and won five, which shows no difference. An earlier try with 64 KiB gained nothing over 1 MiB.

### Why the second mount sometimes waits ten seconds

`git status` on a second mount right after a clone on the first took between 1.6 and 15.1 s in 22 runs, over 5 s in 6 of them. Git reads again what was written in the same second as its index, and for that the mount loads about 63 MB in 12 packs, one after the other. A trace of the packets in three slow runs: the first byte of the slow packs came within 0.3 s and nothing was sent twice, but then 11 to 17 MB took 2 to 4.4 s. The connection to the storage gave 2.5 to 9 MB/s then; usually it is about 100. The program wants a few kilobytes and waits for the whole pack.

A pack of 16 MiB straight from the storage, 636 times each, in turns:

| | middle | 90 % | 99 % | longest |
|---|---|---|---|---|
| in one stream | 0.15 s | 0.27 s | 0.73 s | 1.25 s |
| as four ranges at once | 0.09 s | 0.29 s | 0.87 s | 1.72 s |
| only its first MiB | 0.03 s | 0.07 s | 0.25 s | 0.48 s |

So more streams don't help against the slow ones. What would help is to load the wanted piece first and the rest of the pack behind it. That is built now, see the next section; these runs of `git status` weren't repeated.

### Reading what isn't here yet, in parts and ahead (H1)

One mount with an empty cache, real bucket, server on the same box, 8 runs each in turns. "Folders": a listing also asks for the next 8 folders (`along`). "Parts": a program waits for 1 MiB instead of its pack, the rest follows in parts of 4 MiB, a file is read 32 MiB ahead and the packs of the next files 4 packs ahead. Medians, and how many runs took over 15 s:

| | before | folders | parts | both |
|---|---|---|---|---|
| `rg -j4` through 50,000 files (1 GB) | 11.6 s (2) | 12.4 s (2) | 8.0 s (1) | 7.5 s (1) |
| the same, 20 ms to the server, 6 runs | 21.9 s (6) | 16.7 s (3) | 9.7 s (1) | 10.0 s (1) |
| `cat` of 1 GB | 8.8 s (1) | 8.9 s (1) | 6.0 s (0) | 5.1 s (0) |
| `find`, 53,036 names | 0.5 s | 0.4 s | 0.5 s | 0.4 s |
| the same, 20 ms to the server | 2.3 s | 0.8 s | 2.3 s | 0.8 s |

The second try on a silent connection came after this table. With it `rg` is neither faster nor slower: medians of 10.3 s without and 10.9 s with it, 15 runs each in turns; of its 21 runs none took more than 15.0 s. (Six runs before that had shown 9.6 against 13.3 s. That was chance.)

The bucket decides over the slow runs: the slowest `rg` took 58.7 s without parts and 22.4 s with them, with 20 ms 108.2 and 23.5 s. At the same hour it gave 65 to 99 MB/s in one stream, 261 to 272 in four and 438 to 510 in eight or sixteen, so 1 GB could take 2 to 3 s. In an earlier series it gave about half of that in four or more.

How it came about, each step in turns with the version before (medians of 5 or 6 runs, on a slower day):

| | `rg` | 1 GB |
|---|---|---|
| before | 16.9 s | 12.9 s |
| parts of 4 MiB | | 9.0 s |
| and 32 MiB ahead in a file | | 8.0 s |
| or 64 MiB ahead | 15.9 s | 7.4 s |
| and the packs of the next files | 8.8 s | |

- **64 MiB ahead** gain little and cost more when the cache is small: with 320 MiB, the least there is, 1 GB brought 1,475 MB instead of 1,229 to 1,274. `rg` with that cache loads 1,654 to 1,700 MB instead of 2,143 to 2,200 before.
- **Loading the packs around every file** instead of only those of a program that goes on in one direction: 400 files read here and there loaded 180 to 196 MB instead of 89, a search in `arch/arm` 125 to 129 MB instead of 36. As it is now they load 89 and 36 to 40.
- **8 packs ahead instead of 4, a window of 4 MiB instead of 1** for the second piece: no difference that these runs could show.
- **A connection that falls silent** held up whoever needed the same part of the pack for 30 s. Now such a download takes 2.6 s (`two.py quiet`).
- **Right after much was uploaded everything comes more slowly.** Twenty times all of Linux, 25 GB in all, and then `rg` five times on each of two servers: 17 to 27 s in the first three runs, 10.8 to 12.2 s in the last five, with as many loads as ever. A large load came at 10 to 19 MB/s in the first three and at 22 to 36 afterwards (medians). A tree from the day before that nobody had touched, on another server, took 10.5 to 15.4 s at that time, 10 s five minutes later, and 7.3 to 8.9 s shortly before. Whether that is the bucket or the network of the box we haven't separated.
- **Once the server on Cloudflare was silent for 5 s** in the middle of `rg`: five questions, no answer, no download, and the connection held. Seen once, not explained.
- **Not explained:** two of 9 runs of earlier versions stood still for 13 and 14 s without a download. Loads of one pack that failed together counted as so many failures in a row, and the pack was left alone for up to 10 s; that is mended. Whether it was the cause isn't known: it didn't come back in 48 more runs without the mend either. The log now says what a program waits for.

### Memory of the second mount, and one heap for all threads

`find` and then `grep -r` through Linux 6.12 on a mount that has none of it, live server. glibc gives each thread a heap of its own; what the loading threads fill and the loop frees stays there, about 46 MB in each of 15.

| resident memory | a heap for each thread | one heap |
|---|---|---|
| after `find` | 65 MB | 64 MB |
| after `grep -r` | 790 and 832 MB | 146 and 151 MB |
| 20 s later | the same | the same |
| the first mount, after unpacking | 437 and 450 MB | 367 and 385 MB |

One heap isn't slower. `grep -r` through `drivers/net` (151 MB) from the live server, 30 pairs of new mounts in turns: 2.99 s with a heap for each thread and 2.90 s with one (medians), one heap slower in 8 of the 30. From a server on the same box, `drivers` (1.1 GB), 7 runs each: 8.5 and 7.8 s; blocks from 256 KiB on in mappings of their own: 9.2 s. Single runs through all of Linux over the network say nothing: the same program took 37 to 73 s within a quarter of an hour.

What the first mount held after unpacking was free memory that glibc keeps. All of Linux 6.12, live server, two runs each in turns; since then a mount gives it back a second after the last pack went up or down:

| resident memory | before | now |
|---|---|---|
| after unpacking (35 to 37 s in all four runs) | 470 and 458 MB | 474 and 593 MB |
| 5 s after everything is in the cloud | 466 and 454 MB | 166 and 174 MB |

Giving it back keeps the loop for 1 to 22 ms. In both runs it happened 5 times, counting a copy of a folder made afterwards. With a server on the same box, where uploads are quick, there is less to give back: 117 MB become 65 for 32,360 files.

### `find` on a mount that has never seen the tree

Linux 6.12, 5,758 folders and 92,437 names, live server, round trips of about 6 to 28 ms.

| | questions for folders | at once | `find` |
|---|---|---|---|
| server breadth first | 1,496 | 1 | 12.6 to 29.6 s, five runs |
| server depth first (`db90d6e`) | 222 | 1 | 8.8, 7.5 and 6.6 s |

Of the last three, 6.3, 5.2 and 4.3 s were waiting for answers.

### Where unpacking spends its time

A part of the tree, 32,360 files with 369 MB: ext4 1.06 s, the mount 9.2 to 10.4 s. The loop's thread computes for 5.5 to 6.1 s of that, 1.6 s in our code and 4.3 s in Linux. While the whole tree is unpacked it is busy 57 to 65 % of the time. What the rest is spent on wasn't measured.

| calls of the loop | in all | per file |
|---|---|---|
| `write` (answers, their notes, the guard) | 293,000 | 9.1 |
| `read` (requests) | 225,000 | 7.0 |
| `epoll_pwait2` | 225,000 | 7.0 |
| `pwrite` (journal) | 158,000 | 4.9 |
| `fsync` | 28 | |

Most of the rest was falling asleep and being woken, as the next section shows.

### The loop stays awake for a moment

32,360 files, server on the box, in turns, medians of 6 runs (one processor: 3):

| | `epoll` before each request | requests until there are none | the same, and 10 µs awake | 50 µs awake |
|---|---|---|---|---|
| unpack them | 10.76 s | 10.97 s | **6.73 s** | 6.91 s |
| the loop's processor time | 6.5 s | 6.8 s | 6.3 s | 6.5 s |
| unpack them with 8 programs | 5.45 s | 5.05 s | **4.80 s** | 4.69 s |
| everything on one processor | 8.20 s | 7.63 s | **8.24 s** | 8.80 s |

A single program waits for each answer, so there never is a second request to take, and only staying awake helps. 10 µs cost nothing even on one processor, 50 µs do. What we have now also looks at the clocks before each answer (B8), and stays awake after any event: 6.99 s, in turns with 6.76 s for the 10 µs above and 10.61 s for the version before. Reading all files from the mount's cache with `grep -r` is as fast as before: 5.39 and 5.45 s.

### What is left of it, and what we didn't build

One program needs 6.4 s now: 4.4 s of the loop's own work, 1.6 s of `tar`, 0.4 s asleep. (Before, the loop fell asleep once for each of the 294,650 requests, 3.9 s in all.) Eight programs keep the loop busy all the time. Then its 15 µs for a request are: our code 42 % (no single place has more than 3 %), waking the program 19 %, writing to the journal 17 %, reading the request 8 %, the notes about 3 %.

- **One write to the journal for several requests.** A program that waits for its answers never has two requests out: 286,849 of 290,238 came alone. With eight, one write for 32 requests would save 15 % of the loop at the very most. Then answers would have to be kept back until the write is done, in the place that A2 depends on.
- **Notes in memory shared with the guard** instead of a `write` for each: 6.52 s instead of 6.62 s (9 runs each); 200,000 lookups of missing names by one program 2.94 instead of 3.03 s, by eight 1.84 instead of 1.95 s. Too little for mapped memory where B8 depends on every byte.
- **Fewer requests.** For each file Linux asks 9 times: `LOOKUP`, `MKNOD`, 2.8 `WRITE`, 3.2 `SETATTR`, `GETATTR`. The three `SETATTR` are what `tar` does: time, owner, mode. The `GETATTR` is for the folder: a new file in it makes Linux doubt its attributes, and it needs them for the next path. The `LOOKUP` comes before every new name. `CREATE` instead of `MKNOD` saves nothing and brings a `RELEASE` for each file.
- **Not tried:** io_uring for `/dev/fuse`, which newer versions of Linux have.

### What a new file costs the loop

50,000 files of Linux with 972 MB, unpacked by eight `tar` at once so that the loop never waits, server on the same box. It needs about 10.6 s of processor (9.4 to 11.4 in six runs), 212 µs for a file. From `perf` with 4,000 samples a second, each counted once, 49,772 in one run. Another box than above, and slower:

| | µs for a file | | in Linux |
|---|---|---|---|
| send answers; 20 µs of it wake the program on another processor | 44 | 21 % | 98 % |
| the journal: a record for each change, with what was written | 38 | 18 % | 78 % |
| the mount around all this: notes, lists of what waits, freeing memory | 25 | 12 % | 37 % |
| read requests | 20 | 9 % | 100 % |
| core: attributes, which `tar` sets three times | 20 | 9 % | |
| write what was uploaded into the cache | 18 | 9 % | 81 % |
| core: choose what to upload, pushes | 14 | 6 % | |
| core: the new file | 11 | 5 % | |
| core: the write | 6 | 3 % | |
| core: news from the server | 5 | 2 % | |
| all the rest: other requests, checkpoints, clocks | 13 | 6 % | |

- No place stands out. Of our own functions none has more than 3 % by itself.
- 64 µs are reading requests and sending answers, and only fewer requests would change that.
- The one piece of work that is done twice is the cache: the contents are in the journal already, and are written once more after the upload. Without that a file would cost at most 9 % less.
- One `tar` alone needs about 15 s of the loop for the same files, because the loop then looks for the next request again and again instead of falling asleep.
- Protocol 3 made no difference that shows: in turns with the version before, four runs each, 9.4 to 11.4 s against 9.4 to 11.2 s.
- Nor did anything since the first look (`7d7eba4`): ten versions from there to `accb7af` in turns, 100,000 new files of 6 bytes each, 3 rounds. Their medians are 95 to 106 µs for a file, the first look's 102, the last one's 96. Single runs went up to 129 µs, whatever the version: the box itself is slower at times. With 400,000 files and six of the versions, an hour later: 85 to 88 µs, the first look's 86, the last one's 88. And yet `size_million` in the lab makes 6 % fewer files in a minute than with the first look's (478,000 and 510,000, 4 runs each in turns, and they don't overlap). We don't know why.

### Writing more than 1 GiB in one go (A8, H4)

31 December 2026, server on the box, in turns, medians and from the fastest to the slowest. Since `39d9fc2` a machine starts with room for 1 GiB and 20,000 files; before, it got a quarter of what was free. "Larger start" is `accb7af` with a server that gives 64 GiB and 200,000 files at once.

| | `7d7eba4`, 4 runs | `accb7af`, 4 runs | `accb7af`, 3 runs | larger start, 3 runs |
|---|---|---|---|---|
| all of Linux, 86,668 files with 1.5 GB | 38.3 s (34.9 to 44.1) | 51.4 s (49.7 to 57.2) | 52.4 s (51.9 to 52.8) | 42.7 s (41.8 to 45.5) |
| from then until all of it is in the cloud | 21.7 s | 5.0 s | 4.4 s | 16.6 s |
| 100,000 files of 6 bytes in one folder | 15.6 s (13.3 to 17.9) | 17.3 s (15.4 to 17.9) | 16.3 s (15.8 to 17.2) | 17.5 s (16.2 to 18.8) |

- Whoever writes more than it was given waits for the upload from there on. A client asks for more only when nothing is on its way, and with one writing all the time something always is.
- Until everything is in the cloud it takes as long as before: 56 to 61 s in all four columns.
- **Not the cause of the slower 100,000 files:** we thought that the 20,000 files to begin with held them up. With 200,000 they took no less time.

### Attributes that are good for no time (B7)

On an old Linux, or one that may be old, all attributes but those from `GETATTR` are good for no time, on a new one only those of `LINK`. 32,360 files, server on the box, in turns, Linux 6.12.117, the old way with `--linux old`:

| | new Linux | as on an old one |
|---|---|---|
| unpack them (6 runs, median and range) | 6.40 s (6.31 to 6.99) | 7.18 s (6.70 to 7.39) |
| the first `stat` of all of them after that (3 runs) | 0.16 s | 0.58 to 0.66 s |
| the second | 0.11 s | 0.11 s |

A file that Linux doesn't know is told again after its name only if an answer gave Linux the file. When another machine changed 10,000 files that Linux had forgotten, doing it for all of them took 30,000 notices and 40,000 reads of the notes. With the condition it is 10,000 notices and none, as before.

### News about a file that was just made or linked (B7, C2)

1 January 2027, main at `9b31da4` and the same with the notifier telling such a file twice, in turns, 5 to 12 rounds each, medians, one program, the server on the same box (4 cores, Linux 6.12.117). Time for each link or file, in brackets the processor of the mount process:

| | before | after |
|---|---|---|
| 100,000 `ln`, 1,000 in each folder | 80 µs (78) | 78 µs (76) |
| `ln` of 20,000 files into one folder | 82 µs (81) | 80 µs (79) |
| into 2,000 folders, one after the other | 73 µs (71) | 74 µs (73) |
| into 2,000 folders in turns, so that each link needs a notice more | 80 µs (78) | 77 µs (80) |
| `git clone --local` of 20,102 objects | 109 µs (104) | 99 µs (95) |
| 20,000 new files in 2,000 folders | 141 µs (120) | 138 µs (120) |
| `pnpm install` with 24,048 linked files, all of it | 4.09 s (3.25) | 4.09 s (3.25) |
| 50,000 new files, while another mount appends to the newest about 2,000 times | 126 µs (142) | 125 µs (143) |
| `rosfs wait` for a change of the other mount meanwhile, the median | 3.3 ms | 4.0 ms |
| the longest of a round | 396 ms (93 to 779) | 430 ms (44 to 757) |
| another mount changes 20,000 files, and 990 new ones were made here before | 189 µs (24) | 199 µs (30) |

None of this is more than the rounds differ among themselves. In the last row the processor took 15 to 36 µs before and 12 to 43 after.

The notes of such answers have no limit of their own. Four programs without a pause, names of 240 bytes: 840,000 links in 90 s, 1,050,000 new files in 60 s, and the notes were 75 and 77 MiB at most. At 64 MiB they begin to be used up.

### Full notes, and who waits for them (B12, F5)

31 December 2026, main at `30838bb` and the same with the change, a mount and a second one that writes, both on one box (4 cores, 8 GB, Linux 6.12.117) with the server.

**Small files that change** (300 files, 50 or 500 changes a second, with and without 4 programs that read all the time, a minute each) were no trouble before: `status` said current 99.4 to 99.9 % of the time, `rosfs wait` took 0.06 s at most, and a new mount said `READY=1` after 0.07 s at most.

**500 new files a second in one folder, and 4 programs that list and read it without a pause**, 110 s:

| | before | after |
|---|---|---|
| notes at 20,000 files | 62 MiB | 2 MiB |
| notes at 55,000 files | 160 MiB | 9.5 MiB |
| `status` says current, up to 20,000 files | 97 to 99 % | 96 to 99 % |
| from 25,000 files on | never | 91 to 98 % |
| a file replaced on the other mount is seen after, at most | 2.2 s | 1.7 s |

Before, each listing noted each name again. From 64 MiB on they were undone, slower than new ones came, and `rosfs wait` had no result after two minutes. Programs saw no old files meanwhile.

**4 programs that ask for a new name of 240 bytes each time**, 30 s (`filled` in `app/tests/two.py`), while the other mount changes a file in that folder:

| | the change counts as seen after, at most | notes, at most |
|---|---|---|
| before | 30.8 s, when the programs ended | 211 MiB |
| nobody waits for the undoing, 4 KiB of notes a turn | 0.07 s | 270 MiB |
| as it is now: 16 KiB a turn, a limit of 128 MiB | 0.18 s | 128 MiB |
| the same with 64 KiB a turn, up to 20,000 notices in line | 2.3 s | 128 MiB |

After a crash of the mount process everything is undone in large steps: 69 to 80 MiB in about 2 s, and nothing is current before.

**How long `rosfs wait` waits while others write**, with the change (`9d7eb17`), contents in the real bucket and 20 ms there and back to the server, a minute each:

| another mount writes, each second | programs that list and read here | `status` says current | the longest time without | `rosfs wait`, at most | `READY=1`, the slowest of 10 mounts |
|---|---|---|---|---|---|
| 50 times to 300 files | | 99.9 % | 0.02 s | 0.05 s | 0.10 s |
| 500 times | | 99.6 % | 0.03 s | 0.06 s | 0.11 s |
| 50 times | 4 | 99.9 % | 0.02 s | 0.05 s | 0.11 s |
| 500 times | 4 | 99.9 % | 0.03 s | 0.06 s | 0.11 s |
| 500 new files | 4 | 97.7 % | 0.07 s | 0.41 s | 0.11 s |
| 500 times, 8 mounts together | 4 | 64.6 % | 1.78 s | 1.81 s | 0.11 s |

Without the 20 ms and the bucket the last two said current 97.9 and 96.6 % of the time, and `rosfs wait` took 0.07 and 0.16 s at most.

### A box that is paused (B8)

`cubicle boxes pause`, then `start`; a mount on the live server; the other machine writes 12,000 files anew meanwhile (`app/tests/paused.py`):

- `CLOCK_MONOTONIC` and `CLOCK_BOOTTIME` stand still, only the wall clock jumps (45.0 s after a pause of about 45 s). A program that looked every 4 ms had its last look with the old clock 4 ms before the first with the new one.
- The TCP connection survives, after 45 seconds and after 15 minutes: the same ports, no error on either side, and the next ping is answered.
- News that the server sent during the pause came up to 16 seconds after the start. Until then a mount that looks at `CLOCK_BOOTTIME` gave out old sizes (3,809 and 3,973 answers in two runs) and called itself current.
- With the wall clock there were none in two runs. The first request after the start waited 1.1 s for the new connection. A program that reads only what Linux has cached saw the old contents for 0.4 and 1.0 s when we looked once a second; before that, for 6.4 s after a pause of 20 s.
- Since Linux wakes us when the clock is set, the mount has heard from the server again 0.36 to 0.45 s after the jump (4 pauses). The network of the box itself answers only 0.06 to 0.07 s after it, and what is sent before that is lost. Without a pause the same takes 0.15 to 0.22 s (10 times). So asking over the old connection first would save little: its question is lost too, and TCP repeats it after 0.2 s.

## The disk: journal and cache

`lab/disk/bench.blood` on a Cubicle box to itself, 4 cores (AMD EPYC Rome), 8 GB, ext4, release build. Lowest and highest of two runs, or of six for small records. The disk isn't steady: another time the same program wrote and read half as fast.

| | |
|---|---|
| append a record of 200 B | 1.05–1.08 us, the write alone 0.94–0.98 us |
| the same while a sync runs | median 1 us, slowest 5.3 ms |
| append 128 KiB while a sync runs | median 42–45 us, slowest 9.1 ms |
| sync after 1,000 records | median 0.77–0.84 ms, slowest 19 ms |
| sync after 200,000 records | 22–40 ms |
| append 1 MiB at a time | 1,680–1,780 MiB/s, 411–413 with syncs and checkpoints |
| checkpoint, synced every 8 MiB before | median 7.8 ms, slowest 16 ms |
| checkpoint with a whole file not synced | median 120 ms, slowest 123 ms |
| read a journal file of 100,000 records | 62–75 ms |
| recover with 1 GiB unsent, not in memory | 55–65 ms, then 6–9 ms to start |
| recover with 10 GiB of cache, not in memory | 84–87 ms in ranges of 1 MiB, 294–314 ms in ranges of 32 KiB, then 3–4 ms to start |
| read 4 KiB that is cached and in memory | 5.2 us, 1.6 of them to see whether the file still has its name |

### What the loop waits for the cache (`bench.blood paced`)

`keep` of 1 MiB, 100 times a second for 30 seconds, four runs each; then many at once after a pause, two runs each.

| | with syncs (`d9cf357`) | no syncs | no syncs, Linux writes at once |
|---|---|---|---|
| slowest of 3,072 | 0.9–1.6 s | up to 1.1 s | 1.2–1.5 ms |
| median | 0.35–0.48 ms | 0.38–0.49 ms | 0.55–0.73 ms |
| 64 MiB at once, ranges of 1 MiB | | 19 ms | 32 ms |
| 64 MiB at once, ranges of 32 KiB | | 26–27 ms | 43–53 ms |
| 256 MiB at once, ranges of 32 KiB | | 96–102 ms | 494–497 ms |

A program without our code that writes at this rate has the same stalls (0.5 to 1.5 s), and loses them the same way. The same for written data in the journal gained nothing. After 4 GiB as fast as the disk takes them, an edit that needs a cached file waited 1 ms to 2.3 s for its sync.

### The sync that a change waits for, on the other thread (A6)

A change needs the rest of its file on the disk first. Until now the loop synced the cache file itself. Three turns each on a box, server on the same box, new pieces before each edit:

| | the loop syncs | the thread of the journal syncs |
|---|---|---|
| SQLite, 300 inserts one after the other | 10.7, 7.1, 7.6 s | 6.1, 6.0, 5.5 s |
| the slowest insert | 731, 83, 954 ms | 85, 73, 57 ms |
| syncs by the loop meanwhile | 301 | 0 |
| an edit every 0.3 s for 18 s: syncs by the loop | 59, 61, 61 | 0 |

While another program writes as fast as it can, this doesn't help, and the edit itself waits longer:

| | the loop syncs | the thread of the journal syncs |
|---|---|---|
| the slowest of 60 edits | 66, 79, 186 ms | 267, 147, 337 ms |
| the loop in syncs, of about 19 s | 2.2, 2.6, 4.6 s | 3.9, 3.8, 4.3 s |

The edit now stands in one queue with the syncs of the journal, and two threads aren't possible: one could take the other's error. What the loop waits for there was never the edit. In one more run it was the old journal file at a checkpoint for 2.8 of 3.2 s (51 times, median 44 ms, at most 212 ms), and that data has to be on disk before the new file names it (A2). We leave it.

### The second load of a pack (`bench.blood loaded`)

16 MiB of which every other piece is here already: only the rest is written, two runs each.

| pieces of | half of it here | nothing here |
|---|---|---|
| 1 MiB | 7–9 ms | 14–16 ms |
| 16 KiB | 12–13 ms | 19 ms |
| 4 KiB | 73 ms | 50–51 ms |

With a write for each gap instead of one for all, 4 KiB took 0.74–0.81 s: each write waited until Linux had written the page that it shares with the one before.

A start right after 6 GiB of downloads took 1.6 to 2.4 s, since its syncs wait for what Linux still writes. Once that was on disk, one with 100 cache files that unsent changes need took 19 and 83 ms.

### A sync that fails (`lab/disk/failed-sync.sh`)

A disk that has no room for what Linux writes back later. The first sync says so, a second one succeeds, and Linux still shows the bytes. A piece in the cache looked whole to the next start, too. Now the store drops the file from Linux's memory, and the start finds what the disk has.

## The server: rows for each operation

Counted by `pkg/server/cost_tests.blood` ("what operations cost") at the `Sql` service, with 5 connected clients; the test fails when a number changes. Rows are what Cloudflare bills. It counts a few more for the index and for the pack that a push carries.

| | statements | rows read | rows written |
|---|---|---|---|
| a client connects | 5 | 1 | 2 |
| 10,000 new files in one push | 20,916 | 14 | 20,005 |
| one file is saved | 13 | 12 | 5 |
| a folder with 10,000 files is renamed | 17 | 14 | 8 |
| that folder is listed | 23 | 10,003 | 0 |
| `chmod` of 10,000 files | 30,007 | 10,011 | 20,003 |
| 10,000 files are deleted | 40,725 | 20,014 | 30,004 |
| a client catches up with two pushes | 5 | 6 | 2 |
| a month later, all that is dropped | 70,041 | 40,019 | 30,011 |

So a new file is 2.0 rows, a changed one 2 (itself and its old version), a deleted one 3 (its tombstone, its name, and the name's past). When its month is over, each old version, tombstone and past name is one more. A push that carries contents writes 2 more, for its pack and the next one ("what a small file costs that comes with its contents"): 8 for a new file, all in one transaction after the upload. Only the first two pushes after the server woke up write 2 or 3 rows before it. "no statement reads a table that grows" checks the plan of every statement that random runs use: only the clients and the one row of `rosfs_meta` are ever read as a whole.

Small pushes, one thing each ("what ordinary work costs"). The contents are in a pack that is there already; a new file that brings its own writes 8 rows instead of 7.

| | rows written | a month later |
|---|---|---|
| a file is saved in place, or a line is added to a log | 5 | 3 |
| a file is saved as a new one and renamed over the old one | 9 | 5 |
| a new file, also if it is made under another name first | 7 | 2 |
| a file is renamed | 8 | 3 |
| `chmod` | 5 | 3 |
| a file is deleted | 7 | 5 |

3 of them come with every push: the counters, the client and the log. The others are the file, its folder's time, its name, the use of its pack, and what the file and the name were before.

**When nobody is there** ("with nobody there the server soon sleeps"): 3,000 machines that went without a word, 3,000 uploads that no push used, 3,000 dead packs and 3,000 small changes, 20 seconds apart, and a bucket that doesn't answer for the first day. What the machines had in reserve needs no alarm: it stays until somebody needs it. The server ends all of it with 57 alarms and 39,093 rows read, then sets no alarm any more. When each of them had an alarm of its own, 5,000 alarms and 12 million rows read were not enough.

### A walk through a large tree

5,758 folders with 92,437 names that the machine has never seen, and a program that goes through them depth first ("a walk through a large tree waits for the server only a few times"). How often it waits for the server, if the client asks for this many folders at a time:

| | 1 | 4 | 8 | 16 | 32 |
|---|---|---|---|---|---|
| the answer goes breadth first | 338 | 190 | 186 | 186 | 186 |
| depth first, in the order of our listings | 59 | 16 | 10 | 7 | 5 |

An answer with 10,000 names takes the object 34 to 50 ms on a Mac, and 80 ms if it is about thousands of empty folders.

### Memory of one call

Linear memory of the WebAssembly module after one call on a fresh instance, `workerd` on a Mac, files of 80 bytes with names of 26. A Durable Object has 128 MB for this, JavaScript and buffers together.

| files | restored as a copy | removed |
|---|---|---|
| 1,000 | 3 MB | 4 MB |
| 10,000 | 23 MB | 24 MB |
| 20,000 | 53 MB | 52 MB |
| 40,000 | 97 MB | 127 MB |
| 50,000 | 102 MB | 164 MB |

So a call may change 20,000 files, as a push may. Bringing back one file of a folder with 90,000 compares 180,000 names and takes 45 MB. A push of 580,000 extents took 37 MB.

### The server's part of an `fsync`

One small file with its contents in the push, live on Cloudflare, 100 in a row on a new folder after 10 that don't count, client and object near London, bucket in Frankfurt; median / 95th percentile in ms. Clocks stand still while a Durable Object computes, so the time to send the news can't be told apart. Each pair ran on the same object, the second one in the other order.

| | `db90d6e`: 2 rows before the upload, 8 after | `ad733f2`: none before, 9 after |
|---|---|---|
| message arrives → first transaction durable | 7 / 8 and 10 / 11 | 0 |
| → the bucket has the contents | 30 / 239 and 34 / 40 | 26 / 49 and 33 / 41 |
| → second transaction durable, news out | 8 / 9 and 11 / 12 | 8 / 9 and 11 / 12 |
| from the client's message to its news | 59 / 264 and 57 / 63 | 49 / 70 and 47 / 56 |

So one commit less saves 10 ms of 58. Most of the rest is the bucket, and so is the 95th percentile.

### A mount that stays connected (H4)

**The open socket by itself showed no running cost.** In three hours the only work between saves was one reconnect. Even if that happened every three hours for 30 days, it would cost about $0.0023, mostly SQL writes. One disconnect doesn't tell us how often to expect one.

One Linux mount on its own box, a fresh Worker and filesystem (`ebd94ad`, protocol 3), 2026-12-31 00:21:59–03:21:59 UTC. Write 64 bytes to the same file and `rosfs sync` at the start and an hour and two hours later. Each hour the same two processes reported current, nothing unsent. All three versions read back from Tigris with the right SHA-256. The mount logged one unexpected EOF and reconnected by itself.

Cloudflare GraphQL, by minute for just that Durable Object namespace, before verification and cleanup. The first HTTP request ended with `clientDisconnected`. All the other invocations succeeded. No alarms ran. The 18 WebSocket invocations (`hibernation`) are not a count of wakes. The text `ping` every ten quiet seconds has an automatic `pong`.

| UTC | HTTP | WebSocket | active seconds | GB-s | rows read | written |
|---|---:|---:|---:|---:|---:|---:|
| 00:21 mount, create | 1 | 7 | 15.033 | 1.924 | 58 | 38 |
| 01:21 save | 0 | 2 | 15.003 | 1.920 | 21 | 9 |
| 02:07 reconnect | 1 | 4 | 1.390 | 0.178 | 17 | 7 |
| 02:21 save | 0 | 2 | 15.002 | 1.920 | 23 | 9 |
| 03:21 unmount | 0 | 3 | 0.033 | 0.004 | 10 | 2 |
| total | 2 | 18 | 46.461 | 5.947 | 129 | 65 |

**With one save an hour, before the timer fix**, repeating the whole run 240 times (even creating a new filesystem each time) gives about **$0.034/month**: $0.0178 for duration, $0.0156 for rows written, under $0.001 for the rest. Just the two ordinary saves repeated 360 times would be $0.024. The object used only 110 ms of CPU, but was active for 15 seconds each time we wrote.

[Durable Objects](https://developers.cloudflare.com/durable-objects/platform/pricing/) and [Workers](https://developers.cloudflare.com/workers/platform/pricing/) paid rates, not a bill: $12.50 per million GB-s and $1 per million rows written. Estimate two upgrades, counting the 18 invocations as incoming messages at 20:1 (the incoming message counter said zero), and 2 ms of front-end CPU per upgrade (only one appeared there). This is within the included usage on an otherwise empty paid account. No account minimum, rounding, Tigris or storage growth in these estimates. The database ended at 60 KiB.

**Let the object sleep after the upload.** `AbortSignal.timeout(15000)` lasted the full 15 seconds even when the bucket had answered. On a separate Worker, one fresh filesystem per build, connect, push the same 64 bytes and close. Clear the timer after cancelling the response body: active time fell from **15.020 s to 0.268 s** (1.923 to 0.034 GB-s). Both runs read 47 rows, wrote 40 and made one bucket request. This saves time billed to the object, not time waiting for the push: the replies took 223 and 239 ms respectively.

At the new duration per save and the 9 rows per ordinary overwrite above, 720 saves would cost about $0.0003 in duration and $0.0065 in rows written. That's an estimate, not a second three-hour run.

### Reading again, and how soon others have a change (H2, H3)

31 December 2026, `8c444bb`, both mounts on one box (4 cores, 8 GB, Linux 6.12.117) with nothing else on it, by `cached` and `seen` in `app/tests/two.py`.

**Reading again (H2)**, 3 runs, a server on the same box. 3,000 files of up to 32 KiB, 48 MB in all, and one file of 256 MiB:

| | small files | large file |
|---|---|---|
| first time, from the bucket's stand-in | 0.8 to 0.9 s | 0.8 to 1.2 s |
| again, best of 5 | 44 to 46 ms | 30 to 33 ms |
| ext4 again, best of 5 | 29 to 33 ms | 25 to 32 ms |
| mounted anew, nothing in Linux's cache | 0.80 to 0.93 s | 0.74 to 0.82 s |
| ext4, nothing in Linux's cache | 0.59 to 0.68 s | 0.54 s |

The second time nothing went to the server or the bucket. After the new mount nothing went to the bucket, and 31 bytes to the server: one question for all names.

**How soon others have a change (H3)**, in seconds from `close`, rename or removal until the other mount has it, with all of its contents (up to 64 KiB, 128 KiB after an addition). A fifth each new, replaced by a rename, added to, renamed, removed. *Alone*: the next change comes when this one was seen. *Among others*: one change every 0.05 s, 200 of them.

| | changes | half | 95 of 100 | 99 of 100 | slowest |
|---|---|---|---|---|---|
| server on the same box, alone | 3 x 100 | 0.21 | 0.21 | | 0.42 |
| among others | 3 x 200 | 0.55 to 0.56 | 0.96 to 1.00 | | 1.05 |
| the lab's Worker, 12 to 20 ms away, alone | 14 x 100 | 0.30 | 0.51 | 0.70 | 1.67 |
| among others | 14 x 200 | 0.75 | 1.38 | 1.86 | 2.56 |

Alone, 0.2 s of that is the wait for more changes before a push. Among others it is up to 1 s, and a change that just missed a push waits for the next one. Renames and removals, which need nothing from the bucket, were there after 0.24 s alone and 1.08 s among others in 95 of 100 cases.

**One run of 200 says little about the 95th percentile**: it has about ten pushes, so a single slow one decides. Over 25 such runs (11 more before these) it was between 1.15 and 2.55 s, twice over 2 s. In 5 runs of 1,000 changes, which is what the test does with a server that is far away, it was 1.22 to 1.55 s.
