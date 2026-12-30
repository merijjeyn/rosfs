"""D8. Test getdents itself, not libc readdir's own buffer."""
from mount import mounted
import os, sys, ctypes, struct

getdents = ctypes.CDLL(None, use_errno=True).getdents64
getdents.restype = ctypes.c_ssize_t

def chunk(fd):
    b = ctypes.create_string_buffer(64)
    n = getdents(fd, b, len(b))
    if n < 0: raise OSError(ctypes.get_errno(), 'getdents64')
    names = []
    i = 0
    while i < n:
        size, = struct.unpack_from('<H', b, i + 16)
        assert size >= 20 and i + size <= n
        names.append(b.raw[i+19:i+size].split(b'\0')[0].decode())
        i += size
    return names

def listing(m, warm):
    root = m.path / ('warm' if warm else 'cold')
    root.mkdir()
    stable = {f'file-{i:04d}' for i in range(300)}
    for n in sorted(stable): (root/n).touch()
    if warm:
        assert set(os.listdir(root)) == stable
        m.stats()
        order = os.listdir(root)
        print('second listing requests', m.stats(), flush=True)
    else: order = sorted(stable)
    fd = os.open(root, os.O_DIRECTORY)
    try:
        seen = chunk(fd)
        assert seen == ['.', '..'], seen
        seen = chunk(fd)
        assert 0 < len(seen) < len(stable)
        gone = order[-1] if order[-1] not in seen else order[-2]
        assert gone not in seen
        (root/gone).unlink()
        stable.remove(gone)
        (root/'incoming').touch()
        while more := chunk(fd):
            assert gone not in more, f'{gone} returned after unlink; warm={warm}, {len(seen)} seen'
            seen.extend(more)
            assert len(seen) <= len(stable)+1
        assert len(seen) == len(set(seen)) and stable <= set(seen)
        assert set(os.listdir(root)) == stable | {'incoming'}
    finally: os.close(fd)

if __name__ == '__main__':
    with mounted('audit', *sys.argv[1:]) as m:
        listing(m, False)
        listing(m, True)
    print('ok    D8, warm and cold')
