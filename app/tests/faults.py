"""Plants faults in a copy of app/, each behind a name of its own: see PLANTED in two.py."""
import sys

p = sys.argv[1] + '/mount.blood'
s = open(p).read()

def plant(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)

# A request that ends the process, whoever takes it.
plant('''    let unique = r.unique
    match r.op {
        .Init''', '''    let unique = r.unique
    if r.op is .Lookup(n) && n == b"fault-deadly" { std.os.exit(3) }
    match r.op {
        .Init''')
# The same, but only when it had to wait and its turn has come.
plant('''    let out: Vec<client.Action> = []
    let t = m.now()
''', '''    if e is .Next && m.core.next() is .Some(u) && m.waiting.get_view(u) is .Some(w) && (try fuse.decode(w.raw)) is .Ok(r) && r.op is .Lookup(n) && n == b"fault-woken" { std.os.exit(3) }
    let out: Vec<client.Action> = []
    let t = m.now()
''')
# An answer a byte too long, and the same when `accept` doesn't see it.
plant('''    let bad = try { fuse.accept(r, m.out)?; "" } catch { fuse.Refusal { why } => why }
''', '''    let name: [u8] = b""
    if r.op is .Lookup(n) { name = n }
    if name == b"fault-length" || name == b"fault-unseen" { fuse.begin(mut m.out); fuse.missing(mut m.out); m.out.push_byte(0); fuse.finish(mut m.out, r.unique, 0) }
    let bad = if name == b"fault-unseen" { "" } else { try { fuse.accept(r, m.out)?; "" } catch { fuse.Refusal { why } => why } }
''')
# A read whose contents are never where they should be, as long as this file is there. With the other one, whoever looks again ends the process.
plant('''    match move a {
        .Answer {''', '''    if a is .Read { unique, .. } && there("/run/rosfs-fault-lost") { m.again(unique)?; return }
    match move a {
        .Answer {''')
plant('''        m.events.push_back(move e)
        m.settle()?
''', '''        if there("/run/rosfs-fault-again") { std.os.exit(3) }
        m.events.push_back(move e)
        m.settle()?
''')
# A process that ends after 2 s whatever it is asked, as long as this file is there.
plant('''    while true {
        m.settle()?
        while m.told()? { m.settle()? }
        let t = ms() - m.zero
''', '''    while true {
        m.settle()?
        while m.told()? { m.settle()? }
        if ms() - m.zero > 2000 && (try std.os.Libc.open("/run/rosfs-fault-end", 0, 0)).is_ok() { fail Stop { why: "a planted fault" } }
        let t = ms() - m.zero
''')
s += '''
fn there(path: str) -> bool needs { std.os.Libc, Linux } { match (try std.os.Libc.open(path, 0, 0)) { .Ok(fd) => { let _ = Linux.close(fd) ?? 0; true }, .Err(_) => false } }
'''
open(p, 'w').write(s)

# A disk that never answers a read that begins while this file is there.
p = sys.argv[1] + '/work.blood'
s = open(p).read()
plant('''        .Read { unique, from } => {
''', '''        .Read { unique, from } => {
            if (try std.os.Libc.open("/run/rosfs-fault-disk", 0, 0)).is_ok() { while true { std.sys.Clock.sleep(std.time.millis(1000)) } }
''')
open(p, 'w').write(s)

# A dial that ends well, but not as long as this file is there.
p = sys.argv[1] + '/connection.blood'
s = open(p).read()
plant('''    defer conn.close()
''', '''    defer conn.close()
    while (try std.os.Libc.open("/run/rosfs-fault-dial", 0, 0)).is_ok() { std.sys.Clock.sleep(std.time.millis(100)) }
''')
open(p, 'w').write(s)
