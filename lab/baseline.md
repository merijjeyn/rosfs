# RosFS Lab Baseline: ext4 vs JuiceFS 1.4.2

Measured on Cubicle Debian 12 boxes (Linux 6.12, 4 vCPU, 8 GiB RAM, Strasbourg) with Tigris S3 in Frankfurt (`s3://rosfs-lab.t3.storage.dev/juicefs-test/`, ~13 ms TCP / ~21 ms TTFB). Remote Redis ran on a second Cubicle box over an authenticated WebSocket tunnel (~20 ms steady-state RTT). Every workload ran 5 interleaved repeats rotating candidate order each round; raw records are in [baseline.jsonl](baseline.jsonl) (725 records, rendered with `lab/report lab/baseline.jsonl`).

- **Cold**: `ext4` runs `sync && echo 3 > /proc/sys/vm/drop_caches`; JuiceFS runs `lab/jfs cold-remount` (unmount, delete `--cache-dir`, `drop_caches`, remount).
- **Warm**: mount, kernel VFS caches, and `--cache-dir` stay populated.
- **Two-machine workloads (`two_*`)**: `ext4` and `jfs-local-default` run two writers on one box (local reference); `jfs-remote-*` run concurrently across two Cubicle boxes sharing Redis on a third box.
- **JuiceFS 1.4.2 profiles**: see [README.md](README.md#juicefs-142-candidate-settings).

| Workload | State | Candidate | N | Wall median [min–max] | vs ext4 | CPU | Net reqs | Net bytes | Check |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `agent_day` | cold | `ext4` | 5 | 7.10s [7.05s–8.21s] | 1.0x | 7.77s | 0 | 0 | ok |
| `agent_day` | cold | `jfs-local-default` | 5 | 24.31s [22.75s–32.69s] | 3.4x | 10.06s | 18.8k | 97.3MiB | ok |
| `agent_day` | cold | `jfs-remote-default` | 5 | 210.7s [208.8s–212.0s] | 29.7x | 13.60s | 23.6k | 97.6MiB | ok |
| `agent_day` | cold | `jfs-remote-writeback` | 5 | 196.8s [195.7s–201.6s] | 27.7x | 13.36s | 23.4k | 57.6MiB | ok |
| `agent_day` | cold | `jfs-remote-tuned` | 5 | 153.8s [152.4s–154.9s] | 21.7x | 12.21s | 18.5k | 57.2MiB | ok |
| `dev_git_clone` | cold | `ext4` | 5 | 263.3ms [254.9ms–271.0ms] | 1.0x | 166.4ms | 0 | 0 | ok |
| `dev_git_clone` | cold | `jfs-local-default` | 5 | 31.94s [29.27s–34.02s] | 121.3x | 1.70s | 15.9k | 1.9MiB | ok |
| `dev_git_clone` | cold | `jfs-remote-default` | 5 | 201.2s [200.2s–216.0s] | 764.0x | 4.32s | 18.6k | 2.2MiB | ok |
| `dev_git_clone` | cold | `jfs-remote-writeback` | 5 | 170.7s [169.4s–171.4s] | 648.3x | 4.12s | 18.3k | 2.1MiB | ok |
| `dev_git_clone` | cold | `jfs-remote-tuned` | 5 | 151.6s [150.4s–155.1s] | 575.6x | 3.67s | 16.5k | 2.0MiB | ok |
| `dev_git_ops` | cold | `ext4` | 5 | 79.8ms [73.1ms–203.1ms] | 1.0x | 48.1ms | 0 | 0 | ok |
| `dev_git_ops` | cold | `jfs-local-default` | 5 | 6.23s [5.82s–10.36s] | 78.0x | 1.02s | 15.6k | 1.9MiB | ok |
| `dev_git_ops` | cold | `jfs-remote-default` | 5 | 213.3s [211.6s–223.8s] | 2672.6x | 5.58s | 27.6k | 2.7MiB | ok |
| `dev_git_ops` | cold | `jfs-remote-writeback` | 5 | 216.9s [212.0s–217.4s] | 2718.1x | 5.36s | 27.6k | 2.6MiB | ok |
| `dev_git_ops` | cold | `jfs-remote-tuned` | 5 | 87.8s [87.4s–98.4s] | 1099.9x | 2.37s | 11.3k | 1.5MiB | ok |
| `dev_git_ops` | warm | `ext4` | 5 | 41.5ms [38.0ms–54.5ms] | 1.0x | 38.8ms | 0 | 0 | ok |
| `dev_git_ops` | warm | `jfs-local-default` | 5 | 4.91s [4.56s–5.75s] | 118.3x | 826.2ms | 13.8k | 1.7MiB | ok |
| `dev_git_ops` | warm | `jfs-remote-default` | 5 | 210.2s [208.2s–214.3s] | 5065.0x | 5.35s | 27.5k | 2.6MiB | ok |
| `dev_git_ops` | warm | `jfs-remote-writeback` | 5 | 215.4s [213.6s–216.4s] | 5191.4x | 5.36s | 27.8k | 2.6MiB | ok |
| `dev_git_ops` | warm | `jfs-remote-tuned` | 5 | 71.0s [70.7s–71.9s] | 1711.3x | 1.87s | 9,278 | 1.2MiB | ok |
| `dev_pnpm` | cold | `ext4` | 5 | 1.01s [975.0ms–1.15s] | 1.0x | 1.12s | 0 | 0 | ok |
| `dev_pnpm` | cold | `jfs-local-default` | 5 | 11.61s [11.22s–16.45s] | 11.5x | 2.52s | 12.2k | 43.4MiB | ok |
| `dev_pnpm` | cold | `jfs-remote-default` | 5 | 118.6s [116.7s–119.8s] | 117.0x | 4.32s | 16.1k | 43.7MiB | ok |
| `dev_pnpm` | cold | `jfs-remote-writeback` | 5 | 108.5s [108.4s–110.9s] | 107.0x | 4.31s | 16.1k | 35.7MiB | ok |
| `dev_pnpm` | cold | `jfs-remote-tuned` | 5 | 90.0s [89.3s–91.9s] | 88.8x | 3.92s | 12.6k | 35.4MiB | ok |
| `dev_python` | cold | `ext4` | 5 | 3.22s [3.13s–3.32s] | 1.0x | 3.10s | 0 | 0 | ok |
| `dev_python` | cold | `jfs-local-default` | 5 | 101.7s [95.6s–118.4s] | 31.6x | 10.34s | 83.6k | 34.5MiB | ok |
| `dev_python` | cold | `jfs-remote-default` | 5 | 160.1s [160.0s–160.1s] | 49.8x | 3.47s | 16.4k | 6.4MiB | TIMEOUT>160s (/usr/bin/python3) |
| `dev_python` | cold | `jfs-remote-writeback` | 5 | 160.1s [160.1s–160.1s] | 49.8x | 3.64s | 17.9k | 6.8MiB | TIMEOUT>160s (/usr/bin/python3) |
| `dev_python` | cold | `jfs-remote-tuned` | 5 | 160.1s [160.0s–160.1s] | 49.8x | 3.51s | 17.3k | 8.0MiB | TIMEOUT>160s (/usr/bin/python3) |
| `dev_linux_unpack_50k` | cold | `ext4` | 5 | 3.71s [3.61s–3.78s] | 1.0x | 2.44s | 0 | 0 | ok |
| `dev_linux_unpack_50k` | cold | `jfs-local-default` | 5 | 90.1s [90.1s–90.2s] | 24.3x | 6.12s | 60.9k | 14.9MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_50k` | cold | `jfs-remote-default` | 5 | 90.2s [90.1s–90.4s] | 24.3x | 1.81s | 8,502 | 1.5MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_50k` | cold | `jfs-remote-writeback` | 5 | 90.1s [90.1s–90.2s] | 24.3x | 1.95s | 9,364 | 1.5MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_50k` | cold | `jfs-remote-tuned` | 5 | 90.2s [90.1s–90.2s] | 24.3x | 2.02s | 9,060 | 1.5MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_all` | cold | `ext4` | 5 | 6.54s [6.54s–6.70s] | 1.0x | 3.93s | 0 | 0 | ok |
| `dev_linux_unpack_all` | cold | `jfs-local-default` | 5 | 90.1s [90.0s–90.1s] | 13.8x | 5.23s | 57.5k | 14.5MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_all` | cold | `jfs-remote-default` | 5 | 90.1s [90.1s–90.3s] | 13.8x | 1.78s | 8,358 | 1.4MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_all` | cold | `jfs-remote-writeback` | 5 | 90.1s [90.1s–90.2s] | 13.8x | 2.05s | 9,342 | 1.5MiB | TIMEOUT>90s (tar) |
| `dev_linux_unpack_all` | cold | `jfs-remote-tuned` | 5 | 90.1s [90.1s–90.2s] | 13.8x | 1.89s | 9,075 | 1.5MiB | TIMEOUT>90s (tar) |
| `dev_rg` | cold | `ext4` | 5 | 6.02s [5.78s–6.03s] | 1.0x | 2.50s | 0 | 0 | ok |
| `dev_rg` | cold | `jfs-local-default` | 5 | 90.0s [90.0s–90.0s] | 15.0x | 9.94s | 39.7k | 115.0MiB | TIMEOUT>90s (rg) |
| `dev_rg` | cold | `jfs-remote-default` | 5 | 90.0s [90.0s–90.0s] | 15.0x | 832.2ms | 1,691 | 211.8KiB | TIMEOUT>90s (rg) |
| `dev_rg` | cold | `jfs-remote-writeback` | 5 | 90.0s [90.0s–90.0s] | 15.0x | 872.4ms | 1,711 | 205.0KiB | TIMEOUT>90s (rg) |
| `dev_rg` | cold | `jfs-remote-tuned` | 5 | 90.0s [90.0s–90.0s] | 15.0x | 930.0ms | 1,178 | 171.4KiB | TIMEOUT>90s (rg) |
| `dev_rg` | warm | `ext4` | 5 | 194.9ms [165.8ms–229.3ms] | 1.0x | 745.8ms | 0 | 0 | ok |
| `dev_rg` | warm | `jfs-local-default` | 5 | 11.21s [9.99s–11.31s] | 57.5x | 24.73s | 237.2k | 25.6MiB | ok |
| `dev_rg` | warm | `jfs-remote-default` | 5 | 90.0s [90.0s–90.0s] | 461.8x | 788.5ms | 1,634 | 188.8KiB | TIMEOUT>90s (rg) |
| `dev_rg` | warm | `jfs-remote-writeback` | 5 | 90.0s [90.0s–90.0s] | 461.8x | 849.5ms | 1,643 | 189.6KiB | TIMEOUT>90s (rg) |
| `dev_rg` | warm | `jfs-remote-tuned` | 5 | 90.0s [90.0s–90.0s] | 461.8x | 955.0ms | 1,190 | 95.4KiB | TIMEOUT>90s (rg) |
| `dev_rm_rf` | cold | `ext4` | 5 | 1.45s [1.44s–2.11s] | 1.0x | 1.43s | 0 | 0 | ok |
| `dev_rm_rf` | cold | `jfs-local-default` | 5 | 29.11s [28.11s–30.24s] | 20.1x | 26.28s | 1.33M | 81.8MiB | ok |
| `dev_rm_rf` | cold | `jfs-remote-default` | 5 | 90.1s [90.1s–90.1s] | 62.1x | 1.87s | 15.3k | 1.1MiB | TIMEOUT>90s (rm) |
| `dev_rm_rf` | cold | `jfs-remote-writeback` | 5 | 90.1s [90.1s–90.2s] | 62.1x | 1.87s | 15.3k | 1.1MiB | TIMEOUT>90s (rm) |
| `dev_rm_rf` | cold | `jfs-remote-tuned` | 5 | 90.2s [90.1s–90.2s] | 62.1x | 1.79s | 15.1k | 1000.9KiB | TIMEOUT>90s (rm) |
| `dev_c_build_clean` | cold | `ext4` | 5 | 1.77s [1.76s–1.80s] | 1.0x | 6.59s | 0 | 0 | ok |
| `dev_c_build_clean` | cold | `jfs-local-default` | 5 | 7.85s [6.87s–9.68s] | 4.4x | 7.77s | 8,088 | 2.7MiB | ok |
| `dev_c_build_clean` | cold | `jfs-remote-default` | 5 | 39.84s [39.38s–40.20s] | 22.5x | 8.65s | 9,435 | 2.9MiB | ok |
| `dev_c_build_clean` | cold | `jfs-remote-writeback` | 5 | 34.80s [34.09s–35.98s] | 19.6x | 8.52s | 9,319 | 2.7MiB | ok |
| `dev_c_build_clean` | cold | `jfs-remote-tuned` | 5 | 27.00s [26.62s–27.23s] | 15.2x | 8.31s | 7,951 | 2.4MiB | ok |
| `dev_c_build_inc` | warm | `ext4` | 5 | 222.3ms [219.3ms–224.8ms] | 1.0x | 223.2ms | 0 | 0 | ok |
| `dev_c_build_inc` | warm | `jfs-local-default` | 5 | 3.69s [3.61s–4.48s] | 16.6x | 625.0ms | 2,572 | 2.0MiB | ok |
| `dev_c_build_inc` | warm | `jfs-remote-default` | 5 | 22.47s [22.32s–27.38s] | 101.1x | 984.0ms | 3,153 | 2.2MiB | ok |
| `dev_c_build_inc` | warm | `jfs-remote-writeback` | 5 | 18.68s [18.62s–23.80s] | 84.1x | 952.7ms | 3,058 | 2.1MiB | ok |
| `dev_c_build_inc` | warm | `jfs-remote-tuned` | 5 | 14.97s [14.90s–20.12s] | 67.3x | 818.5ms | 2,680 | 2.2MiB | ok |
| `dev_watch` | warm | `ext4` | 5 | 64.9ms [17.5ms–71.4ms] | 1.0x | 14.3ms | 0 | 0 | ok |
| `dev_watch` | warm | `jfs-local-default` | 5 | 1.13s [1.07s–2.35s] | 17.5x | 257.3ms | 1,942 | 124.1KiB | ok |
| `dev_watch` | warm | `jfs-remote-default` | 5 | 17.42s [16.83s–17.67s] | 268.3x | 597.5ms | 2,479 | 159.6KiB | ok |
| `dev_watch` | warm | `jfs-remote-writeback` | 5 | 16.30s [16.18s–16.46s] | 251.1x | 560.1ms | 2,513 | 165.0KiB | ok |
| `dev_watch` | warm | `jfs-remote-tuned` | 5 | 11.98s [11.85s–12.09s] | 184.7x | 458.3ms | 1,950 | 124.3KiB | ok |
| `other_new` | cold | `ext4` | 5 | 103.5ms [101.4ms–109.5ms] | 1.0x | 68.4ms | 0 | 0 | ok |
| `other_new` | cold | `jfs-local-default` | 5 | 884.4ms [813.5ms–1.42s] | 8.5x | 117.9ms | 580 | 37.7KiB | ok |
| `other_new` | cold | `jfs-remote-default` | 5 | 7.42s [7.37s–7.46s] | 71.7x | 184.6ms | 683 | 46.3KiB | ok |
| `other_new` | cold | `jfs-remote-writeback` | 5 | 7.55s [7.39s–8.08s] | 73.0x | 192.7ms | 683 | 46.2KiB | ok |
| `other_new` | cold | `jfs-remote-tuned` | 5 | 6.98s [6.86s–7.01s] | 67.4x | 173.7ms | 643 | 42.4KiB | ok |
| `other_replace` | warm | `ext4` | 5 | 62.7ms [60.0ms–65.9ms] | 1.0x | 61.5ms | 0 | 0 | ok |
| `other_replace` | warm | `jfs-local-default` | 5 | 919.2ms [860.2ms–921.7ms] | 14.7x | 102.4ms | 118 | 13.2KiB | ok |
| `other_replace` | warm | `jfs-remote-default` | 5 | 764.0ms [718.7ms–895.4ms] | 12.2x | 93.5ms | 79 | 12.3KiB | ok |
| `other_replace` | warm | `jfs-remote-writeback` | 5 | 805.1ms [781.3ms–825.2ms] | 12.8x | 71.1ms | 85 | 12.4KiB | ok |
| `other_replace` | warm | `jfs-remote-tuned` | 5 | 30.57s [30.56s–30.59s] | 487.6x | 1.08s | 253 | 24.6KiB | FAIL(0/5) |
| `other_open_edit` | warm | `ext4` | 5 | 117.6ms [113.8ms–119.3ms] | 1.0x | 116.4ms | 0 | 0 | ok |
| `other_open_edit` | warm | `jfs-local-default` | 5 | 891.5ms [826.4ms–1.09s] | 7.6x | 160.6ms | 142 | 16.2KiB | FAIL(4/5) |
| `other_open_edit` | warm | `jfs-remote-default` | 5 | 1.39s [1.34s–1.50s] | 11.8x | 142.5ms | 119 | 15.7KiB | FAIL(0/5) |
| `other_open_edit` | warm | `jfs-remote-writeback` | 5 | 1.43s [1.38s–1.46s] | 12.1x | 140.3ms | 117 | 15.5KiB | FAIL(0/5) |
| `other_open_edit` | warm | `jfs-remote-tuned` | 5 | 31.04s [31.01s–31.19s] | 264.0x | 1.60s | 252 | 23.1KiB | FAIL(0/5) |
| `other_1gb` | cold | `ext4` | 5 | 2.46s [2.46s–2.46s] | 1.0x | 1.35s | 0 | 0 | ok |
| `other_1gb` | cold | `jfs-local-default` | 5 | 7.50s [5.66s–12.99s] | 3.0x | 4.86s | 312 | 1.0GiB | ok |
| `other_1gb` | cold | `jfs-remote-default` | 5 | 18.27s [5.82s–38.10s] | 7.4x | 4.94s | 441 | 1.0GiB | ok |
| `other_1gb` | cold | `jfs-remote-writeback` | 5 | 12.87s [5.73s–51.83s] | 5.2x | 4.80s | 406 | 1.0GiB | ok |
| `other_1gb` | cold | `jfs-remote-tuned` | 5 | 13.12s [6.43s–45.44s] | 5.3x | 4.92s | 395 | 1.0GiB | ok |
| `other_1gb` | warm | `ext4` | 5 | 1.12s [1.10s–1.14s] | 1.0x | 1.12s | 0 | 0 | ok |
| `other_1gb` | warm | `jfs-local-default` | 5 | 1.12s [1.11s–1.29s] | 1.0x | 1.13s | 10 | 2.0KiB | ok |
| `other_1gb` | warm | `jfs-remote-default` | 5 | 1.24s [1.22s–1.27s] | 1.1x | 1.16s | 13 | 2.2KiB | ok |
| `other_1gb` | warm | `jfs-remote-writeback` | 5 | 1.24s [1.20s–1.55s] | 1.1x | 1.14s | 12 | 2.1KiB | ok |
| `other_1gb` | warm | `jfs-remote-tuned` | 5 | 1.12s [1.11s–2.48s] | 1.0x | 1.14s | 3 | 1.4KiB | ok |
| `other_list_10k` | cold | `ext4` | 5 | 15.5ms [15.0ms–16.8ms] | 1.0x | 5.4ms | 0 | 0 | ok |
| `other_list_10k` | cold | `jfs-local-default` | 5 | 20.0ms [19.0ms–22.0ms] | 1.3x | 23.2ms | 12 | 1.1MiB | ok |
| `other_list_10k` | cold | `jfs-remote-default` | 5 | 400.3ms [377.5ms–785.4ms] | 25.8x | 23.4ms | 13 | 1.1MiB | ok |
| `other_list_10k` | cold | `jfs-remote-writeback` | 5 | 406.1ms [376.6ms–426.4ms] | 26.2x | 23.3ms | 12 | 1.1MiB | ok |
| `other_list_10k` | cold | `jfs-remote-tuned` | 5 | 409.6ms [378.7ms–821.9ms] | 26.4x | 24.6ms | 12 | 1.1MiB | ok |
| `other_list_10k` | warm | `ext4` | 5 | 4.3ms [4.3ms–4.5ms] | 1.0x | 4.3ms | 0 | 0 | ok |
| `other_list_10k` | warm | `jfs-local-default` | 5 | 18.1ms [17.2ms–21.1ms] | 4.2x | 23.4ms | 9 | 1.1MiB | ok |
| `other_list_10k` | warm | `jfs-remote-default` | 5 | 263.2ms [252.9ms–375.9ms] | 61.2x | 23.4ms | 11 | 1.1MiB | ok |
| `other_list_10k` | warm | `jfs-remote-writeback` | 5 | 253.9ms [230.6ms–272.4ms] | 59.0x | 23.3ms | 9 | 1.1MiB | ok |
| `other_list_10k` | warm | `jfs-remote-tuned` | 5 | 2.5ms [2.4ms–22.8ms] | 0.6x | 12.3ms | 2 | 1.4KiB | ok |
| `two_append` | warm | `ext4` | 5 | 509.8ms [509.2ms–510.2ms] | 1.0x | 61.8ms | 0 | 0 | ok |
| `two_append` | warm | `jfs-local-default` | 5 | 574.0ms [566.1ms–620.1ms] | 1.1x | 80.8ms | 33 | 14.0KiB | FAIL(0/5) |
| `two_append` | warm | `jfs-remote-default` | 5 | 759.7ms [738.5ms–826.9ms] | 1.5x | 88.9ms | 47 | 15.5KiB | FAIL(0/5) |
| `two_append` | warm | `jfs-remote-writeback` | 5 | 770.7ms [690.9ms–771.6ms] | 1.5x | 86.6ms | 50 | 15.8KiB | FAIL(0/5) |
| `two_append` | warm | `jfs-remote-tuned` | 5 | 751.4ms [668.3ms–754.4ms] | 1.5x | 86.7ms | 35 | 14.1KiB | FAIL(0/5) |
| `two_save` | warm | `ext4` | 5 | 520.1ms [518.8ms–520.4ms] | 1.0x | 77.3ms | 0 | 0 | ok |
| `two_save` | warm | `jfs-local-default` | 5 | 3.27s [2.62s–3.97s] | 6.3x | 246.9ms | 4,425 | 903.6KiB | ok |
| `two_save` | warm | `jfs-remote-default` | 5 | 26.59s [25.51s–27.01s] | 51.1x | 542.3ms | 5,604 | 1.0MiB | ok |
| `two_save` | warm | `jfs-remote-writeback` | 5 | 27.69s [27.02s–28.41s] | 53.2x | 581.5ms | 5,991 | 1.1MiB | ok |
| `two_save` | warm | `jfs-remote-tuned` | 5 | 27.22s [26.74s–27.86s] | 52.3x | 561.0ms | 5,878 | 1.1MiB | FAIL(0/5) |
| `two_mkdir` | warm | `ext4` | 5 | 513.2ms [511.8ms–514.5ms] | 1.0x | 76.8ms | 0 | 0 | ok |
| `two_mkdir` | warm | `jfs-local-default` | 5 | 3.08s [1.73s–4.79s] | 6.0x | 238.5ms | 3,396 | 203.2KiB | ok |
| `two_mkdir` | warm | `jfs-remote-default` | 5 | 20.33s [19.76s–21.65s] | 39.6x | 521.4ms | 4,272 | 279.5KiB | ok |
| `two_mkdir` | warm | `jfs-remote-writeback` | 5 | 18.70s [18.38s–19.16s] | 36.4x | 559.9ms | 4,216 | 275.2KiB | ok |
| `two_mkdir` | warm | `jfs-remote-tuned` | 5 | 17.53s [17.48s–17.88s] | 34.2x | 457.2ms | 4,013 | 264.2KiB | ok |
| `two_rename_edit` | warm | `ext4` | 5 | 752.9ms [752.8ms–753.0ms] | 1.0x | 63.9ms | 0 | 0 | ok |
| `two_rename_edit` | warm | `jfs-local-default` | 5 | 946.0ms [930.5ms–1.23s] | 1.3x | 92.3ms | 469 | 33.9KiB | ok |
| `two_rename_edit` | warm | `jfs-remote-default` | 5 | 5.19s [5.16s–5.21s] | 6.9x | 145.4ms | 713 | 53.2KiB | ok |
| `two_rename_edit` | warm | `jfs-remote-writeback` | 5 | 5.19s [5.16s–5.22s] | 6.9x | 133.3ms | 690 | 49.8KiB | ok |
| `two_rename_edit` | warm | `jfs-remote-tuned` | 5 | 4.61s [4.55s–4.62s] | 6.1x | 124.3ms | 589 | 44.1KiB | ok |
| `size_million` | cold | `ext4` | 5 | 33.99s [33.04s–34.93s] | 1.0x | 33.76s | 0 | 0 | ok |
| `size_million` | cold | `jfs-local-default` | 5 | 60.0s [60.0s–60.0s] | 1.8x | 5.83s | 51.4k | 2.9MiB | cap (2,386/1.00M) |
| `size_million` | cold | `jfs-remote-default` | 5 | 60.1s [60.1s–60.3s] | 1.8x | 1.32s | 5,863 | 363.3KiB | cap (230/1.00M) |
| `size_million` | cold | `jfs-remote-writeback` | 5 | 60.2s [60.1s–60.2s] | 1.8x | 1.36s | 5,934 | 371.3KiB | cap (233/1.00M) |
| `size_million` | cold | `jfs-remote-tuned` | 5 | 60.1s [60.1s–60.2s] | 1.8x | 1.40s | 5,866 | 363.0KiB | cap (243/1.00M) |
| `size_100k_dir` | cold | `ext4` | 5 | 3.27s [3.25s–3.29s] | 1.0x | 3.25s | 0 | 0 | ok |
| `size_100k_dir` | cold | `jfs-local-default` | 5 | 60.0s [60.0s–60.0s] | 18.4x | 5.59s | 55.2k | 3.4MiB | cap (2,571/100.0k) |
| `size_100k_dir` | cold | `jfs-remote-default` | 5 | 60.3s [60.2s–60.3s] | 18.5x | 1.30s | 5,882 | 393.8KiB | cap (231/100.0k) |
| `size_100k_dir` | cold | `jfs-remote-writeback` | 5 | 60.2s [60.2s–60.3s] | 18.4x | 1.52s | 6,481 | 432.9KiB | cap (258/100.0k) |
| `size_100k_dir` | cold | `jfs-remote-tuned` | 5 | 60.2s [60.1s–60.2s] | 18.4x | 1.51s | 6,361 | 425.6KiB | cap (266/100.0k) |
| `size_20gb` | cold | `ext4` | 5 | 244.5ms [195.0ms–350.9ms] | 1.0x | 157.4ms | 0 | 0 | ok |
| `size_20gb` | cold | `jfs-local-default` | 5 | 7.13s [7.00s–33.37s] | 29.2x | 4.06s | 8,840 | 64.3MiB | ok |
| `size_20gb` | cold | `jfs-remote-default` | 5 | 91.6s [90.5s–92.1s] | 374.7x | 5.18s | 11.6k | 266.5MiB | ok |
| `size_20gb` | cold | `jfs-remote-writeback` | 5 | 91.2s [90.8s–92.3s] | 373.1x | 5.31s | 13.2k | 258.6MiB | ok |
| `size_20gb` | cold | `jfs-remote-tuned` | 5 | 91.0s [90.7s–91.4s] | 372.2x | 4.82s | 13.2k | 258.6MiB | ok |
| `soak` | warm | `ext4` | 5 | 20.00s [20.00s–20.00s] | 1.0x | 16.56s | 0 | 0 | ok (176.0k ops) |
| `soak` | warm | `jfs-local-default` | 5 | 20.04s [20.00s–20.04s] | 1.0x | 2.25s | 31.5k | 5.8MiB | ok (1,631 ops) |
| `soak` | warm | `jfs-remote-default` | 5 | 20.27s [20.07s–20.32s] | 1.0x | 471.9ms | 2,160 | 287.2KiB | ok (85 ops) |
| `soak` | warm | `jfs-remote-writeback` | 5 | 20.15s [20.02s–20.32s] | 1.0x | 481.9ms | 2,257 | 300.2KiB | ok (89 ops) |
| `soak` | warm | `jfs-remote-tuned` | 5 | 20.22s [20.07s–20.37s] | 1.0x | 477.2ms | 2,293 | 405.0KiB | ok (103 ops) |
