"""Telling Linux to forget. F1, B8, D8. notices.py [TEST...]"""
import ctypes, errno, fcntl, mmap, os, select, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from mount import mounted

def tell(m, *lines):
    for line in lines: m.ask(line)
    m.ask('wait'); m.expect('told')

def one_by_one():
    with mounted('audit', 'slow') as m:
        f, new = m.path/'f', m.path/'new'
        f.write_bytes(b'one\n')
        with f.open('rb') as held, mmap.mmap(held.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            assert f.read_bytes() == b'one\n'
            m.ask('put f two'); m.stats()
            assert f.read_bytes() == b'one\n' # Linux answers by itself until told
            tell(m, 'put f three', 'pages f')
            assert held.read() == f.read_bytes() == b'three\n' and mapping[:] == b'thre'
        assert not new.exists()
        m.ask('new new n1'); m.stats()
        assert not new.exists() and 'new' in os.listdir(m.path)
        tell(m, 'name new')
        assert new.read_bytes() == b'n1\n'
        m.ask('rm new'); m.stats()
        assert new.read_bytes() == b'n1\n'
        tell(m, 'new new n2', 'name new')
        assert new.read_bytes() == b'n2\n'
        m.ask('name new'); tell(m, 'rm new')
        assert not new.exists() and 'new' not in os.listdir(m.path)
    print('ok    names, contents and missing names, one at a time')

def empty():
    """A folder that was listed as empty fills up. If Linux kept listings, one without any entry would stay:
    there is no page to drop, and the folder's mtime says nothing if the other machine set it back, as tar does."""
    with mounted('audit', *sys.argv[2:]) as m:
        d = m.path/'d'; d.mkdir()
        assert os.listdir(d) == [] and os.listdir(d) == []
        tell(m, 'unpack d/x 1')
        m.stats()
        tell(m, 'name d/x', 'pages d')
        assert os.listdir(d) == ['x'], 'the folder still looks empty'
    print('ok    D8: an empty folder fills up')

def created_meanwhile():
    """A name made elsewhere, of which Linux hasn't heard: open(O_CREAT) opens it, and with O_EXCL refuses."""
    with mounted('audit') as m:
        f = m.path/'f'; assert not f.exists()
        m.ask('new f 1'); m.stats()
        assert not f.exists()
        fd = os.open(f, os.O_CREAT | os.O_RDWR); assert os.read(fd, 9) == b'1\n'; os.close(fd)
        g = m.path/'g'; assert not g.exists()
        m.ask('new g 1'); m.stats()
        try: os.open(g, os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except FileExistsError: pass
        else: raise AssertionError('opened with O_EXCL')
    print('ok    D3: open(O_CREAT) of a file just made elsewhere')

def slow_page():
    """The page that a READ is loading stays locked until our answer: only its own notice may wait."""
    with mounted('audit', 'slow') as m:
        slow, f = m.path/'slow', m.path/'f'
        slow.write_bytes(b'x\n'); f.write_bytes(b'x\n')
        with slow.open('rb') as h: os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        cat = subprocess.Popen(['cat', slow], stdout=subprocess.PIPE)
        time.sleep(.3)
        m.ask('put slow done'); m.ask('pages slow')
        for _ in range(64): m.ask('put f y'); m.ask('pages f')
        m.ask('stats')
        if not select.select([m.p.stderr], [], [], 1.5)[0]:
            # Even stat on this mount can block now.
            assert ctypes.CDLL(None).umount2(bytes(m.path), 3) == 0
            m.p.kill(); m.p.wait(timeout=5); cat.wait(timeout=5)
            raise AssertionError('loop blocked by notification')
        assert m.line().startswith('stats')
        start = time.monotonic()
        for i in range(200): assert not (m.path/f'never-{i}').exists()
        assert f.read_bytes() == b'y\n' and cat.poll() is None
        took = time.monotonic()-start
        assert cat.communicate(timeout=8)[0] == b'done\n'
        tell(m)
    print(f'ok    F1: 200 lookups in {took*1000:.1f} ms while a notice waits for a page')

def held_folder(ms=10000):
    """Linux holds a folder's lock during its fsync, and a notice about a name in it needs that lock."""
    with mounted('audit') as m:
        names = [f'd{i}' for i in range(100)]
        for d in names + ['held']: (m.path/d).mkdir(); assert not (m.path/d/'x').exists()
        fd = os.open(m.path/'held', os.O_DIRECTORY)
        m.ask(f'hold {ms}')
        with ThreadPoolExecutor() as pool:
            start = time.monotonic()
            sync = pool.submit(os.fsync, fd)
            time.sleep(.2)
            m.ask('new held/x 1'); m.ask('name held/x')
            slowest = 0
            for d in names:
                t = time.monotonic()
                m.ask(f'new {d}/x 1'); m.ask(f'name {d}/x')
                while not (m.path/d/'x').exists():
                    assert time.monotonic() < t+2, f'{d} waits for another folder'
                slowest = max(slowest, time.monotonic()-t)
            m.ask('wait')
            assert not sync.done() and not select.select([m.p.stderr], [], [], ms/1000-1.5)[0], 'wait answered too early'
            m.expect('told')
            took = time.monotonic()-start
            assert took >= ms/1000 and (m.path/'held/x').exists()
            sync.result()
        os.close(fd)
    print(f'ok    F1: an fsync of {took:.1f} s holds one folder; news in 100 others took at most {slowest*1000:.1f} ms')

def everything():
    """B8: after `forget` Linux asks about every name and page again, in use or not, and nobody who works inside notices."""
    with mounted('audit', *sys.argv[2:]) as m:
        r = m.path; os.makedirs(r/'a/b/c'); os.makedirs(r/'a/mounted'); home = os.getcwd()
        for n in ['open', 'idle']: (r/'a/b'/n).write_text('1\n')
        (r/'top').write_text('1\n'); (r/'a/b/run').write_bytes(Path('/bin/sleep').read_bytes()); (r/'a/b/run').chmod(0o755)
        subprocess.run(['mount', '-t', 'tmpfs', 'inner', r/'a/mounted'], check=True)
        run = subprocess.Popen([r/'a/b/run', '60'])
        f = open(r/'a/b/open', 'rb', buffering=0); os.chdir(r/'a/b')
        try:
            def look(): return [os.path.exists(n) for n in ['open', 'idle', 'missing', r/'top', r/'absent', 'c/missing']] + [os.pread(f.fileno(), 9, 0)]
            before = look()
            assert before == [True, True, False, True, False, False, b'1\n']
            m.ask('put a/b/open 2')
            for c in ['rm a/b/idle', 'new a/b/missing 1', 'rm top', 'new absent 1', 'new a/b/c/missing 1']: m.ask(c)
            m.stats()
            assert look() == before and m.stats().get(1, 0) == 0
            tell(m, 'forget')
            assert os.getcwd() == str(r/'a/b') and os.readlink(f'/proc/{run.pid}/exe') == str(r/'a/b/run') and run.poll() is None
            os.chdir(r/'a'); tell(m, 'forget'); assert os.getcwd() == str(r/'a'); os.chdir('b')
            assert look() == [True, False, True, False, True, True, b'2\n'], look()
            m.ask('rm a/b/open'); tell(m, 'forget')
            assert not os.path.exists('open') and os.pread(f.fileno(), 9, 0) == b'2\n' # D2
            assert any(f' {r}/a/mounted ' in l for l in open('/proc/self/mountinfo')), 'unmounted what was mounted inside'
        finally:
            os.chdir(home); f.close(); run.kill(); run.wait()
            subprocess.run(['umount', r/'a/mounted'], check=True)
    print('ok    B8: everything forgotten, names in use and missing ones too; working folder, program and inner mount go on')

def many(n=100000):
    with mounted() as m:
        for d in range(100):
            (m.path/f'{d}').mkdir()
            for i in range(n//200): (m.path/f'{d}/{i}').touch(); assert not (m.path/f'{d}/no{i}').exists()
        m.stats()
        with ThreadPoolExecutor() as pool:
            start = time.monotonic(); m.ask('forget')
            worst = 0; done = pool.submit(tell, m)
            while not done.done():
                t = time.monotonic(); (m.path/f'ask{t}').exists(); worst = max(worst, time.monotonic()-t)
            done.result(); took = time.monotonic()-start
        m.stats()
        for d in range(100):
            for i in range(n//200): (m.path/f'{d}/{i}').stat(); (m.path/f'{d}/no{i}').exists()
        asked = m.stats()[1]
        assert asked >= n, asked
    print(f'ok    {n} names, half of them missing ones, forgotten in {took:.2f} s; a lookup meanwhile took at most {worst*1000:.0f} ms; {asked} were asked again')

def bounded(n=50000):
    """Notes of what Linux may hold are used up before they fill the memory: here at 64 KiB."""
    with mounted('few-notes') as m:
        fds = Path(f'/proc/{m.p.pid}/fd')
        notes, = [f for f in fds.iterdir() if 'memfd' in os.readlink(f)]
        worst = 0
        for i in range(n):
            if i % 1000 == 0: (m.path/f'{i//1000}').mkdir()
            p = m.path/f'{i//1000}/{i}'
            assert not p.exists(); p.touch()
            if i % 20 == 0: worst = max(worst, notes.stat().st_blocks*512)
        assert all((m.path/f'{i//1000}/{i}').exists() for i in range(n))
        written = notes.stat().st_size
    assert worst < 512 << 10 < written, f'the notes took {worst >> 10} KiB'
    print(f'ok    {written >> 10} KiB of notes never took more than {worst >> 10} KiB')

if __name__ == '__main__':
    for test in [one_by_one, empty, created_meanwhile, slow_page, held_folder, everything, many, bounded]:
        if len(sys.argv) == 1 or test.__name__ == sys.argv[1]: test()
