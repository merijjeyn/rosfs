"""B8 with a real pause, from the Mac: BOX is paused while OTHER changes every file. Once the wall clock on BOX has
jumped, no request is answered with something old. (What Linux itself has cached may be old for up to about a
second more: that is measured, not judged.)
paused.py BOX OTHER WSS-URL [SECONDS]    both boxes have out/rosfs (app/tests/run.sh builds it) and the token in /root/tok"""
import json, os, subprocess, sys, time

FILES = 12000
WRITE = 'import os; d = "/root/paused/m"; os.makedirs(d + "/p", exist_ok=True); [open(f, "w").write("%s") for f in [d + "/hot"] + [f"{d}/p/{i:05}" for i in range(%d)]]'

def look(d, seconds):
    """On BOX. Every 4 ms the size of a file that nobody has asked for yet, so Linux has to ask us."""
    names = sorted(os.listdir(f'{d}/p')); os.sync(); open('/proc/sys/vm/drop_caches', 'w').write('2'); open(f'{d}/hot').read()
    print('looking', flush=True); end = time.monotonic() + seconds; ahead = time.time() - time.monotonic(); jump = None; old = new = 0; slowest = 0; cached = None
    for n in names:
        begin = time.monotonic(); far = time.time() - begin
        if begin > end: break
        if jump is None and abs(far - ahead) > .5: jump = begin; print(f'the wall clock jumped by {far - ahead:.1f} s')
        if jump is not None and open(f'{d}/hot').read() == 'old': cached = time.monotonic() - jump
        begin = time.monotonic(); size = os.stat(f'{d}/p/{n}').st_size
        if jump is not None: old += size == 3; new += size == 6; slowest = max(slowest, time.monotonic() - begin)
        time.sleep(.004)
    print(f'{old} old answers, {new} new ones, the slowest after {slowest:.2f} s; what Linux had cached was old for {cached or 0:.2f} s')
    print('ok    B8: nothing old after a real pause' if jump is not None and new and not old else 'FAILED')

def main(box, other, url, seconds=30):
    def sh(name, cmd): return subprocess.run(['lab/box', 'sh', name, cmd], capture_output=True, text=True, check=True).stdout
    def write(name, what): return json.loads(sh(name, f"sudo python3 -c '{WRITE % (what, FILES)}'; sudo out/rosfs sync /root/paused/m").splitlines()[-1])['rev']
    url = f'{url}/paused-{int(time.time())}'
    for b in (box, other):
        sh(b, f"sudo sh -c 'mkdir -p /root/paused/m /root/paused/state; nohup out/rosfs mount {url} /root/paused/m --state /root/paused/state --token /root/tok > /root/paused/log 2>&1 & for i in $(seq 100); do grep -q ready /root/paused/log && exit 0; sleep .1; done; cat /root/paused/log; exit 1'")
    try:
        rev = write(other, 'old')
        sh(box, f"sudo out/rosfs wait /root/paused/m {rev}; sudo sh -c 'nohup python3 -uB app/tests/paused.py look /root/paused/m 60 > /root/paused/said 2>&1 & until grep -q looking /root/paused/said; do sleep .1; done; sleep 2'")
        boxes = ['cubicle', 'boxes']; name = subprocess.check_output(['lab/box', 'name', box], text=True).strip()
        subprocess.run([*boxes, 'pause', name, '--wait'], check=True, stdout=subprocess.DEVNULL); until = time.time() + float(seconds)
        write(other, 'longer'); time.sleep(max(0, until - time.time()))
        subprocess.run([*boxes, 'start', name, '--wait'], check=True, stdout=subprocess.DEVNULL); time.sleep(62)
        said = sh(box, 'sudo cat /root/paused/said'); print(said); return 'ok  ' in said
    finally:
        for b in (box, other): sh(b, "sudo umount -l /root/paused/m; sleep 2; sudo rm -rf /root/paused")

if __name__ == '__main__':
    if sys.argv[1] == 'look': look(sys.argv[2], float(sys.argv[3]))
    else: sys.exit(not main(*sys.argv[1:]))
