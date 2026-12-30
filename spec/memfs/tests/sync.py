"""A5: what a mapping changed before a sync began is in it, while a program goes on changing. sync.py [SECONDS]"""
import ctypes, errno, mmap, os, sys, time
from multiprocessing import Array, Process
from mount import mounted

PAGES = 64
libc = ctypes.CDLL(None, use_errno=True)

def writer(path, wrote):
    with open(path, 'r+b') as f, mmap.mmap(f.fileno(), 0) as m:
        words = (ctypes.c_uint64 * (PAGES*512)).from_buffer(m) # one store each, never half of one
        k = 0
        while True:
            k += 1
            i = k*7 % PAGES
            words[i*512] = k
            wrote[i] = k # only after the page has it

def syncing(path, _):
    fd = os.open(path.parent, os.O_DIRECTORY)
    while True: libc.syncfs(fd)

def fsyncing(path, _):
    os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))
    fd = os.open(path, os.O_RDWR)
    while True: os.fsync(fd)

def truncating(path, _):
    os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))
    fd = os.open(path, os.O_RDWR)
    while True: os.ftruncate(fd, PAGES*4096)

def spinning(*_):
    while True: pass

class Handle(ctypes.Structure):
    _fields_ = [('bytes', ctypes.c_uint), ('type', ctypes.c_int), ('id', ctypes.c_uint*3)]

def settle(m, fd):
    """close() takes the file's lock and waits until its writes were answered, the held back ones too."""
    m.ask('unsettled')
    for ino in map(int, m.line().split()[1:]):
        h = Handle(12, 0x81, (ino >> 32, ino & 0xffffffff, 0))
        f = libc.open_by_handle_at(fd, ctypes.byref(h), os.O_RDONLY)
        if f >= 0: os.close(f)
        else: assert ctypes.get_errno() == errno.ESTALE, os.strerror(ctypes.get_errno())

def rounds(m, fd, how):
    for step in how.split('+'):
        if step == 's': assert libc.syncfs(fd) == 0
        if step == 'f': os.fsync(fd)
        if step == 'q': os.statvfs(fd)
        if step == 'c': settle(m, fd)
        if step == 'quiet':
            while m.stats().get(16): libc.syncfs(fd); os.fsync(fd)

def trial(how, others, seconds):
    with mounted() as m:
        path = m.path/'mapped'; path.write_bytes(bytes(PAGES*4096))
        fd = os.open(m.path, os.O_DIRECTORY)
        wrote = Array('Q', PAGES, lock=False)
        ps = [Process(target=f, args=(path, wrote), daemon=True) for f in [writer, *others]]
        for p in ps: p.start()
        time.sleep(.2)
        n = missed = slow = 0
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            before = wrote[:]
            t = time.monotonic(); rounds(m, fd, how); slow = max(slow, time.monotonic()-t)
            m.ask('synced'); got = list(map(int, m.line().split()[1:]))
            assert len(got) == PAGES
            missed += any(g < b for g, b in zip(got, before)); n += 1
        for p in ps: p.kill(); p.join()
        os.close(fd)
    print(f'{how:10} {"+".join(f.__name__ for f in others) or "alone":40} {n:6} syncs, {missed} missed something, slowest {slow*1000:.1f} ms', flush=True)
    return missed

if __name__ == '__main__':
    s = float(sys.argv[1]) if len(sys.argv) > 1 else 3
    busy = [spinning]*8
    for how in sys.argv[2:] or ['s+f+quiet', 's+q+c+q']:
        for others in [[], [syncing], [fsyncing], [fsyncing, *busy], [truncating], [truncating, *busy]]: trial(how, others, s)
