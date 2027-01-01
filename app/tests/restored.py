"""Box only: sudo python3 -uB app/tests/restored.py [ROUNDS]
A file has the names a, b and c, and the backup that is put back doesn't know it (A2, A4, B10). A program writes into it, and removes or replaces c, before the
connection breaks or while the server is away; then it writes on. What has a name for the program has one in the end, with every line. With 0.1.0 the file was gone
in six of these, and in two of them `fsync` said Ok for a line that was nowhere."""
import ctypes, os, sys, tempfile, time
from pathlib import Path
from two import Mount
from wire import Server, Wire, mp

libc = ctypes.CDLL(None, use_errno=True)
def look(d, f): os.fstat(f)
def write(d, f): os.write(f, b'more\n')
def remove(d, f): (d/'c').unlink()
def replace(d, f): (d/'n').write_text('new\n'); (d/'n').rename(d/'c')
def swap(d, f):
    if libc.renameat2(-100, bytes(d/'c'), -100, bytes(d/'o'), 2): raise OSError(ctypes.get_errno(), 'swap')
# Before the connection breaks; while the server is away; which names were given after b, in this order.
CASES = [([write], [remove, write], 'ac'), ([write], [remove], 'ac'), ([write], [replace, write], 'ac'), ([write], [replace], 'ac'), ([write, remove], [], 'ac'),
    ([write, swap, remove], [], 'ac'), ([write, swap], [remove], 'ac'), ([write], [swap, remove], 'ac'), ([write, swap, remove], [], 'ca'), ([write], [remove, write], 'ca')]

def program(pipe, d):
    """In a process of its own: whatever we start closes the files that it inherits first, and that would wait for the server that it is to be."""
    f = os.open(d/'b', os.O_RDWR | os.O_APPEND); errors = []
    while steps := pipe.recv():
        for x in steps:
            try: x(d, f)
            except OSError as e: errors.append(f'{x.__name__}: {e.strerror}')
        pipe.send(list(errors))
    try: os.fsync(f); said = 'Ok'
    except OSError as e: said = e.strerror
    try: text = os.pread(f, 999, 0).decode()
    except OSError as e: text = e.strerror
    os.close(f); pipe.send((text, said, errors))

def case(base, before, late, order):
    server = Server(base); ms = []; p = None
    try:
        for n in 'ab': wire = Wire(server.port); ms.append(Mount(wire.url, server.token, base, n)); ms[-1].wire = wire
        a, b = ms; d = a.path/'d'; d.mkdir(); a.sync(); server.backup()
        (d/'o').write_text('other\n'); (d/'b').write_text('first\n'); [os.link(d/'b', d/x) for x in order]; a.sync(); [x.stat() for x in d.iterdir()]
        here, there = mp.Pipe(); p = mp.Process(target=program, args=(there, d)); p.start()
        here.send([look]); here.recv(); a.wire.held = 1; time.sleep(.05); here.send(before); errors = here.recv(); assert a.status()['unsent'] and not errors, errors
        a.wire.cut(); a.wire.held = 0
        if late: here.send(late); time.sleep(.3)
        server.put_back(); a.wire.up = True
        if late: here.recv()
        here.send(None); mine, said, errors = here.recv()
        # After a loss the first one fails.
        a.run('sync'); assert b.run('wait', a.sync())[0] == 0
        left = {x.name: x.read_text() for x in (b.path/'d').iterdir()}; lines = (before + late).count(write)
        assert mine.count('more') == lines and all(left.get(x) == mine for x in 'ab'), f'the program has {mine!r} as a and b, fsync said {said}, and the folder has {left}'
    finally:
        if p: p.kill(); p.join()
        for m in ms: m.stop(); m.wire.stop()
        server.stop()

if __name__ == '__main__':
    wrong = []; rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    for before, late, order in CASES:
        what = f"names a b c, c given {'last' if order == 'ac' else 'before a'}: {', '.join(x.__name__ for x in before)} | {', '.join(x.__name__ for x in late) or '-'}"; bad = []
        for _ in range(rounds):
            with tempfile.TemporaryDirectory() as d:
                try: case(Path(d), before, late, order)
                except AssertionError as e: bad.append(e)
        print('ok   ' if not bad else f'WRONG in {len(bad)} of {rounds}', what, *bad[:1], flush=True); wrong += bad
    print(f'ok    A2, A4, B10: after a restore a file keeps the names that a program has for it, {len(CASES)} ways, {rounds} times each' if not wrong else f'{len(wrong)} WRONG'); sys.exit(bool(wrong))
