"""The same random operations on the mount and on tmpfs, then both trees compared. tree.py MOUNT TMPFS SEED"""
import os, random, sys, errno
a, b, seed = sys.argv[1], sys.argv[2], int(sys.argv[3])
r = random.Random(seed); names = [f"n{i}" for i in range(12)]
def path(): return "/".join(r.choice(names) for _ in range(r.choice([1, 1, 2, 2, 3])))
def both(f):
    out = []
    for root in (a, b):
        try: out.append(f(root))
        except OSError as e: out.append(errno.errorcode[e.errno])
    assert out[0] == out[1], (out, step, k, p, q)
    return out[0]
def write(p, off, data, flags):
    def f(root):
        fd = os.open(f"{root}/{p}", flags, 0o644)
        try: return os.pwrite(fd, data, off)
        finally: os.close(fd)
    return f
def rd(p):
    def f(root):
        with open(f"{root}/{p}", "rb") as h: return h.read()
    return f
done = {}
for step in range(20000):
    k = r.randrange(9); p, q = path(), path()
    if k == 0: res = both(lambda x: os.mkdir(f"{x}/{p}"))
    elif k in (1, 2): res = both(write(p, r.choice([0, 0, 5, 5000, 1048570]), r.randbytes(r.choice([1, 100, 9000])), os.O_CREAT | os.O_WRONLY | r.choice([0, os.O_TRUNC])))
    elif k == 3: res = both(rd(p))
    elif k == 4: res = both(lambda x: os.unlink(f"{x}/{p}"))
    elif k == 5: res = both(lambda x: os.rmdir(f"{x}/{p}"))
    elif k == 6: res = both(lambda x: os.rename(f"{x}/{p}", f"{x}/{q}"))
    elif k == 7: n = r.choice([0, 3, 7000]); res = both(lambda x: os.truncate(f"{x}/{p}", n))
    else: res = both(lambda x: sorted((e.name, e.is_dir()) for e in os.scandir(f"{x}/{p}")))
    key = res if isinstance(res, str) else "done"; done[key] = done.get(key, 0) + 1
def tree(root):
    return {os.path.relpath(os.path.join(d, n), root): (None if n in ds else open(os.path.join(d, n), "rb").read()) for d, ds, fs in os.walk(root) for n in ds + fs}
assert tree(a) == tree(b); print(f"ok    seed {seed}: {step + 1} operations alike {done}, {len(tree(a))} entries equal")
