"""Dedicated box only. Each workload starts with a new memory tree.
Usage: sudo python3 -B spec/memfs/tests/bench.py ~/material/linux-6.12.tar
"""
from mount import mounted
from pathlib import Path
from contextlib import contextmanager
from subprocess import run, DEVNULL
import ctypes, os, sys, json, time, tarfile, tempfile


def archive(src, dest):
    # A valid prefix ending at the 50,000th non-directory, not 50,000
    # arguments to tar or a full scan in the timed interval.
    files = 0
    with tarfile.open(src, 'r:') as tf:
        for m in tf:
            files += not m.isdir()
            if files == 50000:
                length = tf.offset
                break
    assert files == 50000
    with open(src, 'rb') as f, open(dest, 'wb') as g:
        while length:
            chunk = f.read(min(length, 8 << 20))
            assert chunk
            length -= g.write(chunk)
        g.write(bytes(1024))


def cmd(*args): run(args, stdout=DEVNULL, check=True)


def cold(path):
    # No other jobs on this VM. Flush only the filesystem under test.
    fd = os.open(path, os.O_DIRECTORY)
    try: assert ctypes.CDLL(None).syncfs(fd) == 0
    finally: os.close(fd)
    Path('/proc/sys/vm/drop_caches').write_text('3\n')


def cpu(m):
    if not m: return 0
    info = Path(f'/proc/{m.p.pid}/stat').read_text().split()
    return sum(map(int, info[13:15]))/os.sysconf('SC_CLK_TCK')


@contextmanager
def trial(fs):
    if fs in ('ext4','tmpfs'):
        with tempfile.TemporaryDirectory(dir='/dev/shm' if fs=='tmpfs' else '/tmp') as d:
            yield Path(d), None
    else:
        with mounted(*([] if fs=='loop' else [fs])) as m: yield m.path, m


def measure(m, name, f):
    if m: m.stats()
    before = cpu(m)
    start = time.perf_counter()
    f()
    seconds = time.perf_counter() - start
    after = cpu(m)
    stats = m.stats() if m else {}
    print(json.dumps(dict(fs=fs, test=name, seconds=round(seconds,6), req=sum(stats.values()),
                          cpu=round((after-before)/seconds,3), by_op=stats)), flush=True)


def create(p):
    data = bytes(1024)
    for i in range(10000):
        fd = os.open(f'{p}/{i}', os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o644)
        assert os.write(fd, data) == len(data)
        os.close(fd)


def metadata(fs, tar):
    with trial(fs) as (p,m): measure(m, 'create', lambda: create(p))
    # Keep the archive input hot for all three.
    cmd('cat', tar)
    with trial(fs) as (p,m):
        measure(m,'tar',lambda: cmd('tar','xf',tar,'-C',p))
        tree = p/'linux-6.12'
        git = ['git','-C',tree,'-c','user.name=Loop','-c','user.email=loop@localhost','-c','gc.auto=0']
        cmd(*git,'init','-q'); cmd(*git,'add','-f','.')
        cmd(*git,'commit','-qm','base')
        cold(tree)
        for state in ('cold','warm'):
            measure(m,'status-'+state,lambda: cmd(*git,'status','--porcelain'))
        # Exclude the new .git object store from find and rm.
        cmd('rm','-rf',tree/'.git')
        measure(m,'stat',lambda: cmd('find',tree,'-printf','%s\n'))
        measure(m,'rm',lambda: cmd('rm','-rf',tree))


def sequential(fs):
    with trial(fs) as (p,m):
        file = p/'one'
        measure(m,'write',lambda: cmd('dd','if=/dev/zero',f'of={file}','bs=1M','count=1024','status=none'))
        assert file.stat().st_size == 1<<30
        with file.open('rb') as h:
            os.fdatasync(h.fileno()); os.posix_fadvise(h.fileno(),0,0,os.POSIX_FADV_DONTNEED)
        for state in ('cold','warm'):
            measure(m,'read-'+state,lambda: cmd('dd',f'if={file}','of=/dev/null','bs=1M','status=none'))


def load(p, jobs):
    pids = []
    for k in range(jobs):
        pid = os.fork()
        if pid == 0:
            for i in range(k, 100000, jobs):
                try: os.stat(f'{p}/{i}')
                except FileNotFoundError: continue
                os._exit(1)
            os._exit(0)
        pids.append(pid)
    for pid in pids: assert os.waitpid(pid, 0)[1] == 0


def throughput(fs):
    for jobs in [1,8]:
        with trial(fs) as (p,m): measure(m, f'lookup-{jobs}', lambda: load(p,jobs))


if __name__ == '__main__':
    if sys.argv[1]=='load':
        for fs in sys.argv[2:]: throughput(fs)
    elif sys.argv[1]=='saturation':
        for fs in sys.argv[2:]:
            with trial(fs) as (p,m): measure(m,'create',lambda: create(p))
            throughput(fs)
            sequential(fs)
    else:
        with tempfile.TemporaryDirectory() as d:
            tar = Path(d)/'50000.tar'
            archive(sys.argv[1], tar)
            for fs in (sys.argv[2:] or ['ext4','tmpfs','loop']):
                metadata(fs,tar)
                sequential(fs)
                throughput(fs)
