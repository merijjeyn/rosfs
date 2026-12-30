#!/usr/bin/env python3
"""Local adversarial HTTP/1.1, HTTPS (TLS), WS, and WSS test server for pkg/net.

Zero external dependencies (Python 3 stdlib + openssl CLI).
Prints one JSON line on stdout with ephemeral ports and CA path, then serves until EOF/SIGTERM.
"""

import atexit
import base64
import hashlib
import json
import os
import shutil
import signal
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def run_openssl(args, cwd):
    p = subprocess.run(
        ["openssl"] + args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if p.returncode != 0:
        raise RuntimeError(f"openssl {' '.join(args)} failed: {p.stderr}")


def generate_pki(tmpdir):
    """Generates CA + good, expired, wrong-host, and self-signed server certificates."""
    os.makedirs(os.path.join(tmpdir, "newcerts"), exist_ok=True)
    with open(os.path.join(tmpdir, "index.txt"), "w") as f:
        pass
    with open(os.path.join(tmpdir, "serial"), "w") as f:
        f.write("1000\n")

    ca_cnf = os.path.join(tmpdir, "ca.cnf")
    with open(ca_cnf, "w") as f:
        f.write(
            f"""[ca]
default_ca = CA_default

[CA_default]
dir = {tmpdir}
database = $dir/index.txt
new_certs_dir = $dir/newcerts
serial = $dir/serial
certificate = $dir/ca.pem
private_key = $dir/ca.key
default_md = sha256
policy = policy_any
copy_extensions = copy
unique_subject = no

[policy_any]
commonName = supplied
"""
        )

    # 1. Root CA
    run_openssl(
        [
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "ca.key",
            "-out",
            "ca.pem",
            "-days",
            "365",
            "-subj",
            "/CN=RosFS Test CA",
        ],
        tmpdir,
    )

    def make_ext(name, san):
        path = os.path.join(tmpdir, f"{name}.ext")
        with open(path, "w") as f:
            f.write(
                "basicConstraints=CA:FALSE\n"
                "keyUsage=digitalSignature,keyEncipherment\n"
                "extendedKeyUsage=serverAuth\n"
                f"subjectAltName={san}\n"
            )
        return path

    def make_signed(name, cn, san, startdate=None, enddate=None):
        ext = make_ext(name, san)
        run_openssl(
            [
                "req",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                f"{name}.key",
                "-out",
                f"{name}.csr",
                "-subj",
                f"/CN={cn}",
            ],
            tmpdir,
        )
        if startdate and enddate:
            run_openssl(
                [
                    "ca",
                    "-batch",
                    "-config",
                    ca_cnf,
                    "-in",
                    f"{name}.csr",
                    "-out",
                    f"{name}.pem",
                    "-extfile",
                    ext,
                    "-startdate",
                    startdate,
                    "-enddate",
                    enddate,
                ],
                tmpdir,
            )
        else:
            run_openssl(
                [
                    "x509",
                    "-req",
                    "-in",
                    f"{name}.csr",
                    "-CA",
                    "ca.pem",
                    "-CAkey",
                    "ca.key",
                    "-CAcreateserial",
                    "-out",
                    f"{name}.pem",
                    "-days",
                    "30",
                    "-extfile",
                    ext,
                ],
                tmpdir,
            )

    # 2. Good server cert (valid for localhost, 127.0.0.1, ::1)
    make_signed("good", "localhost", "DNS:localhost,IP:127.0.0.1,IP:::1")
    # 3. Expired server cert (2020-2021, signed by trusted CA)
    make_signed(
        "expired",
        "localhost",
        "DNS:localhost,IP:127.0.0.1,IP:::1",
        startdate="20200101000000Z",
        enddate="20210101000000Z",
    )
    # 4. Wrong host cert (signed by trusted CA, SAN only wrong.example.test)
    make_signed("wronghost", "wrong.example.test", "DNS:wrong.example.test")
    # 5. Self-signed untrusted cert for localhost/127.0.0.1
    ss_ext = make_ext("selfsigned", "DNS:localhost,IP:127.0.0.1")
    run_openssl(
        [
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "selfsigned.key",
            "-out",
            "selfsigned.pem",
            "-days",
            "30",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        tmpdir,
    )
    _ = ss_ext

    return {
        "ca": os.path.join(tmpdir, "ca.pem"),
        "good": (os.path.join(tmpdir, "good.pem"), os.path.join(tmpdir, "good.key")),
        "expired": (os.path.join(tmpdir, "expired.pem"), os.path.join(tmpdir, "expired.key")),
        "wronghost": (os.path.join(tmpdir, "wronghost.pem"), os.path.join(tmpdir, "wronghost.key")),
        "selfsigned": (os.path.join(tmpdir, "selfsigned.pem"), os.path.join(tmpdir, "selfsigned.key")),
    }


def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def ws_send_frame(sock, opcode, payload=b"", fin=True, lock=None):
    b0 = (0x80 if fin else 0x00) | (opcode & 0x0F)
    n = len(payload)
    if n < 126:
        hdr = struct.pack("!BB", b0, n)
    elif n <= 0xFFFF:
        hdr = struct.pack("!BBH", b0, 126, n)
    else:
        hdr = struct.pack("!BBQ", b0, 127, n)
    data = hdr + payload
    if lock:
        with lock:
            sock.sendall(data)
    else:
        sock.sendall(data)


def ws_recv_frame(sock):
    hdr = recv_exact(sock, 2)
    if hdr is None:
        return None
    b0, b1 = hdr[0], hdr[1]
    fin = (b0 & 0x80) != 0
    opcode = b0 & 0x0F
    masked = (b1 & 0x80) != 0
    length = b1 & 0x7F
    if length == 126:
        ext = recv_exact(sock, 2)
        if ext is None:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = recv_exact(sock, 8)
        if ext is None:
            return None
        length = struct.unpack("!Q", ext)[0]
    mask_key = b""
    if masked:
        mask_key = recv_exact(sock, 4)
        if mask_key is None:
            return None
    payload = recv_exact(sock, length) if length > 0 else b""
    if payload is None:
        return None
    if masked and length > 0:
        arr = bytearray(payload)
        for i in range(length):
            arr[i] ^= mask_key[i & 3]
        payload = bytes(arr)
    return (fin, opcode, payload)


def handle_ws(sock, target, headers):
    # Verify custom auth header when path starts with /ws-auth
    parsed = urlsplit(target)
    qs = parse_qs(parsed.query)
    if parsed.path == "/ws-auth":
        if headers.get("x-test-auth") != "rosfs-token":
            sock.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return

    key = headers.get("sec-websocket-key", "")
    accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode("ascii")).digest()).decode("ascii")
    proto_hdr = ""
    if "sec-websocket-protocol" in headers:
        proto = headers["sec-websocket-protocol"].split(",")[0].strip()
        proto_hdr = f"Sec-WebSocket-Protocol: {proto}\r\n"

    sock.sendall(
        (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n"
            f"{proto_hdr}"
            "\r\n"
        ).encode("ascii")
    )

    if "drop" in qs:
        return
    if "close" in qs:
        code = int(qs["close"][0])
        ws_send_frame(sock, 0x8, struct.pack("!H", code) + b"server-bye")
        return
    if "oversize" in qs:
        # Advertise a 2000-byte binary frame (client test caps at 512 bytes)
        ws_send_frame(sock, 0x2, b"x" * 2000)
        try:
            ws_recv_frame(sock)
        except Exception:
            pass
        return

    send_lock = threading.Lock()
    frag_reply = "frag" in qs
    burst_n = int(qs["burst"][0]) if "burst" in qs else 0

    pusher = None
    if burst_n > 0:
        def push_loop():
            try:
                for i in range(burst_n):
                    msg = b"S:" + struct.pack("!I", i)
                    ws_send_frame(sock, 0x2, msg, fin=True, lock=send_lock)
            except Exception:
                pass

        pusher = threading.Thread(target=push_loop, daemon=True)
        pusher.start()

    frag_op = None
    frag_buf = bytearray()
    msg_count = 0
    while True:
        frame = ws_recv_frame(sock)
        if frame is None:
            break
        fin, op, payload = frame
        if op == 0x8:
            # Echo close back
            try:
                ws_send_frame(sock, 0x8, payload[:2], fin=True, lock=send_lock)
            except Exception:
                pass
            break
        elif op == 0x9:
            ws_send_frame(sock, 0xA, payload, fin=True, lock=send_lock)
        elif op == 0xA:
            # Pong received; if client sent ping-check, notify
            if payload == b"srv-ping-1":
                ws_send_frame(sock, 0x1, b"pong-verified", fin=True, lock=send_lock)
        elif op in (0x1, 0x2):
            if fin:
                full = payload
                out_op = op
            else:
                frag_op = op
                frag_buf = bytearray(payload)
                continue
            msg_count += 1
            if out_op == 0x1 and full == b"trigger-server-ping":
                ws_send_frame(sock, 0x9, b"srv-ping-1", fin=True, lock=send_lock)
            elif frag_reply and len(full) >= 2:
                mid = len(full) // 2
                ws_send_frame(sock, out_op, full[:mid], fin=False, lock=send_lock)
                ws_send_frame(sock, 0x9, b"mid", fin=True, lock=send_lock)
                ws_send_frame(sock, 0x0, full[mid:], fin=True, lock=send_lock)
            else:
                ws_send_frame(sock, out_op, full, fin=True, lock=send_lock)
        elif op == 0x0:
            frag_buf.extend(payload)
            if fin and frag_op is not None:
                full = bytes(frag_buf)
                out_op = frag_op
                frag_op = None
                frag_buf = bytearray()
                if frag_reply and len(full) >= 2:
                    mid = len(full) // 2
                    ws_send_frame(sock, out_op, full[:mid], fin=False, lock=send_lock)
                    ws_send_frame(sock, 0x9, b"mid", fin=True, lock=send_lock)
                    ws_send_frame(sock, 0x0, full[mid:], fin=True, lock=send_lock)
                else:
                    ws_send_frame(sock, out_op, full, fin=True, lock=send_lock)
    if pusher is not None:
        pusher.join(timeout=5.0)


_conn_counter_lock = threading.Lock()
_conn_counter = 0


def next_conn_id():
    global _conn_counter
    with _conn_counter_lock:
        _conn_counter += 1
        return _conn_counter


def handle_client(sock):
    conn_id = next_conn_id()
    req_num = 0
    buf = bytearray()
    try:
        sock.settimeout(30.0)
        while True:
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(16384)
                if not chunk:
                    return
                buf.extend(chunk)
                if len(buf) > 131072:
                    return
            head_end = buf.index(b"\r\n\r\n") + 4
            head_bytes = bytes(buf[:head_end])
            del buf[:head_end]

            lines = head_bytes[:-4].decode("iso-8859-1").split("\r\n")
            if not lines:
                return
            parts = lines[0].split(" ")
            if len(parts) < 3:
                return
            method, target, _ver = parts[0], parts[1], parts[2]
            headers = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            if headers.get("upgrade", "").lower() == "websocket":
                handle_ws(sock, target, headers)
                return

            cl = int(headers.get("content-length", "0"))
            while len(buf) < cl:
                chunk = sock.recv(min(65536, cl - len(buf)))
                if not chunk:
                    return
                buf.extend(chunk)
            body = bytes(buf[:cl])
            del buf[:cl]

            req_num += 1
            parsed = urlsplit(target)
            path = parsed.path
            qs = parse_qs(parsed.query)
            req_close = headers.get("connection", "").lower() == "close"

            if path == "/ok":
                resp_body = b"ok"
                conn_hdr = "close" if req_close else "keep-alive"
                sock.sendall(
                    f"HTTP/1.1 200 OK\r\nContent-Length: {len(resp_body)}\r\n"
                    f"X-Conn-Id: {conn_id}\r\nX-Req-Num: {req_num}\r\n"
                    f"Connection: {conn_hdr}\r\n\r\n".encode("ascii")
                    + (b"" if method == "HEAD" else resp_body)
                )
                if req_close:
                    return
            elif path == "/echo":
                conn_hdr = "close" if req_close else "keep-alive"
                sock.sendall(
                    f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n"
                    f"X-Conn-Id: {conn_id}\r\nX-Req-Num: {req_num}\r\n"
                    f"Connection: {conn_hdr}\r\n\r\n".encode("ascii")
                    + body
                )
                if req_close:
                    return
            elif path == "/chunked":
                sock.sendall(
                    f"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n"
                    f"X-Conn-Id: {conn_id}\r\nConnection: keep-alive\r\n\r\n".encode("ascii")
                )
                for piece in [b"5;ext=a\r\nhe", b"llo\r\n", b"6\r\n ", b"world\r\n0\r\nX-Tr: 1\r\n\r\n"]:
                    sock.sendall(piece)
                    time.sleep(0.002)
            elif path == "/slow-headers":
                ms = int(qs.get("ms", ["500"])[0])
                time.sleep(ms / 1000.0)
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nslow")
            elif path == "/slow-body":
                ms = int(qs.get("ms", ["500"])[0])
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\npart")
                time.sleep(ms / 1000.0)
                sock.sendall(b"done")
            elif path == "/cut-mid-body":
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n" + b"A" * 100)
                return
            elif path == "/cut-mid-chunked":
                sock.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n")
                return
            elif path == "/wrong-length-over":
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\n" + b"B" * 50)
                return
            elif path == "/wrong-length-conflict":
                sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nContent-Length: 10\r\n\r\nhello")
                return
            elif path == "/redirect":
                sock.sendall(
                    b"HTTP/1.1 302 Found\r\nLocation: /ok\r\nContent-Length: 2\r\nConnection: keep-alive\r\n\r\ngo"
                )
            elif path == "/big-headers":
                hdrs = "".join(f"X-Pad-{i}: {'x' * 500}\r\n" for i in range(160))
                sock.sendall(f"HTTP/1.1 200 OK\r\n{hdrs}Content-Length: 0\r\n\r\n".encode("ascii"))
                return
            elif path == "/close-after-one":
                sock.sendall(
                    f"HTTP/1.1 200 OK\r\nContent-Length: 3\r\nX-Conn-Id: {conn_id}\r\nConnection: close\r\n\r\nbye".encode("ascii")
                )
                return
            elif path == "/close-idle-fast":
                sock.sendall(
                    f"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nX-Conn-Id: {conn_id}\r\nConnection: keep-alive\r\n\r\nfast".encode("ascii")
                )
                return
            else:
                sock.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
    except Exception:
        pass
    finally:
        try:
            sock.close()
        except Exception:
            pass


def start_listener(host, family, ssl_ctx=None):
    srv = socket.socket(family, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if family == socket.AF_INET6:
        try:
            srv.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        except OSError:
            pass
    srv.bind((host, 0))
    srv.listen(128)
    port = srv.getsockname()[1]

    def accept_loop():
        while True:
            try:
                cli, _ = srv.accept()
            except OSError:
                break
            cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            def serve_one(c=cli):
                if ssl_ctx is not None:
                    try:
                        c = ssl_ctx.wrap_socket(c, server_side=True)
                    except Exception:
                        try:
                            c.close()
                        except Exception:
                            pass
                        return
                handle_client(c)

            threading.Thread(target=serve_one, daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()
    return srv, port


def make_ssl_ctx(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=cert, keyfile=key)
    return ctx


def main():
    tmpdir = tempfile.mkdtemp(prefix="rosfs_net_test_")
    atexit.register(lambda: shutil.rmtree(tmpdir, ignore_errors=True))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    pki = generate_pki(tmpdir)
    servers = []

    s_http4, port_http4 = start_listener("127.0.0.1", socket.AF_INET)
    servers.append(s_http4)

    port_http6 = 0
    try:
        s_http6, port_http6 = start_listener("::1", socket.AF_INET6)
        servers.append(s_http6)
    except OSError:
        port_http6 = 0

    s_good, port_good = start_listener("127.0.0.1", socket.AF_INET, make_ssl_ctx(*pki["good"]))
    s_exp, port_exp = start_listener("127.0.0.1", socket.AF_INET, make_ssl_ctx(*pki["expired"]))
    s_wrong, port_wrong = start_listener("127.0.0.1", socket.AF_INET, make_ssl_ctx(*pki["wronghost"]))
    s_self, port_self = start_listener("127.0.0.1", socket.AF_INET, make_ssl_ctx(*pki["selfsigned"]))
    servers.extend([s_good, s_exp, s_wrong, s_self])

    info = {
        "http_v4": port_http4,
        "http_v6": port_http6,
        "https_good": port_good,
        "https_expired": port_exp,
        "https_wronghost": port_wrong,
        "https_selfsigned": port_self,
        "ca_file": pki["ca"],
    }
    sys.stdout.write(json.dumps(info) + "\n")
    sys.stdout.flush()

    # Keep running until parent closes stdin or kills us.
    try:
        sys.stdin.read()
    except Exception:
        pass
    for s in servers:
        try:
            s.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
