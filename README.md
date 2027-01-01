# RosFS

One folder on many Linux machines. Programs use it like any other: `git`, `npm install` and compilers work in it at close to the speed of the machine's own disk. What they write is in the cloud, and on the other machines, a moment later.

It is for people whose work, or whose coding agents, run on machines that come and go: the folder stays.

- **Each machine** runs `rosfs mount`. What was used stays in a cache on its disk, the rest is loaded when somebody reads it.
- **One small server** puts all changes in order and keeps names and history in SQLite. It runs on Cloudflare or on a machine of yours.
- **File contents** are in an S3-compatible bucket, or in a folder of the server.

This is version 0.1: tested a lot, used by few.

## What it promises

- **Work isn't lost.** What a program wrote survives a crash of RosFS at once, a power cut after about a second, and the loss of the whole machine after a few seconds online. `fsync` returns only when the cloud has the file, with one [very rare exception](#what-it-doesnt-do).
- **Two machines save the same file:** the save that arrives last wins as a whole, unless that machine was more than 10 seconds behind. The other one is in the history. No "conflicted copy" appears, and the two aren't mixed, with one [rare exception](#what-it-doesnt-do).
- **30 days of history**, less only if it would fill the server. Any file or folder comes back as it was. Of several saves that go to the cloud together, only the last is kept.
- **The status is true.** `rosfs status` says what isn't in the cloud yet, and "unknown" when it can't know.

All promises, exactly: [RULES.md](RULES.md).

## Try it on one machine

You need Linux 6.9 or later, root, OpenSSL 3 and SQLite (`apt install libsqlite3-0`). Take the archive of a [release](https://github.com/merijjeyn/rosfs/releases), or [build it](#build-it). Then, as root:

```sh
tar xf rosfs-0.1.1-linux-x86_64.tar.gz && install rosfs-0.1.1/rosfs /usr/local/bin/
mkdir /tmp/try && cd /tmp/try && mkdir a b state-a state-b && echo secret > token && echo "secret me demo write" > tokens
rosfs serve --data data --tokens tokens & sleep 1
rosfs mount ws://127.0.0.1:8080/demo a --state state-a --token token & sleep 2; echo hello > a/hello.txt
rosfs mount ws://127.0.0.1:8080/demo b --state state-b --token token & sleep 2; cat b/hello.txt
```

`a` and `b` are now one folder, as if on two machines. `rosfs status a` says how it is. To end it: `rosfs unmount a; rosfs unmount b; kill %1`.

## Use it

- **The server on Cloudflare**, one Durable Object for each filesystem: [worker/README.md](worker/README.md). **On your own machine:** [docs/SELFHOST.md](docs/SELFHOST.md).
- **The machines:** [docs/USE.md](docs/USE.md) has all commands, systemd units, and what to do when something is refused.

## What it doesn't do

- **It doesn't work offline.** Without a connection programs wait, and after 30 seconds they get errors until it is back. What was written before is kept and sent then.
- **Locks work on one machine, not between machines.** Let one machine at a time write to a database or a git repository.
- **Two machines write to the same file, one of them through memory (`mmap`):** there `msync` may fail with "Input/output error". Then that change wasn't kept. Before Linux 6.16 it can also happen, very rarely, that 4 KiB of the old version end up in the new one: if a program there calls `fsync` on the file or sets its size at that moment. What the other machine saved is in the history.
- **Very rarely, a deleted file comes back** with older contents: one machine had moved it while another saved over it, and then both deleted it. The newer ones are in the history.
- **Very rarely, a file that was just saved is missing.** One machine writes to a file, others move, replace or delete files of the same names at that moment, and nobody is told. What was written is in `rosfs history`, perhaps under the name that the file had before somebody moved it, and [`rosfs restore`](docs/USE.md#bringing-something-back) brings it back.
- **Very rarely, a program is told that its file is saved, and it is nowhere.** It has a file open, and another machine deletes, moves or replaces that file. If RosFS then crashes on the program's machine, or other programs there change the same names at that moment, and the program goes on writing into its file, even `fsync` may succeed. We have seen that only in simulations, in 12 of 2,360,000 runs, three of them without a crash. It is the first thing that we'll mend next. Until then start programs anew that keep files open when RosFS has crashed.
- **Two machines make the same new file and keep it open,** a log for example: only one of them gets the name. What the other one goes on writing is in `rosfs history` under that name, until its program opens the file anew. Better give each machine a log of its own.
- **Two machines build in the same folder, and their clocks differ:** `make` can skip a file that was just changed. [Keep the clocks right.](docs/USE.md#mount-a-folder)
- **Others see a change within a second or two, not at once.** To be sure: `rosfs sync` here, `rosfs wait` there.
- **Whoever writes more than 1 GiB in one go** writes at the speed of the upload from there on.
- **`fsync` waits for the cloud.** Programs that call it often, databases above all, are slower than on a disk.
- **What isn't on the machine yet has to be loaded.** The first search through a large tree is slow.
- **Bringing back more than 20,000 files** takes several steps, folder by folder.
- **After a crash of RosFS** the folder is back within seconds, but files that were open and already deleted are gone.
- **After the server was put back from a backup,** everything that the cloud got since the backup is undone, moves and removals too, and it isn't in `rosfs history` either. If `lost` in `rosfs status` isn't 0, some of it came from this machine, and the next `rosfs sync` fails once to say so. What wasn't sent yet still arrives. Rarely, and even if `lost` is 0, that goes wrong: a file is empty, has older contents or is missing, even one that was saved long ago. Then look into `rosfs history`.
- **Also after that,** a file can have contents that are nowhere any more: if a machine had moved a file that it never read, or changed a part of one over 4 MiB that it hadn't loaded, and that wasn't sent yet. Such files can't be sent or changed, and `rosfs status` names them. Everything else goes on. Copy what you need of them out of the folder, then `rosfs discard`: it throws away only what wasn't sent of these files.
- No extended attributes, ACLs, device files, access times or hole punching. No macOS, no Windows. Mounting needs root.
- At most 64 GiB a file and 10 million files a filesystem. We have tried up to 50 connected machines.

## How fast it is

Medians of five runs, in turns on one machine. The RosFS server, on Cloudflare, or Redis was about 20 ms away. For JuiceFS it is the fastest of three settings in each line.

| | the machine's disk (ext4) | RosFS | JuiceFS |
|---|---|---|---|
| a recorded day of a coding agent | 9.4 s | 10.5 s | 162 s |
| `git clone` | 0.28 s | 0.50 s | 155 s |
| `git status`, `commit`, `rebase`, `checkout` | 0.04 s | 0.08 s | 71 s* |
| `pnpm install` | 1.0 s | 1.7 s | 92 s |
| a C build | 1.9 s | 1.9 s | 27 s |
| unpacking 50,000 files | 4.0 s | 22.3 s | over 90 s |
| reading 1 GB that another machine wrote | 2.5 s | 10.2 s | 7.7 s |
| the same again | 1.1 s | 1.2 s | 1.2 s |

\* We disturbed JuiceFS in this row: our own cleaning emptied its part of the bucket once, and 11 of its 15 runs were under way or came after that, 4 of the 5 behind this figure among them. All passed their check. The one before took 92 s, the four others 71 to 72 s. Whether it made a difference we can't say: [lab/rosfs.md](lab/rosfs.md#the-server-far-away).

**The times are until the program has ended, not until everything is safe in the cloud.** That took RosFS at most 0.9 s more, and 10 to 18 s more for the 50,000 files. For JuiceFS we didn't measure it. Its figures come from [settings of our own](lab/README.md#juicefs-142-candidate-settings), with `--writeback`: like RosFS, it then uploads after a file is closed. Its documentation advises that only for a while, and with our long caches a machine still saw old contents 30 s after another one had replaced a file. With Redis on the same machine JuiceFS is several times faster than here.

The recorded day can't be published, so nobody else can repeat that row. Reading what isn't on the machine yet depends on the bucket and the hour: the 1 GB took RosFS between 5.7 and 14.8 s that night. All numbers and what isn't equal: [lab/rosfs.md](lab/rosfs.md).

## How it is checked

Every rule has checks. Over 450 small bugs, put in on purpose, show that the checks notice. The real client and server run in a made-up world where disks, connections and machines fail in every order we could think of. On real machines, programs run in RosFS and in a normal folder side by side, and the results must match. [docs/CHECKS.md](docs/CHECKS.md) says what is checked where, and what isn't.

## Build it

RosFS is written in [Blood](https://github.com/anomalyco/blood); `tools/blood` loads the right compiler. On Debian 12, in a clone of this repository (newer systems have `clang lld` without the number):

```sh
sudo apt install git curl clang-16 lld-16 libssl-dev libsqlite3-dev
tools/release
```

The archive is then in `out/`. How it works inside: [docs/DESIGN.md](docs/DESIGN.md). How to work on it: [AGENTS.md](AGENTS.md).

MIT license.
