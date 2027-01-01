# RosFS beside JuiceFS and ext4

The run for version 0.1: 31 December 2026, code of 9d7eb17 (protocol 4), Linux 6.12.117, 4 processors, 8 GB. Five rounds (three with Redis on the box), everything in turns, medians, and in brackets from the fastest to the slowest. b8375cf, the last commit with changes to what is measured here, was held against it at the end, in turns: no difference that shows. The same for af96ff82 against 49b0f1f on 1 January 2027, five rounds of `agent_day`, `dev_git_clone`, `dev_pnpm` and `dev_linux_unpack_50k`: the first three were level. Unpacking was 10 % slower in those five, but in ten more only in half of them, with medians of 21.3 and 20.0 s, each between 17 and 22 s. Raw records: [rosfs.jsonl](rosfs.jsonl) for RosFS beside ext4, [rosfs_turns.jsonl](rosfs_turns.jsonl) with JuiceFS. What each workload does, and how to run it: [README.md](README.md). The commit numbers named here are from before the publication: the published history has others.

## What isn't equal

- **When data leaves the machine.** JuiceFS with its defaults uploads a file before `close` returns. RosFS writes to its journal on the disk and sends about a second later, so a machine that is lost for good takes its last seconds along. JuiceFS does the like only with `--writeback`, and even then each file and folder is a round trip to Redis.
- **Distance.** Redis was 20.1 ms away, a ping to the RosFS server on Cloudflare takes 17 ms. The bucket is the same for all.
- **"> 90 s" isn't a result.** The run was stopped then. How long it would have taken isn't known.
- **✗** says how often the check failed. For RosFS and ext4 it never did. In `two_append` half of the lines were missing with JuiceFS. In `other_open_edit`, with JuiceFS's defaults, the new contents were right, but a file that was open while the other machine replaced it couldn't be read any more ("No such file"). We had switched JuiceFS's trash off; whether that is the reason we haven't tried.
- **The tuned JuiceFS profile is [our own choice](README.md#juicefs-142-candidate-settings),** not its documentation's. It uses `--writeback` and caches of 60 s, and with it a machine still saw old contents 30 s after another one had replaced a file.
- **Redis on the box kept nothing on its disk.** JuiceFS's documentation [recommends](https://juicefs.com/docs/community/redis_best_practices/) that it does. How much time it saved JuiceFS that ours didn't, we haven't measured. How the distant Redis was set we don't know.
- **Redis [client-side caching](https://juicefs.com/docs/community/reference/redis-csc/) wasn't tried.** It is new in JuiceFS 1.4 and meant to save requests to Redis.
- **Two boxes of the same kind.** The first table comes from one, the two after it from another. Compare within a table.
- **The hour counts wherever much is loaded.** Reading 1 GB with an empty cache took RosFS 5.7 s in the final series, 10.2 s in turns with JuiceFS and 12.2 and 10.7 s later that night, all with the server on Cloudflare.

## The server far away

The rows of the README. RosFS has its server on Cloudflare, JuiceFS its Redis 20 ms away, in three profiles.

| | | ext4 | RosFS | JuiceFS, defaults | `--writeback` | tuned |
|---|---|---|---|---|---|---|
| other_1gb | cold | **2.46 s** (2.46 s to 2.48 s) | **10.2 s** (9.02 s to 14.8 s) | **13.9 s** (8.17 s to 28.3 s) | **9.90 s** (6.89 s to 13.4 s) | **7.73 s** (6.27 s to 32.2 s) |
| other_1gb | warm | **1.14 s** (1.12 s to 1.17 s) | **1.17 s** (1.14 s to 1.33 s) | **1.26 s** (1.25 s to 1.29 s) | **1.27 s** (1.24 s to 1.28 s) | **1.17 s** (1.14 s to 1.20 s) |
| dev_c_build_clean | cold | **1.85 s** (1.83 s to 2.19 s) | **1.94 s** (1.93 s to 1.97 s) | **40.7 s** (40.4 s to 43.1 s) | **35.3 s** (34.4 s to 35.7 s) | **27.1 s** (27.0 s to 27.8 s) |
| dev_pnpm | cold | **1.04 s** (1.03 s to 1.19 s) | **1.72 s** (1.39 s to 1.81 s) | **117.6 s** (116.5 s to 127.6 s) | **109.6 s** (108.0 s to 113.0 s) | **92.0 s** (90.4 s to 93.7 s) |
| agent_day | cold | **9.41 s** (7.92 s to 12.4 s) | **10.5 s** (8.74 s to 11.8 s) | **223.4 s** (217.2 s to 235.4 s) | **206.3 s** (198.1 s to 225.8 s) | **161.8 s** (159.3 s to 164.8 s) |
| dev_linux_unpack_50k | cold | **3.96 s** (3.79 s to 4.74 s) | **22.3 s** (19.8 s to 29.7 s) | > 90 s | > 90 s | > 90 s |
| dev_git_clone | cold | **279 ms** (266 ms to 439 ms) | **504 ms** (451 ms to 648 ms) | **205.3 s** (199.7 s to 221.8 s) | **172.7 s** (169.5 s to 182.8 s) | **154.6 s** (152.1 s to 155.6 s) |
| dev_git_ops | warm | **41 ms** (40 ms to 94 ms) | **77 ms** (71 ms to 168 ms) | **210.0 s** (208.6 s to 224.2 s) | **204.0 s** (202.4 s to 216.6 s) | **71.3 s** (70.9 s to 92.3 s) |

**We disturbed JuiceFS in the row `dev_git_ops`.** While it ran on one box, we began another series with JuiceFS on a second one. Our script empties JuiceFS's prefix in the bucket when it begins, and both boxes used the same prefix. So during 11 of the 15 JuiceFS runs in this row, what JuiceFS had uploaded before was being deleted or gone. We saw this only afterwards, from the script and the times. Seconds in each round, the disturbed runs in bold:

| | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| JuiceFS, defaults | 224.2 | 212.5 | **209.0** | **208.6** | **210.0** |
| `--writeback` | 216.6 | **203.7** | **204.0** | **202.4** | **204.6** |
| tuned | 92.3 | **71.6** | **71.3** | **70.9** | **71.2** |

All 15 passed the check of this workload. It looks at some of the files, at the commit and at `git status`, not at every file. The disturbed runs took no longer than those before. That doesn't show that it made no difference: the first round was the slowest for ext4 and RosFS, too, and with the tuned profile it is the only one that wasn't disturbed. We haven't measured the row again. All other rows of this table were finished before.

JuiceFS with the tuned profile was faster at one thing: reading 1 GB that wasn't on the machine yet. With `--writeback` it was level with RosFS there.

## Everything on one box

The server or Redis is on the box, the bucket isn't. **Three rounds** instead of five.

| | | ext4 | RosFS | JuiceFS, defaults | `--writeback` |
|---|---|---|---|---|---|
| other_1gb | cold | **2.46 s** (2.46 s to 2.46 s) | **12.1 s** (10.5 s to 13.5 s) | **5.76 s** (4.48 s to 18.7 s) | **8.69 s** (6.67 s to 11.1 s) |
| other_1gb | warm | **1.16 s** (1.12 s to 1.26 s) | **1.14 s** (1.12 s to 1.26 s) | **1.15 s** (1.14 s to 1.31 s) | **1.13 s** (1.13 s to 1.18 s) |
| dev_c_build_clean | cold | **1.89 s** (1.81 s to 1.90 s) | **1.89 s** (1.87 s to 1.91 s) | **7.98 s** (7.64 s to 8.34 s) | **2.58 s** (2.47 s to 2.61 s) |
| dev_pnpm | cold | **964 ms** (958 ms to 966 ms) | **1.26 s** (1.23 s to 1.26 s) | **12.2 s** (10.4 s to 13.1 s) | **1.86 s** (1.84 s to 2.24 s) |
| agent_day | cold | **7.15 s** (7.12 s to 7.18 s) | **7.72 s** (7.68 s to 7.73 s) | **23.7 s** (22.9 s to 34.1 s) | **9.88 s** (9.85 s to 10.7 s) |
| dev_git_clone | cold | **266 ms** (256 ms to 269 ms) | **379 ms** (344 ms to 408 ms) | **32.6 s** (31.2 s to 33.0 s) | **1.10 s** (1.08 s to 1.13 s) |
| dev_git_ops | warm | **38 ms** (37 ms to 95 ms) | **72 ms** (72 ms to 168 ms) | 6.43 s; 2 of 3 ended with an error | **537 ms** (531 ms to 839 ms) |
| dev_git_ops | cold | **79 ms** (78 ms to 81 ms) | **826 ms** (591 ms to 971 ms) | **7.55 s** (6.88 s to 7.82 s) | **1.41 s** (1.27 s to 1.56 s) |
| dev_linux_unpack_50k | cold | **3.68 s** (3.67 s to 3.75 s) | **19.8 s** (19.4 s to 21.3 s) | > 90 s | **83.2 s** (82.1 s to 84.9 s) |
| dev_rm_rf | cold | **1.46 s** (1.46 s to 2.11 s) | **3.47 s** (3.41 s to 3.62 s) |  | **29.7 s** (29.3 s to 33.0 s) |

- **Reading 1 GB that isn't here yet: JuiceFS was faster**, in turns in the same hour, with either profile.
- **With `--writeback`** JuiceFS comes close in a day of an agent, a C build and `pnpm install`. Where many small files are made or removed it stays far behind. `dev_rm_rf` ran without the defaults: unpacking the 50,000 files for it hadn't ended after 20 minutes.
- **The two errors** are `git rebase` with JuiceFS's defaults. It refused because of local changes to a file, though nothing in that file was uncommitted. We haven't looked for the cause.

## All rows, RosFS and ext4

| | | ext4 | RosFS, server on the box | RosFS, server on Cloudflare | until it is in the cloud |
|---|---|---|---|---|---|
| agent_day | cold | **7.17 s** (7.11 s to 7.43 s) | **7.62 s** (7.59 s to 7.89 s) | **7.87 s** (7.64 s to 8.08 s) | +155 ms / +168 ms |
| dev_git_clone | cold | **260 ms** (253 ms to 262 ms) | **343 ms** (338 ms to 372 ms) | **407 ms** (392 ms to 456 ms) | +202 ms / +270 ms |
| dev_git_ops | cold | **84 ms** (76 ms to 136 ms) | **317 ms** (240 ms to 1.21 s) | **355 ms** (271 ms to 449 ms) | +184 ms / +231 ms |
| dev_git_ops | warm | **41 ms** (39 ms to 46 ms) | **83 ms** (78 ms to 91 ms) | **81 ms** (78 ms to 95 ms) | +213 ms / +373 ms |
| dev_pnpm | cold | **985 ms** (971 ms to 1.03 s) | **1.34 s** (1.24 s to 1.48 s) | **1.41 s** (1.31 s to 1.72 s) | +745 ms / +921 ms |
| dev_c_build_clean | cold | **1.84 s** (1.82 s to 1.91 s) | **1.98 s** (1.90 s to 2.03 s) | **2.03 s** (1.90 s to 2.18 s) | +150 ms / +192 ms |
| dev_c_build_inc | warm | **233 ms** (230 ms to 234 ms) | **239 ms** (235 ms to 239 ms) | **237 ms** (235 ms to 238 ms) | +146 ms / +191 ms |
| dev_watch | warm | **67 ms** (64 ms to 70 ms) | **76 ms** (75 ms to 78 ms) | **74 ms** (72 ms to 76 ms) | +126 ms / +146 ms |
| soak | warm | **164,259 ops** (156,000 to 167,737) | **86,082 ops** (82,701 to 88,204) | **82,318 ops** (80,500 to 88,786) | +468 ms / +787 ms |
| dev_python | cold | **3.26 s** (3.20 s to 3.33 s) | **4.85 s** (4.66 s to 5.31 s) | **6.27 s** (5.77 s to 6.32 s) | +277 ms / +360 ms |
| other_new | cold | **109 ms** (106 ms to 111 ms) | **329 ms** (326 ms to 354 ms) | **376 ms** (373 ms to 422 ms) | +97 ms / +96 ms |
| other_replace | warm | **63 ms** (60 ms to 66 ms) | **346 ms** (335 ms to 349 ms) | **402 ms** (382 ms to 426 ms) | +98 ms / +99 ms |
| other_open_edit | warm | **127 ms** (124 ms to 133 ms) | **481 ms** (464 ms to 532 ms) | **518 ms** (497 ms to 589 ms) | +96 ms / +96 ms |
| other_list_10k | cold | **18 ms** (5 ms to 18 ms) | **46 ms** (42 ms to 50 ms) | **192 ms** (168 ms to 195 ms) | +210 ms / +194 ms |
| other_list_10k | warm | **4 ms** (4 ms to 5 ms) | **8 ms** (8 ms to 9 ms) | **9 ms** (8 ms to 10 ms) | +108 ms / +106 ms |
| other_1gb | cold | **2.46 s** (2.46 s to 2.46 s) | **5.44 s** (5.44 s to 6.10 s) | **5.74 s** (5.68 s to 6.35 s) | +106 ms / +101 ms |
| other_1gb | warm | **1.30 s** (1.16 s to 1.35 s) | **1.29 s** (1.21 s to 1.31 s) | **1.32 s** (1.28 s to 1.36 s) | +99 ms / +103 ms |
| dev_linux_unpack_50k | cold | **3.80 s** (3.47 s to 3.82 s) | **19.3 s** (18.2 s to 20.0 s) | **21.8 s** (18.3 s to 22.1 s) | +17.0 s / +15.8 s |
| dev_linux_unpack_all | cold | **6.64 s** (6.59 s to 6.76 s) | **50.7 s** (50.1 s to 52.5 s) | **54.5 s** (52.6 s to 58.4 s) | +4.23 s / +4.76 s |
| dev_rg | cold | **6.04 s** (5.98 s to 6.04 s) | **11.1 s** (9.84 s to 14.7 s) | **10.4 s** (8.57 s to 13.3 s) | +98 ms / +102 ms |
| dev_rg | warm | **200 ms** (187 ms to 216 ms) | **387 ms** (342 ms to 403 ms) | **365 ms** (345 ms to 397 ms) | +110 ms / +108 ms |
| dev_rm_rf | cold | **1.85 s** (1.69 s to 2.20 s) | **4.18 s** (3.79 s to 5.03 s) | **5.94 s** (5.50 s to 6.62 s) | +174 ms / +230 ms |
| size_20gb | cold | **220 ms** (206 ms to 229 ms) | **2.63 s** (2.63 s to 2.97 s) | **2.78 s** (2.75 s to 3.30 s) | +117 ms / +125 ms |
| size_100k_dir | cold | **3.48 s** (3.48 s to 4.14 s) | **16.5 s** (15.9 s to 18.5 s) | **16.9 s** (16.2 s to 24.1 s) | +202 ms / +268 ms |
| size_million | cold | **37.2 s** (35.8 s to 49.3 s) | **474,490 files** in 60 s (326,706 to 500,119) | **449,546 files** in 60 s (313,944 to 474,323) | +314 ms / +485 ms |

`dev_rg` and `size_million` ran on their own, two hours after the others.

## Slower than on the first look

The first look (30 December, 7d7eba4, three runs) had better figures in three rows; its records are in the history of this file. So that version ran again, in turns with today's, on one box:

| | first look | that version again | accb7af | runs each |
|---|---|---|---|---|
| dev_linux_unpack_all | 33.6 s | 38.3 s | 51.4 s | 4 |
| size_100k_dir | 12.3 s | 15.6 s | 17.3 s | 4 |
| size_million, files in 60 s | 544,649 | 509,591 | 478,327 | 4 |

- **The box was slower that night**, for both.
- **All of Linux** is really slower, about 10 s of it because a machine now starts with room for 1 GiB instead of a quarter of what is free (A8). Until everything is in the cloud it takes as long as before. More in [MEASUREMENTS.md](../docs/MEASUREMENTS.md).
- **Many small files** take 6 to 11 % longer. We don't know why: in a simpler run, 400,000 files with 1,000 to a folder, six versions from the first look to today's need the same time for each file, 85 to 88 µs.

## `rg` through 50,000 files

It has to load 1.1 GB, and how fast that comes changes from hour to hour. All with an empty cache:

| 31 December | server on the box | server on Cloudflare | runs |
|---|---|---|---|
| 19:14, right after 20 times all of Linux | 30.5 s (21.8 to 39.9) | 22.8 s (13.7 to 37.4) | 5 |
| 19:46, on its own | 7.0 s (6.9 to 8.7) | 9.3 s (8.6 to 10.6) | 3 |
| 20:10, right after 20 times all of Linux | 11.6 s (11.2 to 26.6) | 14.5 s (10.8 to 27.1) | 5 |
| 21:04, on its own | 11.1 s (9.8 to 14.7) | 10.4 s (8.6 to 13.3) | 5 |

It isn't the code: on the same tree the version of the night before took 9.2 and 9.5 s, and today's 9.4 and 8.8 s, in turns, 3 runs each. Nor is it who wrote the tree. Right after much was uploaded everything comes more slowly from the bucket for some minutes, also a tree that nobody had touched for a day.

## Where RosFS's time goes

- **Reading what isn't here.** The bucket decides. A program waits for 1 MiB, the rest follows in parts of 4 MiB, 32 MiB ahead in a file and 4 packs ahead in a folder.
- **`fsync`** (`dev_pnpm`, `dev_python`) waits until its changes are in the cloud. It takes along up to 1 MiB of what else is unsent.
- **Making files** (`dev_linux_unpack`, `size_million`): the loop computes nearly the whole time, 95 to 130 µs for each small file.
- **More than 1 GiB in one go** (`dev_linux_unpack_all`): from there on writes wait for the upload.

## JuiceFS in the other rows

Not repeated, medians from before the first look, on another box, with ext4 of the same day. RosFS is in the table of all rows. JuiceFS far away is the best of its three profiles for each line.

| | | ext4 | JuiceFS, Redis on the box | JuiceFS, Redis 20 ms away |
|---|---|---|---|---|
| dev_c_build_inc | warm | 222 ms | 3.69 s | 15.0 s tuned |
| dev_watch | warm | 65 ms | 1.13 s | 12.0 s tuned |
| soak | warm | 176,035 ops | 1,631 ops | 103 ops tuned |
| dev_python | cold | 3.22 s | 102 s | > 160 s tuned |
| other_new | cold | 104 ms | 884 ms | 6.98 s tuned |
| other_replace | warm | 63 ms | 919 ms | 764 ms default |
| other_open_edit | warm | 118 ms | 892 ms ✗1/5 | 1.39 s ✗5/5 default |
| other_list_10k | cold | 16 ms | 20 ms | 400 ms default |
| other_list_10k | warm | 4 ms | 18 ms | 2 ms tuned |
| dev_linux_unpack_all | cold | 6.54 s | > 90.1 s | > 90.1 s default |
| dev_rg | cold | 6.02 s | > 90.0 s | > 90.0 s writeback |
| dev_rg | warm | 195 ms | 11.2 s | > 90.0 s writeback |
| size_20gb | cold | 244 ms | 7.13 s | 91.0 s tuned |
| size_100k_dir | cold | 3.27 s | 2,571 files in 60.0 s | 266 files in 60.2 s tuned |
| size_million | cold | 34.0 s | 2,386 files in 60.0 s | 243 files in 60.1 s tuned |

Two machines at the same files, RosFS from the first look (three runs). With the server far away these ran on two boxes:

| | | ext4 | RosFS, server on the box | RosFS, server on Cloudflare | JuiceFS, Redis on the box | JuiceFS, Redis 20 ms away |
|---|---|---|---|---|---|---|
| two_append | warm | 520 ms | 684 ms | 712 ms | 574 ms ✗5/5 | 751 ms ✗5/5 tuned |
| two_save | warm | 556 ms | 651 ms | 831 ms | 3.27 s | 26.6 s default |
| two_mkdir | warm | 532 ms | 894 ms | 708 ms | 3.08 s | 17.5 s tuned |
| two_rename_edit | warm | 784 ms | 1.32 s | 1.38 s | 946 ms | 4.61 s tuned |
