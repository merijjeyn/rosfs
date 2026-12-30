"""Box only. Each trial owns a fresh mountpoint and a private command pipe."""
import contextlib, os, subprocess, tempfile, time
from pathlib import Path

class Mount:
    def __init__(self, target, args):
        self.guard = "guard" in args
        self.path = Path(target)
        self.p = subprocess.Popen(['out/memfs', target, *args], text=True,
                                  stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        self.ready()

    def line(self):
        s = self.p.stderr.readline().strip()
        if not s or s.startswith(('blood failure', 'request ')):
            raise RuntimeError(f'mount: {s} status={self.p.poll()}')
        return s

    def ready(self):
        if self.guard:
            tag, pid = self.line().split()
            assert tag == 'child'
            self.pid = int(pid)
        self.expect('ready')
        assert os.path.ismount(self.path)

    def expect(self, want):
        result = self.line()
        assert result == want, (result, want)

    def ask(self, cmd):
        print(cmd, file=self.p.stdin, flush=True)

    def stats(self):
        self.ask('stats')
        tag, *counts = self.line().split()
        assert tag == 'stats', tag
        return dict(tuple(map(int, c.split('='))) for c in counts)

@contextlib.contextmanager
def mounted(*args):
    with tempfile.TemporaryDirectory() as d:
        try:
            m = Mount(d, args)
            try:
                yield m
            finally:
                if m.p.poll() is None:
                    m.ask('quit')
                    if 'audit' in args: m.expect('audit ok')
                assert m.p.wait(timeout=10) == 0, m.p.stderr.read()
        finally:
            if os.path.ismount(d): subprocess.run(['umount', '-l', d], check=True)
