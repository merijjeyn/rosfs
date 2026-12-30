"""Shared maps of a file on the mount. maps.py FILE"""
import mmap, os, sys
p = sys.argv[1]; data = os.urandom(3 * 4096 + 100)
open(p, "wb").write(data)
f = open(p, "r+b"); m = mmap.mmap(f.fileno(), 0)
assert m[:] == data; m[4096:4100] = b"MAPS"; m.flush()
assert os.pread(f.fileno(), 4, 4096) == b"MAPS"; print("ok    mmap: read whole, written through the map, read back with pread")
