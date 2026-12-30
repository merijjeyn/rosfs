# RosFS: plan, draft 1

30 December 2026, with your answers in it. The rules are in "RosFS rules, draft 2".

## What RosFS is

An open-source library (MIT), written in Blood, that mounts one shared folder on many machines and feels local. Names and history live in SQLite on a small server, contents in any object store. **It is only a filesystem.** What an application puts in it is the application's business. ROS will be its first user, in a project of its own.

## What you decided

| | |
| --- | --- |
| Speed | "Feels local" is enough. FUSE on Linux |
| Changes | Appear live. No branches |
| Saving | `close` keeps a change on the machine, and it reaches the cloud seconds later. `fsync` waits for the cloud |
| Same file changed twice | The last save wins. The other version stays in the history. Nothing new appears on the client |
| History | 30 days, on the server |
| Language | Blood for everything |
| First version | Linux machines that are online |
| Lab | Your Cloudflare account, and a Tigris bucket of its own |

## What we reuse, and from whom

| Idea | From |
| --- | --- |
| Remember everything until told to forget it | EdenFS, AFS |
| Load a whole folder's names at once, contents on first use | EdenFS |
| A journal of our own changes, sent again after a lost connection | Coda |
| Three trees: the server's, the last agreed one, ours. Files have ids, so a move is one change | Dropbox |
| A push names the version it started from, and is applied in one step | git |
| SQL for names, unchangeable blocks for contents | JuiceFS |
| Small files packed together | ZeroFS |
| One record of what exists, and never a name before its contents | Learned from Fly's Sprites, which lost disks without it |
| The whole system on a simulated disk and network | Dropbox, FoundationDB |

Cloudflare's `computer` (MIT) is the closest existing project. It keeps all contents inside SQLite and has no history. We read its documents before designing our server.

## The parts

| Part | Does |
| --- | --- |
| **Rules and model** | Say what must hold, and try every order of events |
| **Core** | Makes every client decision: what to load, send, keep, forget. Touches no disk or network |
| **Mount** | Talks to Linux |
| **Store** | The cache and the journal on the machine's disk |
| **Server** | Checks a push, numbers it, settles double changes, keeps history. A library that runs inside the host program's own Durable Object, or on any machine with SQLite |
| **Guard** | A tiny second program that restarts the mount, or disconnects it when stuck |

The host program supplies three things: a permission check, a bucket and a connection.

**A change on its way:** a program writes → the core puts it in the journal → small files are packed and uploaded → the server gets one push with a list of changes → it gives them a number and tells every other client → they forget the old version and load the new one when needed.

**How it stays fast,** as design choices and not as rules: the first look into a folder loads all its names, sizes and dates at once; small files are packed together before upload.

## Blood for everything: what it takes

- **A failed check ends the whole program.** So the guard is part of the design. In our trial the mount came back 20 out of 20 times, but files open at that moment gave errors. We'll test whether the guard can hold the connection to Linux open, so that they survive.
- **Encryption:** Blood's makers say theirs is unaudited and not for production. We'd use an established C library for that one part, as they advise. All code of our own stays Blood.
- **Cloudflare** needs a small JavaScript file to start any WebAssembly. It would hold no logic.
- **Blood changes almost daily.** We pin one version and move on purpose, with the full lab run in between.
- **The history is the net.** Even a faulty client can't destroy an old version, because only the server's cleanup deletes anything.

**Before RosFS holds real people's files:** Blood's known memory bugs that touch us are closed, and weeks of nonstop lab work pass without one lost change.

## How we'd trust it

Blood can't prove the code right for every possible case. It can do this, from strictest to broadest:

1. **Try every order of events** in small cases: 2 machines, 2 files, a crash, a lost message. In our trial, code like the real core went through 976,000 situations in 15 seconds.
2. **Simulate** big cases with random failures. Every failure can be replayed exactly.
3. **Compare** with a normal folder: thousands of the same operations on both.
4. **Run real work** on real machines.

Amazon checks S3's storage in a similar way and reports 16 bugs stopped before release. We say "every rule is checked on the code that ships", not "formally verified".

Agents may change any code, but not the rules. That is what lets them keep working on it safely.

## The lab on Cubicle

- **Clean every time.** One prepared box is copied for each test, so every run starts the same. A script builds that box, so nothing depends on one we keep.
- **Close to the real thing.** The boxes run Linux 6.12, which users report on Sprites too, and can run a newer Linux inside for disk and network faults.
- **Pausing a box is a real sleep.** A test mount survived a 6.5-hour pause in the middle of an install.
- **Speed varies by 4 to 16% between runs.** So the old and new version run side by side, and only differences above about 20% count. Request counts are exact, so those are hard limits.

| Angle | What runs |
| --- | --- |
| An agent | 12 recorded sessions of real agent work, replayed |
| A developer | Clone, status, commit, rebase; pnpm, pip and cargo installs; a dev server watching files |
| Another writer | Saving a file that Linux has open, uploading 1 GB, listing 10,000 files |
| Two machines | Same folder, same file, the same log |
| A machine's life | Cold start, sleep, kill, full disk, full cache |
| Bad network | 130 ms delay, lost messages, a cut in the middle of a push, a slow object store |
| Size | A million files, very large files, 100,000 names in one folder |
| Time | Three days of random work by everyone, then every byte compared |

Each also runs on a normal folder and on JuiceFS, so the numbers mean something.

**When what runs**

| Moment | Checks |
| --- | --- |
| Every change | Model and simulation |
| Every commit | A fresh box: comparison with a normal folder, request limits |
| End of every step | All workloads on fresh boxes, with a report for you |

## Steps

The next step starts only when the one before has passed the lab.

1. **Rules, model, core and the server's push step.** No mount yet. Done when every rule the model or simulation can check has caught its planted bug.
2. **The server** on Durable Objects and Tigris, with history, packing and cleanup.
3. **The mount, remembering reads.** Writes go straight to the cloud, so none is at risk.
4. **Writes on the machine first.** Makes installs and clones fast. The riskiest step.
5. **Version 0.1:** documentation, an example server, and hosting it yourself.

Later, if wanted: Macs, working offline, using it in ROS.

## Goals

- In the replayed agent sessions, waiting requests drop from 21,638 today to about 200. A simulation says this is possible.
- No accepted change is ever lost, in any test.
- An install takes at most about 3 times as long as in a normal folder. In our first measurement, a simple example mount took 2.3 times as long.

## What I'm least sure of

- How fast our own mount will be at many small files. The example mount took 10 times as long as a normal folder to unpack 54,700 files. Another project reports 5 to 6 times.
- Whether files can stay open through a restart of the mount.
- How Blood's WebAssembly behaves on Cloudflare over weeks. We've only run it in Node.
