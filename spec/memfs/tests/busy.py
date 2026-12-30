"""8 processes change the mount at once, each in names of its own; every byte is checked. busy.py MOUNT"""
import os, sys, random
from multiprocessing import Pool
def work(w):
    r = random.Random(w); d = f"{sys.argv[1]}/shared"; mine = {}
    for k in range(3000):
        n = f"{d}/{w}-{r.randrange(60)}"
        if n in mine and r.random() < .3: os.unlink(n); del mine[n]
        elif n in mine and r.random() < .3: os.rename(n, n + "r"); assert open(n + "r", "rb").read() == mine[n]; os.rename(n + "r", n)
        else:
            mine[n] = r.randbytes(r.choice([10, 5000, 200000]))
            with open(n, "wb") as f: f.write(mine[n])
        if k % 50 == 0: os.listdir(d)
    for n, v in mine.items(): assert open(n, "rb").read() == v, n
    return {os.path.basename(n) for n in mine}
os.makedirs(f"{sys.argv[1]}/shared", exist_ok=True)
with Pool(8) as p: names = set().union(*p.map(work, range(8)))
assert names == set(os.listdir(f"{sys.argv[1]}/shared")); print(f"ok    8 processes, 24000 steps, {len(names)} files left and right")
