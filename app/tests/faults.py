"""Plants three faults in a copy of mount.blood, each behind a name of its own: see `faulty` in two.py."""
import sys

p = sys.argv[1]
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
# An answer a byte too long, and the same when `accept` doesn't see it.
plant('''    let bad = try { fuse.accept(r, m.out)?; "" } catch { fuse.Refusal { why } => why }
''', '''    let name: [u8] = b""
    if r.op is .Lookup(n) { name = n }
    if name == b"fault-length" || name == b"fault-unseen" { fuse.begin(mut m.out); fuse.missing(mut m.out); m.out.push_byte(0); fuse.finish(mut m.out, r.unique, 0) }
    let bad = if name == b"fault-unseen" { "" } else { try { fuse.accept(r, m.out)?; "" } catch { fuse.Refusal { why } => why } }
''')
open(p, 'w').write(s)
