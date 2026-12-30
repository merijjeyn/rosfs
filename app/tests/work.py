"""Box only: everyday work on ext4, on a mount, and what a second mount has of it. work.py WSS-URL TOKEN-FILE
Wants ~/material with linux-6.12.tar, and the network the first time."""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from two import Mount

HOME = Path(os.path.expanduser('~' + os.environ.get('SUDO_USER', '')))
MATERIAL = HOME/'material'
PACKAGES = '{"name":"x","version":"1.0.0","dependencies":{"next":"14.2.5","react":"18.3.1","react-dom":"18.3.1","typescript":"5.5.4","eslint":"8.57.0","vite":"5.4.0","@aws-sdk/client-s3":"3.600.0"}}'
PNPM = f'pnpm --store-dir {MATERIAL}/store --package-import-method copy install --ignore-scripts --silent'
failed = []

def sh(command, cwd, quiet=False):
    start = time.monotonic()
    r = subprocess.run(['bash', '-c', command], cwd=cwd, capture_output=True, text=True, errors='replace', timeout=1500)
    took = time.monotonic() - start
    if r.returncode and not quiet: failed.append(command); print(f'FAILED {r.returncode} in {cwd}: {command}\n{(r.stdout[-600:] + r.stderr[-600:])}')
    return took, r.stdout

def material():
    if not Path('/usr/include/zlib.h').exists(): sh('apt-get install -y zlib1g-dev', '/')
    if not (MATERIAL/'git.git').exists(): sh(f'git clone -q --bare --branch v2.46.0 https://github.com/git/git {MATERIAL}/git.git', '/')
    if not (MATERIAL/'store').exists():
        with tempfile.TemporaryDirectory() as d: Path(d, 'package.json').write_text(PACKAGES); sh(PNPM, d); shutil.copy(Path(d, 'pnpm-lock.yaml'), MATERIAL)

def main():
    material()
    url = f'{sys.argv[1]}/work-{os.getpid()}-{int(time.time())}'
    base = Path(tempfile.mkdtemp(dir=HOME)); ms = [Mount(url, sys.argv[2], base, n) for n in 'ab']
    a, b = ms; ext = base/'ext4'; ext.mkdir(); A = a.path/'w'; A.mkdir(); B = b.path/'w'
    print(f'{"":38}{"ext4":>9}{"mount":>9}{"second":>9}')
    def line(name, *t): print(f'{name:38}' + ''.join(f'{x:8.2f}s' if x is not None else f'{"":9}' for x in t), flush=True)
    def do(name, command, second=True, same=True):
        """In every place, and the output has to be the same."""
        got = [sh(command, d) for d in ([ext, A, B] if second else [ext, A])]
        line(name, *[t for t, _ in got])
        if second: # B12: git status writes too, and the next step on the other mount mustn't see it halfway
            for x, y in ((a, b), (b, a)):
                code, r = y.run('wait', x.sync()); assert code == 0, r
        if same and len({out for _, out in got}) > 1: failed.append(name); print(f'DIFFERENT output: {name}: {[o[-300:] for _, o in got]}')
    def across():
        start = time.monotonic(); rev = a.sync(); sent = time.monotonic(); code, r = b.run('wait', rev); assert code == 0, r
        line('  until the server has it, and second', None, sent - start, time.monotonic() - sent)
    def compare(what):
        line(f'  diff -r with ext4', None, *[sh(f'diff -r --no-dereference {ext}/{what} {d}/{what}', '/')[0] for d in (A, B)])
    try:
        do('unpack linux', f'tar xf {MATERIAL}/linux-6.12.tar', second=False); across()
        for again in ['', ' again']:
            do('find' + again, 'find linux-6.12 -type f -printf "%p %s %m %T@\\n" | sort | md5sum')
            do('grep -r' + again, 'grep -rl EXPORT_SYMBOL_GPL linux-6.12 | sort | md5sum')
        compare('linux-6.12')
        do('git clone', f'git clone -q --no-local {MATERIAL}/git.git git', second=False); across()
        do('git status', 'git -C git status --porcelain | wc -l'); do('git status again', 'git -C git status --porcelain | wc -l')
        do('git checkout v2.30.0', 'git -C git checkout -q v2.30.0', second=False); across()
        do('git status', 'git -C git status --porcelain | wc -l'); do('git fsck', 'git -C git fsck --no-dangling 2>/dev/null; git -C git log -1 --format=%H')
        compare('git --exclude=index --exclude=logs') # times
        do('make', 'make -C git -j4 NO_CURL=1 NO_EXPAT=1 NO_GETTEXT=1 NO_TCLTK=1 NO_OPENSSL=1 >/dev/null 2>&1; git/git --version', second=False); across()
        do('make again, nothing to do', 'make -C git -j4 NO_CURL=1 NO_EXPAT=1 NO_GETTEXT=1 NO_TCLTK=1 NO_OPENSSL=1 2>/dev/null | grep -c "CC\\|LINK"; git/git --version', same=False)
        do('pnpm install', f"mkdir p && cd p && echo '{PACKAGES}' > package.json && cp {MATERIAL}/pnpm-lock.yaml . && {PNPM} --offline --frozen-lockfile", second=False); across()
        do('find in node_modules', 'find p -printf "%P %y %l\\n" | grep -v "\\.modules.yaml\\|workspace-state" | sort | md5sum')
        do('node loads typescript', """cd p && node -e 'console.log(require("typescript").version)'""")
        # pnpm writes the whole path of the project into these.
        compare('p --exclude=.bin --exclude=.modules.yaml --exclude=".pnpm-workspace-state*"')
        line('  diff -r of both mounts', None, None, sh(f'diff -r --no-dereference {A}/p {B}/p', '/')[0])
        do('rm -rf linux', 'rm -rf linux-6.12', second=False); across()
        line('rm -rf the rest, on the second', sh('rm -rf git p', ext)[0], None, sh('rm -rf git p', B)[0])
        code, r = a.run('wait', b.sync()); assert code == 0, r
        left = [sorted(os.listdir(d)) for d in (A, B)]
        if left != [[], []]: failed.append('rm'); print('LEFT', left)
    finally:
        for m in ms:
            print(m.path.name, sh(f'ps -o rss=,time= -p {m.child()}', '/', True)[1].split(), 'kB, processor;', m.status(), '\n  ' + m.said()[-800:].replace('\n', '\n  '))
        for m in ms:
            m.stop()
            if not m.audit(): failed.append('audit'); shutil.copy(m.args[9], HOME)
        shutil.rmtree(base)
    print('failed:', failed or 'nothing'); sys.exit(bool(failed))
if __name__ == '__main__': main()
