// Independent encoder for the requests used here; inspect replies up to the
// fields each test is checking. Never log frames: some contain signed URLs.
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';

export const sha = bytes => createHash('sha256').update(bytes).digest();
function num(n) {
  const parts = [];
  while (n >= 128) { parts.push(128 + n % 128); n = Math.floor(n / 128); }
  return Buffer.from([...parts, n]);
}
const frame = (...parts) => Buffer.concat(parts.map(x => typeof x === 'number' ? num(x) : x));
const bytes = x => frame(x.length, x);
export const PROTOCOL = 4;
export const hello = ({ protocol = PROTOCOL, client = 0, epoch = Buffer.alloc(8), session = 0, head = 0, push = 0, hash = Buffer.alloc(32), later = '' } = {}) =>
  frame(0, protocol, client, epoch, session, head, push, hash, ...protocol < 4 ? [] : [bytes(Buffer.from(later))]);
export const load = (after = '', budget = 10000) => frame(1, 1, 1, bytes(Buffer.from(after)), budget);
export const keep = ({ client, ino }, start, seq) => frame(6, 1, ino + start, client, seq, 0);
export const letGo = ino => frame(11, 1, ino);
export const bye = frame(8);
export const credit = ino => frame(9, ino, 1);
export const links = pack => frame(4, 1, 1, pack);
export const slots = data => frame(5, 1, 1, data.length, sha(data));
export const ask = call => frame(10, 1, bytes(Buffer.from(JSON.stringify(call))));
export const nameAt = i => `package-${String(i).padStart(5, '0')}.bundled.js`;

// One push creating n files with one piece per file packed back to back.
export function push({ ino }, { n = 1, start = 0, number = 1, data = Buffer.alloc(0), pack = 0, name, long, mixed, folders = 0 } = {}) {
  const changes = [num(n + folders)], size = data.length / n;
  assert(Number.isInteger(size));
  const time = frame(3600000000, 999999999);
  for (let i = 0; i < folders; i++) {
    changes.push(frame(start + i + 1, time, 0, 1, bytes(Buffer.from(`package-${i}`)), 0,
      ino + start + i, 1, 0o755, 1000, 1000, time, time, 0, 0));
  }
  for (let i = 0; i < n; i++) {
    const path = Buffer.from(name ?? nameAt(start + i).padEnd(long ? 240 : 0, 'x'));
    const at = i * size;
    const extents = size ? frame(1, 1, size, mixed && i ? 0 : pack, mixed ? 0 : at, size, 0, sha(data.subarray(at, at + size)).subarray(0, 16)) : num(0);
    const parent = folders ? ino + start + Math.floor(i * folders / n) : 1;
    changes.push(frame(start + folders + i + 1, time, 0, parent, bytes(path), 0, ino + start + folders + i,
      0, 0o644, 1000, 1000, time, time, 0, extents));
  }
  const carried = mixed ? data.subarray(size) : pack ? Buffer.alloc(0) : data;
  const hash = sha(Buffer.concat([...changes, carried]));
  return { hash, bytes: frame(7, number, hash, ...changes, bytes(carried)) };
}

// Write the file from push 1. Each intervening push added to it.
export function rewrite({ client, ino }, name, data, tail, number = 2) {
  const adds = Array.from({ length: number - 2 }, (_, i) => frame(client, i + 2));
  const changes = frame(1, number, 0, 0, 1, ino, 1, bytes(Buffer.from(name)), client, 1, adds.length, ...adds,
    1, 1, data.length, 0, 0, data.length, 0, sha(data).subarray(0, 16),
    tail === undefined ? 0 : frame(1, tail), 0, 0);
  const hash = sha(Buffer.concat([changes, data]));
  return { hash, bytes: frame(7, number, hash, changes, bytes(data)) };
}

// Version 2: remove a file and put a new file in its place, in one push.
export function replace({ client, ino }) {
  const place = frame(1, bytes(Buffer.from(nameAt(0))));
  const old = frame(ino, client, 1, 0); // version of the first Create
  const changes = frame(2,
    2, 0, 0, 4, place, old, 1, // Remove: only
    3, 0, 0, 0, place, 1, old, 3, // Create over it: only | gone
    ino + 1, 0, 0o644, 1000, 1000, 0, 0, 0, 0, 0, 0);
  return frame(7, 2, sha(changes), changes, 0);
}

export class Frame {
  i = 0;
  constructor(buf) { this.buf = buf; }
  num() {
    let n = 0, k = 1;
    for (;;) {
      const b = this.buf.readUInt8(this.i++);
      n += (b % 128) * k;
      if (b < 128) return n;
      k *= 128;
    }
  }
  bytes(n = this.num()) { this.i += n; assert(this.i <= this.buf.length); return this.buf.subarray(this.i - n, this.i); }
  // Empty files only: the moving listing needs the inode and the name edits,
  // not a second general decoder for the protocol.
  emptyFile() {
    const flags = this.buf.readUInt8(this.i++);
    assert.equal(flags & 23, 16); // file, one link, alive
    const ino = this.num();
    this.num(); this.num(); this.num(); // mode and owners
    assert.equal(this.num(), 0);
    this.num(); this.num(); // mtime
    if (!(flags & 32)) { this.num(); this.num(); }
    this.bytes(); this.num(); this.num(); // target and version
    assert.equal(this.num(), 0); // no additions
    this.num();
    if (!(flags & 64)) this.num();
    if (!(flags & 8)) { this.num(); this.bytes(); }
    return ino;
  }
  renameNews(rev) {
    assert.equal(this.num(), rev);
    this.num(); this.num(); this.num(); // client, push, clean
    assert.equal(this.num(), 1); // last
    this.num();
    const edits = new Map();
    for (let i = this.num(); i; i--) {
      const kind = this.num();
      if (kind === 0) {
        this.emptyFile(); assert.equal(this.num(), 0); this.num(); // same content
      } else if (kind === 1) {
        assert.equal(this.num(), 1);
        const name = this.bytes().toString();
        if (this.num()) {
          edits.set(name, this.num()); assert.equal(this.num(), 0); assert.equal(this.num(), rev);
        } else edits.set(name, null);
        this.num(); // keep
      } else {
        assert.equal(kind, 2); this.num(); this.num(); this.num(); // touch parent
      }
    }
    assert.equal(this.i, this.buf.length);
    return edits;
  }
  // From version 4 on.
  credit() {
    const c = { bytes: this.num(), files: this.num(), ino: this.num(), count: this.num(), freeBytes: this.num(), freeFiles: this.num(),
      more: this.num(), write: this.num(), fresh: this.num(), later: this.bytes().toString() };
    assert.equal(this.i, this.buf.length);
    return c;
  }
  facts() {
    return { epoch: this.bytes(8), client: this.num(), session: this.num(), head: this.num(),
      push: this.num(), hash: this.bytes(32), rev: this.num(), floor: this.num(),
      space: this.num(), files: this.num(), ino: this.num(), count: this.num() };
  }
}
