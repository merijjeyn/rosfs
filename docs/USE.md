# Using RosFS on a machine

For the server see [SELFHOST.md](SELFHOST.md), or [worker/README.md](../worker/README.md) for Cloudflare.

## Mount a folder

```sh
rosfs mount wss://fs.example.com/team /mnt/team --state /var/lib/rosfs-team --token /etc/rosfs/token
```

It needs root, Linux 6.9 or later, and stays in the foreground: the folder is there when it says `rosfs: ready`. For a service see [below](#as-a-service).

| | |
|---|---|
| `wss://HOST/NAME` | The server and the name of the filesystem. `ws://` is without encryption: for the same machine only. |
| `/mnt/team` | A folder that is there already and empty. |
| `--state FOLDER` | A folder on a local ext4 or xfs disk with nothing else in it, so not the top of a disk, where `lost+found` is. It has the cache, **and what isn't in the cloud yet**, so never delete it while something is unsent. Only one mount can use it, and never copy it to another machine. |
| `--token FILE` | A file with the token. Not the token itself, because everybody on a machine can read a program's arguments. |
| `--space BYTES` | What the state folder may take. 10 GiB if you say nothing, at least 335544320 (320 MiB). Only a part of it may be unsent: see ["No space left on device"](#what-to-do). |
| `--record FILE` | Writes down all that Linux and RosFS say to each other, for `rosfs audit`. Only for hunting bugs: the file grows quickly. |

**Who may do what in it:** modes and owners work as in any folder, and owners are numbers. A user should have the same number on all machines. A new filesystem belongs to root, so begin with `chown` or `chmod` on the folder. Containers see it like any other folder of the machine. A `chmod` or `chown` is lost if another machine deletes the file or folder at the same moment and something else brings it back: nobody is told, and `fsync` succeeds. An open file that has had no name for 30 days, and gets one again, has mode 0600.

**No connection:** whoever reads or writes in the folder waits. After 30 seconds they get "Input/output error", until the connection is back. What was written before is kept and sent then.

**Clocks:** keep the clocks of all machines right, with NTP for example. The time of a change is that of the machine that makes it. If the clocks differ, a file that was just changed can look older than what another machine has built from it before. Then `make` skips it, and goes on skipping it. It warns ("Clock skew detected") only in the first such run. What helps is `make clean`, or `touch` on the changed file once the clock here is past the time of what was built. The contents are right all the while.

## The commands

All print one line of JSON, and end with 0 if it worked, 1 if not, 2 if the command makes no sense. They need root.

| | |
|---|---|
| `rosfs status FOLDER` | How it is. See [below](#what-the-status-says). |
| `rosfs sync FOLDER` | Waits until everything written so far is in the cloud. Prints `{"rev":42}`: whoever has revision 42 has it all. Without a connection it fails after 30 seconds, or at once if there has been none for that long. What was written is kept: say it again when `current` is true. After the server was put back from a backup it fails once if something was lost, and shows the status with `lost`. The next one waits as usual. |
| `rosfs wait FOLDER` | Waits until a new mount is ready: programs see what the server has. Waits as long as there is no connection. |
| `rosfs wait FOLDER REVISION` | Waits until this machine has that revision. What is opened after it is at least as new. So: `sync` on one machine, send the number to the other, `wait` there. If the server is put back from a backup in between, `wait` ends, too, though what that number stood for is gone: then say `sync` and `wait` again. |
| `rosfs history FOLDER PATH [BEFORE]` | The older versions of a file or folder, newest first. `BEFORE` is `next` of the last answer, if there are more than 100. |
| `rosfs restore FOLDER PATH REVISION` | Makes the file or folder as it was at that revision, with all that is in it. Fails without a connection, as `sync` does. |
| `... --to PATH` | Puts it there instead, and leaves what is there now. The folder for it must be there. |
| `... --lost INO` | Brings back a version that lost against another one. |
| `rosfs retry FOLDER` | Sends again what the server refused. Also starts a mount again that gave up. |
| `rosfs discard FOLDER` | **Throws away everything that isn't in the cloud,** and says on the standard error output what that is. If `refused` says `contents are gone`, that is only what wasn't sent of the files in `gone`, and what depends on them. If the status doesn't name any, or something has changed since it was said, `discard` fails and throws nothing away: say `retry`, wait a moment and look at the status again. Don't say `discard` right after a start or a `retry`: until this machine has looked anew, which needs the connection, it knows of no such files and throws away everything that is unsent. First stop the programs that write here, or at least look at their last files afterwards: if RosFS crashed just before, a program that was waiting in `fsync` can be told that its file is saved, though it was thrown away. A new file that was thrown away gives a program that still has it open "Input/output error" from then on: start that program anew. So can a file, once or from then on, if something that was thrown away had been moved over it here: then open it again. |
| `rosfs unmount FOLDER` | Fails with "Device or resource busy" while a program uses the folder. If both processes of the mount were killed, it ends what is left of it. What is unsent stays in the state folder and is sent after the next mount. Run `rosfs sync` first if the machine goes away. |
| `rosfs audit FILE` | Judges a recording of `--record`, after unmounting. |
| `rosfs serve ...` | The server: [SELFHOST.md](SELFHOST.md). |
| `rosfs --version` | Version, protocol, commit. |

`PATH` starts in the folder: `notes/today.md`, not `/mnt/team/notes/today.md`. In what is printed, each byte of a name is one character, so names with other letters than English ones look odd there; give them to a command as usual.

### Bringing something back

```sh
rosfs history /mnt/team notes/today.md
{"versions":[{"path":"notes/today.md",...,"from":17,"until":42,"at":1767139200000,"lost":false}, ...],"next":null}
rosfs restore /mnt/team notes/today.md 17
```

A version was there from revision `from` until `until` (0: it still is), which ended at the time `at`, in milliseconds since 1970. Restore it with its `from`. If the history no longer goes back so far, use the `floor` of the status. Not every save is a version: of several within a second or so, and of all while there is no connection, only the last is kept, since they go to the cloud together. A program that calls `fsync` after each save gets a version of each.

`"lost":true` is a version that never was in the folder: another machine's save won. Restore it with its `until` and `--lost` with its `ino`. It takes the place of what has the name now, and that is in the history then. `--to` doesn't go with `--lost`: copy the file that is there first if you want both.

A program that keeps a file open goes on writing into that one, also if another machine has removed it or put another one in its place meanwhile. What it writes then is a version like any other, with `"lost":true`, under the name that the file had.

One command changes at most 20,000 files and folders. For a larger one it says so and changes nothing: then restore the folders in it one by one. If the connection breaks meanwhile, all of it has come back or nothing, and the command can't always say which: give it again, which does no harm. Restoring is a change like any other, so it can be undone in the same way.

## What the status says

```json
{"healthy":true,"current":true,"behind":null,"rev":42,"unsent":0,"bytes":0,"stuck":null,"may_write":true,"refused":null,"gone":[],"gone_changes":0,"lost":0,"careful":false,"floor":1}
```

| | |
|---|---|
| `healthy` | The mount answers. If not, `status` is `"unknown"` and `error` says why. |
| `current` | Connected, and Linux has forgotten everything that this machine knows to be old. On a busy folder it is `false` for moments, again and again. |
| `behind` | Why it isn't `current`, in plain words, or `null`: no connection, for how long and why, or still catching up. |
| `rev` | The last revision this machine has. |
| `unsent`, `bytes` | Changes that the server hasn't confirmed, and the bytes in them. For a moment after each write that is normal. Before a machine goes away use `rosfs sync` and not this number: a program may have changed a mapped file, and Linux hasn't told us yet. |
| `stuck` | Why `unsent` doesn't get less, in plain words, or `null`: the server hasn't confirmed changes for so many seconds, or uploads fail. Nothing is lost: it is all on this machine and is sent again. |
| `may_write` | `false`: this machine may only read, so every change fails with "Read-only file system". That is no fault, and `refused` stays `null`. It changes by itself when the machine's rights do. `null` without a connection. |
| `refused` | Why the server doesn't take them, or `null`. |
| `gone` | With `contents are gone` in `refused`: the files that can't be sent, by path. Everything else is sent. Rarely no path is known here, then it says `(inode 1234)`, and `find FOLDER -inum 1234` finds it. |
| `gone_changes` | How many of the `unsent` changes that is: what was written into these files, and what depends on it. `rosfs discard` throws away exactly these. |
| `lost` | How many of this machine's pushes, at least, the server had and then lost, because it was restored from a backup. And how many open files the history no longer has, into which a program here went on writing. |
| `careful` | This Linux sometimes keeps an old answer, so RosFS has it ask twice for each file. Slower, never wrong. |
| `floor` | How far back the history goes. `"unknown"` without an answer from the server. |

### What to do

- **`refused` isn't `null`.** Nothing that was written here is lost: it is all on this machine. But new writes fail with "Read-only file system" until you decide. Only with `contents are gone` everything else goes on.
  - `revoked`: this machine lost its access, or may only read, while something was unsent. Give it access again and say `retry`, or `discard`.
  - `copied`: another machine goes on with a copy of this state folder. `retry` sends what is unsent as a new machine; `discard` if the copy has sent it already.
  - `the server ... may be of another version`: update the one that is behind. Until then the folder is as without a connection. It goes away by itself.
  - `contents are gone`: a part of the files in `gone` is nowhere any more, so what was written into them here can't be sent. Mostly the server was put back from a backup, and this machine had moved a file that it had never read (`mv`), or had changed or lengthened a file over 4 MiB of which it hadn't loaded everything. Rarely it happens without a backup: a program went on writing into an open file that another machine had removed or replaced, and this machine then had no connection for longer than the history goes back. All other files are sent, and programs go on. Of these files, what is still here can be read, also after the mount was started again, and the rest gives "Input/output error". So does every change of them, `rm` and a new file under that name too, and `rosfs sync` fails: the only way out is `discard`. First copy what you need of them out of the folder. Then `discard` throws away what wasn't sent of these files, and they are again what the server has. `retry` doesn't bring them back. If `gone` is empty, the mount still runs 0.1.0, which lets everything wait for such a file: don't say `discard` to it, which would throw away all that is unsent. Update, and start the mount anew (`rosfs unmount`, `rosfs mount`): then the others are sent.
  - Anything else is a bug of ours. Copy the files that you need out of the folder, then `discard`, and tell us.
- **`lost` is over 0.** The server was restored from a backup that is older than some of your changes. Those are gone, from the folder here and from `rosfs history`, too. Whoever runs the server may still have them ([SELFHOST.md](SELFHOST.md#back-up-and-restore)). The next `rosfs sync` fails once. So does the next `fsync` of each folder, but not if the mount was started anew since. Start programs anew that keep files in the folder open: what they write could be lost, in rare cases without an error. Look at what this machine did last, and do it again if it is missing. Moves and removals are undone, too. What wasn't sent yet still arrives, unless `refused` says `contents are gone`. Rarely that goes wrong, and it isn't always counted: a file is empty, has older contents or is missing, even one that was saved long ago, or something is back in its old place. Then look into `rosfs history`. The number stays as a reminder. Revision numbers are very large from then on: that is normal.
  Rarely it is something else: another machine removed or replaced a file, longer ago than the history goes back, and a program here still has it open and writes into it. What it writes now is nowhere, its `fsync` fails, and `rosfs sync` fails once. Have it open the file anew.
- **`unsent` doesn't go down.** If `current` is false, `behind` says why, for example that the server doesn't let this token in. If it is true, look at `stuck`, and then into the log of the server: its disk may be full. With nothing free at all the server hangs up: then `behind` says `the server hung up: 1011`, and after 30 seconds reading and writing fail here as without a connection. Nothing is lost, and with room again everything goes on by itself. `rosfs sync` fails after those 30 seconds, too: say it again when there is room.
- **`careful` is true.** Use a Linux with the mend: 6.12.110 or later in 6.12, 6.15.5 or later in 6.15, or 6.16 and later.
- **`healthy` is false.** `no rosfs answers for ...`: is it mounted there? `no mount process lasts: ...`: it ended again and again within a minute. The reason stands behind it, for example a full disk. Mend that and say `retry`.
- **A write fails with "No space left on device".** Either the filesystem is full: `df` shows what it has left. Or too much is unsent: `unsent` and `bytes` in the status are high, and `stuck` may say why. Or a file was to grow a lot in one step: see the next point. A write waits up to a minute for room before it fails, and removing and renaming still work. There is room for this much:
  - **about three quarters of what `--space` has over 256 MiB**, which RosFS needs for itself: 45 MiB with 320 MiB, 180 MiB with 512 MiB, 570 MiB with 1 GiB
  - **and no more than about 1 GiB or 20,000 new files**, however large `--space` is. So more than 2 GiB helps the cache, not this.
  - **Less, if programs keep deleted files open and wrote into them after that.** Each of these can hold 64 MiB until it is closed, even with a few bytes in it. With `--space` at 320 MiB one is enough to stop all writing, at 512 MiB four. If `unsent` is 0 and writing still fails, that may be why. `sudo find /proc/[0-9]*/fd -lname '/mnt/team/* (deleted)'` lists them: the number behind `/proc/` is the program. End it, or mount with a larger `--space`.
  - **With `--space` at 320 MiB, nothing while the status names files in `gone`.** Copy what you need of them out of the folder, then `discard`.
- **Making a file much larger in one step fails with "No space left on device", although `df` shows enough.** For example `truncate -s 10G disk.img`, or a write far behind the end of a file. The file keeps its old size. Copying and ordinary writing aren't affected: they make a file larger bit by bit.
  - **If it fails after a minute**, another program was writing here all the time. One step of more than 1 GiB needs a moment in which nothing is unsent, and many small writes a second may leave none. Do it again while nothing else writes here. With less than 64 GiB free this begins at 1/64 of that: at 160 MiB with 10 GiB free.
  - **If it fails at once**, the step was more than a quarter of what is free: with 10 GiB free, 2.5 GiB is the most. Write the file in pieces instead, for example with `dd if=/dev/zero of=disk.img bs=1M count=3072`.

## As a service

`/etc/systemd/system/rosfs-team.service`:

```ini
[Unit]
Description=RosFS folder /mnt/team
After=network.target

[Service]
Type=notify
TimeoutStartSec=infinity
ExecStart=/usr/local/bin/rosfs mount wss://fs.example.com/team /mnt/team --state /var/lib/rosfs-team --token /etc/rosfs/token
KillMode=mixed
StateDirectory=rosfs-team
StateDirectoryMode=0700
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
```

```sh
mkdir -p /mnt/team && chattr +i /mnt/team
systemctl enable --now rosfs-team
```

`chattr +i` is for the time without a mount: programs would write into the empty folder then, and nobody would ever see it. Now they get an error.

`Type=notify`: the mount tells systemd when it is ready, that is, connected and up to date for the first time. Without a connection it stays "activating" and goes on trying. A service that uses the folder gets `Requires=rosfs-team.service` and `After=rosfs-team.service`, and so starts when the folder is ready. Don't add `PrivateTmp=` and the like to the unit of the mount: nobody else would see the folder then.

**To stop it**, `systemctl stop rosfs-team`. The mount waits up to 5 seconds until no program uses the folder. Then it ends all the same: whoever still has files open there gets errors ("Software caused connection abort", "Transport endpoint is not connected") and has to open them again after the next start. What programs wrote before isn't lost: what the server doesn't have yet is in the state folder and is sent after the next start. The same holds for `kill` and Ctrl-C. `KillMode=mixed` lets systemd ask only the first of the two processes, which ends the other one.

If both were killed the hard way (`kill -9`), programs in the folder may hang. The next start ends what is left of the old mount, and so does `rosfs unmount /mnt/team`.

**Logs** go to the standard error output, so `journalctl -u rosfs-team` has them. A line with `BUG` is one: please tell us.

## Update

`rosfs --version` names the protocol. Machines and servers of the same protocol work together, whatever their versions are. From protocol 4 on, a server will also serve machines whose protocol is one lower than its own: then update the server first, and the machines one after the other. Any other two don't work together, and nothing gets lost either: the folder is as without a connection, `refused` says why, and the machine asks again every few seconds. So from protocol 3 to 4 choose a quiet moment, and keep it short:

1. Put the new `rosfs` in place on all machines. What runs isn't touched.
2. Restart the server, or deploy the Worker. On Cloudflare the old one may answer for a few more minutes.
3. On each machine `systemctl restart rosfs-team`, when no program uses the folder: those that do get errors.

A newer `rosfs` reads what an older one left on the disk, on the machine and on the server. The other way round it may refuse, and then touches nothing. So don't go back to an older one while something is unsent.
