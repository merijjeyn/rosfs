"""Box only, against a real server: two mounts of one filesystem. two.py WSS-URL TOKEN-FILE [TEST...]"""
import contextlib, json, mmap, os, signal, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROSFS = os.environ.get('ROSFS', 'out/rosfs')

class Mount:
    def __init__(self, url, token, base, name):
        self.path = base/name; self.path.mkdir()
        state = base/f'{name}-state'; state.mkdir()
        self.log = open(base/f'{name}.log', 'w+')
        self.args = [ROSFS, 'mount', url, str(self.path), '--state', str(state), '--token', token]
        self.start()
    def start(self):
        self.guard = subprocess.Popen(self.args, stderr=self.log)
        until = time.monotonic() + 20
        while not os.path.ismount(self.path) or not self.status().get('current'):
            assert self.guard.poll() is None and time.monotonic() < until, self.said()
            time.sleep(.05)
    def said(self): self.log.flush(); return Path(self.log.name).read_text()
    def run(self, *args):
        r = subprocess.run([ROSFS, args[0], str(self.path), *map(str, args[1:])], capture_output=True, text=True, timeout=90)
        return r.returncode, json.loads(r.stdout)
    def status(self): return self.run('status')[1]
    def sync(self):
        code, r = self.run('sync'); assert code == 0, r
        return r['rev']
    def child(self): return int(subprocess.check_output(['pgrep', '-P', str(self.guard.pid)]))
    def stop(self):
        if os.path.ismount(self.path): subprocess.run(['umount', '-l', self.path], check=True)
        self.guard.wait(20)

def mapped(a, b, rounds=40):
    """A5, B12: what a mapping held before `sync` began is on the other machine after `wait`."""
    f = open(a.path/'mapped', 'w+b'); f.truncate(65536)
    m = mmap.mmap(f.fileno(), 65536)
    now, stop = [0], threading.Event()
    def write():
        while not stop.is_set():
            k = now[0] + 1
            m[k % 16 * 4096:k % 16 * 4096 + 8] = struct.pack('<Q', k); now[0] = k
    t = threading.Thread(target=write); t.start(); slowest = 0
    try:
        for _ in range(rounds):
            before = now[0]; start = time.monotonic()
            rev = a.sync(); slowest = max(slowest, time.monotonic() - start)
            code, r = b.run('wait', rev); assert code == 0, r
            data = (b.path/'mapped').read_bytes()
            for k in range(max(1, before - 15), before + 1):
                got, = struct.unpack_from('<Q', data, k % 16 * 4096)
                assert got >= k, f'page {k % 16} has {got}, but {k} was written before the sync'
    finally: stop.set(); t.join()
    print(f'ok    A5, B12: {rounds} syncs of a mapping that changes all the time ({now[0]} changes), slowest {slowest*1000:.0f} ms')

def status(a, b):
    """F5"""
    (a.path/'s').write_text('x'); rev = a.sync()
    s = a.status(); assert s['healthy'] and s['current'] and s['unsent'] == 0 and s['rev'] >= rev and s['refused'] is None, s
    os.kill(a.child(), signal.SIGSTOP)
    start = time.monotonic(); code, s = a.run('status'); took = time.monotonic() - start
    os.kill(a.child(), signal.SIGCONT)
    assert code == 1 and s['status'] == 'unknown' and not s['healthy'] and took < 7, (code, s, took)
    (a.path/'s').write_text('y'); a.sync()
    print(f'ok    F5: status is true, and unknown when nobody answers ({took:.1f} s)')

def killed(a, b, kills=20):
    """A2, F3: no program notices, and the other machine gets everything once."""
    count, stop = [0], threading.Event()
    def write():
        with open(a.path/'log', 'ab', buffering=0) as f:
            while not stop.is_set(): f.write(b'%08d\n' % count[0]); count[0] += 1; time.sleep(.001)
    t = threading.Thread(target=write); t.start()
    try:
        for _ in range(kills): time.sleep(.3); os.kill(a.child(), signal.SIGKILL)
    finally: stop.set(); t.join()
    time.sleep(1)
    rev = a.sync(); assert b.run('wait', rev)[0] == 0
    want = b''.join(b'%08d\n' % i for i in range(count[0]))
    assert (a.path/'log').read_bytes() == want and (b.path/'log').read_bytes() == want
    print(f'ok    A2, F3: {kills} kills, {count[0]} appends, each once, on both machines')

def unreadable(a, b):
    """F7, F2: with a journal it can't read, the mount ends with an error and leaves the journal as it is."""
    a.sync(); a.stop()
    state = Path(a.args[5]); j = max(state.glob('j*'), key=lambda p: int(p.name[1:]))
    good = j.read_bytes(); bad = b'\xff' * 64 + good[64:]; j.write_bytes(bad)
    g = subprocess.run(a.args, stderr=subprocess.PIPE, text=True, timeout=20)
    assert g.returncode == 1 and j.read_bytes() == bad and 'journal' in g.stderr and not os.path.ismount(a.path), g.stderr
    j.write_bytes(good); a.start()
    print('ok    F7: refused, untouched, and fine once it is whole again')

def faulty(a, b):
    """F2: a request that ends the process, or whose answer Linux refuses, costs one program an error
    and nobody else anything. Only with the build of faults.sh."""
    f = open(a.path/'open', 'w')
    for name, starts in [('fault-length', 0), ('fault-unseen', 0), ('fault-deadly', 2), ('fault-deadly', 2)]:
        before = a.said().count('rosfs: ready'); start = time.monotonic()
        try: os.stat(a.path/name); got = 0
        except OSError as e: got = e.errno
        took = time.monotonic() - start; begun = a.said().count('rosfs: ready') - before
        assert (got, begun) == (5, starts) and took < 5, (name, got, begun, took)
        f.write(name); f.flush(); assert (a.path/'open').read_text().endswith(name)
    said = a.said()
    assert said.count('BUG') == 4 and said.count('twice') == 2 and 'Linux says 22' in said, said
    print('ok    F2: a refused answer and a deadly request are one error each, and an open file goes on')

if __name__ == '__main__':
    url = f'{sys.argv[1]}/test-{os.getpid()}-{int(time.time())}'
    with tempfile.TemporaryDirectory() as d:
        ms = []
        try:
            for n in 'ab': ms.append(Mount(url, sys.argv[2], Path(d), n))
            for test in [status, mapped, killed, unreadable, faulty]:
                if test.__name__ in sys.argv[3:] or len(sys.argv) == 3 and test is not faulty: test(*ms)
        except BaseException:
            for m in ms: print('--- log', m.path.name, m.said()[-1500:], file=sys.stderr)
            raise
        finally:
            for m in ms: m.stop()
