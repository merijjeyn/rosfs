# RosFS beside JuiceFS and ext4

A first look, with three repeats, at the code of 7d7eba4 (protocol 2). The run that counts comes with version 0.1 and has five. Raw records: [rosfs.jsonl](rosfs.jsonl) and [rosfs_turns.jsonl](rosfs_turns.jsonl); those of JuiceFS in the first table: [baseline.jsonl](baseline.jsonl). What each workload does, and how to run it: [README.md](README.md).

## What isn't equal

- **Another day, another box.** JuiceFS was measured before RosFS, on a box of the same kind. ext4 ran both times, in the first and the last column of numbers: on the day of RosFS it took 0.7 to 1.2 times as long.
- **When data leaves the machine.** JuiceFS with its defaults uploads a file before `close` returns. RosFS writes to its journal on the disk and sends about a second later, so a machine that is lost for good takes its last seconds along. JuiceFS does the like only with `--writeback`, and even then each file and folder is a round trip to Redis. The second table has that profile, in turns with RosFS on one box.
- **JuiceFS far away** is the best of three profiles for each line, RosFS has only one.
- **Distance.** Redis was about 20 ms away, a ping to the RosFS server on Cloudflare takes 17 ms. The bucket is the same for all.
- **"> 90 s" isn't a result.** The run was stopped then. How long it would have taken isn't known.
- **✗** says how often the contents were wrong at the end. For RosFS and ext4 they never were.

Medians. `two_…` ran on two boxes where the server is far away.

| | | ext4 | JuiceFS, Redis on the box | **RosFS, server on the box** | JuiceFS, Redis 20 ms away, best profile | **RosFS, server on Cloudflare** | RosFS: until it is in the cloud | ext4 on the day of JuiceFS |
|---|---|---|---|---|---|---|---|---|
| agent_day | cold | 8.01 s | 24.3 s | 9.57 s | 154 s tuned | 8.54 s | +274 ms / +280 ms | 7.10 s |
| dev_git_clone | cold | 272 ms | 31.9 s | 399 ms | 152 s tuned | 477 ms | +250 ms / +270 ms | 263 ms |
| dev_git_ops | cold | 97 ms | 6.23 s | 360 ms | 87.8 s tuned | 569 ms | +217 ms / +298 ms | 80 ms |
| dev_git_ops | warm | 42 ms | 4.91 s | 82 ms | 71.0 s tuned | 87 ms | +195 ms / +235 ms | 42 ms |
| dev_pnpm | cold | 1.04 s | 11.6 s | 2.61 s | 90.0 s tuned | 2.67 s | +255 ms / +466 ms | 1.01 s |
| dev_c_build_clean | cold | 1.86 s | 7.85 s | 1.90 s | 27.0 s tuned | 1.93 s | +182 ms / +171 ms | 1.77 s |
| dev_c_build_inc | warm | 231 ms | 3.69 s | 238 ms | 15.0 s tuned | 235 ms | +147 ms / +186 ms | 222 ms |
| dev_watch | warm | 71 ms | 1.13 s | 76 ms | 12.0 s tuned | 77 ms | +128 ms / +170 ms | 65 ms |
| soak | warm | 158,851 ops | 1,631 ops | 80,074 ops | 103 ops tuned | 79,821 ops | +453 ms / +761 ms | 176,035 ops |
| dev_python | cold | 3.29 s | 102 s | 6.99 s | > 160 s tuned | 8.36 s | +267 ms / +281 ms | 3.22 s |
| other_new | cold | 116 ms | 884 ms | 403 ms | 6.98 s tuned | 432 ms | +105 ms / +104 ms | 104 ms |
| other_replace | warm | 63 ms | 919 ms | 337 ms | 764 ms default | 444 ms | +97 ms / +93 ms | 63 ms |
| other_open_edit | warm | 124 ms | 892 ms ✗1/5 | 472 ms | 1.39 s ✗5/5 default | 643 ms | +93 ms / +95 ms | 118 ms |
| other_list_10k | cold | 15 ms | 20 ms | 42 ms | 400 ms default | 242 ms | +155 ms / +166 ms | 16 ms |
| other_list_10k | warm | 4 ms | 18 ms | 10 ms | 2 ms tuned | 9 ms | +103 ms / +105 ms | 4 ms |
| other_1gb | cold | 2.46 s | 7.50 s | 11.9 s | 12.9 s writeback | 37.2 s | +106 ms / +98 ms | 2.46 s |
| other_1gb | warm | 1.32 s | 1.12 s | 1.24 s | 1.12 s tuned | 1.32 s | +102 ms / +105 ms | 1.12 s |
| dev_linux_unpack_50k | cold | 4.00 s | > 90.1 s | 20.4 s | > 90.1 s writeback | 21.6 s | +18.8 s / +19.3 s | 3.71 s |
| dev_linux_unpack_all | cold | 6.77 s | > 90.1 s | 33.6 s | > 90.1 s default | 34.2 s | +22.0 s / +32.0 s | 6.54 s |
| dev_rg | cold | 6.03 s | > 90.0 s | 63.8 s (1 of 3 > 90 s) | > 90.0 s writeback | 42.5 s | +98 ms / +97 ms | 6.02 s |
| dev_rg | warm | 160 ms | 11.2 s | 348 ms | > 90.0 s writeback | 314 ms | +98 ms / +92 ms | 195 ms |
| dev_rm_rf | cold | 1.60 s | 29.1 s | 3.53 s | > 90.1 s default | 8.79 s | +161 ms / +275 ms | 1.45 s |
| size_20gb | cold | 166 ms | 7.13 s | 2.83 s | 91.0 s tuned | 3.17 s | +100 ms / +100 ms | 244 ms |
| size_100k_dir | cold | 3.32 s | 2,571 files in 60.0 s | 12.3 s | 266 files in 60.2 s tuned | 13.0 s | +255 ms / +357 ms | 3.27 s |
| size_million | cold | 33.8 s | 2,386 files in 60.0 s | 544,649 files in 60.0 s | 243 files in 60.1 s tuned | 560,701 files in 60.0 s | +270 ms / +412 ms | 34.0 s |
| two_append | warm | 520 ms | 574 ms ✗5/5 | 684 ms | 751 ms ✗5/5 tuned | 712 ms | +2.07 s / +2.34 s | 510 ms |
| two_save | warm | 556 ms | 3.27 s | 651 ms | 26.6 s default | 831 ms | +2.11 s / +2.11 s | 520 ms |
| two_mkdir | warm | 532 ms | 3.08 s | 894 ms | 17.5 s tuned | 708 ms | +1.94 s / +2.55 s | 513 ms |
| two_rename_edit | warm | 784 ms | 946 ms | 1.32 s | 4.61 s tuned | 1.38 s | +2.12 s / +2.40 s | 753 ms |

## In turns on one box

Three rounds each, medians, and from the fastest to the slowest. The server or Redis is on the box, the bucket isn't.

| | | ext4 | JuiceFS, `--writeback` | RosFS |
|---|---|---|---|---|
| agent_day | cold | **8.96 s** (7.96 s to 10.1 s) | **12.1 s** (11.3 s to 13.5 s) | **9.24 s** (8.84 s to 10.1 s) |
| dev_git_ops | cold | **184 ms** (174 ms to 259 ms) | **1.53 s** (1.37 s to 16.8 s) | **902 ms** (285 ms to 1.01 s) |
| dev_git_ops | warm | **47 ms** (44 ms to 47 ms) | **734 ms** (636 ms to 790 ms) | **97 ms** (96 ms to 109 ms) |
| dev_pnpm | cold | **1.20 s** (1.16 s to 1.85 s) | **2.83 s** (2.48 s to 3.26 s) | **2.99 s** (2.97 s to 3.13 s) |
| dev_linux_unpack_50k | cold | **4.46 s** (4.17 s to 4.47 s) | > 90 s | **24.6 s** (23.5 s to 26.4 s) |
| dev_rm_rf | cold | **2.14 s** (1.75 s to 3.02 s) | **51.0 s** (40.0 s to 56.4 s) | **4.75 s** (3.70 s to 5.41 s) |

An earlier hour, with JuiceFS's defaults:

| | | ext4 | JuiceFS, defaults | RosFS |
|---|---|---|---|---|
| agent_day | cold | **7.39 s** (7.13 s to 7.43 s) | **26.8 s** (22.7 s to 44.4 s) | **7.96 s** (7.94 s to 8.16 s) |
| other_1gb | cold | **2.46 s** (2.46 s to 2.46 s) | **17.6 s** (10.2 s to 71.2 s) | **12.8 s** (10.8 s to 15.6 s) |

With `--writeback` JuiceFS is about as fast as RosFS in `pnpm install`, and takes a third longer for a day of an agent. Where many small files are made or removed it stays far behind.

## Where RosFS's time goes

- **Reading what isn't here** (`dev_rg` cold, `other_1gb` cold). `rg` over 50,000 files needs 159 loads with 1.2 GB, but only about 1.5 of them run at once. One load runs at 2 to 116 MB/s, even on the same connection; sixteen at once reach 130 to 191 MB/s together.
- **`fsync`** (`dev_pnpm`, `dev_python`) takes everything unsent along, up to 8 MiB, and waits for an upload that is under way. One `fsync` of 9 KB in `pnpm install` took 1.3 to 1.9 s. This is better in protocol 3: there `pnpm install` takes 0.7 s instead of 2.4.
- **Making files** (`dev_linux_unpack`, `size_million`): the loop computes the whole time, about 120 µs for each file. `size_million` stops after 60 s, and RosFS had made about 550,000 files by then.
