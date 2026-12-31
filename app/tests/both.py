"""Box only: sudo python3 -uB app/tests/both.py [ROUNDS]
Both processes of a mount are killed at the same moment, by turns with SIGKILL and SIGTERM, while programs work in one folder on two
machines (F3, F4, F6). Every mount after that must work at once, and the other machine's mount must never notice. In a few of a
hundred rounds a thread of ours is inside Linux at that moment, and programs hang until the next mount: `bereft` in two.py makes
that happen on purpose. 150 rounds take a quarter of an hour."""
import contextlib, os, shutil, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
from two import Mount, number
from wire import Server, Wire

HERE = """import os, sys
n = 0
while True:
    n += 1
    try:
        f = os.open(f'{sys.argv[1]}/f/{sys.argv[2]}-{n % 20}', os.O_CREAT | os.O_RDWR); os.write(f, b'x' * 5000); os.fsync(f); os.close(f); os.listdir(sys.argv[1] + '/f')
        g = os.open(sys.argv[1] + '/f', os.O_RDONLY); os.fsync(g); os.close(g)
    except OSError as e: sys.exit(e.errno)"""
rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 150; hung = {signal.SIGKILL: 0, signal.SIGTERM: 0}; worst = 0; hurt = []; stop = threading.Event()
with tempfile.TemporaryDirectory() as d:
    d = Path(d); server = Server(d); wa, wb = Wire(server.port), Wire(server.port); b = Mount(wb.url, server.token, d, 'b'); (b.path/'f').mkdir(); b.sync(); before = number(b.path), b.child()
    def others(k):
        i = 0
        while not stop.is_set():
            p = b.path/'f'/f'{k}-{i % 20}'; i += 1
            try:
                p.write_bytes(os.urandom(5000))
                if i % 3 == 0: p.unlink()
            except FileNotFoundError: pass
            except OSError as e: hurt.append(e)
            time.sleep(.01) # or the server's disk is full too soon
    ts = [threading.Thread(target=others, args=(k,)) for k in range(8)]; [t.start() for t in ts]
    try:
        for r in range(rounds):
            how = signal.SIGTERM if r % 2 else signal.SIGKILL; a = Mount(wa.url, server.token, d, f'a{r}'); child = a.child(); control = os.open(f'/sys/fs/fuse/connections/{number(a.path)}/abort', os.O_WRONLY)
            ps = [subprocess.Popen([sys.executable, '-c', HERE, str(a.path), str(k % 4)]) for k in range(6)]; time.sleep(1 + r % 7 / 10)
            try:
                os.kill(a.guard.pid, how); os.kill(child, how); code = a.guard.wait(12); time.sleep(1.5); left = sum(p.poll() is None for p in ps)
                assert how is signal.SIGKILL or code == 0 and left == 0, (r, code, left)
                start = time.monotonic(); a.start(); took = time.monotonic() - start; worst = max(worst, took); assert took < 5, took
                rev = a.sync(); assert b.run('wait', rev)[0] == 0 and all(p.wait(5) for p in ps)
                if left: hung[how] += 1; print(f'round {r}: {left} programs hung after {how.name}, and ended with the next mount, after {took:.2f} s', flush=True)
                assert before == (number(b.path), b.child()) and not hurt, hurt[:3]
                assert a.run('unmount')[0] == 0; a.guard.wait(5)
            finally: os.write(control, b'1'); os.close(control)
            shutil.rmtree(d/f'a{r}-state'); (d/f'a{r}.tape').unlink()
    finally:
        stop.set(); [t.join() for t in ts]; b.stop(); wa.stop(); wb.stop(); server.stop()
print(f'ok    F3, F4, F6: {rounds} rounds. Programs hung after {hung[signal.SIGKILL]} SIGKILLs and {hung[signal.SIGTERM]} SIGTERMs, until the next mount, which took {worst:.2f} s at most. The other mount never noticed')
