"""Box only: two mounts of one filesystem, on a server of their own or on another one.
two.py local [TEST...]    two.py WSS-URL TOKEN-FILE [TEST...]
OLD=1: they treat this Linux as one that doesn't find old answers by itself."""
import contextlib, ctypes, errno, fcntl, json, mmap, os, random, select, shutil, signal, socket, stat, struct, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from wire import Server, Wire, mp

ROSFS = os.environ.get('ROSFS', 'out/rosfs')
OLD = 'OLD' in os.environ

class Mount:
    def __init__(self, url, token, base, name, *more):
        self.path = base/name; self.path.mkdir()
        state = base/f'{name}-state'; state.mkdir()
        self.log = open(base/f'{name}.log', 'w+')
        self.args = [ROSFS, 'mount', url, str(self.path), '--state', str(state), '--token', token, '--record', str(base/f'{name}.tape'), *['--linux', 'old'] * OLD, *more]
        self.wire = None
        self.start()
    def start(self):
        self.guard = subprocess.Popen(self.args, stderr=self.log)
        until = time.monotonic() + 20
        while not self.mounted() or not self.status().get('current'):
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
    def memory(self): return int(Path(f'/proc/{self.child()}/status').read_text().split('VmRSS:')[1].split()[0]) // 1024
    # The newest: one that was killed can stay in Linux's list, dead, until the guard starts the next.
    def child(self): return int(subprocess.check_output(['pgrep', '-n', '-P', str(self.guard.pid)]))
    def audit(self):
        """Everything Linux said and heard, from the first process to the last."""
        r = subprocess.run([ROSFS, 'audit', self.args[9]], capture_output=True, text=True)
        print(f'audit of {self.path.name}:', r.stderr.strip()); return r.returncode == 0
    # Not os.path.ismount: that takes an error for a no.
    def mounted(self): return f' {self.path} ' in Path('/proc/mounts').read_text()
    def stop(self):
        if self.mounted(): subprocess.run(['umount', '-l', self.path], check=True)
        # A program that still has a file open keeps the mount, and here that is a test that failed.
        try: self.guard.wait(20)
        except subprocess.TimeoutExpired: subprocess.run(['pkill', '-9', '-P', str(self.guard.pid)]); self.guard.kill(); print('left open:', self.path)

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
    s = a.status(); assert s['healthy'] and s['current'] and s['behind'] is None and s['unsent'] == 0 and s['rev'] >= rev and s['refused'] is None and 0 <= s['floor'] <= rev, s
    os.kill(a.child(), signal.SIGSTOP)
    start = time.monotonic(); code, s = a.run('status'); took = time.monotonic() - start
    os.kill(a.child(), signal.SIGCONT)
    assert code == 1 and s['status'] == 'unknown' and not s['healthy'] and took < 7, (code, s, took)
    (a.path/'s').write_text('y'); a.sync()
    print(f'ok    F5: status is true, and unknown when nobody answers ({took:.1f} s)')

def hung(a, b):
    """Whoever gives up waiting leaves nothing behind in the mount process."""
    fds = Path(f'/proc/{a.child()}/fd'); before = len(list(fds.iterdir()))
    ps = [subprocess.Popen([ROSFS, 'wait', a.path, str(10 ** 9)], stdout=subprocess.DEVNULL) for _ in range(40)]
    time.sleep(1.5); during = len(list(fds.iterdir())); assert during >= before + 40, (before, during)
    for p in ps: p.kill(); p.wait()
    time.sleep(2.5); after = len(list(fds.iterdir())); assert after <= before + 2, (before, during, after)
    print('ok    40 programs that gave up waiting left nothing behind')

def past(a, b):
    """A10: a file and a folder as they were, on both machines, and nothing else touched."""
    d = a.path/'past \u00e4\u6f22'; (d/'in').mkdir(parents=True); name = d.name
    (d/'file').write_text('one'); (d/'in'/'x').write_text('x'); (d/'other').write_text('other'); first = a.sync()
    (d/'file').write_text('two, longer'); (d/'in'/'x').unlink(); (d/'in').rmdir(); a.sync()
    code, r = a.run('history', f'{name}/file'); assert code == 0 and [v['size'] for v in r['versions']] == [11, 3] and r['versions'][1]['from'] <= first < r['versions'][1]['until'], r
    # What was written just before is older than the restore, not newer. No sync in between.
    (d/'file').write_text('three'); code, r = a.run('restore', f'{name}/file', first); assert code == 0, r
    assert (d/'file').read_text() == 'one' and not (d/'in').exists()
    code, r = b.run('wait', r['rev']); assert code == 0 and (b.path/name/'file').read_text() == 'one'
    assert 5 in [v['size'] for v in a.run('history', f'{name}/file')[1]['versions']] # A9
    code, r = b.run('restore', f'{name}/in', first, '--to', f'{name}/copy'); assert code == 0, r
    assert (b.path/name/'copy'/'x').read_text() == 'x' and not (b.path/name/'in').exists() and (b.path/name/'other').read_text() == 'other'
    assert a.run('wait', r['rev'])[0] == 0 and (d/'copy'/'x').read_text() == 'x'
    code, r = a.run('restore', f'{name}/nowhere', first); assert code == 1 and 'error' in r, r
    code, r = a.run('restore', f'{name}/file', 10 ** 9); assert code == 1 and 'error' in r, r
    assert (d/'file').read_text() == 'one'
    print('ok    A10: a file and a folder came back as they were, on both machines')

def slowly(m, ready, do, look, meanwhile, first=0):
    """Runs `do` in a program that loses its processor once the answer is there and before it can take it.
    Then `meanwhile`, and after that `look`, in the same program. `first`: requests of `do` before the one that is meant."""
    cpu = max(os.sched_getaffinity(0)); rest = os.sched_getaffinity(0) - {cpu}
    for t in os.listdir(f'/proc/{m.child()}/task'): os.sched_setaffinity(int(t), rest)
    said, say = os.pipe(); told, tell = os.pipe()
    program = os.fork()
    if program == 0:
        try:
            os.sched_setaffinity(0, {cpu}); os.stat(m.path); x = ready(); os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0)); os.write(say, b'r'); os.read(told, 1)
            x = do(x); os.write(say, b'd'); os.read(told, 1); os.write(say, str(look(x)).encode())
        except BaseException as e: os.write(say, repr(e).encode())
        os._exit(0)
    hogs = []; mount = m.child(); turns = lambda: Path(f'/proc/{program}/schedstat').read_text().split()[2]
    def stop_hog():
        while hogs: os.kill(hogs[0], 9); os.waitpid(hogs.pop(0), 0)
    try:
        x = os.read(said, 1); assert x == b'r', x + os.read(said, 1000)
        os.kill(mount, signal.SIGSTOP); os.write(tell, b'g')
        for n in range(first + 1):
            time.sleep(.3)
            # Against each of these the program gets a 30,000th of the time. With a single one Linux would let it begin.
            for _ in range(6):
                hogs.append(os.fork())
                if hogs[-1] == 0:
                    os.sched_setaffinity(0, {cpu}); os.nice(-20)
                    while True: pass
            time.sleep(.3); before = turns(); os.kill(mount, signal.SIGCONT); time.sleep(.5)
            if n < first: os.kill(mount, signal.SIGSTOP); time.sleep(.1); stop_hog()
        rev = meanwhile(); assert turns() == before, 'the program got its processor too soon'
        stop_hog(); x = os.read(said, 1); assert x == b'd', x + os.read(said, 1000)
        code, r = m.run('wait', rev); assert code == 0, r
        os.write(tell, b'l'); return os.read(said, 1000).decode()
    finally:
        os.kill(mount, signal.SIGCONT); stop_hog(); os.kill(program, 9); os.waitpid(program, 0)
        for fd in (said, say, told, tell): os.close(fd)

def raced(a, b):
    """B7, B12: news that Linux hears between an answer and the moment that the program takes it.
    Linux 6.12.36 and later get SETATTR right by themselves."""
    def grown(name):
        def go():
            until = time.monotonic() + 10
            while not (b.path/name).exists(): assert time.monotonic() < until; time.sleep(.05)
            with open(b.path/name, 'a') as f: f.write('longer')
            rev = b.sync(); time.sleep(1); return rev
        return go
    def new(name):
        (b.path/name).parent.mkdir(exist_ok=True); (b.path/name).write_text('old'); assert a.run('wait', b.sync())[0] == 0
    size = lambda name: lambda x: os.stat(a.path/name).st_size
    os.listdir(a.path); bad = {}
    def case(what, want, name, ready, do, look, first=0):
        got = slowly(a, ready, do, look, grown(name), first)
        if got != str(want): bad[what] = got
    new('times'); case('SETATTR', 9, 'times', lambda: os.open(a.path/'times', os.O_RDWR), lambda fd: os.utime(fd, (1, 1)), size('times'))
    new('link'); case('LINK', 9, 'link', lambda: os.stat(a.path/'link'), lambda x: os.link(a.path/'link', a.path/'link2'), size('link'), 1)
    new('seen'); case('LOOKUP', 9, 'seen', lambda: None, lambda x: os.stat(a.path/'seen'), size('seen'))
    new('folder/listed'); case('READDIRPLUS', 9, 'folder/listed', lambda: os.open(a.path/'folder', os.O_RDONLY), lambda fd: os.listdir(fd), size('folder/listed'))
    case('MKNOD', 6, 'made', lambda: None, lambda x: os.mknod(a.path/'made'), size('made'), 1)
    assert not bad, f'old attributes stay: {bad}'
    print('ok    B7, B12: news between an answer and the program that waits for it')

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

def away(a, b):
    """A server that ends every connection at once is asked less and less often, but at once when the
    machine has a new address. The log stays short."""
    tries = []; door = socket.create_server(('127.0.0.1', 0))
    def accept():
        with contextlib.suppress(OSError):
            while True: c, _ = door.accept(); tries.append(time.monotonic()); c.close()
    threading.Thread(target=accept, daemon=True).start()
    base = a.path.parent; path = base/'away'; path.mkdir(); state = base/'away-state'; state.mkdir(); log = open(base/'away.log', 'w+')
    g = subprocess.Popen([ROSFS, 'mount', f'ws://127.0.0.1:{door.getsockname()[1]}/x', str(path), '--state', str(state), '--token', a.args[7]], stderr=log)
    address = ['10.99.99.99/32', 'dev', 'lo']
    try:
        time.sleep(15); gaps = [y - x for x, y in zip(tries, tries[1:])]
        assert 4 <= len(tries) <= 12 and max(gaps) > 2, gaps
        waiting = tries[-1] + max(gaps) / 2 - time.monotonic()
        if waiting < 0: # the next try is near: let it pass
            n = len(tries)
            while len(tries) == n: time.sleep(.01)
        n = len(tries); start = time.monotonic(); subprocess.run(['ip', 'addr', 'add', *address], check=True)
        while len(tries) == n and time.monotonic() < start + 2: time.sleep(.01)
        took = tries[-1] - start; assert len(tries) > n and took < .5, (took, len(tries) - n)
        log.flush(); lines = Path(log.name).read_text().count('no connection'); assert 1 <= lines <= 6, lines
    finally:
        subprocess.run(['ip', 'addr', 'del', *address]); subprocess.run(['umount', '-l', path]); g.wait(20); door.close()
    print(f'ok    {n} tries in {tries[n - 1] - tries[0]:.0f} s, gaps up to {max(gaps):.1f} s, {lines} lines of log; one {took*1000:.0f} ms after a new address')

def jumps(a, b, n=8):
    """B8: whenever the wall clock is set, as after a pause, the mount connects anew at once, also if nobody asks it for anything."""
    slowest = 0
    for i in range(n):
        time.sleep(1 + i / n); before = a.wire.dials; begin = time.monotonic()
        time.clock_settime(time.CLOCK_REALTIME, time.time() + (5 if i % 2 == 0 else -5))
        while a.wire.dials == before and time.monotonic() < begin + 5: time.sleep(.002)
        slowest = max(slowest, time.monotonic() - begin)
    assert slowest < .3, slowest
    (b.path/'jumps').write_text('x'); assert a.run('wait', b.sync())[0] == 0
    print(f'ok    B8: the wall clock was set {n} times, and the mount connected anew after {slowest * 1000:.0f} ms at most')

def slept(a, b, n=8):
    """B8: a machine that slept says nothing it knew before, not even to the second of several requests that came together."""
    base = a.path.parent; lib = base/'asleep.so'; flag = base/'asleep'
    subprocess.run(['cc', '-shared', '-fPIC', '-o', lib, Path(__file__).parent/'asleep.c', '-ldl'], check=True)
    os.environ.update(LD_PRELOAD=str(lib), ASLEEP=str(flag))
    try: c = Mount(a.wire.url, a.args[7], base, 'slept')
    finally: del os.environ['LD_PRELOAD']
    ps = []
    try:
        for i in range(n): (b.path/f'slept{i}').write_text('old')
        assert c.run('wait', b.sync())[0] == 0; os.listdir(c.path)
        # Linux forgets the files, the mount process knows them.
        os.sync(); Path('/proc/sys/vm/drop_caches').write_text('2'); time.sleep(.5); a.wire.silent = True
        for i in range(n): (b.path/f'slept{i}').write_text('longer')
        b.sync(); os.kill(c.child(), signal.SIGSTOP)
        ps = [subprocess.Popen(['stat', '-c', '%s', c.path/f'slept{i}'], stdout=subprocess.PIPE, text=True) for i in range(n)]
        time.sleep(1); flag.touch(); os.kill(c.child(), signal.SIGCONT)
        time.sleep(3); early = sum(p.poll() is not None for p in ps); a.wire.silent = False
        got = sorted(int(p.communicate(timeout=20)[0]) for p in ps)
        # The first may have been answered before it slept.
        assert early <= 1 and got[1:] == [6] * (n - 1), (early, got)
    finally: a.wire.silent = False; c.stop()
    assert c.audit()
    print(f'ok    B8: {n} requests at once, the machine slept after the first, and the others waited for the news')

def twice(a, b):
    """B7: on an old Linux attributes that came with a name are asked for once more, on a new one they are not."""
    assert a.status()['careful'] == OLD and ('asks twice' in a.said()) == OLD, a.said()
    (b.path/'twice').write_text('x'); assert a.run('wait', b.sync())[0] == 0
    os.listdir(a.path); ino = os.stat(a.path/'twice').st_ino; time.sleep(.2)
    tape = Path(a.args[9]).read_bytes(); at = asked = 0
    while at < len(tape):
        kept, _, _, kind = struct.unpack_from('<IIQB', tape, at)
        asked += kind == 1 and struct.unpack_from('<IQQ', tape, at + 21)[::2] == (3, ino); at += 17 + kept
    assert (asked > 0) == OLD, asked
    print('ok    B7: this Linux', 'asks twice' if OLD else 'finds old answers by itself')

def leaving(a, b):
    """A8, A6: whoever leaves with nothing unsent says goodbye, and nobody waits long for that. With something unsent it doesn't."""
    base = a.path.parent
    def byes(m):
        tape = Path(m.args[9]).read_bytes(); at = n = 0
        while at < len(tape):
            kept, _, _, kind = struct.unpack_from('<IIQB', tape, at); n += kind == 6 and tape[at + 17] == 8; at += 17 + kept
        return n
    def unmount(m):
        t = time.monotonic(); code, r = m.run('unmount'); assert code == 0, r
        m.guard.wait(.5); return time.monotonic() - t
    c = Mount(a.wire.url, a.args[7], base, 'leaving'); c.wire = a.wire
    try:
        (c.path/'leaving').write_text('one'); c.sync(); quick = unmount(c); assert byes(c) == 1 and quick < .5, (byes(c), quick)
        # The same machine comes back, and what it had was not forgotten.
        c.start(); assert (c.path/'leaving').read_text() == 'one'
        a.wire.packs.uploads = False; big = os.urandom(3 << 20); (c.path/'leaving').write_bytes(big); time.sleep(.3)
        assert c.status()['unsent'] > 0; quick = max(quick, unmount(c)); assert byes(c) == 1 and quick < .5, (byes(c), quick)
        a.wire.packs.uploads = True; c.start(); assert b.run('wait', c.sync())[0] == 0 and (b.path/'leaving').read_bytes() == big
        a.wire.silent = True; slow = unmount(c); assert byes(c) == 2 and slow < 1.5, (byes(c), slow)
    finally: a.wire.silent = False; a.wire.packs.uploads = True; c.stop()
    print(f'ok    A6, A8: goodbye with nothing unsent only, after {quick * 1000:.0f} ms, or {slow:.1f} s if the server is silent')

def lean(a, b):
    """What went up and down through the threads doesn't stay in memory."""
    n = 600; first = a.memory()
    for i in range(n): (a.path/f'lean{i}').write_bytes(os.urandom(1 << 20))
    assert b.run('wait', a.sync())[0] == 0; before = b.memory(); most = left = 0
    # Twice: how much glibc would keep is chance.
    for part in range(2):
        todo = list(range(part * n // 2, (part + 1) * n // 2))
        def read():
            while todo:
                with contextlib.suppress(IndexError): i = todo.pop(); assert len((b.path/f'lean{i}').read_bytes()) == 1 << 20
        ts = [threading.Thread(target=read) for _ in range(24)]
        for t in ts: t.start()
        for t in ts: t.join()
        most = max(most, b.memory() - before); time.sleep(4); left = max(left, b.memory() - before)
    more = a.memory() - first
    assert most < 150 and more < 40 and left < 25, (first, before, most, more, left)
    print(f'ok    {n} MiB written and loaded, {most} MiB more in memory, and {more} and {left} soon after')

def unreadable(a, b):
    """F7, F2: with a journal it can't read, the mount ends with an error and leaves the journal as it is."""
    a.sync(); a.stop()
    state = Path(a.args[5]); j = max(state.glob('j*'), key=lambda p: int(p.name[1:]))
    good = j.read_bytes(); bad = b'\xff' * 64 + good[64:]; j.write_bytes(bad)
    g = subprocess.run(a.args, stderr=subprocess.PIPE, text=True, timeout=20)
    assert g.returncode == 1 and j.read_bytes() == bad and 'journal' in g.stderr and not a.mounted(), g.stderr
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

def woken(a, b):
    """F2: the same for a request that had to wait, and ends the process when its turn has come."""
    f = open(b.path/'open', 'w')
    for n in range(2):
        # Not loaded on b, so whoever looks into it waits for the server.
        (a.path/f'deep{n}').mkdir(); (a.path/f'deep{n}'/'beside').write_text('x'); assert b.run('wait', a.sync())[0] == 0
        before = b.said().count('rosfs: ready'); start = time.monotonic()
        try: os.stat(b.path/f'deep{n}'/'fault-woken'); got = 0
        except OSError as e: got = e.errno
        took = time.monotonic() - start; begun = b.said().count('rosfs: ready') - before
        assert (got, begun) == (5, 2) and took < 5, (got, begun, took, b.said()[-600:])
        f.write('x'); f.flush(); assert (b.path/f'deep{n}'/'beside').read_text() == 'x' and (b.path/'open').read_text() == 'x' * (n + 1)
    print('ok    F2: a request that is deadly once it was woken is one error, and an open file goes on')

def stuck(a, b):
    """F4: a disk that never answers a read. The guard ends the process, and the next one has the answer."""
    with open(a.path/'disk', 'wb') as f: f.write(b'x' * 100000)
    with open(a.path/'disk', 'rb') as f: os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    flag = Path('/run/rosfs-fault-disk'); flag.touch(); got = []
    try:
        t = threading.Thread(target=lambda: got.append((a.path/'disk').read_bytes())); start = time.monotonic(); t.start(); time.sleep(5)
    finally: flag.unlink()
    (a.path/'beside').write_text('x'); assert not got # one stuck read holds up nobody else
    t.join(40); took = time.monotonic() - start
    assert got == [b'x' * 100000] and 'a request has waited for' in a.said() and 15 < took < 30, (len(got), took, a.said())
    print(f'ok    F4: a read stuck on the disk was answered after {took:.0f} s, by the next process')

def lost(a, b):
    """F2: a read whose contents are never where they should be costs one program an error, a minute after it began, also if it begins anew with
    another mount process. Nobody else notices, and the mount doesn't work itself to death."""
    (a.path/'known').write_text('known'); f = os.open(a.path/'mine', os.O_RDWR | os.O_CREAT | os.O_DIRECT); room = mmap.mmap(-1, 4096); room[:] = b'm' * 4096
    assert os.pwrite(f, room, 0) == 4096; g = os.open(a.path/'mine', os.O_RDONLY | os.O_DIRECT); flag = Path('/run/rosfs-fault-lost'); deadly = Path('/run/rosfs-fault-again')
    def read(got):
        start = time.monotonic(); page = mmap.mmap(-1, 4096)
        try: n = os.preadv(g, [page], 0); assert page[:] == b'm' * 4096; got.append((n, time.monotonic() - start))
        except OSError as e: got.append((e.errno, time.monotonic() - start))
    def one(): got = []; t = threading.Thread(target=read, args=(got,)); t.start(); return got, t
    def used(): x = Path(f'/proc/{a.child()}/stat').read_text().rsplit(')', 1)[1].split(); return (int(x[11]) + int(x[12])) / os.sysconf('SC_CLK_TCK')
    def others():
        """How long somebody else waited, at most."""
        most = 0
        for i, what in enumerate([lambda: os.stat(a.path), lambda: os.path.exists(a.path/f'nowhere{random.random()}'), lambda: (a.path/'beside').write_text('x'), a.status]):
            t = time.monotonic(); what(); most = max(most, time.monotonic() - t)
        return most
    try:
        # It finds them in the end.
        flag.touch(); got, t = one(); time.sleep(1); assert not got; flag.unlink(); t.join(5); assert got and got[0][0] == 4096, got
        flag.touch(); start = time.monotonic(); began = used(); got, t = one(); most = 0
        while time.monotonic() - start < 30: most = max(most, others()); time.sleep(.2)
        work = used() - began; before = a.said().count('rosfs: ready'); assert not got and most < 1 and work < 10, (got, most, work)
        os.kill(a.child(), signal.SIGKILL)
        while a.said().count('rosfs: ready') == before: time.sleep(.05)
        while t.is_alive() and time.monotonic() - start < 130: most = max(most, others()); time.sleep(.2)
        assert got and got[0][0] == errno.EIO and 55 < got[0][1] < 66 and most < 5, (got, most); took = got[0][1]
        # F2: two processes die of the same request when its turn comes again, the third refuses it.
        deadly.touch(); before = a.said().count('rosfs: ready'); got, t = one(); t.join(20); begun = a.said().count('rosfs: ready') - before
        assert got and got[0][0] == errno.EIO and begun == 2, (got, begun)
    finally: flag.unlink(missing_ok=True); deadly.unlink(missing_ok=True)
    got, t = one(); t.join(10); assert got and got[0][0] == 4096, got; [os.close(x) for x in (f, g)]
    print(f'ok    F2: contents that are never found: an error after {took:.0f} s, over two processes; others waited {most:.2f} s at most, and it took {work:.1f} s of processor in 30 s')

def hopeless(a, b):
    """F2, F5: if no process lasts, programs get errors, the status says why, and `retry` brings all back."""
    f = open(a.path/'kept', 'w'); f.write('before'); f.flush(); (a.path/'sub').mkdir()
    flag = Path('/run/rosfs-fault-end'); flag.touch(); start = time.monotonic()
    def error(what):
        try: what(); return 0
        except OSError as e: return e.errno
    try:
        # Each process serves for 2 s, so Linux goes on learning until the last one ends.
        known = [lambda: os.listdir(a.path), lambda: os.stat(a.path/'sub'), lambda: (a.path/'kept').read_text()]; n = 0
        while error(lambda: os.stat(a.path/f'nowhere{n}')) != 5:
            assert time.monotonic() - start < 100; n += 1
            for what in known: error(what)
            time.sleep(.02)
        took = time.monotonic() - start; assert 50 < took < 80, took
        # Nothing of what Linux knew is shown any more, and nothing is taken.
        time.sleep(1)
        for i, what in enumerate(known + [lambda: os.write(f.fileno(), b'x'), lambda: (a.path/'other').write_text('x')]):
            assert error(what) == 5, i
        code, s = a.run('status'); assert code == 1 and s['healthy'] is False and 'a planted fault' in s['error'], s
        assert a.mounted()
    finally: flag.unlink()
    # What was planted ended both.
    for m in (a, b): code, r = m.run('retry'); assert code == 0, r
    f.write(' and after'); f.flush(); rev = a.sync(); assert b.run('wait', rev)[0] == 0
    assert (b.path/'kept').read_text() == 'before and after' == (a.path/'kept').read_text() and a.status()['healthy']
    print(f'ok    F2, F5: no process lasted: errors after {took:.0f} s, the status has the reason, all well after `retry`')

def late(a, b):
    """B8: a dial that takes so long that the next one is wanted (a slow name server, a machine that slept).
    What it brings must not get in the way of that one."""
    flag = Path('/run/rosfs-fault-dial'); flag.touch()
    try: before = a.wire.dials; a.wire.cut(); a.wire.up = True; time.sleep(24); assert not a.status()['current']
    finally: flag.unlink()
    until = time.monotonic() + 15
    while not a.status()['current']: assert time.monotonic() < until, a.said(); time.sleep(.1)
    (a.path/'late').write_text('x'); assert b.run('wait', a.sync())[0] == 0 and (b.path/'late').read_text() == 'x'
    time.sleep(3); assert a.status()['current'] and a.wire.dials - before == 2, (a.wire.dials - before, a.said())
    print('ok    B8: one late dial, one good one, and no third')

def burst(a, b, n=120):
    """Writes that waited for the connection come all at once, more than a journal file holds. None is lost, no process ends."""
    first = a.said().count('rosfs: ready'); bad = []
    # Open before the cut: so it's the writes that wait, not the lookups.
    fs = [open(a.path/f'burst{i}', 'wb', buffering=0) for i in range(n)]; a.sync()
    a.wire.cut(); time.sleep(.3)
    def write(i):
        try:
            with fs[i] as f: assert f.write(bytes([i]) * 1048576) == 1048576
        except OSError as e: bad.append((i, e))
    ts = [threading.Thread(target=write, args=(i,)) for i in range(n)]
    for t in ts: t.start()
    time.sleep(2); a.wire.up = True
    for t in ts: t.join()
    assert not bad and a.said().count('rosfs: ready') == first, (bad[:3], a.said()[-500:])
    assert b.run('wait', a.sync())[0] == 0
    for i in range(n): assert (b.path/f'burst{i}').read_bytes() == bytes([i]) * 1048576
    print(f'ok    A2, F2: {n} writes of 1 MiB at once after a lost connection')

def full(a, b):
    for space, least in (320, 40), (448, 100): fill(a, b, space, least)

def fill(a, b, space, least):
    """E4, A5, A8: nothing gets into the cloud until the disk is full. Writes fail with "no space", but
    what makes room works, a page that is lost is no success, and afterwards everything arrives."""
    base = a.path.parent; path = base/f'small{space}'
    few = subprocess.run([ROSFS, 'mount', a.wire.url, '/', '--state', '/', '--token', a.args[7], '--space', '1000'], capture_output=True, text=True)
    assert few.returncode == 2 and 'at least' in few.stderr, few
    cold = os.urandom(40 << 20); (b.path/'cold').write_bytes(cold); rev = b.sync()
    c = Mount(a.wire.url, a.args[7], base, path.name, '--space', str(space << 20)); c.wire = a.wire
    try:
        with open(path/'map', 'wb') as f: f.write(bytes(8192))
        (path/'old').write_text('old'); c.sync(); first = c.said().count('rosfs: ready')
        a.wire.packs.uploads = False; written = 0; error = 0
        with open(path/'big', 'wb', buffering=0) as f:
            until = time.monotonic() + 150
            while time.monotonic() < until and not error:
                try: written += f.write(os.urandom(1 << 20))
                except OSError as e: error = e.errno
        assert error == 28 and written > least << 20, (error, written, c.status())
        # E1: what isn't here can still be read.
        assert c.run('wait', rev)[0] == 0 and (path/'cold').read_bytes() == cold
        # Changes without contents still work, however many.
        for i in range(2000): os.rename(path/'old', path/'new'); os.rename(path/'new', path/'old')
        (path/'old').unlink()
        f = open(path/'map', 'r+b'); m = mmap.mmap(f.fileno(), 8192); m[0:4] = b'lost' # closing it would tell this program
        try: code, r = c.run('sync')
        except subprocess.TimeoutExpired: code, r = None, 'it waits until everything is saved, and that will never be'
        assert code == 1 and 'mapped' in r['error'], r
        assert (path/'big').stat().st_size == written and c.status()['unsent'] > 0
        os.kill(c.child(), signal.SIGKILL) # F3: with a full disk, too
        assert not (path/'old').exists()
        assert c.said().count('rosfs: ready') == first + 1, c.said()
        a.wire.packs.uploads = True
        rev = c.sync(); (path/'after').write_text('after'); m[0:4] = b'kept'; rev = c.sync()
        assert b.run('wait', rev)[0] == 0
        assert (b.path/'big').read_bytes() == (path/'big').read_bytes() and (b.path/'after').read_text() == 'after' and (b.path/'map').read_bytes()[:4] == b'kept' and not (b.path/'old').exists()
        m.close(); f.close()
    finally: a.wire.packs.uploads = True; c.stop()
    assert c.audit()
    print(f'ok    E4, A5, A8: {space} MiB are full after {written >> 20} MiB, then renames and removals work, a lost page is an error, and all arrives')

# In a process of its own: whoever starts another program gives it its open files, and Linux writes their pages when that closes them.
PAGES = """import mmap, os, sys
all = [mmap.mmap(os.open(x, os.O_RDWR), 16384) for x in sys.argv[1:]]
for x in all: x[0] = x[0]; x.flush()
print(flush=True)
sys.stdin.readline()
for x in all: x[0:4] = b'page'
print(flush=True)
sys.stdin.readline()
for x in all:
    try: x.flush(); print(0, flush=True)
    except OSError as e: print(e.errno, flush=True)"""
def old(a, b):
    """C2, A5: the mount process dies, and Linux still has a changed page of a file that is another one by now."""
    if not a.wire: return
    for name in 'old', 'same': (b.path/name).write_bytes(b'1' * 16384)
    assert a.run('wait', b.sync())[0] == 0
    p = subprocess.Popen([sys.executable, '-c', PAGES, a.path/'old', a.path/'same'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def go(): p.stdin.write('\n'); p.stdin.flush()
    p.stdout.readline(); a.sync(); go(); p.stdout.readline()
    a.wire.cut(); (b.path/'old').write_bytes(b'2' * 16384); b.sync()
    os.kill(a.child(), signal.SIGKILL); a.wire.up = True; go()
    told = [int(p.stdout.readline()) for _ in range(2)]; p.wait(); code, r = a.run('sync')
    # F5: the new process says `current` when Linux has nothing any more that is older.
    assert a.run('wait')[0] == 0 and b.run('wait', a.sync())[0] == 0
    for m in a, b:
        assert (m.path/'old').read_bytes() == b'2' * 16384, 'a page of the old one is in the new one'
        assert (m.path/'same').read_bytes() == b'page' + b'1' * 16380
    assert told == [errno.EIO, 0] and code != 0, (told, code, r)
    print('ok    C2, A5: after a crash an old page doesn\'t get into a newer file, its program hears of it, and other pages arrive')

def cached(a, b, files=3000, large=256):
    """H2: what was read once is read again without a word to the server or the bucket, about as fast as from ext4. When the
    folder was mounted anew, from our own cache about as fast as ext4 from the disk: only the names are asked for."""
    here = a.path.parent/'cached'; there = b.path/'cached'; mine = a.path/'cached'; size = 0
    for d in [root/f'{i}' for root in (here, there) for i in range(50)]: d.mkdir(parents=True)
    for i in range(files):
        data = os.urandom(i * 7919 % 32768); size += len(data)
        for root in here, there: (root/f'{i % 50}'/f'{i}').write_bytes(data)
    with open(here/'large', 'wb') as f:
        for _ in range(large): f.write(os.urandom(1 << 20))
    shutil.copyfile(here/'large', there/'large'); assert a.run('wait', b.sync())[0] == 0
    room = bytearray(1 << 20)
    def small(root):
        start = time.monotonic(); n = 0
        for f in (f for d in os.scandir(root) if d.is_dir() for f in os.scandir(d.path)):
            with open(f.path, 'rb', buffering=0) as x: n += len(x.read(os.fstat(x.fileno()).st_size + 1))
        assert n == size, (root, n, size); return time.monotonic() - start
    def whole(root):
        start = time.monotonic(); n = 0
        with open(root/'large', 'rb', buffering=0) as x:
            while got := x.readinto(room): n += got
        assert n == large << 20, (root, n); return time.monotonic() - start
    def read(tries):
        """How long each takes here and on ext4: the best try, because others use the machine too."""
        both = [(min(look(mine) for _ in range(tries)), min(look(here) for _ in range(tries))) for look in (small, whole)]
        assert subprocess.run(['diff', '-r', here, mine]).returncode == 0; return both
    def drop(): os.sync(); Path('/proc/sys/vm/drop_caches').write_text('3')
    asked = lambda: (a.wire.asked, a.wire.packs.asked)
    before = asked(); read(1); assert asked()[1] > before[1], 'nothing was loaded, so this shows nothing'
    before = asked(); again = read(5); assert asked() == before, (before, asked())
    a.stop(); a.start(); drop(); before = asked(); anew = read(1); after = asked()
    assert after[1] == before[1] and after[0] - before[0] < 1000, (before, after)
    # Measured on a quiet box: 1.2 to 1.6 times ext4 for the small files, the rest 1.0 to 1.4.
    assert all(ours < 3 * ext4 for ours, ext4 in again + anew), (again, anew)
    show = lambda both: ' and '.join(f'{ours * 1000:.0f} ms (ext4 {ext4 * 1000:.0f})' for ours, ext4 in both)
    print(f'ok    H2: {files} files and one of {large} MiB again: {show(again)}, nothing asked. Mounted anew: {show(anew)}, only the names asked')

def seen(a, b):
    """H3: from `close`, a rename or a removal until programs on the other machine have it, contents included."""
    kinds = ['new', 'replaced', 'appended', 'renamed', 'removed']; said = []
    # One after the other, and in the midst of others: then the oldest change waits up to a second for a push. DESIGN,
    # section 7, has the times for a server that is 20 ms away. Here nothing is, and a second more has to show. Far away
    # one slow push is a tenth of 200 changes, so there it takes more of them.
    for way, changes, limit in ('alone', 100, 1.0), ('among others', 200, 1.5) if a.wire else ('among others', 1000, 2.0):
        here, there = (m.path/f'seen {way}' for m in (a, b)); here.mkdir(); names, times, jobs = {}, {}, []
        had, more = ([os.urandom(100 + i * step % 65536) for i in range(changes)] for step in (7919, 104729))
        for i in range(changes):
            if i % 5: (here/f'{i}').write_bytes(had[i])
        assert b.run('wait', a.sync())[0] == 0
        for i in range(changes): assert not i % 5 or (there/f'{i}').read_bytes() == had[i]
        want = [had[i] * (i % 5 == 2) + more[i] for i in range(changes)]; began = mp.Array('d', changes, lock=False)
        def change(i):
            kind, p = kinds[i % 5], here/f'{i}'
            if kind in ('new', 'appended'):
                with open(p, 'ab', buffering=0) as f: f.write(more[i]); began[i] = time.monotonic()
                return
            if kind == 'replaced': (here/f'{i}~').write_bytes(more[i])
            began[i] = time.monotonic()
            if kind == 'removed': p.unlink()
            elif kind == 'renamed': p.rename(here/f'{i} now')
            else: (here/f'{i}~').rename(p)
        def shows(i):
            kind, p = kinds[i % 5], there/f'{i}'
            if kind == 'removed': return not p.exists()
            if kind == 'renamed': return (there/f'{i} now').exists() and not p.exists()
            return p.exists() and p.stat().st_size == len(want[i])
        def read(i):
            if i % 5 < 3: assert (there/f'{i}').read_bytes() == want[i], f'{i} has something else'
            times[i] = time.monotonic() - began[i]
        def until(done):
            end = time.monotonic() + 120
            while not done():
                for i in range(changes):
                    if began[i] and i not in names and shows(i): names[i] = 1; jobs.append(readers.submit(read, i))
                time.sleep(.001); assert time.monotonic() < end, sorted(set(range(changes)) - set(times))
                for j in jobs: j.done() and j.result()
        with ThreadPoolExecutor(32) as readers:
            if way == 'alone':
                for i in range(changes): change(i); until(lambda: i in times)
            else:
                p = mp.Process(target=lambda: [(change(i), time.sleep(.05)) for i in range(changes)]); p.start()
                until(lambda: len(times) == changes); p.join(); assert p.exitcode == 0
        t = sorted(times.values()); most = t[changes * 95 // 100 - 1]
        said.append(f'{way} half within {t[changes // 2]:.2f} s, 95 of 100 within {most:.2f} s, all within {t[-1]:.2f} s')
        assert most < limit, (said, {k: round(max(times[i] for i in range(n, changes, 5)), 2) for n, k in enumerate(kinds)})
    print(f'ok    H3: {"; ".join(said)}')

def locks(a, b):
    """D6: between programs on one mount, not across machines."""
    def other(m, how):
        """What another program gets that wants all of the file, at once."""
        return subprocess.run([sys.executable, '-c', f'import fcntl, sys\ntry: fcntl.{how}(open(sys.argv[1], "r+"), fcntl.LOCK_EX | fcntl.LOCK_NB); print("got it")\nexcept OSError as e: print(e.errno)', m.path/'lock'], capture_output=True, text=True).stdout.strip()
    f = open(a.path/'lock', 'w+'); f.write('x' * 100); f.flush(); assert b.run('wait', a.sync())[0] == 0
    for how, take in ('flock', lambda x: fcntl.flock(f, x)), ('lockf', lambda x: fcntl.lockf(f, x, 10, 50)):
        assert other(a, how) == 'got it', how
        take(fcntl.LOCK_EX | fcntl.LOCK_NB); got = other(a, how), other(b, how); take(fcntl.LOCK_UN)
        assert got == (str(errno.EAGAIN), 'got it'), (how, got)
        assert other(a, how) == 'got it', how
    f.close()
    print('ok    D6: a lock holds off other programs on this mount, none on the other machine')

def rights(a, b):
    """G5: a program in the folder runs as whoever starts it, and there are no devices."""
    a.path.parent.chmod(0o711); me = a.path/'me'; shutil.copy('/usr/bin/id', me); os.chown(me, 0, 0); os.chmod(me, 0o6755)
    assert b.run('wait', a.sync())[0] == 0
    for m in a, b:
        assert os.stat(m.path/'me').st_mode & 0o7777 == 0o6755
        for what in '-u', '-g':
            got = subprocess.run([m.path/'me', what], user=65534, group=65534, extra_groups=[], capture_output=True, text=True).stdout.strip()
            assert got == '65534', f'started by 65534 it runs as {got} ({what})'
    try: os.mknod(a.path/'null', stat.S_IFCHR | 0o666, os.makedev(1, 3)); assert False, 'a device was made'
    except PermissionError: pass
    print('ok    G5: a program that is root\'s, with the bit to run as root, runs as whoever starts it, and there are no devices')

def times(a, b):
    """D5: times to the nanosecond, owners and modes as in a normal folder, on both machines, after a kill, after a new mount,
    and on a machine that never saw them. Every step is done in the folder and in a normal one."""
    base = a.path.parent; base.chmod(0o755); a.path.chmod(0o755); OLD_T, T = 1_111_111_111_123_456_789, 1_222_222_222_987_654_321
    def at(p, t=T, **how): os.utime(p, ns=(t, t), **how)
    def into(p, *do, how=os.O_WRONLY):
        f = os.open(p, how | os.O_CREAT, 0o600)
        try: [x(f) for x in do]
        finally: os.close(f)
    def text(f): os.write(f, b'new' * 2000)
    def own(p, uid, gid, mode): os.chown(p, uid, gid); os.chmod(p, mode)
    def other(do):
        """As a user that isn't root."""
        was = os.getgroups(); os.setgroups([1000]); os.setegid(1000); os.seteuid(1000)
        try: do()
        finally: os.seteuid(0); os.setegid(0); os.setgroups(was)
    def page(p):
        with open(p, 'r+b') as f, mmap.mmap(f.fileno(), 0) as m: m[5:8] = b'map'
    steps = {
        'time': lambda d: at(d/'f'), 'before 1970': lambda d: at(d/'f', -1_500_000_001), 'after 2038': lambda d: at(d/'f', 13_600_000_000_999_999_999), 'now': lambda d: os.utime(d/'f'),
        'mode': lambda d: os.chmod(d/'f', 0o4751), 'owner': lambda d: os.chown(d/'f', 1234, 4_000_000_000), 'group': lambda d: os.chown(d/'f', -1, 77), 'link': lambda d: (at(d/'to', follow_symlinks=False), os.chown(d/'to', 8, 9, follow_symlinks=False)),
        'write': lambda d: into(d/'f', text), 'same bytes': lambda d: into(d/'f', lambda f: os.write(f, b'x')), 'nothing written': lambda d: into(d/'f', lambda f: os.write(f, b'')), 'opened': lambda d: into(d/'f', how=os.O_RDWR),
        'cut': lambda d: os.truncate(d/'f', 9), 'cut to what it was': lambda d: os.truncate(d/'f', 5000), 'emptied': lambda d: into(d/'f', how=os.O_WRONLY | os.O_TRUNC), 'empty emptied': lambda d: into(d/'empty', how=os.O_WRONLY | os.O_TRUNC),
        # The order that cp -p, tar and rsync have: written, and the time set while it is open.
        'write, time': lambda d: into(d/'f', text, lambda f: at(f)), 'time, write': lambda d: into(d/'f', lambda f: at(f), text), 'write, fsync, time': lambda d: into(d/'f', text, os.fsync, lambda f: at(f)), 'new': lambda d: into(d/'new', text, lambda f: at(f), lambda f: own(f, 5, 6, 0o4755)),
        'time, move': lambda d: (at(d/'f'), os.rename(d/'f', d/'sub'/'g')), 'over another': lambda d: os.rename(d/'f', d/'g'), 'second name': lambda d: os.link(d/'f', d/'h'), 'mapped, closed, time': lambda d: (page(d/'f'), at(d/'f')),
        'folder': lambda d: (own(d/'sub', 3, 4, 0o2750), at(d/'sub')), 'folder, new in it': lambda d: (at(d/'sub'), (d/'sub'/'n').touch()), 'folder, less in it': lambda d: os.unlink(d/'sub'/'in'), 'folder, written in it': lambda d: into(d/'sub'/'in', text), 'folder moved': lambda d: os.rename(d/'sub', d/'sub2'),
        'owner goes, and the right to run as him': lambda d: (os.chmod(d/'f', 0o6755), os.chown(d/'f', 7, 7)), 'another writes, and so it goes': lambda d: (os.chmod(d/'f', 0o6777), other(lambda: into(d/'f', text))),
        "another's time": lambda d: (os.chmod(d/'f', 0o666), other(lambda: at(d/'f'))), "another's now": lambda d: (os.chmod(d/'f', 0o666), other(lambda: os.utime(d/'f'))), 'another gives it away': lambda d: (own(d/'f', 1000, 1000, 0o644), other(lambda: os.chown(d/'f', 0, 0))), "a group's folder": lambda d: (own(d/'sub', 0, 5, 0o2777), other(lambda: ((d/'sub'/'x').mkdir(), (d/'sub'/'y').touch())))}
    def made(d):
        (d/'sub').mkdir(parents=True); (d/'f').write_bytes(b'x' * 5000); (d/'g').write_text('g'); (d/'empty').touch(); (d/'sub'/'in').write_text('in'); os.symlink('f', d/'to')
        for p in d/'f', d/'g', d/'empty', d/'sub'/'in', d/'sub', d: at(p, OLD_T)
        at(d/'to', OLD_T, follow_symlinks=False)
    def seen(top):
        """All that `stat` says of each file, and that lasts."""
        got = {}
        for p in [top, *top.rglob('*')]:
            s = p.lstat(); folder = stat.S_ISDIR(s.st_mode)
            got[str(p.relative_to(top))] = oct(s.st_mode), s.st_uid, s.st_gid, folder or s.st_nlink, folder or s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino
        return got
    def same(x, y, when): wrong = [(k, x.get(k), y.get(k)) for k in sorted({*x, *y}) if x.get(k) != y.get(k)]; assert not wrong, (when, len(wrong), wrong[:3])
    def step(name, d, start):
        """What it changed: a time that was set is the same in both folders, any other one is just new."""
        was = seen(d); time.sleep(.003); err = None
        try: steps[name](d)
        except OSError as e: err = e.errno
        now = seen(d); return err, {k: (*v[:5], v[5] if v[5] in (OLD_T, T) or abs(v[5] - start) > 600e9 else 'new', k in was and v[6] == was[k][6]) for k, v in now.items()}
    normal = base/'normal'; total = 0
    for top in 'sent', 'unsent':
        for name in steps: made(a.path/top/name); made(normal/top/name)
        if top == 'sent': assert b.run('wait', a.sync())[0] == 0; seen(b.path/top) # Linux there has all the old answers.
        for name in steps:
            start = time.time_ns(); got, want = step(name, a.path/top/name, start), step(name, normal/top/name, start); assert got[0] == want[0], (top, name, got[0], want[0]); same(got[1], want[1], f'{top}: {name}: here, and in a normal folder')
        assert b.run('wait', a.sync())[0] == 0; all_ = seen(a.path/top); total += len(all_); same(all_, seen(b.path/top), f'{top}: here, and on the other machine')
    all_ = {top: seen(a.path/top) for top in ('sent', 'unsent')}
    def still(m, when): [same(all_[top], seen(m.path/top), when) for top in all_]
    os.kill(a.child(), signal.SIGKILL); time.sleep(.5); still(a, 'after a kill')
    assert a.run('unmount')[0] == 0; a.guard.wait(20); a.start(); still(a, 'after a new mount')
    c = Mount(a.args[2], a.args[7], base, 'times'); c.wire = a.wire
    try: assert c.run('wait', a.sync())[0] == 0; still(c, 'on a machine that never saw them')
    finally: c.stop()
    print(f'ok    D5: after {len(steps)} ways to change a file or its folder, sent before or not, {total} files have the times, owners and modes they would have in a normal folder, on both machines, after a kill and a new mount')

def tools(a, b):
    """D5: programs that go by times find nothing to do on the other machine: rsync, tar, git, make."""
    base = a.path.parent; src = base/'tools'; quiet = ['-c', 'safe.directory=*', '-c', 'user.name=x', '-c', 'user.email=x']
    def run(*c, at=None): r = subprocess.run([str(x) for x in c], cwd=at, capture_output=True, text=True); assert r.returncode == 0, (c[:3], r.stdout[-300:], r.stderr[-300:]); return r.stdout
    def settle(x, y): assert y.run('wait', x.sync())[0] == 0
    (src/'in'/'odd \u00e4').mkdir(parents=True)
    for i in range(40): p = src/'in'/f'f{i}'; p.write_bytes(os.urandom(i * 900)); os.chown(p, i % 3 * 500, i % 2 * 7); p.chmod([0o644, 0o600, 0o4755][i % 3]); os.utime(p, ns=(0, 1_500_000_000_000_000_000 + i * 86_399_123_456_789))
    os.link(src/'in'/'f1', src/'hard'); os.symlink('in/f2', src/'soft'); os.utime(src/'soft', ns=(0, 10 ** 18 + 1), follow_symlinks=False)
    for p in src/'in'/'odd \u00e4', src/'in', src: os.utime(p, ns=(0, 10 ** 18 + 7))
    def rsync(m): return run('rsync', '-aHi', f'{src}/', m.path/'rsync').strip()
    assert rsync(a) != ''; again = rsync(a); assert again == '', again; settle(a, b); again = rsync(b); assert again == '', again
    run('tar', '-C', src, '--format=posix', '-cf', base/'tools.tar', '.'); (a.path/'tar').mkdir(); run('tar', '-C', a.path/'tar', '-xpf', base/'tools.tar'); run('cp', '-a', src, a.path/'cp'); settle(a, b)
    for m in a, b: run('tar', '-C', m.path/'tar', '-df', base/'tools.tar'); again = run('rsync', '-aHni', f'{src}/', m.path/'cp').strip(); assert again == '', again
    # git remembers what `stat` said of each file, and would have to read all that looks changed.
    repo = a.path/'repo'; shutil.copytree(src/'in', repo); run('git', *quiet, 'init', '-q', at=repo); time.sleep(1.1); run('git', *quiet, 'add', '-A', at=repo); run('git', *quiet, 'commit', '-qm', 'one', at=repo); settle(a, b)
    for m in a, b: changed = run('git', *quiet, 'diff-files', '--raw', at=m.path/'repo'); assert changed == '', changed
    d = a.path/'make'; d.mkdir(); n = 20
    (d/'Makefile').write_text(f'O=$(patsubst %,o/%.o,$(shell seq {n}))\nall: $(O)\n\tcat $^ > $@\no/%.o: %.c all.h | o\n\tcat $< all.h > $@; echo built $<\no:\n\tmkdir o\n'); (d/'all.h').write_text('h')
    for i in range(1, n + 1): (d/f'{i}.c').write_text(str(i))
    def make(m, want, when): out = run('make', '-sj4', at=m.path/'make'); assert out.count('built') == want and 'skew' not in out, (when, want, out)
    make(a, n, 'first'); make(a, 0, 'again'); settle(a, b); make(b, 0, 'on the other machine'); turns = 6
    for i in range(turns):
        x, y = (b, a) if i % 2 else (a, b); (x.path/'make'/f'{i + 1}.c').write_text(f'{i} changed'); make(x, 1, 'one changed'); settle(x, y); make(y, 0, 'on the other machine')
        settle(y, x); make(x, 0, 'back again')
    # Through one open file, the later times before anything of it is sent.
    with open(a.path/'make'/'9.c', 'ab', buffering=0) as f:
        for i in range(5): f.write(b'more'); make(a, 1, 'written through an open file'); make(a, 0, 'again')
        settle(a, b); make(b, 0, 'on the other machine, while it is open here')
    os.kill(b.child(), signal.SIGKILL); time.sleep(.5); make(b, 0, 'after a kill')
    print(f'ok    D5: rsync, tar, cp -a and git find nothing that differs, on either machine, and make built only what had changed in {turns} turns between them')

def reader(a, b):
    """A8, A7, G3: a mount whose user may only read. The right goes and comes back while programs run, on the same connection."""
    base = a.path.parent
    def tell(right): f = base/'tokens.new'; f.write_text(f'tok-write alice demo {right}\ntok-admin root * admin\n'); f.chmod(0o600); os.replace(f, base/'tokens')
    def allow(right):
        """Returns how long it took until both mounts knew."""
        tell(right); start = time.monotonic()
        while not all(m.status()['may_write'] == (right == 'write') for m in (a, b)): assert time.monotonic() < start + 20, a.status(); time.sleep(.05)
        return time.monotonic() - start
    def refused(what, *codes):
        try: what()
        except OSError as e: assert e.errno in (codes or (errno.EROFS,)), e; return
        assert False, 'a change went through'
    def write(f, data): os.pwrite(f, data, 0)
    home = a.path/'home'; home.mkdir(); (home/'f').write_text('before'); (home/'empty').mkdir()
    git = lambda m, *args: subprocess.run(['git', '-c', 'safe.directory=*', '-c', 'user.name=a', '-c', 'user.email=a@b', '-C', m.path/'home/repo', *args], capture_output=True, text=True)
    repo = home/'repo'; repo.mkdir(); (repo/'x').write_text('1\n')
    for args in ['init', '-q'], ['add', 'x'], ['commit', '-qm', 'x']: r = git(a, *args); assert r.returncode == 0, r.stderr
    (home/'page').write_bytes(b'p' * 8192)
    held = os.open(home/'f', os.O_RDWR); gone = os.open(home/'gone', os.O_RDWR | os.O_CREAT); os.write(gone, b'text'); os.unlink(home/'gone')
    page = open(home/'page', 'r+b'); m = mmap.mmap(page.fileno(), 8192)
    assert b.run('wait', a.sync())[0] == 0
    dials = [x.wire.dials for x in (a, b)]; took = allow('read')

    # Every kind of change fails, through an open file, too, and leaves nothing behind.
    for what in [
        lambda: write(held, b'x'), lambda: os.ftruncate(held, 0), lambda: write(gone, b'x'), lambda: (home/'new').write_text('x'), lambda: (home/'d').mkdir(), lambda: (home/'f').unlink(),
        lambda: (home/'empty').rmdir(), lambda: os.rename(home/'f', home/'g'), lambda: os.link(home/'f', home/'g'), lambda: os.symlink('f', home/'g'), lambda: os.chmod(home/'f', 0o600),
        lambda: os.utime(home/'f', (1, 1)), lambda: os.truncate(home/'f', 0),
    ]: refused(what)
    # Who only reads notices nothing.
    for x in a, b:
        assert (x.path/'home/f').read_text() == 'before' and sorted(os.listdir(x.path/'home')) == ['empty', 'f', 'page', 'repo']
        r = git(x, 'status', '--porcelain'); assert (r.returncode, r.stdout) == (0, ''), (r.stdout, r.stderr)
        r = git(x, 'log', '--oneline'); assert r.returncode == 0 and r.stdout.count('\n') == 1, r.stderr
    assert os.pread(gone, 9, 0) == b'text'
    r = git(a, 'commit', '--allow-empty', '-qm', 'y'); assert r.returncode != 0 and 'Read-only file system' in r.stderr, r.stderr
    s = a.status(); assert s['refused'] is None and s['unsent'] == 0 and s['current'] and s['stuck'] is None, s
    a.sync()
    # A page of a mapping can't be refused beforehand. Its program hears it from msync, and the next sync says it, too (A5).
    m[0:4] = b'lost'; refused(m.flush, errno.EROFS, errno.EIO)
    code, r = a.run('sync'); assert code != 0 and 'mapped' in r['error'], r
    a.sync()

    back = allow('write')
    write(held, b'after!'); (home/'new').write_text('new'); m[0:4] = b'kept'; m.flush()
    r = git(a, 'commit', '--allow-empty', '-qm', 'y'); assert r.returncode == 0, r.stderr
    assert b.run('wait', a.sync())[0] == 0
    assert (b.path/'home/f').read_text() == 'after!' and (b.path/'home/new').read_text() == 'new' and (b.path/'home/page').read_bytes()[:4] == b'kept'
    assert dials == [x.wire.dials for x in (a, b)], 'a new connection'

    # What was unsent when the right went is refused, and stays (A7).
    late = os.urandom(3_000_000); a.wire.packs.uploads = False
    try:
        (home/'late').write_bytes(late); time.sleep(1); assert a.status()['unsent'] > 0
        allow('read')
    finally: a.wire.packs.uploads = True
    start = time.monotonic()
    while not (s := a.status())['refused']: assert time.monotonic() < start + 60, s; time.sleep(.05)
    assert s['refused'].startswith('revoked') and s['unsent'] > 0 and s['may_write'] is False, s
    refused(lambda: (home/'more').write_text('x')); assert (home/'late').read_bytes() == late and not (b.path/'home/late').exists()
    code, r = a.run('sync'); assert code != 0, r
    tell('write')
    while not b.status()['may_write']: time.sleep(.05)
    refused(lambda: (home/'more').write_text('x')) # that is for the host program to decide
    assert a.run('retry')[0] == 0; assert b.run('wait', a.sync())[0] == 0
    assert (b.path/'home/late').read_bytes() == late and a.status()['refused'] is None; (home/'more').write_text('x')
    m.close(); page.close(); os.close(held); os.close(gone)
    print(f'ok    A8, A7: a mount that may only read refuses 13 kinds of change and reads as ever, git too; it knew after {took:.1f} s, and after {back:.1f} s that it may write again')

def quiet(a, b):
    """H1, F2: a download whose connection falls silent, before its first byte or in the middle, is asked for once more
    on a new one. When all of them are silent, the log says what a program waits for."""
    took = []
    for i, after in enumerate((0, 100_000)):
        data = os.urandom(6 << 20); (b.path/f'quiet{i}').write_bytes(data)
        assert a.run('wait', b.sync())[0] == 0
        a.wire.packs.after = after; a.wire.packs.hush = 1; start = time.monotonic()
        assert (a.path/f'quiet{i}').read_bytes() == data
        took.append(time.monotonic() - start); assert a.wire.packs.hush == 0 and 2 < took[-1] < 8, took
    lines = a.said().count('fell silent'); assert lines == 2, a.said()[-1000:]
    (b.path/'quiet2').write_bytes(data); assert a.run('wait', b.sync())[0] == 0
    before = a.said().count('a program has waited'); a.wire.packs.after = 0; a.wire.packs.hush = 1000
    p = subprocess.Popen(['cat', a.path/'quiet2'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(9); a.wire.packs.hush = 0; said = [l for l in a.said().splitlines() if 'a program has waited' in l][before:]
    assert 1 <= len(said) <= 3 and 'downloads' in said[0], said
    # The silent ones end by themselves.
    assert p.wait(60) == 0, a.said()[-1000:]
    print(f'ok    H1, F2: two downloads fell silent and took {took[0]:.1f} and {took[1]:.1f} s. The log: {said[0]}')

def untouched(a, b, rounds=80):
    """G5, B7: whoever is the first to touch a new mount gets in, also while others make names in its root. Linux starts
    with no rights at all for the root, and doesn't take the answer to its first question if it is told of a change meanwhile."""
    base = a.path.parent; base.chmod(0o755); a.path.chmod(0o755); a.sync(); stop = threading.Event(); made = [0]
    def make():
        while not stop.is_set():
            f = os.open(a.path/f'untouched{made[0] % 8}', os.O_CREAT | os.O_WRONLY); os.fsync(f); os.close(f)
            os.unlink(a.path/f'untouched{made[0] % 8}'); made[0] += 1
    t = threading.Thread(target=make); t.start(); refused = []
    try:
        for i in range(rounds):
            c = Mount(a.wire.url if a.wire else a.args[2], a.args[7], base, f'untouched{i}')
            try:
                p = os.fork()
                if p == 0:
                    try: os.setgroups([]); os.setgid(65534); os.setuid(65534); os.listdir(c.path); os._exit(0)
                    except OSError as e: os._exit(e.errno)
                code = os.waitstatus_to_exitcode(os.waitpid(p, 0)[1])
                if code: refused.append((i, errno.errorcode[code]))
            finally: c.stop(); shutil.rmtree(base/f'untouched{i}-state')
    finally: stop.set(); t.join()
    assert not refused, f'{len(refused)} of {rounds} were refused: {refused}'
    print(f'ok    G5, B7: the first to touch each of {rounds} new mounts got in, while {made[0]} files came and went')

def announced(a, b):
    """F5: systemd (from the process that it started, once) and `rosfs wait` hear when programs see what the server has, not before."""
    base = a.path.parent; wire = Wire(a.wire.port); path = base/'announced'; path.mkdir(); state = base/'announced-state'; state.mkdir(); log = open(base/'announced.log', 'w+')
    said = lambda: Path(log.name).read_text().count('rosfs: current')
    status = lambda: json.loads(subprocess.run([ROSFS, 'status', str(path)], capture_output=True, text=True, timeout=10).stdout)
    for name in (str(base/'notify'), '\0rosfs-notify'):
        ear = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); ear.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1); ear.bind(name); ear.settimeout(3); before = said()
        wire.up = False
        g = subprocess.Popen([ROSFS, 'mount', wire.url, str(path), '--state', str(state), '--token', a.args[7]], stderr=log, env={**os.environ, 'NOTIFY_SOCKET': name.replace('\0', '@')})
        w = subprocess.Popen([ROSFS, 'wait', str(path)], stdout=subprocess.PIPE, text=True)
        try:
            try: got = ear.recv(100); assert False, f'{got} without a connection'
            except TimeoutError: pass
            assert w.poll() is None and said() == before, (w.poll(), said())
            s = status(); assert s['healthy'] and not s['current'] and s['behind'].startswith('no connection for ') and ': ' in s['behind'], s
            # F3: also if the first process ends before that.
            child = lambda: int(subprocess.check_output(['pgrep', '-P', str(g.pid)]).split()[0]); first = child(); os.kill(first, signal.SIGKILL); start = time.monotonic()
            begun = Path(log.name).read_text().count('rosfs: ready')
            while Path(log.name).read_text().count('rosfs: ready') == begun: assert time.monotonic() < start + 5, Path(log.name).read_text()[-300:]; time.sleep(.01)
            wire.up = True; ear.settimeout(20); got, more, _, _ = ear.recvmsg(100, 100); pid, _, _ = struct.unpack('iII', more[0][2])
            assert got == b'READY=1' and pid == g.pid, (got, pid, g.pid)
            assert w.wait(5) == 0 and w.stdout.read() == '{}\n'; assert (path/'.').stat().st_ino == 1 and said() == before + 1
            os.kill(child(), signal.SIGKILL); time.sleep(.5)
            assert subprocess.run([ROSFS, 'wait', str(path)], timeout=20, capture_output=True).returncode == 0; ear.settimeout(2)
            try: got = ear.recv(100); assert False, f'{got} once more'
            except TimeoutError: pass
            assert said() == before + 1
        finally: wire.up = True; w.kill(); subprocess.run(['umount', '-l', path]); g.wait(20); ear.close()
    # F1: a mount that never got a connection can be unmounted. F5: it says why.
    wire.up = True; (base/'wrong').write_text('nobody'); g = subprocess.Popen([ROSFS, 'mount', wire.url, str(path), '--state', str(state), '--token', str(base/'wrong')], stderr=log); time.sleep(2)
    try:
        s = status(); assert not s['current'] and "doesn't let this token in" in s['behind'], s
        r = subprocess.run([ROSFS, 'unmount', str(path)], capture_output=True, text=True, timeout=10); assert r.returncode == 0, r; assert g.wait(5) == 0
    finally:
        # A thread that waits for an answer from its own mount doesn't end when it is killed.
        for l in Path('/proc/self/mountinfo').read_text().splitlines():
            if l.split()[4] == str(path): Path(f'/sys/fs/fuse/connections/{l.split()[2][2:]}/abort').write_text('1'); subprocess.run(['umount', '-l', path])
        g.wait(20)
    start = time.monotonic(); r = subprocess.run([ROSFS, 'wait', str(base)], capture_output=True, text=True, timeout=20)
    assert r.returncode == 1 and 'error' in r.stdout and 4 < time.monotonic() - start < 8, r
    wire.stop()
    print('ok    F5: READY=1 comes from the process that systemd started, once, when programs see what the server has, and `rosfs wait` ends then. Until then the status says why')

def number(path):
    """The number of the connection behind a mount."""
    return int([l.split()[2].split(':')[1] for l in Path('/proc/self/mountinfo').read_text().splitlines() if l.split()[4] == str(path)][-1])

def bereft(a, b):
    """F3, F4, F6: the guard and the mount process end together, while a thread of ours is inside Linux: it waits for a folder's lock, and
    its owner waits for an answer from us. Nothing ends that but the abort file. The next mount writes there, and never to another mount's."""
    base = a.path.parent; wire = Wire(a.wire.port); c = Mount(wire.url, a.args[7], base, 'bereft'); state = Path(c.args[5]); aborts = []
    held = lambda pid: any('fuse_reverse_inval' in (t/'stack').read_text() for t in Path(f'/proc/{pid}/task').glob('*'))
    # The neighbour works all the time and must never notice.
    stop = threading.Event(); hurt = []; before = number(b.path), b.child()
    def neighbour():
        i = 0
        while not stop.is_set():
            try: (b.path/'neighbour').write_text(str(i)); assert (b.path/'neighbour').read_text() == str(i)
            except (OSError, AssertionError) as e: hurt.append(e)
            i += 1; time.sleep(.005)
    t = threading.Thread(target=neighbour); t.start()
    def trap(n):
        """A program that waits in the folder, and a thread of ours that waits for it."""
        wire.up = True; until = time.monotonic() + 30
        while not c.status().get('current'): assert time.monotonic() < until, c.status(); time.sleep(.05)
        d = c.path/f'd{n}'; d.mkdir(); c.sync(); [(d/f'x{i}').exists() for i in range(20)]
        p = subprocess.Popen([sys.executable, '-c', 'import os, sys\nf = os.open(sys.argv[1], os.O_RDONLY); print(flush=True); sys.stdin.readline()\ntry: os.fsync(f)\nexcept OSError as e: sys.exit(e.errno)', d], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        aborts.append(os.open(f'/sys/fs/fuse/connections/{number(c.path)}/abort', os.O_WRONLY))
        p.stdout.readline(); wire.silent = True; (d/'unsent').write_text(f'{n}'); wire.cut(); wire.silent = False; p.stdin.write('\n'); p.stdin.flush()
        while not held(c.child()): assert p.poll() is None and time.monotonic() < until; time.sleep(.05)
        assert b.run('wait', b.sync())[0] == 0 and not (b.path/f'd{n}/unsent').exists(), 'it was sent already, so this shows nothing'
        return p
    def dead(p, how):
        child = c.child(); os.kill(c.guard.pid, how); os.kill(child, how); return child
    try:
        # Both killed, and a new mount.
        p = trap(0); dead(p, signal.SIGKILL); c.guard.wait(5); time.sleep(1); assert p.poll() is None, 'nothing hangs, so this shows nothing'
        wire.up = True; start = time.monotonic(); c.start(); again = time.monotonic() - start; assert p.wait(5) != 0 and again < 5, again
        assert b.run('wait', c.sync())[0] == 0 and (b.path/'d0/unsent').read_text() == '0' and Path('/proc/mounts').read_text().count(f' {c.path} ') == 1
        # Both killed, and only the command.
        p = trap(1); dead(p, signal.SIGKILL); c.guard.wait(5); r = subprocess.run([ROSFS, 'unmount', str(c.path)], capture_output=True, text=True, timeout=10)
        assert r.returncode == 0 and p.wait(5) != 0 and not c.mounted(), r
        # What systemd says, to both of them. The folder is in use.
        wire.up = True; c.start(); p = trap(2); start = time.monotonic(); dead(p, signal.SIGTERM); code = c.guard.wait(15); asked = time.monotonic() - start
        assert code == 0 and p.wait(5) != 0 and not c.mounted() and 4 < asked < 10, (code, asked)
        wire.up = True; c.start(); assert b.run('wait', c.sync())[0] == 0 and [(b.path/f'd{i}/unsent').read_text() for i in range(3)] == ['0', '1', '2']
        # And when nobody uses it.
        start = time.monotonic(); c.guard.send_signal(signal.SIGINT); assert c.guard.wait(5) == 0 and time.monotonic() - start < 3 and not c.mounted()
        # The number of its connection is another mount's by now, and something still has the folder locked.
        c.start(); was = number(c.path); child = c.child(); os.kill(c.guard.pid, signal.SIGKILL); os.kill(child, signal.SIGKILL); c.guard.wait(5); subprocess.run(['umount', '-l', c.path], check=True)
        lock = os.open(state, os.O_RDONLY); until = time.monotonic() + 5
        while True:
            try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except OSError: assert time.monotonic() < until; time.sleep(.01)
        e = Mount(a.wire.url, a.args[7], base, 'other')
        try:
            assert number(e.path) == was, 'the number was not given out again, so this shows nothing'
            f = open(e.path/'open', 'w'); notes = {json.loads(n.read_text().split('\n')[0])['folder']: n for n in Path('/run/rosfs').glob('state-*')}
            def refused():
                r = subprocess.run(c.args, capture_output=True, text=True, timeout=30); assert r.returncode == 1 and 'still locked' in r.stderr and '/sys/fs/fuse/connections/' in r.stderr, r
                f.write('x'); f.flush(); assert e.guard.poll() is None and number(e.path) == was
            refused()
            # From before a restart of the machine, and all else in it is right.
            mine, other = notes[str(c.path)], json.loads(notes[str(e.path)].read_text().split('\n')[0]); own = json.loads(mine.read_text().split('\n')[0])
            mine.write_text(json.dumps({**own, 'boot': 'before', 'number': other['number'], 'abort': other['abort']}) + '\n'); refused()
            mine.write_text('no note\n'); refused()
            f.close()
        finally: os.close(lock); e.stop()
        # Two at the same moment.
        for i in range(8):
            ps = [subprocess.Popen(c.args, stderr=subprocess.PIPE, text=True) for _ in range(2)]; until = time.monotonic() + 10
            while all(p.poll() is None for p in ps): assert time.monotonic() < until, 'both run'; time.sleep(.01)
            lost = [p for p in ps if p.poll() is not None]; assert len(lost) == 1 and lost[0].returncode == 1 and 'belongs to another mount' in lost[0].stderr.read(), lost
            c.guard = [p for p in ps if p.poll() is None][0]
            while not c.status().get('current'): assert c.guard.poll() is None and time.monotonic() < until; time.sleep(.02)
            assert c.run('unmount')[0] == 0; c.guard.wait(5)
        assert not hurt and before == (number(b.path), b.child()), hurt[:3]
    finally:
        wire.up = True; stop.set(); t.join()
        # Whatever went wrong: nothing of these may stay, and killing isn't enough. An open abort file is for its own connection only.
        if sys.exc_info()[0]: [os.write(f, b'1') for f in aborts]; time.sleep(2)
        c.stop(); wire.stop()
    print(f'ok    F3, F4, F6: both processes gone while a program waited, and mounted again after {again:.1f} s; asked to end, in use, after {asked:.1f} s; no other mount was touched')

def brimful(a, b):
    """F5: the disk of the server is full. What is written waits here, and nobody is left to guess: the status, the log of the mount, a
    waiting `rosfs sync` and the log of the server say it. With room again everything arrives by itself."""
    base = a.path.parent/'brim'; base.mkdir(); small = base/'small'; small.mkdir(); subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=48m', 'none', small], check=True)
    (small/'serve.err').symlink_to(base/'serve.err'); server = Server(small); wire = Wire(server.port); c = p = None
    try:
        c = Mount(wire.url, server.token, base, 'c'); (c.path/'first').write_text('first'); c.sync(); assert c.status()['stuck'] is None
        # Up to 1 MiB goes along with the push, and the server stores it. Larger files are uploaded.
        # The last push has no contents, but the database grows by it. Then that fails, and the server hangs up.
        for size, left, words in (600_000, 300_000, "the server hasn't confirmed changes for "), (3 << 20, 300_000, 'uploads fail: PUT: '), (0, 0, "the server hasn't confirmed changes for "):
            with open(small/'filler', 'wb', buffering=0) as f:
                with contextlib.suppress(OSError):
                    while True: f.write(bytes(65536))
                f.truncate(f.tell() - left)
            start = time.monotonic()
            if size: (c.path/str(size)).write_bytes(os.urandom(size))
            else: (c.path/'many').mkdir(); [(c.path/'many'/f'{i}-{"x" * 100}').touch() for i in range(5000)]
            p = subprocess.Popen([ROSFS, 'sync', str(c.path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            while words not in ((s := c.status())['stuck'] or ''): assert time.monotonic() - start < 20 and (size or not s['stuck']), (s, c.said()[-500:]); time.sleep(.2)
            assert s['healthy'] and (s['current'] or not left) and s['unsent'] > 0, s
            said = p.stderr.readline() if select.select([p.stderr], [], [], 20)[0] else ''; assert (words in said or not left) and time.monotonic() - start < 20 and p.poll() is None, said
            # Each trouble has its line, at once and not only when another one looks the same.
            said = (small/'serve.err').read_text(); assert f'{small}/served/{"packs/demo" if left else "demo.db"}: ' in said, (size, said)
            (small/'filler').unlink(); out = p.communicate(timeout=60); assert p.returncode == 0 and 'rev' in out[0], out
            assert (s := c.status())['stuck'] is None and s['unsent'] == 0, s
        assert "hasn't confirmed changes for " in c.said() and 'the bucket: PUT: ' in c.said(), c.said()
        assert 'No space left on device' in said and 'disk is full' in said and len(said.splitlines()) < 12, said
        assert c.audit()
    finally:
        if p and p.poll() is None: p.kill()
        if c: c.stop()
        wire.stop(); server.stop(); subprocess.run(['umount', '-l', small])
    print('ok    F5: the disk of the server was full, everybody was told, and with room again everything arrived')

class Held:
    """Threads of a mount process that stand still while the others go on."""
    libc = ctypes.CDLL(None, use_errno=True)
    def __init__(self, tids):
        self.tids = tids
        for t in tids:
            self.ask(0x4206, t); self.ask(0x4207, t); os.waitpid(t, 0x40000000) # SEIZE, INTERRUPT; __WALL
    def ask(self, what, t):
        if self.libc.ptrace(what, t, ctypes.c_void_p(0), ctypes.c_void_p(0)) != 0: raise OSError(ctypes.get_errno(), f'ptrace {what:x}')
    def until(self, there):
        """The only one goes on, up to the system call before which `there` is true."""
        end = time.monotonic() + 10
        while not there(): assert time.monotonic() < end; self.ask(24, self.tids[0]); os.waitpid(self.tids[0], 0x40000000) # SYSCALL
    def go(self):
        for t in self.tids: self.ask(17, t) # DETACH
        self.tids = []

def untold(m):
    """Linux hears of nothing until these go on."""
    loop = m.child(); files = lambda t: len(os.listdir(f'/proc/{loop}/task/{t}/fd')); tasks = [int(t) for t in os.listdir(f'/proc/{loop}/task')]
    # They hold fewer files than all others.
    tell = [t for t in tasks if files(t) < files(loop)]; assert len(tell) == 8, (tell, tasks); return Held(tell)
def heard(m, rev):
    until = time.monotonic() + 10
    while m.status()['rev'] < rev: assert time.monotonic() < until; time.sleep(.01)

def dropped(a, b):
    """C2: a page that a program changed in a mapping is on its way to us when Linux drops the version it belongs to, because another machine
    has written the file anew. Before 6.16 Linux doesn't wait with that. The page makes a new version of the old one: two are never mixed.
    `size`: of the file. Of a large one that isn't all here the server has to keep the contents first, so the page waits in the core meanwhile.
    `first`: so many programs have asked something before, more than the loop takes at once."""
    for name, size, waits, first in ('dropped', 4 * 4096, False, 0), ('dropped-behind', 4 * 4096, False, 100), ('dropped-large', 6 << 20, True, 0):
        old, new = b'o' * size, b'n' * size
        # The newest file of a folder is told of by its name as well (B7), and that waits for whoever asks for something in there.
        (x, y) = (b, a) if waits else (a, b); (x.path/name).write_bytes(old); (x.path/f'{name}-newer').touch(); assert y.run('wait', x.sync())[0] == 0
        with open(a.path/name, 'r+b') as f, mmap.mmap(f.fileno(), size) as m:
            # Whom we stop is asked first: that starts a program, and when it closes our files, Linux writes the page back (see `PAGES`).
            assert m[:4096] == old[:4096]; loop = a.child(); notifiers = untold(a); reads = Held([]); asks = [threading.Thread(target=os.path.exists, args=(a.path/f'nobody-{name}-{i}',)) for i in range(first)]
            try:
                (b.path/name).write_bytes(new); heard(a, b.sync()); m[:4] = b'mine'
                if waits: a.wire.silent = True
                else: reads = Held([loop])
                [t.start() for t in asks]; time.sleep(first / 200)
                # SYNC_FILE_RANGE_WRITE: Linux writes the page back, and nobody waits for that.
                assert Held.libc.sync_file_range(f.fileno(), ctypes.c_long(0), ctypes.c_long(4096), 2) == 0; time.sleep(.3)
                notifiers.go(); time.sleep(.3)
            finally: notifiers.go(); reads.go(); a.wire.silent = False; [t.join() for t in asks]
        assert a.run('wait', b.sync())[0] == 0 and b.run('wait', a.sync())[0] == 0
        mine = b'mine' + old[4:]
        for x in a, b:
            got = (x.path/name).read_bytes(); assert got in (mine, new), (name, x.path.name, len(got), [(i, got[i:i + 8]) for i in range(0, len(got), 4096) if i == 0 or got[i:i + 4] != got[i - 4096:i - 4092]][:6])
        print(f'      {name}: {"mine" if got == mine else "theirs"}')
    print('ok    C2: a page that came after Linux had dropped its version went onto that one, and the two were never mixed')

def flipped(a, b, secs=20):
    """C2: another machine changes a file back and forth between two contents, while a program here writes to it through a mapping. Each version there
    ever was has all of one of them, with what the program wrote. First the order that was wrong once: Linux has a page of each and hasn't
    heard of either change, and the contents are back when the program's page arrives. Zeros written anew would be something else, but a hole is
    the same hole as before. Then whatever comes, for `secs` seconds."""
    name = 'flipped'; pages = 4; size = pages * 4096; put = lambda c: (fd := os.open(b.path/name, os.O_WRONLY), os.pwrite(fd, c * size, 0), os.close(fd))
    def one(data, what):
        # The program writes bytes 8 to 16 of a page.
        kinds = {data[i:i + 8] + data[i + 16:i + 4096] for i in range(0, len(data), 4096)}
        assert len(data) == size and len(kinds) == 1, (what, 'mixed', [data[i:i + 24] for i in range(0, len(data), 4096)])
        return data[:1]
    lost = 0
    def settle(what):
        # A5: after a lost page it fails once.
        while a.run('sync')[0] != 0: pass
        assert a.run('wait', b.sync())[0] == 0 and b.run('wait', a.sync())[0] == 0
        x, y = (a.path/name).read_bytes(), (b.path/name).read_bytes(); one(x, what); z = m[:]; assert x == y == z, (what, [[d[i:i + 20] for i in range(0, size, 4096)] for d in (x, y, z)])
    def hole(): os.truncate(b.path/name, 0); os.truncate(b.path/name, size)
    (a.path/name).touch(); os.truncate(a.path/name, size); assert b.run('wait', a.sync())[0] == 0
    with open(a.path/name, 'r+b') as f, mmap.mmap(f.fileno(), size) as m:
        m.madvise(mmap.MADV_RANDOM); drop = lambda: os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        drop(); assert m[0:1] == b'\0'; notifiers = untold(a)
        try:
            put(b'y'); heard(a, b.sync()); assert m[4096:4097] == b'y' and m[0:1] == b'\0'
            hole(); heard(a, b.sync()); m[4096 + 8:4096 + 16] = b'program!'
            try: m.flush(4096, 4096); said = 'taken'
            except OSError as e: assert e.errno == errno.EIO; said = 'EIO'
        finally: notifiers.go()
        settle('in order'); print(f'      a page of what was there in between: {said}')
        end = time.monotonic() + secs; n = flips = rounds = 0
        while time.monotonic() < end:
            stop = threading.Event()
            def flip():
                nonlocal flips
                while not stop.is_set(): put(b'xy'[flips % 2:][:1]); flips += 1; time.sleep(random.random() * .4)
            t = threading.Thread(target=flip); t.start(); until = time.monotonic() + 2
            try:
                while time.monotonic() < until:
                    n += 1; at = random.randrange(pages) * 4096 + 8; m[at:at + 8] = b'%08d' % n
                    if random.random() < .3: drop()
                    if random.random() < .5:
                        try: m.flush()
                        except OSError as e: assert e.errno == errno.EIO; lost += 1
                    time.sleep(random.random() * .03)
            finally: stop.set(); t.join()
            settle(f'round {rounds}'); rounds += 1
    seen = mine = before = 0
    while True:
        code, r = b.run('history', name, *([before] if before else [])); assert code == 0, r
        for v in r['versions']:
            if v['size'] != size: continue
            code, x = b.run('restore', name, v['from'], '--to', f'{name}-{v["from"]}'); assert code == 0, x
            data = (b.path/f'{name}-{v["from"]}').read_bytes(); one(data, f'revision {v["from"]}'); seen += 1; mine += data != data[:1] * size
        before = r.get('next')
        if not before: break
    print(f'ok    C2: {flips} flips and {n} writes through a mapping, {lost} times EIO; {seen} versions, {mine} with something of the program, none of them mixed')

def filled(a, b, secs=30):
    """F5, B12: programs ask for so many names that our notes of what Linux knows are full, again and again. Letting go of them is housekeeping:
    `rosfs wait` and the status don't wait for it, and what another machine writes in that folder is seen as soon as ever. The notes have an end,
    however fast programs ask. B8: but what a dead mount process left behind may be stale, and that is waited for."""
    (a.path/'filled').mkdir(); assert b.run('wait', a.sync())[0] == 0; end = time.monotonic() + secs; pid = a.child()
    held = os.open(next(p for f in os.listdir(f'/proc/{pid}/fd') if 'memfd' in os.readlink(p := f'/proc/{pid}/fd/{f}')), os.O_RDONLY)
    undone = lambda: struct.unpack('<Q', os.pread(held, 8, 0))[0]; size = lambda: os.fstat(held).st_size; notes = lambda: (size() - undone()) >> 20
    ask = "import os, sys\ni = 0\nwhile True: os.path.exists(f'{sys.argv[1]}/{sys.argv[2]}-{i:0240}'); i += 1"
    ps = [subprocess.Popen([sys.executable, '-c', ask, str(a.path/'filled'), str(k)]) for k in range(4)]; waits = []; news = []; yes = []; most = turns = 0; now = notes()
    try:
        while time.monotonic() < end:
            (b.path/'filled'/'x').write_text(str(len(news))); rev = b.sync(); t = time.monotonic(); assert a.run('wait', rev)[0] == 0; news.append(time.monotonic() - t); assert (a.path/'filled'/'x').read_text() == str(len(news) - 1)
            t = time.monotonic(); assert a.run('wait')[0] == 0; waits.append(time.monotonic() - t); yes.append(a.status()['current'])
            was, now = now, notes(); most = max(most, now); turns += now < was - 20
    finally: [p.kill() for p in ps]; [p.wait() for p in ps]
    print(f'      {len(news)} changes, seen after {max(news):.2f} s at most; wait {max(waits):.2f} s at most; {100 * sum(yes) / len(yes):.0f}% current; the notes were full {turns} times, {most} MiB at most')
    assert most >= 60 and max(news) < 1 and max(waits) < 1, 'somebody waited for housekeeping'
    assert most <= 130, 'the notes have no end'
    upto = size(); left = notes(); t = time.monotonic(); os.kill(pid, signal.SIGKILL); assert a.run('wait')[0] == 0; took = time.monotonic() - t
    assert undone() >= upto, f'{(upto - undone()) >> 20} MiB of what Linux knew were not undone yet'
    os.close(held); print(f'ok    F5, B12, B8: the notes were full, and nobody waited for that; after a crash {left} MiB were undone in {took:.1f} s, before anything was current')

def overdue(a, b):
    """B7, C2: a program makes or links a file, and comes to our answer late, because its processor is busy. Linux takes the size in there whatever it has
    heard since (`create_new_entry`), and cuts the pages to that. Meanwhile another machine has made the file longer, and a program here has read
    it. Once `rosfs wait` ends, everybody reads what is there, also by the other name. And it doesn't end before. `mknod`: the other machine has
    linked the new file, and a program here has found it by that name when Linux hears of it."""
    cpu = max(os.sched_getaffinity(0)); py = lambda *args: subprocess.Popen([sys.executable, '-c', *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    # One of SCHED_IDLE that wakes up on a processor with four busy programs waits for seconds. The threads of Linux itself don't.
    does = "import os, sys\nos.sched_setaffinity(0, {int(sys.argv[1])}); os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0)); print(flush=True); sys.stdin.readline(); exec(sys.argv[2])"
    spins = "import os, sys\nos.sched_setaffinity(0, {int(sys.argv[1])}); os.nice(-5); print(flush=True); sys.stdin.readline(); print(flush=True)\nwhile True: pass"
    # It never closes the file: that would wait for its lock, which `ln` holds as well.
    reads = "import os, sys, time\nf = os.open(sys.argv[1], os.O_RDONLY)\nwhile True: print(os.pread(f, 9, 0).decode(), flush=True); time.sleep(.01)"
    def once(how, turn):
        """Whether the program came late enough to show something."""
        for x in 'd', 'e': (a.path/f'{how}-{x}{turn}').mkdir()
        assert b.run('wait', a.sync())[0] == 0
        new = f'{how}-d{turn}/new'; other = f'{how}-e{turn}/other'; now = 'abc' if how == 'link' else ''
        if how == 'link': (b.path/other).write_text(now)
        assert a.run('wait', b.sync())[0] == 0
        p = py(does, cpu, f'os.link({str(a.path/other)!r}, {str(a.path/new)!r})' if how == 'link' else f'os.mknod({str(a.path/new)!r})'); hogs = [py(spins, cpu) for _ in range(4)]; tell = Held([])
        for x in p, *hogs: x.stdout.readline()
        if how == 'link': reader = py(reads, a.path/other); assert reader.stdout.readline() == now + '\n'
        waits = lambda: f'fuse_{how}' in Path(f'/proc/{p.pid}/stack').read_text(); go = lambda x: (x.stdin.write('\n'), x.stdin.flush()); loop = Held([a.child()])
        try:
            go(p); loop.until(waits); [go(x) for x in hogs]; [x.stdout.readline() for x in hogs]; loop.go(); end = time.monotonic() + 10
            # The other machine has the new name now, so the answer is on its way.
            while not (b.path/new).exists(): assert time.monotonic() < end; time.sleep(.01)
            if how == 'mknod': tell = untold(a); os.link(b.path/new, b.path/other)
            with open(b.path/other, 'a') as f: f.write('def')
            rev = b.sync(); told = subprocess.Popen([ROSFS, 'wait', str(a.path), str(rev)], stdout=subprocess.DEVNULL)
            if how == 'mknod': heard(a, rev); reader = py(reads, a.path/other)
            while reader.stdout.readline() != now + 'def\n': assert time.monotonic() < end, 'the news was held up'
            tell.go(); time.sleep(.5); early = told.poll() is not None; late = waits()
        finally: loop.go(); tell.go(); [(x.kill(), x.wait()) for x in hogs]
        assert p.wait(10) == 0 and told.wait(10) == 0
        # The new name first: Linux may ask for the other one again, and that answer would mend the size.
        got = [((a.path/x).read_text(), (a.path/x).stat().st_size) for x in (new, other)]; reader.kill(); reader.wait()
        assert got == [(now + 'def', len(now) + 3)] * 2, f'{how}: an old answer came over what others had written: {got}'
        assert not (late and early), f'{how}: `rosfs wait` ended while an old answer was on its way'
        return late
    for how in 'link', 'mknod': assert any(once(how, turn) for turn in range(6)), f'{how}: the program had the answer too soon each time, so this shows nothing'
    print('ok    B7, C2: a program came late to the answer that gave it a new name, and what others had written to the file meanwhile stayed')

def twins(a, b, lines=25):
    """A2, A4, C2: two machines make the same new file at nearly the same moment, and both programs keep it open and add lines. One of the files gets
    the name. Every line is in the folder or in the history in the end, whoever wrote it, with `fsync` or without. A file that nobody syncs is sent up
    to a second later, so that far apart they still meet; and a machine that loses its connection in between brings its file later yet."""
    does = """import os, sys, time
path, who, at, sync, lines = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4] == 'sync', int(sys.argv[5])
time.sleep(max(0, at - time.time()))
f = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY)
for i in range(lines):
    os.write(f, (who + ' ' + str(i) + chr(10)).encode())
    if sync: os.fsync(f)
    time.sleep(.1)"""
    def write(m, name, at, sync): return subprocess.Popen([sys.executable, '-c', does, str(m.path/name), m.path.name, str(at), 'sync' if sync else '-', str(lines)])
    def kept(name):
        """All lines that the folder or the history has."""
        got = set((a.path/name).read_text().splitlines()); best = {}; before = 0
        while True:
            code, r = a.run('history', name, *([before] if before else [])); assert code == 0, r
            # Only ever added to: the longest version has all.
            for v in r['versions']: best[v['ino']] = max(best.get(v['ino'], v), v, key=lambda v: v['size'])
            before = r.get('next')
            if not before: break
        for v in best.values():
            code, r = a.run('restore', name, *([v['until'], '--lost', v['ino']] if v['lost'] else [v['from']])); assert code == 0, r
            got |= set((a.path/name).read_text().splitlines())
        return got, len(best)
    def settle(): assert a.run('wait', b.sync())[0] == 0 and b.run('wait', a.sync())[0] == 0
    def check(names):
        settle(); met = 0; gone = []
        for name, what in names.items():
            assert (a.path/name).read_bytes() == (b.path/name).read_bytes(), what
            got, files = kept(name); met += files > 1; lack = [f'{m} {i}' for m in 'ab' for i in range(lines) if f'{m} {i}' not in got]
            if lack: gone.append(f'{what}: {len(lack)} lines are nowhere, from "{lack[0]}" on')
        assert not gone, '\n'.join([f'{len(gone)} of {len(names)} files', *gone])
        return met
    names = {}; ps = []; start = time.time() + 2
    for x, y in (True, True), (False, True), (True, False), (False, False):
        for gap in 0, .002, .02, .3, .9:
            name = f'twins-{len(names)}'; names[name] = f'a {"with" if x else "without"} fsync, b {gap} s later {"with" if y else "without"}'
            # Not all in one moment: they would wait for each other.
            at = start + len(names) * .15; ps += [write(a, name, at, x), write(b, name, at + gap, y)]
    assert all([p.wait(60) == 0 for p in ps]); met = check(names); assert met >= 8, f'only {met} met, so this shows little'
    late = {}; ps = []; start = time.time() + .5
    for k, gap in enumerate((.2, .6, 1.2)): name = f'twins-late-{k}'; late[name] = f'a makes it and loses its connection, b makes it {gap} s later'; ps += [write(a, name, start, False), write(b, name, start + gap, True)]
    time.sleep(max(0, start + .1 - time.time())); a.wire.cut(); time.sleep(1.5); a.wire.up = True # b is still writing.
    assert all([p.wait(60) == 0 for p in ps]); again = check(late); assert again == len(late), f'only {again} met'
    print(f'ok    A2, A4, C2: {len(names) + len(late)} files that two machines made at once and went on writing; {met + again} times there were two, and every line of both is in the folder or the history')

PLANTED = [faulty, woken, stuck, late, lost, hopeless]
WIRED = [reader, leaving, jumps, slept, burst, full, quiet, cached, untouched, announced, bereft, brimful, dropped, flipped, filled, overdue, twins]
if __name__ == '__main__':
    local = sys.argv[1] == 'local'; names = sys.argv[2 if local else 3:]
    with tempfile.TemporaryDirectory() as d:
        ms = []; d = Path(d); server = Server(d) if local else None
        try:
            for n in 'ab':
                wire = Wire(server.port) if local else None
                ms.append(Mount(wire.url if local else f'{sys.argv[1]}/test-{os.getpid()}-{int(time.time())}' if not ms else ms[0].args[2], server.token if local else sys.argv[2], d, n)); ms[-1].wire = wire
                if local: wire.packs = server.packs
            for test in [status, twice, hung, past, raced, mapped, killed, away, unreadable, lean, old, seen, locks, rights, times, tools] + WIRED * local + PLANTED:
                if test.__name__ in names or not names and test not in PLANTED: test(*ms)
        except BaseException:
            for m in ms: print('--- log', m.path.name, m.said()[-1500:], file=sys.stderr)
            raise
        finally:
            for m in ms: m.stop()
            if local: server.stop()
        # What was planted is no fault of the mount.
        if not set(names) & {t.__name__ for t in PLANTED}: sys.exit(not all([m.audit() for m in ms]))
