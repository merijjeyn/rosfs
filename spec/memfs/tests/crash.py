"""F3, F4. Kill only our child. Never discover connections by scanning sysfs."""
from mount import mounted
import errno, fcntl, os, tempfile, sys, time, signal, mmap, struct, concurrent.futures
from pathlib import Path
from multiprocessing import Process, Event, Array


def kill(m):
    start = time.monotonic()
    os.kill(m.pid, signal.SIGKILL)
    how = m.line(); assert how in ('exit 9', 'exit -1'), how # -1: a thread of it still waits for a folder's lock
    m.ready()
    return time.monotonic()-start, how == 'exit -1'


def writer(root, i, count, stop):
    os.chdir(root)
    # Shared file, individual open descriptions, working directory and fd
    # survive every kill. Per-writer sequence numbers detect drops or repeats.
    with open('shared', 'ab', buffering=0) as f:
        n = 0
        while not stop.is_set():
            assert f.write(struct.pack('<QQ', i, n)) == 16
            n += 1
            if n % 5 == 0:
                name = f'{i}-{n}'
                with open(name, 'xb') as h: h.write(name.encode())
                os.rename(name, name+'r')
                assert Path(name+'r').read_text() == name
                os.unlink(name+'r')
            count[i] = n
            time.sleep(.0005)


def inspect(log):
    data = log.read_bytes()
    ids = set()
    resent = at = 0
    while at < len(data):
        size, op, unique = struct.unpack_from('<IIQ', data, at+12)
        assert size >= 40
        key = unique & ((1 << 63) - 1)
        assert key not in ids, ('duplicate', op, unique)
        ids.add(key)
        resent += unique >> 63
        at += size+12
    assert at == len(data)
    print(len(ids), 'unique records,', resent, 'first applied after resend')


def crashes(log, cycles):
    with mounted('guard', log, 'inject') as m:
        with log.open('r+b') as second:
            try: fcntl.flock(second, fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: pass
            else: raise AssertionError('journal not locked')
        root = m.path
        f = root/'held'
        f.write_bytes(b'held\n')
        with f.open('r+b', buffering=0) as h, mmap.mmap(h.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            assert mapping[:] == b'held\n'
            os.unlink(f)
            m.ask('trap')
            assert m.line().startswith('blood trap: assertion_failed')
            while not (s := m.line()).startswith('exit '): pass
            assert s == 'exit 25856', s # Blood trap status 101
            m.ready()
            # Deterministic: create is already logged but not yet answered.
            m.ask('gap')
            assert isinstance(m.stats(), dict)
            with concurrent.futures.ThreadPoolExecutor() as pool:
                fut = pool.submit((root/'once').touch, exist_ok=False)
                assert m.line().startswith('gap ')
                kill(m)
                fut.result(timeout=3)
                stats = m.stats()
                assert stats[62] == stats[63] == 1, stats
            assert h.read() == b'held\n'
            (root/'shared').touch()
            count, stop = Array('q', 8), Event()
            workers = [Process(target=writer, args=(root, i, count, stop)) for i in range(8)]
            for p in workers: p.start()
            elapsed = []
            try:
                for i in range(cycles):
                    until = time.monotonic()+5
                    old = sum(count)
                    while sum(count) < old+8:
                        assert time.monotonic() < until, (i, old, count[:])
                        time.sleep(.0002)
                    elapsed.append(kill(m))
                    assert os.pread(h.fileno(), 5, 0) == b'held\n'
                    if i % 50 == 49: print('kill', i+1, 'writes', sum(count), flush=True)
            finally:
                stop.set()
                for p in workers: p.join(10)
            assert all(p.exitcode == 0 for p in workers)
            elapsed, stayed = zip(*elapsed)
            assert min(count)>0
            assert sorted(os.listdir(root)) == ['once','shared']
            with (root/'shared').open('rb') as result:
                os.posix_fadvise(result.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                got = [0]*8
                for i, n in struct.iter_unpack('<QQ', result.read()):
                    assert n == got[i], (i,n,got)
                    got[i] += 1
                assert got == count[:]
            h.write(b'after')
            os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            assert os.pread(h.fileno(), 10, 0) == b'held\nafter'
            print('ok   ', cycles, 'kills, max restart', round(max(elapsed)*1000, 1), 'ms,', sum(stayed), 'times before the old process was gone,', sum(count), 'appends')
    inspect(log)


def stuck(log):
    with mounted('guard', log, 'fast-watch') as m, mounted() as other:
        p = m.path/'before'
        p.write_text('kept')
        original = os.open(p, os.O_RDONLY)
        for i in range(3):
            os.kill(m.pid, signal.SIGSTOP)
            m.expect('stuck')
            if i == 2:
                m.expect('aborted')
                m.expect('remount')
            m.ready()
            assert p.read_text() == 'kept'
            assert (other.path/'unrelated').write_text('ok') == 2
            assert (other.path/'unrelated').read_text() == 'ok'
        try:
            os.fsync(original)
        except OSError as e:
            assert e.errno in (errno.ENOTCONN, errno.ECONNABORTED, errno.EIO), e
        else: raise AssertionError('old connection still live')
        finally: os.close(original)
        print('ok    F4: 3 stuck children, aborted, remounted; other mount live')

def aging(log):
    # Heartbeats continue, but the worker is slower than the watchdog limit.
    with mounted('guard', log, 'fast-watch', 'slow') as m:
        f = m.path/'slow'; f.write_bytes(b'held')
        with f.open('rb') as h, concurrent.futures.ThreadPoolExecutor() as pool:
            os.posix_fadvise(h.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            pending = pool.submit(os.pread, h.fileno(), 4, 0)
            for i in range(3):
                m.expect('stuck')
                if i == 2:
                    m.expect('aborted')
                    m.expect('remount')
                m.ready()
            try: pending.result(timeout=5)
            except OSError as e: assert e.errno in (errno.ENOTCONN, errno.ECONNABORTED, errno.EIO), e
            else: raise AssertionError('overdue read escaped abort')
        print('ok    F4: reporting but stuck on the oldest read')

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        crashes(Path(d)/'log', int(sys.argv[1]) if len(sys.argv)>1 else 200)
        stuck(Path(d)/'other')
        aging(Path(d)/'age')
