"""The old mount trials with the one-thread loop, plus open unlink and append."""
import errno, shutil, tempfile, subprocess, sys, os, time, concurrent.futures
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
            assert m.path.is_dir()
            m.stats()
        print('ok    F2: EIO after the set time')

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
    for test in [deadlines, programs, compare]:
        if len(sys.argv) == 1 or test.__name__ in sys.argv: test()
