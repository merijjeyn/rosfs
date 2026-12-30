"""The old mount trials with the one-thread loop, plus open unlink and append."""
import ctypes, errno, mmap, select, shutil, tempfile, subprocess, sys, os, time, concurrent.futures
from mount import mounted
from pathlib import Path

here = Path(__file__).parent

def run(name, *args):
    subprocess.run([sys.executable, '-B', here / (name+'.py'), *args], check=True)

def compare():
    for seed in ['1', '2', '3']:
        with mounted('audit') as m, tempfile.TemporaryDirectory(dir='/dev/shm') as tmp:
            run('tree', m.path, tmp, seed)
    with mounted('audit') as m:
        run('busy', m.path)

def notices():
    with mounted('audit', 'slow') as m:
        f, new = m.path/'f', m.path/'new'
        f.write_bytes(b'one\n')
        with f.open('rb') as held, mmap.mmap(held.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            assert f.read_bytes() == b'one\n'
            m.ask('quiet-write f two'); m.expect('quiet')
            assert f.read_bytes() == b'one\n'
            m.ask('write f three'); m.expect('told 0')
            assert held.read() == f.read_bytes() == b'three\n'
            assert mapping[:] == b'thre'
        assert not new.exists()
        m.ask('quiet-add new n1'); m.expect('quiet')
        assert not new.exists() and 'new' in os.listdir(m.path)
        m.ask('quiet-rm new'); m.expect('quiet')
        m.ask('add new n2'); m.expect('told 0')
        assert new.read_bytes() == b'n2\n'
        m.ask('quiet-rm new'); m.expect('quiet')
        assert new.read_bytes() == b'n2\n'
        m.ask('add new n3'); m.expect('told 0')
        assert new.read_bytes() == b"n3\n"
        m.ask('rm new'); m.expect('told 0')
        assert not new.exists() and 'new' not in os.listdir(m.path)
        slow = m.path/'slow'
        slow.write_bytes(b'x\n')
        with slow.open('rb') as h:
            os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        # F1: the notice can't invalidate the locked page until READ completes.
        process = subprocess.Popen(['cat', slow], stdout=subprocess.PIPE)
        time.sleep(.3)
        m.ask('write slow done')
        # A notifier doing device I/O cannot take these yet. Bound the test
        # even for the inline notification mutant, which deadlocks in Linux.
        for _ in range(64): m.ask('write f update')
        m.ask('stats')
        if not select.select([m.p.stderr], [], [], 1.5)[0]:
            # Use umount2 directly; even stat on this mount can block now.
            assert ctypes.CDLL(None).umount2(bytes(m.path), 3) == 0
            m.p.kill(); m.p.wait(timeout=5); process.wait(timeout=5)
            raise AssertionError('loop blocked by notification')
        assert m.line().startswith('stats')
        start = time.monotonic()
        for i in range(200): assert not (m.path/f'never-{i}').exists()
        assert process.poll() is None
        print('200 lookups during slow read:', round(1000*(time.monotonic()-start), 2), 'ms')
        assert process.communicate(timeout=8)[0] == b'done\n'
        for _ in range(65): m.expect('told 0')
        print('ok    notices, F1')

def deadlines():
    with mounted('audit', 'slow', 'fast-limit') as m:
        f = m.path/'slow'; f.write_bytes(b'data')
        with f.open('rb') as h:
            os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            start = time.monotonic()
            try: os.pread(h.fileno(), 4, 0)
            except OSError as e: assert e.errno == errno.EIO, e
            else: raise AssertionError('slow read did not time out')
            assert time.monotonic()-start < 2
            time.sleep(3) # late worker completion owes no second answer
            assert m.path.is_dir()
            m.stats()
        print('ok    F2: worker timeout, ignored late result')

def programs():
    with mounted('audit') as m:
        p = m.path
        run('maps', p/'mapped')
        for name in ['ls', 'node']:
            shutil.copy(shutil.which(name), p/name)
            with (p/name).open('rb') as h: os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        assert subprocess.check_output([p/'ls', '-d', p]).strip() == bytes(p)
        dep = p/'app/node_modules/dep'; dep.mkdir(parents=True)
        (dep/'index.js').write_text('exports.x = 41')
        app = p/'app/main.js'; app.write_text('console.log(require("dep").x+1, __filename)')
        assert subprocess.check_output([p/'node', app]).strip() == b'42 ' + bytes(app)
        subprocess.run(['cmp', shutil.which('node'), p/'node'], check=True)
        # Debian splits libnode out of the executable. Standalone node bundles it.
        for line in subprocess.check_output(['ldd', shutil.which('node')], text=True).splitlines():
            if 'libnode.so' in line:
                lib = Path(line.split()[2]); shutil.copy(lib, p/lib.name)
                assert subprocess.check_output([p/'node', '-p', f'require("fs").readFileSync("/proc/self/maps","utf8").includes("{p/lib.name}")'], env={'LD_LIBRARY_PATH': str(p)}).strip() == b'true'
        with (p/'keep').open('w+b', buffering=0) as f:
            f.write(b'held'); os.unlink(f.name); f.write(b' still'); os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            assert os.pread(f.fileno(), 12, 0) == b'held still'
        f = p/'append'; f.touch()
        def append(i):
            with f.open('ab', buffering=0) as h:
                for k in range(1000): h.write(f'{i}:{k}\n'.encode())
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(append, range(8)))
        assert sorted(f.read_text().splitlines()) == sorted(f'{i}:{k}' for i in range(8) for k in range(1000))
        name = bytes(p) + b'/\xff'; os.link(f, name); os.symlink(b'\xff', p/'sym')
        assert os.readlink(bytes(p/'sym')) == b'\xff' and os.path.samefile(f, p/'sym')
        print('ok    programs, links, open unlink, append')

if __name__ == '__main__':
    for test in [notices, deadlines, programs, compare]:
        if len(sys.argv) == 1 or test.__name__ in sys.argv: test()
