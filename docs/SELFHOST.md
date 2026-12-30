# Running your own RosFS server

`rosfs serve` runs the RosFS server as one process on Linux or macOS. Each filesystem gets its own SQLite database in `--data`, opened on first use and closed once idle (`--idle-ms`, default 60 s).

## Start it

With a local folder for pack contents (no bucket needed):

```sh
rosfs serve --listen 127.0.0.1:8080 --data /var/lib/rosfs --tokens /etc/rosfs/tokens \
  --public-url https://fs.example.com
```

With an S3-compatible bucket (contents go straight from clients to the bucket):

```sh
export AWS_ENDPOINT_URL=https://fly.storage.tigris.dev
export AWS_REGION=auto
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
rosfs serve --listen 127.0.0.1:8080 --data /var/lib/rosfs --tokens /etc/rosfs/tokens \
  --bucket my-rosfs-bucket --prefix prod/
```

Pass `--path-style` if your S3 endpoint requires path-style URLs. Without `--bucket`, packs live in `DATA_DIR/packs/<fs>/` and are served through HMAC-signed `/_pack/...` links built from `--public-url` (or `http://127.0.0.1:<port>` if omitted).

## Tokens file

One entry per line (`#` starts a comment): `<token> <user> <filesystem|*> <read|write|admin>`.

```text
s3cr3t-alice alice team write
s3cr3t-bob   bob   team read
s3cr3t-admin root  *    admin
```

Clients connect to `wss://HOST/<filesystem>` with `Authorization: Bearer <token>`. Admin tokens may also `POST /<filesystem>` with one JSON call on line 1 (plus `\n` and raw bytes for `write`). Changes to the tokens file are picked up while running; removing a user's access revokes and closes their open sessions.

## TLS proxy

`rosfs serve` speaks plain HTTP/1.1 and WebSocket; put a TLS proxy in front of it. With Caddy:

```caddyfile
fs.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

## Backup and restore

Safe while the server is running (packs first, then online SQLite snapshots, then new packs; uses hard links when source and destination share a filesystem):

```sh
rosfs serve backup --data /var/lib/rosfs /var/backups/rosfs-2026-01-01
```

After restoring a backup onto disk, start the server **once** with `--restored` so it starts a new epoch and tells returning clients which earlier pushes may be missing (rule B10):

```sh
rosfs serve --listen 127.0.0.1:8080 --data /var/lib/rosfs --tokens /etc/rosfs/tokens --restored
```

Keep the data you replaced if you may want it back: going back to it is safe for a day, again with `--restored`. After that, contents that only the replaced data needed may be deleted from the bucket.

## Limits

- HTTP request headers: 16 KiB; incoming WebSocket message: 32 MiB; pack size: 16 MiB.
- Outgoing send buffer: 8 MiB per socket, 48 MiB across all sockets (a slow peer is closed; others do not wait).
- Heartbeat: `--ping-ms` (default 30 s) and `--ping-timeout-ms` (default 60 s); worker threads: `--workers` (default 4).
