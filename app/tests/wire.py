"""A server of our own, and a wire to it that can be cut or closed to uploads."""
import contextlib, multiprocessing, os, shutil, socket, subprocess, threading, time
from pathlib import Path

mp = multiprocessing.get_context('fork')
SERVE = os.environ.get('ROSFS_SERVE', 'out/rosfs_serve')

class Server:
    def __init__(self, base):
        self.data = base/'served'; self.data.mkdir()
        (base/'tokens').write_text('tok-write alice demo write\ntok-admin root * admin\n'); (base/'token').write_text('tok-write\n')
        for f in ('tokens', 'token'): (base/f).chmod(0o600)
        self.token = str(base/'token')
        self.base = base; self.out = base/'serve.out'; self.packs = Wire(0); self.start()
    def start(self, port=0):
        self.p = subprocess.Popen([SERVE, '--listen', f'127.0.0.1:{port}', '--data', str(self.data), '--tokens', str(self.base/'tokens'), '--public-url', self.packs.url.replace('ws', 'http', 1).removesuffix('/demo')], stdout=open(self.out, 'w'), stderr=open(self.base/'serve.err', 'a'))
        while not (said := self.out.read_text()).startswith('listening'): assert self.p.poll() is None, (self.base/'serve.err').read_text(); time.sleep(.02)
        self.port = self.packs.port = int(said.split()[1])
    def backup(self): shutil.rmtree(self.base/'backup', ignore_errors=True); subprocess.run([SERVE, 'backup', '--data', self.data, self.base/'backup'], check=True, capture_output=True)
    def put_back(self):
        """As docs/SELFHOST.md says it, on the same port."""
        self.p.kill(); self.p.wait(); shutil.rmtree(self.data); shutil.copytree(self.base/'backup', self.data)
        subprocess.run([SERVE, '--restored', '--data', self.data], check=True, capture_output=True); self.start(self.port)
    def stop(self): self.packs.stop(); self.p.kill(); self.p.wait()

class Wire:
    """In a process of its own: a program that touches a mapped page keeps all of Python waiting for the answer.
    `up`: whether new connections are let through.
    `uploads`: whether what programs wrote gets through. `silent`: what the server says is kept back.
    `held`: what the machine says is kept back, and it hasn't noticed: so what programs do stays unsent.
    `dials`: how many there were. `hush`: so many of the next GETs get `after` bytes of their answer, and then nothing more,
    while the connection stays open. `asked`: the bytes that programs of ours sent, without the pings of an idle connection."""
    def __init__(self, port):
        self.v = {'up': mp.Value('b', 1), 'uploads': mp.Value('b', 1), 'silent': mp.Value('b', 0), 'held': mp.Value('b', 0), 'dials': mp.Value('i', 0), 'port': mp.Value('i', port), 'cuts': mp.Value('i', 0), 'hush': mp.Value('i', 0), 'after': mp.Value('i', 0), 'asked': mp.Value('q', 0)}
        door = socket.create_server(('127.0.0.1', 0), backlog=100)
        self.url = f'ws://127.0.0.1:{door.getsockname()[1]}/demo'
        self.p = mp.Process(target=Carrier, args=(door, self.v), daemon=True); self.p.start(); door.close()
    def cut(self): self.up = False; self.cuts += 1; time.sleep(.05)
    def stop(self): self.p.kill()
for name in ('up', 'uploads', 'silent', 'held', 'dials', 'port', 'cuts', 'hush', 'after', 'asked'):
    setattr(Wire, name, property(lambda w, n=name: w.v[n].value, lambda w, x, n=name: setattr(w.v[n], 'value', x)))

class Carrier:
    def __init__(self, door, v):
        self.v, self.open, seen = v, set(), 0
        threading.Thread(target=self.accept, args=(door,), daemon=True).start()
        while True:
            time.sleep(.01)
            if v['cuts'].value != seen:
                seen = v['cuts'].value
                for s in list(self.open): self.end(s)
    def end(self, s):
        self.open.discard(s)
        with contextlib.suppress(OSError): s.shutdown(socket.SHUT_RDWR)
    def accept(self, door):
        while True: threading.Thread(target=self.carry, args=(door.accept()[0],), daemon=True).start()
    def carry(self, near):
        v = self.v; self.open.add(near)
        with contextlib.suppress(OSError):
            first = near.recv(65536)
            if not first or not v['up'].value or first.startswith(b'PUT') and not v['uploads'].value: self.end(near); near.close(); return
            if b'upgrade' in first.lower():
                with v['dials'].get_lock(): v['dials'].value += 1
            left = []; self.hush(first, left); self.count(first)
            far = socket.create_connection(('127.0.0.1', v['port'].value)); self.open.add(far); far.sendall(first)
            threading.Thread(target=self.pass_on, args=(far, near, left, True), daemon=True).start()
            self.pass_on(near, far, left); near.close(); far.close()
    def count(self, data):
        # A ping or pong: a text or control frame with nothing after it.
        if len(data) > 14 or data[0] & 15 not in (1, 9, 10):
            with self.v['asked'].get_lock(): self.v['asked'].value += len(data)
    def hush(self, data, left):
        with self.v['hush'].get_lock():
            if data.startswith(b'GET') and b'upgrade' not in data.lower() and self.v['hush'].value > 0: self.v['hush'].value -= 1; left.append(self.v['after'].value)
    def pass_on(self, a, b, left, said=False):
        with contextlib.suppress(OSError):
            while data := a.recv(65536):
                if not said: self.count(data); self.hush(data, left)
                elif left: data = data[:left[0]]; left[0] -= len(data)
                # A connection that is kept open brings one request after the other.
                if data.startswith(b'PUT') and not self.v['uploads'].value: break
                cuts = self.v['cuts'].value
                while self.v['silent' if said else 'held'].value and cuts == self.v['cuts'].value: time.sleep(.01)
                if cuts != self.v['cuts'].value: break
                b.sendall(data)
        self.end(a); self.end(b)
