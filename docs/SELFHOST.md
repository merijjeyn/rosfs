# Your own RosFS server

`rosfs serve` is the server: one process, on Linux. It keeps each filesystem in an SQLite database of its own in `--data`, and makes it when a machine first asks for its name. File contents are in a folder next to it, or in a bucket.

## Start it

```sh
rosfs serve --data /var/lib/rosfs --tokens /etc/rosfs/tokens --listen 127.0.0.1:8080 --public-url https://fs.example.com
```

It says `listening 8080` when it is ready, and speaks plain HTTP and WebSocket. Put a proxy with TLS in front of it, for example [Caddy](https://caddyserver.com):

```caddyfile
fs.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

| | |
|---|---|
| `--data FOLDER` | Databases, and contents if there is no bucket. On a local disk. |
| `--tokens FILE` | Who may do what. See below. |
| `--listen ADDRESS:PORT` | `127.0.0.1:8080` if you say nothing. |
| `--public-url URL` | **How the machines reach this server.** They load contents from there. Without it they are told `http://127.0.0.1:PORT`, which works on this machine only. Not needed with a bucket. |
| `--bucket NAME` | Contents go to this bucket, straight from the machines. Also as `ROSFS_BUCKET`. |
| `--endpoint URL`, `--region NAME` | Where the bucket is. Also as `AWS_ENDPOINT_URL` and `AWS_REGION` (`auto` if you say nothing). |
| `--prefix PREFIX/` | What its keys begin with. Two servers must never share one. |
| `--path-style` | For services that want the bucket's name in the path. |
| `--workers N`, `--idle-ms MS` | How many threads work on the contents (4), and after how long without use a database is closed (60,000). |
| `--ping-ms MS`, `--ping-timeout-ms MS` | How often it asks a quiet machine whether it is still there (30,000), and when it gives up (60,000). |

The keys of the bucket come from the environment, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. They must allow reading, writing and deleting objects. The bucket needs no public access and no CORS rules.

## Which bucket

| Service | Tested | |
|---|---|---|
| [Tigris](https://www.tigrisdata.com) | 31 December 2026 | What we use ourselves. |
| [Garage](https://garagehq.deuxfleurs.fr) 2.6.0 | 31 December 2026 | `--region` must be the `s3_region` from its settings, usually `garage`. |
| [SeaweedFS](https://github.com/seaweedfs/seaweedfs) 4.60 | 31 December 2026 | |
| MinIO RELEASE.2025-10-15T17-29-55Z | 31 December 2026 | Its last version. It is no longer maintained and gets no security updates, so don't start with it. |
| Cloudflare R2, AWS S3 | **not tested** | |

Tested means: every request that RosFS makes, with `--path-style` and without, and then two mounts whose processes, server and bucket were killed again and again during uploads (at Tigris only the first two), with files deleted and expired. Garage, SeaweedFS and MinIO each ran as a single process on one machine, without TLS.

**A bucket has to compare what it gets with the signed SHA-256** (`x-amz-checksum-sha256`), and refuse anything else. RosFS relies on that and doesn't check it: a service that ignores that header would store broken contents and say nothing. All tested ones refuse. Before you use another one, or another version, run our test on an empty bucket, from a checkout of this repository:

```sh
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
export AWS_ENDPOINT_URL_S3=https://s3.example.com AWS_REGION=auto ROSFS_BUCKET=test
export ROSFS_PATH_STYLE=1   # leave it out for the bucket's name in the host
ROSFS_RUN_LIVE=1 tools/blood test pkg/net -k 'needs from a bucket' --show-output
```

It names each point, and says `WRONG` where the service does something else.

## Tokens

One line for each: token, user, filesystem (or `*`), and `read`, `write` or `admin`.

```text
# made with: openssl rand -hex 32
4f1c...  alice  team  write
9b02...  bob    team  read
77ae...  root   *     admin
```

Changes count at once, without a restart. Who isn't in there any more is told so and disconnected; the machine drops its cache.

An `admin` may also work without a mount, with one line of JSON:

```sh
curl -H "Authorization: Bearer 77ae..." https://fs.example.com/team -d '{"do":"list","path":""}'
```

All such calls are in [worker/README.md](../worker/README.md#files-without-a-mount). For `write` a newline and the bytes follow the JSON (`curl --data-binary`).

## As a service

`/etc/systemd/system/rosfs-server.service`, after `useradd --system rosfs`. The tokens file must be readable for that user, and for nobody else.

```ini
[Unit]
Description=RosFS server
After=network.target

[Service]
User=rosfs
ExecStart=/usr/local/bin/rosfs serve --data /var/lib/rosfs --tokens /etc/rosfs/tokens --public-url https://fs.example.com
# AWS_ACCESS_KEY_ID=... and so on, if there is a bucket
EnvironmentFile=-/etc/rosfs/bucket.env
StateDirectory=rosfs
StateDirectoryMode=0700
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

If this machine has the folder mounted, too, write `After=network.target rosfs-server.service caddy.service` into the unit of the mount. Otherwise the server stops first when the machine is shut down, and a program that is just writing holds that up for half a minute. Nothing is lost by that.

**Logs** go to the standard error output: `journalctl -u rosfs-server`. A restart doesn't disturb the machines: they connect again within seconds.

**Keep an eye on the disk** with the data folder. When it is full, the server can't take anything new. What the machines write waits on their own disks, their status says so in `stuck`, and the server's log has a line like this, at most once a minute:

```
rosfs serve: demo: /var/lib/rosfs/packs/demo: No space left on device
```

**When nothing at all is free,** the server can't write its databases either, and hangs up. That hits every machine that writes something or connects; one that only reads goes on until its connection breaks. Then `current` in their status is `false`, `behind` says `the server hung up: 1011`, and after 30 seconds reading and writing in the folder give "Input/output error", also for what was read before.

In both cases nothing is lost, and with room again everything goes on by itself, without a restart.

## Back up and restore

While the server runs, as often as you like, each time into a new folder:

```sh
rosfs serve backup --data /var/lib/rosfs /var/backups/rosfs-2026-01-01
```

Without a bucket that is everything. With one, the contents stay where they are, and the backup is good for **30 days**: contents that nobody needs any more are deleted from the bucket after that. **It is good for less if the history gets too full** (2 GiB, for its names and versions, not for contents) **and lets go of old versions earlier:** then only until about a day after the history no longer goes back to the backup. So write down `rev` from `rosfs status` with each backup. As long as `floor` in the status isn't higher, the backup is whole. It stays good if an older one is put back in between, but only if `--restored` below was run by 0.1.1 or later. With 0.1.0 some of its contents may be gone after about a day on the older one. Nobody is told, and those files give "Input/output error". On the same disk contents take no space twice, but then the disk is all you have: copy the folder to another machine.

**Going back to a backup drops everything that the server got since then**, from the folder and from `rosfs history`. Moves and removals are undone, too. If the folder can still be read, first copy what you need of it to another place. Then, with the server's clock right, since new files get their numbers from it:

```sh
systemctl stop rosfs-server
mv -T /var/lib/rosfs /var/lib/rosfs-before && cp -a /var/backups/rosfs-2026-01-01 /var/lib/rosfs
rosfs serve --restored --data /var/lib/rosfs
chown -R rosfs: /var/lib/rosfs
systemctl start rosfs-server
```

If `mv` says "Directory not empty", `rosfs-before` is still there from an earlier restore, and nothing has been put back. Move it away, and start again from the first line. The same goes for `rosfs-restored` below.

**Never leave out the line with `--restored`.** It tells every filesystem in that folder that it was put back, says which ones, and ends. When the server runs again, the machines load everything anew, send what they still have unsent, and count in the status (`lost`) which of their changes the server no longer has. Without that line a machine can go on showing contents that no longer exist, and miss files that came since, while its status says `healthy` and `current`. That ends when its mount is started anew. And if the server or that machine still has 0.1.0, one that has lost something may not say so.

Running that line twice does no harm, so if it fails or you aren't sure, run it again. It refuses while a server runs on that folder. In a unit file it does no harm either, but the server doesn't run then: the log says so.

**Then start programs anew that keep files in the folder open**, for example with a log, on every machine. If the backup doesn't know such a file, they get "Stale file handle" until they open it again. In rare cases there is no error, and what they write is lost.

**If new files give "No space left on device" on a machine after that, though its status says that nothing is unsent, start its mount anew.** It happens with a small `--space`, for example 320 MiB, if the machine had written more than about a third of that since the backup. Nothing is lost by it.

**A file that another machine saved after the restore may be gone from its place.** That can happen if a program elsewhere had made a file of the same name and deleted it again just before the restore. Nobody is told. The file is in `rosfs history`, and `rosfs restore` brings it back (USE.md).

**What the machines hadn't sent yet arrives after the restore**, with two exceptions: files that the status of a machine names in `gone` ([USE.md](USE.md#what-to-do)), and what was for a folder that the backup doesn't know (see below). Rarely it goes wrong, for example when files had just been moved, swapped or linked: a file is empty, has older contents or is missing, even one that was saved long ago and that nobody touched, or something is back in its old place. `lost` doesn't always count that. So if the folder matters, look through it. `rosfs history FOLDER PATH` has what is missing, also what never got into the folder (`"lost":true`), and USE.md says how to bring it back.

**What a machine had unsent for a folder that the backup doesn't know** is neither in the folder nor in `rosfs history`. An `admin` finds it, and brings it back to another place with the `ino` and the `until` from the list:

```sh
curl -H "Authorization: Bearer 77ae..." https://fs.example.com/team -d '{"do":"lost"}'
curl -H "Authorization: Bearer 77ae..." https://fs.example.com/team -d '{"do":"restore","path":"today.md","rev":UNTIL,"lost":true,"ino":INO,"to":"found-today.md"}'
```

Keep `/var/lib/rosfs-before`. You can go back to it for 30 days, or for a day if `--restored` was run by 0.1.0. After that, contents that only it needs may be gone from the bucket.

For these 30 days nothing that was in the bucket before the restore is deleted from it, so it may take more room than usual. **What was uploaded between the backup and the restore stays there for good**: the server that was put back doesn't know of it.

**To get single files out of it**, start a second server on a copy, and mount that beside the real folder:

```sh
mkdir /root/look && cp -a /var/lib/rosfs-before /root/look/data && mkdir /root/look/state /root/look/folder
rosfs serve --data /root/look/data --tokens /etc/rosfs/tokens --listen 127.0.0.1:8081 & sleep 1
rosfs mount ws://127.0.0.1:8081/team /root/look/folder --state /root/look/state --token /etc/rosfs/token & sleep 2; ls /root/look/folder
```

To end it: `rosfs unmount /root/look/folder; kill %1; wait; rm -r /root/look`. **Never do that with a bucket:** two servers must not share one. There you can only go back, copy the files out, and restore again.

**Going back to it drops everything that was changed since the restore**, from the folder and from `rosfs history`. A machine whose `rosfs` is still 0.1.0 may not say so: `lost` stays as it was, and `rosfs sync` succeeds. So first stop the programs that write, and copy what you need of it out of the folder. `rosfs sync` doesn't save it: that sends it to the state that you are about to leave. Then run `rosfs sync FOLDER` on every machine, so that nothing is unsent, and go back:

```sh
systemctl stop rosfs-server
mv -T /var/lib/rosfs /var/lib/rosfs-restored && cp -a /var/lib/rosfs-before /var/lib/rosfs
rosfs serve --restored --data /var/lib/rosfs
chown -R rosfs: /var/lib/rosfs
systemctl start rosfs-server
```

Then, too, start programs anew that keep files in the folder open. Otherwise what they write may from then on only be in `rosfs history`, and they hear nothing of it.

A machine that still had something unsent may say `refused: copied`, and nothing can be written there. Run `rosfs retry FOLDER` on it: that sends what was unsent. If some of that isn't in the folder afterwards, it is in `rosfs history`, and `rosfs restore` brings it back (USE.md). Look at files that programs only add to, such as logs: a few of their last lines may be there twice. If a machine says `refused: contents are gone`, unmount and mount there before you `discard` anything: those contents may be back, and it doesn't ask again before. Then wait until the status names files in `gone` again: right after the start it doesn't yet, and a `discard` at that moment throws away everything that is unsent.

**If you put a backup back once more after that,** look on each machine whether its older files are there: `lost` can stay as it was although some are gone, if the machine has written nothing since you went back. The same goes for a machine of which a copy was running.

## Limits

16 MiB for a `write` without a mount. A machine that takes its news too slowly is disconnected once 8 MiB wait for it (48 MiB for all together), and connects again.
