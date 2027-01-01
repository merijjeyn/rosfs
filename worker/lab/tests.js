import WebSocket from 'ws';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes } from 'node:crypto';
import { setTimeout as wait } from 'node:timers/promises';
import { once } from 'node:events';
import { Frame, PROTOCOL, hello, load, push, replace, rewrite, keep, letGo, bye, credit, links, slots, ask, sha, nameAt } from './wire-tests.js';

const base = process.argv[2];
const live = base.startsWith('https:');
const auth = token => ({ Authorization: `Bearer ${token}` });
const admin = auth(process.env.ADMIN), client = auth(process.env.TOKEN);
const post = (folder, path, body, headers = admin) => fetch(`${base}/${folder}${path ? '?test=' + path : ''}`,
  { headers, method: 'POST', body, redirect: 'error', signal: AbortSignal.timeout(45000) });
async function request(folder, path, body) {
  const response = await post(folder, path, body);
  assert.equal(response.status, 200, `${path || 'call'}: HTTP ${response.status}`);
  return response.text();
}
const status = async f => JSON.parse(await request(f, 'status'));
const call = async (f, cmd, data) => JSON.parse(await request(f, '', data ?
  Buffer.concat([Buffer.from(JSON.stringify(cmd) + '\n'), data]) : JSON.stringify(cmd)));
const rev = async f => (await call(f, { do: 'status' })).rev;
async function until(fn) {
  for (let i = 0; i < 100; i++) {
    if (await fn()) return;
    await wait(100);
  }
  assert.fail('timeout');
}
const opened = new Set(), folders = new Set();
function fresh() { const f = 'lab-' + randomUUID(); folders.add(f); return f; }
async function connect(f, who, last, { reset = false, trace } = {}) {
  const path = trace ? '?test=restore' : who ? `?test=ws&who=${encodeURIComponent(who)}` : '';
  const ws = new WebSocket(`${base}/${f}${path}`.replace(/^http/, 'ws'),
    { headers: path ? admin : client, handshakeTimeout: 15000 });
  opened.add(ws);
  if (trace) ws.on('upgrade', res => { trace.front = res.headers['x-rosfs-front'] ?? null; });
  const queue = [];
  let wake;
  ws.on('message', (bytes, binary) => { queue.push({ bytes, binary }); wake?.(); });
  ws.on('close', () => { opened.delete(ws); wake?.(); });
  await once(ws, 'open');
  const peer = {
    send: bytes => ws.send(bytes),
    async take(kind) {
      if (!queue.length && ws.readyState !== ws.CLOSED) {
        let timer;
        try {
          await new Promise((resolve, reject) => {
            wake = resolve;
            timer = setTimeout(() => reject(Error(`timeout waiting for ${kind}`)), 30000);
          });
        } finally { clearTimeout(timer); wake = undefined; }
      }
      assert(queue.length, `${who} disconnected waiting for ${kind}`);
      const { bytes, binary } = queue.shift();
      if (trace && !binary && !trace.object) {
        trace.object = JSON.parse(bytes).object;
        assert(trace.object, 'missing Durable Object version');
        return this.take(kind);
      }
      if (kind === 'pong') { assert(!binary); assert.equal(bytes.toString(), 'pong'); return; }
      const r = new Frame(bytes);
      assert(binary);
      if (kind !== 'hello') assert.equal(r.num(), kind, `${who} expected ${kind}`);
      return r;
    },
    async news(rev, credit = false) {
      let size = 0;
      for (;;) {
        const r = await this.take(2);
        assert.equal(r.num(), rev, 'news out of order');
        r.num(); r.num(); r.num();
        size += r.buf.length;
        if (r.num()) break;
      }
      if (credit) await this.take(3);
      return size;
    },
    async closed() {
      await until(() => ws.readyState === ws.CLOSED);
      assert.equal(queue.length, 0, 'sent after close');
    },
    close: () => ws.close(1000),
  };
  peer.send(hello(last));
  const msg = await peer.take('hello');
  const reply = msg.num();
  if (trace) trace.reply = reply;
  assert(reply === 0 || reply === 1, `unexpected Hello reply ${reply}`);
  const reason = reply === 1 && msg.num();
  peer.facts = msg.facts();
  if (trace) {
    trace.head = peer.facts.head;
    trace.epoch = peer.facts.epoch.toString('hex');
  }
  assert.equal(reply, reset ? 1 : 0, 'unexpected Welcome or Reset');
  if (reset) assert.equal(reason, 1, 'restore not reported');
  return peer;
}

async function sockets() {
  const f = fresh();
  assert.equal((await post(f, '', '{}', client)).status, 401);
  const a = await connect(f, 'a'), b = await connect(f, 'b');
  assert.equal(a.facts.session, 1); assert.equal(b.facts.session, 2);
  await request(f, "exact");
  const begin = async bytes => {
    await request(f, 'hold'); a.send(bytes);
    await until(async () => (await status(f)).waiting);
  };
  const release = async () => { await request(f, 'release'); await until(async () => !(await status(f)).waiting); };
  const one = push(a.facts, { data: randomBytes(1024), name: Buffer.from([255, 1]) });
  await begin(one.bytes);
  b.send(push(b.facts).bytes);
  await b.news(1, true);
  await release();
  a.send(load());
  await a.news(1); await a.news(2, true); await a.take(4);
  b.send(ask({ do: 'status' }));
  await b.news(2);
  const answer = await b.take(12); assert.equal(answer.num(), 1);
  assert.equal(JSON.parse(answer.bytes()).rev, 2);
  const stat = await call(f, { do: 'stat', path: '\xff\x01' });
  assert.equal(stat.mtime_ns, 999999999);
  console.log('D5 name and time, news and replies around PUT: ok');

  for (const cmd of ['sql', 'trap']) {
    const before = await status(f);
    assert.ok(before.memory);
    const failure = await post(f, cmd);
    assert.equal(failure.status, 500, 'step did not roll back');
    const e = await failure.json();
    if (cmd === 'trap') assert.equal(e.error, 'RuntimeError');
    else assert.match(e.message, /UNIQUE constraint failed/);
    const after = await status(f);
    assert.equal(after.boot, before.boot);
    assert.equal(after.memory, undefined);
    assert.equal(await rev(f), 2, 'partial push persisted');
    for (const p of [a, b]) { p.send(load()); await p.take(4); }
  }
  await request(f, 'alarm'); await until(async () => (await status(f)).alarms > 0);
  console.log('SQL failure and wasm trap after writing: no change or send, fresh instance; alarm: ok');

  const two = push(a.facts, { start: 1, number: 2, data: randomBytes(64) });
  await begin(two.bytes);
  await request(f, 'read-only&who=a');
  await release();
  const denial = await a.take(11); assert.equal(denial.num(), 2); assert.equal(denial.num(), 1);
  await request(f, 'read-only&who=nobody');
  await begin(two.bytes);
  await request(f, 'linger');
  const newer = await connect(f, 'a', { ...a.facts, head: 2, push: 1, hash: one.hash });
  a.send('ping'); await a.take('pong');
  await release();
  a.send('ping'); await a.take('pong'); a.send(two.bytes); await a.closed();
  assert.equal(await rev(f), 2, 'old PUT applied');
  newer.send(two.bytes); await newer.news(3, true); await b.news(3);
  await request(f, 'hold');
  const batch = call(f, { do: 'write', path: 'later' }, randomBytes(1024));
  await until(async () => (await status(f)).waiting);
  assert.equal(await rev(f), 3);
  await release(); assert.equal((await batch).rev, 4);
  await newer.news(4); await b.news(4);
  await request(f, 'hold');
  newer.send(push(newer.facts, { number: 3, start: 2, data: randomBytes(100) }).bytes);
  await until(async () => (await status(f)).waiting);
  await request(f, 'revoke&who=a'); await newer.take(11); await newer.closed();
  await release(); assert.equal(await rev(f), 4, 'revoked PUT applied');
  await request(f, 'forget&client=' + b.facts.client); await b.take(11); await b.closed();
  console.log('permission downgrade after PUT, stale socket + completion, delayed host reply, revoke and forget: ok');

  const pending = await connect(f, 'c');
  await request(f, 'hold'); pending.send(push(pending.facts, { data: randomBytes(100) }).bytes);
  await until(async () => (await status(f)).waiting);
  assert.equal((await post(f, 'trap')).status, 500);
  assert.equal(await rev(f), 4);
  await release(); await pending.closed();
  assert.equal(await rev(f), 4);
  await request(f, 'read-only&who=%EF%BB%BFb');
  const denied = await request(f, 'call&who=%EF%BB%BFb', JSON.stringify({ do: 'mkdir', path: 'x' }));
  assert.equal(JSON.parse(denied).error, 'no access');
  console.log('lost ticket invalidated, exact principal: ok');
}

async function refused(f, last) {
  const ws = new WebSocket(`${base}/${f}`.replace(/^http/, 'ws'), { headers: client });
  opened.add(ws);
  await once(ws, 'open');
  const closed = once(ws, 'close');
  ws.send(hello(last));
  const [bytes] = await once(ws, 'message', { signal: AbortSignal.timeout(5000) });
  assert(bytes.equals(Buffer.of(11, 0, 0, 1)), 'expected permanent protocol refusal');
  assert.equal((await closed)[0], 1008);
  opened.delete(ws);
}

async function version() {
  const f = fresh();
  for (const protocol of [1, 2, 3, PROTOCOL + 1]) await refused(f, { protocol });
  // One of a later version says more than this server knows, and is served all the same.
  const a = await connect(f, null, { later: 'what only 0.2 knows' });
  // A4, B10: client numbers count from the clock, 1,024 for a millisecond, so that none is given out twice.
  assert(Math.abs(a.facts.client / 1024 - Date.now()) < 60000, `client number ${a.facts.client}`);
  a.send(push(a.facts).bytes); await a.news(1, true);
  a.send(replace(a.facts)); await a.news(2, true);
  assert.equal((await call(f, { do: 'stat', path: nameAt(0) })).ino, a.facts.ino + 1);
  a.close();
  console.log('F7: old and future Hello refused, current client replaced a removed name: ok');
}

async function replay() {
  const f = fresh();
  const maker = await connect(f), b = await connect(f, 'b');
  const cut = push(maker.facts);
  maker.send(cut.bytes); maker.close(); // before reading the answer
  await b.news(1);
  const again = await connect(f, null, { ...maker.facts, push: 1, hash: cut.hash });
  assert.equal(again.facts.push, 1, 'cut forgotten');
  assert(again.facts.hash.equals(cut.hash));
  assert.equal(again.facts.rev, 1);
  again.send(cut.bytes);
  again.send(load()); await again.take(4);
  assert.equal(await rev(f), 1, 'replayed push counted twice');
  b.send(load()); await b.take(4);
  b.close(); again.close();
  console.log('lost reply, reconnect and identical cut counted once: ok');
}

async function pressure() {
  const f = fresh();
  const closing = await connect(f, 'a'), slow = await connect(f, 'b'), c = await connect(f, 'c');
  const amounts = JSON.parse(await request(f, 'faults'));
  assert.equal(amounts.length, 3); assert(amounts.every(Number.isFinite));
  assert.equal((await call(f, { do: 'mkdir', path: 'x' })).rev, 1);
  c.send(load()); await c.news(1); await c.take(4);
  await closing.closed(); await slow.closed(); c.close();
  console.log('closing and over-budget sockets do not block a broadcast: ok');
}

async function hibernate() {
  const f = fresh(), a = await connect(f);
  // H4: a bucket timeout left behind by the push would keep this instance awake.
  a.send(push(a.facts, { data: randomBytes(64) }).bytes); await a.news(1, true);
  const before = await status(f);
  assert(before.attempts > 0);
  await wait(15000);
  a.send('ping'); await a.take('pong');
  a.send(push(a.facts, { number: 2, start: 1 }).bytes); await a.news(2, true);
  const after = await status(f);
  assert.equal(after.pongs, 1);
  assert.notEqual(after.boot, before.boot, 'did not hibernate');
  a.close();
  console.log('automatic pong and session survived hibernation: ok');
}

async function rewind(f, mark) {
  const old = await status(f);
  assert.equal((await post(f, 'rewind', mark)).status, 503);
  await until(async () => (await post(f, 'status')).ok);
  assert.notEqual((await status(f)).boot, old.boot);
}

async function deployment() {
  console.log('Press Enter after deploying the second build.');
  try { await once(process.stdin, 'data', { signal: AbortSignal.timeout(180000) }); }
  finally { process.stdin.pause(); }
}

async function restore(split = false) {
  const f = fresh(), steps = [];
  const report = () => `B10 ${f} ${JSON.stringify(steps)}`;
  try {
    await recoveries(f, steps, split);
    assert(steps.every(s => s.front && s.object), 'missing Cloudflare version');
  } catch (error) { throw new Error(`${error.message}\n${report()}`, { cause: error }); }
  console.log(report());
}

async function recoveries(f, steps, split) {
  function join(phase, last) {
    const trace = { phase, at: new Date().toISOString(), front: null, object: null, head: null, epoch: null };
    steps.push(trace);
    return connect(f, null, last, { reset: !!last, trace });
  }
  const a = await join('initial');
  const first = push(a.facts);
  a.send(first.bytes); await a.news(1, true);
  const mark = live && await request(f, 'mark');
  const lost = push(a.facts, { start: 1, number: 2 });
  a.send(lost.bytes); await a.news(2, true);
  a.close(); await a.closed();
  if (live) await rewind(f, mark);
  else console.log('cloud only: PITR');
  const r = await post(f, 'restored');
  const announced = r.headers.get('X-RosFS-Object');
  steps.push({ phase: 'restored()', at: new Date().toISOString(),
    front: r.headers.get('X-RosFS-Front'), object: announced });
  assert.equal(r.status, 200, 'restored()');
  const back = await join('announced', { ...a.facts, head: 2, push: 2, hash: lost.hash });
  assert(!back.facts.epoch.equals(a.facts.epoch), 'restored epoch reused');
  assert(back.facts.head > 2, 'revision reused');
  if (live) {
    assert.equal(back.facts.push, 1, 'did not report missing push');
    assert(back.facts.hash.equals(first.hash));
    assert.equal((await call(f, { do: 'list' })).names.length, 1);
    back.send(lost.bytes); await back.news(back.facts.head + 1, true);
  }
  back.close();
  console.log('B10 Reset, epoch and revision fence' + (live ? ', lost push reported + replayed after PITR' : '') + ': ok');
  if (!live) return;

  // B10: a client that joined between recoveries has an unsent file with an
  // inode the backup never gave out. It must still be able to use that inode.
  await back.closed();
  const between = await join('between');
  const data = randomBytes(100), pending = push(between.facts, { name: 'unsent', data });
  between.close(); await between.closed();
  await wait(2000); // more than the random part of the restore counter
  if (split) {
    console.log(`B10 ${f} before deployment ${JSON.stringify(steps)}`);
    await deployment();
  }
  await rewind(f, mark);
  // No restored() this time: the Hello itself must fence the old numbers.
  const again = await join('unannounced', between.facts);
  assert(again.facts.head > between.facts.head, 'second recovery went backwards');
  assert(!again.facts.epoch.equals(a.facts.epoch) && !again.facts.epoch.equals(between.facts.epoch));
  again.send(pending.bytes); await again.news(again.facts.head + 1, true);
  assert.equal((await call(f, { do: 'stat', path: 'unsent' })).ino, between.facts.ino);
  assert.equal(JSON.parse(await request(f, 'get', 'unsent')).sha, sha(data).toString('hex'));
  again.close();
  if (split) assert.notEqual(steps.at(-1).object, announced, 'same Durable Object version handled both restores');
  console.log('B10 unannounced second PITR, unsent inode and bytes survived: ok');
}

// A4, B10: the storage is put back, and somebody new gets in before restored(). The one whose confirmed
// push is gone must hear of it. 0.1.0 gave the new one the same number, and nobody was told.
async function gap() {
  if (!live) return console.log('cloud only: gap');
  const f = fresh(), a = await connect(f);
  a.send(push(a.facts).bytes); await a.news(1, true); a.close(); await a.closed();
  const mark = await request(f, 'mark');
  const b = await connect(f), gone = push(b.facts, { name: 'confirmed' });
  b.send(gone.bytes); await b.news(2, true); b.close(); await b.closed();
  await rewind(f, mark);
  const c = await connect(f);
  c.send(push(c.facts, { name: 'inside' }).bytes); await c.news(2, true); c.close(); await c.closed();
  await request(f, 'restored');
  const back = await connect(f, null, { ...b.facts, head: 2, push: 1, hash: gone.hash }, { reset: true });
  assert.equal(back.facts.push, 0, 'the push that is gone was not reported');
  assert.deepEqual((await call(f, { do: 'list' })).names.map(x => x.name).sort(), [nameAt(0), 'inside'].sort());
  back.close();
  console.log('B10 somebody got in before restored(), and the push that is gone is reported all the same: ok');
}

async function slot(peer, data) {
  peer.send(slots(data));
  const reply = await peer.take(8); assert.equal(reply.num(), 1); assert.equal(reply.num(), 1);
  return { pack: reply.num(), url: reply.bytes().toString() };
}

async function kept(peer, start = 0, seq = start + 1) {
  peer.send(keep(peer.facts, start, seq));
  const reply = await peer.take(9);
  assert.equal(reply.num(), 1); assert.equal(reply.num(), 1, 'Keep refused');
}

async function readLink(f, path, rev) {
  const file = await call(f, { do: 'read', path, rev });
  assert.equal(file.stretches?.length, 1, `cannot read ${path}`);
  return file.stretches[0].link;
}

// A fresh link checks what the server will still give out. An old link
// checks Tigris itself, even after the server has forgotten the pack.
async function renew(peer, link) {
  const pack = Number(new URL(link).pathname.split('/').pop().split('-')[0]);
  assert(Number.isSafeInteger(pack) && pack > 0);
  peer.send(links(pack));
  const r = await peer.take(7);
  assert.equal(r.num(), 1); assert.equal(r.num(), 1);
  if (!r.num()) return null;
  const url = r.bytes().toString();
  assert.equal(r.num(), 900, 'download lifetime in seconds');
  return url;
}

async function contents(link, expected) {
  assert(link, 'missing download link');
  const r = await fetch(link, { redirect: 'error' });
  if (!expected) {
    await r.body?.cancel();
    assert.equal(r.status, 404, 'unused pack still in bucket');
    return;
  }
  assert.equal(r.status, 200, 'missing pack');
  assert(sha(Buffer.from(await r.arrayBuffer())).equals(sha(expected)), 'wrong contents');
}

async function retention() {
  if (!live) return;
  const f = fresh(), owner = await connect(f);
  const [held, unused, later, old, current, pending] = Array.from({ length: 6 }, () => randomBytes(128));
  owner.send(push(owner.facts, { name: 'held', data: held }).bytes);
  await owner.news(1, true); await kept(owner);
  owner.close(); await owner.closed(); // not Bye
  const heldLink = await readLink(f, 'held');
  assert.equal((await call(f, { do: 'write', path: 'unused' }, unused)).rev, 2);
  const unusedLink = await readLink(f, 'unused');
  assert.equal((await call(f, { do: 'remove', path: 'held' })).rev, 3);
  assert.equal((await call(f, { do: 'remove', path: 'unused' })).rev, 4);
  await request(f, 'expire');
  assert.equal((await call(f, { do: 'status' })).floor, 4);
  assert.equal((await call(f, { do: 'write', path: 'later' }, later)).rev, 5);
  assert.equal((await call(f, { do: 'write', path: 'file' }, old)).rev, 6);
  assert.equal((await call(f, { do: 'write', path: 'file' }, current)).rev, 7);

  // The PUT reached the bucket, but the server is still waiting for the answer.
  const writer = await connect(f);
  await request(f, 'hold');
  writer.send(push(writer.facts, { name: 'pending', data: pending }).bytes);
  await until(async () => (await status(f)).waiting);
  let mark;
  try {
    await request(f, 'waiting'); // 25-hour upload; dead pack only 23 hours old
    await contents(unusedLink, unused);
    mark = await request(f, 'mark');
    await request(f, 'day');
    await contents(unusedLink, null);
    await contents(await readLink(f, 'file', 6), old);
    await contents(await readLink(f, 'file'), current);
  } finally { await request(f, 'release'); }
  await writer.news(8, true);
  await contents(await readLink(f, 'pending'), pending);
  await contents(await renew(writer, heldLink), held);
  assert(!await renew(writer, unusedLink));
  writer.close(); await writer.closed();

  // This file dies *after* the bookmark. A rewind inside its day must work.
  assert.equal((await call(f, { do: 'remove', path: 'later' })).rev, 9);
  await request(f, 'expire');
  assert.equal((await call(f, { do: 'status' })).floor, 9);
  await rewind(f, mark); await request(f, 'restored');
  assert.deepEqual((await call(f, { do: 'list' })).names.map(n => n.name), ['file', 'later']);
  await contents(await readLink(f, 'later'), later);
  await contents(await readLink(f, 'file'), current);
  await contents(await readLink(f, 'file', 6), old);
  console.log('A11 alarm: unused pack gone, history, keep, pending PUT and rewound tree readable: ok');
}

async function keeps() {
  if (!live) return;
  const f = fresh(), a = await connect(f);
  const [first, second, other, current] = Array.from({ length: 4 }, () => randomBytes(128));
  a.send(push(a.facts, { name: 'a', data: first }).bytes);
  await a.news(1, true); await kept(a);
  const one = await readLink(f, 'a');
  // A second Keep on the same inode adds to the first. Neither push ends it.
  a.send(rewrite(a.facts, 'a', second).bytes);
  await a.news(2, true); await kept(a, 0, 2);
  const two = await readLink(f, 'a');
  a.send(push(a.facts, { name: 'b', start: 2, number: 3, data: other }).bytes);
  await a.news(3, true); await kept(a, 2);
  const three = await readLink(f, 'b');
  assert.equal((await call(f, { do: 'write', path: 'new' }, current)).rev, 4);
  assert.equal((await call(f, { do: 'rename', path: 'new', to: 'a' })).rev, 5);
  assert.equal((await call(f, { do: 'remove', path: 'b' })).rev, 6);
  for (let rev = 4; rev <= 6; rev++) await a.news(rev);
  await contents(await renew(a, two), second);
  await request(f, 'expire');
  assert.equal((await call(f, { do: 'status' })).floor, 6);
  await request(f, 'day');
  await contents(await renew(a, one), first);
  await contents(await renew(a, two), second);
  await contents(await renew(a, three), other);

  a.send(letGo(a.facts.ino));
  assert(!await renew(a, one) && !await renew(a, two));
  await request(f, 'day');
  await contents(one, null); await contents(two, null);
  await contents(await renew(a, three), other);
  a.send(bye); await a.closed();
  await request(f, 'day');
  await contents(three, null);
  await contents(await readLink(f, 'a'), current);
  console.log('A6 D2: both kept versions survived replacement and history; LetGo and Bye released only their packs: ok');
}

// F7: the old server wrote every row; the updated client still has the same
// journal (client, session, epoch, push hash) and an upload it hasn't sent.
async function upgrade() {
  const f = fresh(), before = {}, after = {};
  const old = await connect(f, null, { protocol: 2 }, { trace: before });
  const first = randomBytes(128), second = Buffer.concat([first, randomBytes(64)]);
  const third = Buffer.concat([second, randomBytes(32)]), other = randomBytes(96), pending = randomBytes(256);
  old.send(push(old.facts, { name: 'log', data: first }).bytes); await old.news(1, true);
  const initial = await readLink(f, 'log');
  old.send(rewrite(old.facts, 'log', second, first.length).bytes); await old.news(2, true);
  const added = rewrite(old.facts, 'log', third, second.length, 3);
  old.send(added.bytes); await old.news(3, true);
  await kept(old); // the version before either addition
  assert.equal((await call(f, { do: 'write', path: 'other' }, other)).rev, 4);
  await old.news(4);
  const { pack, url } = await slot(old, pending);
  const put = await fetch(url, { method: 'PUT', body: pending, redirect: 'error',
    headers: { 'x-amz-checksum-sha256': sha(pending).toString('base64') } });
  await put.body?.cancel(); assert.equal(put.status, 200);
  const next = push(old.facts, { name: 'pending', start: 3, number: 4, data: pending, pack });
  const last = { ...old.facts, head: 4, push: 3, hash: added.hash };
  old.close(); await old.closed();
  console.log(`F7 ${f} protocol 2`, before);
  await deployment();

  await refused(f, { ...last, protocol: 2 });
  const a = await connect(f, null, last, { trace: after });
  console.log(`F7 ${f} protocol ${PROTOCOL}`, after);
  assert(before.object && after.object && before.object !== after.object);
  assert(a.facts.epoch.equals(last.epoch) && a.facts.hash.equals(added.hash));
  assert.equal(a.facts.client, last.client); assert.equal(a.facts.push, 3); assert.equal(a.facts.head, 4);
  const versions = (await call(f, { do: 'history', path: 'log' })).versions;
  assert.deepEqual(versions.map(v => [v.from, v.until]), [[3, 0], [2, 3], [1, 2]]);
  await contents(await readLink(f, 'other'), other);
  await contents(await readLink(f, 'log', 2), second);
  await contents(await readLink(f, 'log', 1), first);
  await contents(await readLink(f, 'log'), third);
  a.send(next.bytes); await a.news(5, true);
  await contents(await readLink(f, 'pending'), pending);
  assert.equal((await call(f, { do: 'restore', path: 'log', rev: 1, to: 'copy' })).rev, 6);
  await a.news(6);
  await contents(await readLink(f, 'copy'), first);
  assert.equal((await call(f, { do: 'remove', path: 'copy' })).rev, 7);
  await a.news(7);
  await request(f, 'expire'); await request(f, 'day');
  assert.equal((await call(f, { do: 'status' })).floor, 7);
  await contents(await renew(a, initial), first);
  a.send(bye); await a.closed();
  await request(f, 'day'); await contents(initial, null);
  await contents(await readLink(f, 'log'), third);
  console.log('F7: old client refused, updated client resumed; append, history, restore, keep and upload survived: ok');
}

async function historyLimit() {
  const f = fresh(), held = randomBytes(64), anchor = randomBytes(96);
  await request(f, 'limits');
  const owner = await connect(f);
  owner.send(push(owner.facts, { name: 'held', data: held }).bytes);
  await owner.news(1, true); await kept(owner);
  const link = await readLink(f, 'held');
  owner.close(); await owner.closed();
  assert.equal((await call(f, { do: 'remove', path: 'held' })).rev, 2);
  assert.equal((await call(f, { do: 'write', path: 'anchor' }, anchor)).rev, 3);

  // Stay well inside the age limit. Only pressure on history can move floor.
  let floor = 0;
  const data = new Map();
  for (let rev = 4; rev <= 35; rev++) {
    data.set(rev, randomBytes(rev));
    assert.equal((await call(f, { do: 'write', path: 'file' }, data.get(rev))).rev, rev);
    const s = await call(f, { do: 'status' });
    assert.equal(s.most_history, 4096);
    assert(s.history <= s.most_history && s.floor >= floor && s.floor < rev);
    floor = s.floor;
  }
  assert(floor > 4, 'history never filled');
  assert((await call(f, { do: 'read', path: 'file', rev: floor - 1 })).error);
  const versions = (await call(f, { do: 'history', path: 'file' })).versions;
  assert.deepEqual(versions.map(v => v.from), Array.from({ length: 36 - floor }, (_, i) => 35 - i));
  await request(f, 'day');
  for (const { from, size } of versions) {
    assert.equal(size, data.get(from).length);
    if (live) await contents(await readLink(f, 'file', from), data.get(from));
  }
  // One revision alone exceeds the limit: early trimming cannot make room.
  const reader = await connect(f);
  reader.send(push(reader.facts, { n: 64, folders: 1 }).bytes);
  await reader.news(36, true);
  assert.equal((await call(f, { do: 'remove', path: 'package-0', all: true })).rev, 37);
  await reader.news(37);
  const end = await call(f, { do: 'status' });
  assert(end.floor > floor && end.history <= 4096);
  assert.deepEqual((await call(f, { do: 'list' })).names.map(n => n.name), ['anchor', 'file']);
  await request(f, 'day');
  const promised = await renew(reader, link);
  assert(promised);
  if (live) {
    await contents(promised, held);
    await contents(await readLink(f, 'anchor'), anchor);
    await contents(await readLink(f, 'file'), data.get(35));
  }
  reader.close();
  console.log(`A12 history: revisions ${floor} through 35, oversized removal, current files and Keep: ok`);
}

async function more(peer) {
  peer.send(credit(peer.facts.ino));
  const r = await peer.take(3);
  const bytes = r.num(), files = r.num();
  r.num(); r.num(); // any new block of inode numbers
  const free = r.num(); r.num();
  assert.equal(r.num(), 1, 'not an answer to Credit(more)');
  return { bytes, files, free };
}

async function space() {
  const f = fresh(), size = 65536;
  await request(f, 'limits&space');
  const a = await connect(f);
  assert.equal(a.facts.space, size / 64);
  assert.deepEqual(await more(a), { bytes: size / 4, files: size / 4, free: 3 * size / 4 });
  // The machine used its whole promise, but nobody knows that yet.
  const data = randomBytes(size / 4), pending = push(a.facts, { name: 'promised', data });
  a.close(); await a.closed();
  let reserved = data.length;
  for (let i = 1; i < 100; i++) {
    const b = await connect(f);
    assert(b.facts.space > 0 && b.facts.files > 0);
    reserved += b.facts.space;
    b.close(); await b.closed(); // disconnect, no Bye
  }
  await until(async () => {
    const { clients } = await call(f, { do: 'status' });
    assert.equal(clients.length, 100);
    return clients.every(c => c.connected === false);
  });
  await request(f, 'away&recent'); // nine minutes: no vanished client's space is free
  const freshPeer = await connect(f);
  assert.equal((await more(freshPeer)).bytes, Math.floor((size - reserved) / 4));
  const full = randomBytes(3 * size / 4);
  assert.equal((await call(f, { do: 'write', path: 'full' }, full)).error, 'no space');
  await request(f, 'away'); // eleven minutes: the same request gets a quarter of it all
  assert.equal((await more(freshPeer)).bytes, size / 4);
  assert.equal((await call(f, { do: 'write', path: 'full' }, full)).rev, 1);
  await freshPeer.news(1);
  freshPeer.send(push(freshPeer.facts, { name: 'rest', data: randomBytes(size / 4) }).bytes);
  await freshPeer.news(2, true);
  freshPeer.send(bye); await freshPeer.closed();
  assert.equal((await call(f, { do: 'write', path: 'extra' }, Buffer.of(1))).error, 'no space');

  const back = await connect(f, null, a.facts);
  assert.equal(back.facts.space, 0);
  const blocked = await more(back);
  assert.equal(blocked.bytes, 0); assert.equal(blocked.free, 0);
  back.send(pending.bytes); await back.news(3, true);
  assert.equal((await call(f, { do: 'status' })).bytes, size + data.length);
  if (live) {
    await contents(await readLink(f, 'full'), full);
    await contents(await readLink(f, 'promised'), data);
  }
  assert.equal((await call(f, { do: 'remove', path: 'full' })).rev, 4);
  await back.news(4);
  assert.equal((await more(back)).bytes, (full.length - data.length) / 4);
  back.close();
  console.log('A8 Credit(more): 100 vanished clients, full filesystem, promised write accepted, space returned: ok');
}

async function expiry() {
  const f = fresh(), path = 'file', data = randomBytes(128);
  assert.equal((await call(f, { do: 'write', path }, data)).rev, 1);
  const reader = await connect(f, 'reader');
  const link = await renew(reader, await readLink(f, path));
  assert(link);
  assert.equal(new URL(link).searchParams.get('X-Amz-Expires'), '900');
  await request(f, 'revoke&who=reader');
  const refusal = await reader.take(11);
  assert.equal(refusal.num(), 0); assert.equal(refusal.num(), 1);
  await reader.closed();
  await contents(link, data); // revocation cannot recall an issued link
  console.log('G3: waiting for the real 15-minute Tigris link to expire');
  await wait(910000);
  const r = await fetch(link, { redirect: 'error' });
  await r.body?.cancel();
  assert.equal(r.status, 403, 'expired download link');
  const freshLink = await readLink(f, path);
  assert(new URL(freshLink).pathname === new URL(link).pathname);
  await contents(freshLink, data);
  console.log('G3: Tigris refused the expired link but served the same pack with a new one: ok');
}

async function bucket() {
  const f = fresh(), other = fresh();
  const a = await connect(f), foreign = await connect(other);
  const data = randomBytes(102400);
  const { pack, url } = await slot(a, data), distant = await slot(foreign, data);
  const id = (await status(f)).id;
  assert(new URL(url).pathname.startsWith(`/rosfs-lab/cloud-test/${id}/`), 'wrong filesystem prefix');
  assert(new URL(url).pathname !== new URL(distant.url).pathname, 'filesystems share keys');
  assert(new URL(url).searchParams.get('X-Amz-SignedHeaders').includes('content-length;host;x-amz-checksum-sha256'));
  async function noLink(peer) {
    peer.send(links(pack)); const r = await peer.take(7);
    assert.equal(r.num(), 1); assert.equal(r.num(), 1); assert.equal(r.num(), 0, 'uncommitted pack exposed');
  }
  await noLink(a);
  const begin = performance.now();
  // A PUT and a missing HEAD in the same batch. Only the second is missing.
  foreign.send(push(foreign.facts, { n: 2, pack: distant.pack, data: Buffer.concat([data, data]), mixed: true }).bytes);
  const missing = await foreign.take(11); assert.equal(missing.num(), 1); assert.equal(missing.num(), 3, 'missing pack accepted');
  assert.equal(missing.num(), 1); assert.equal(missing.num(), distant.pack, 'bucket answers swapped');
  assert(performance.now() - begin >= 4500, 'HEAD not retried');
  assert((await status(other)).attempts >= 6);
  await request(other, 'wrong');
  foreign.send(push(foreign.facts, { pack: distant.pack, data }).bytes);
  await foreign.take(11);
  assert.equal(await rev(other), 0);
  console.log('disjoint keys, no links to pending packs, bounded HEAD retries and size check: ok');
  if (live) {
    async function put(body, hash) {
      const r = await fetch(url, { method: 'PUT', body, redirect: 'error', headers: { 'x-amz-checksum-sha256': hash.toString('base64') } });
      await r.body?.cancel();
      return r.status;
    }
    const good = sha(data), wrong = randomBytes(data.length);
    assert.equal(await put(data, good), 200);
    for (const digest of [good, sha(wrong)]) assert((await put(wrong, digest)) >= 400, 'changed signed contents');
    assert((await put(data.subarray(1), good)) >= 400);
    a.send(push(a.facts, { n: 2, pack, data }).bytes); await a.news(1, true);
    await noLink(foreign);
    a.send(links(pack)); const link = await a.take(7);
    assert.equal(link.num(), 1); assert.equal(link.num(), 1); assert.equal(link.num(), 1);
    const get = link.bytes().toString();
    assert.equal(new URL(get).pathname, new URL(url).pathname, 'link crosses packs');
    const r = await fetch(get, { redirect: 'error' }); assert.equal(r.status, 200);
    assert(Buffer.from(await r.arrayBuffer()).equals(data));
    console.log('Tigris signed PUT rejects other length/hash/bytes, HEAD then packed file download: ok');
  }
  a.close(); foreign.close();
}

async function latency() {
  if (!live) return;
  const f = fresh(), writer = await connect(f);
  let number = 0;
  for (const size of [1024, 102400, 1048576]) {
    const data = randomBytes(size);
    const { pack, url } = await slot(writer, data);
    const r = await fetch(url, { method: 'PUT', body: data, redirect: 'error',
      headers: { 'x-amz-checksum-sha256': sha(data).toString('base64') } });
    await r.body?.cancel(); assert.equal(r.status, 200);
    const start = number * 2;
    writer.send(push(writer.facts, { number: ++number, start, pack, data }).bytes);
    await writer.news(start + 1, true);
    const path = `inline-${size}`;
    assert.equal((await call(f, { do: 'write', path }, data)).rev, start + 2);
    await writer.news(start + 2);
    const result = JSON.parse(await request(f, 'get', path));
    assert.equal(result.sha, sha(data).toString('hex'));
    console.log(JSON.stringify({ size, ...result.timing }));
  }
  writer.close();
}

async function host() {
  const f = fresh(), path = 'a';
  const data = randomBytes(16 << 20);
  assert.equal((await call(f, { do: 'write', path }, data)).rev, 1);
  assert.equal((await call(f, { do: 'stat', path })).size, data.length);
  const viewer = await connect(f, 'viewer');
  await request(f, 'deny&who=viewer');
  viewer.send(links(1));
  const refused = await viewer.take(11);
  assert.equal(refused.num(), 0); assert.equal(refused.num(), 1);
  await viewer.closed();
  assert.equal((await call(f, { do: 'rename', path, to: 'b' })).rev, 2);
  assert.equal((await call(f, { do: 'remove', path: 'b' })).rev, 3);
  assert((await call(f, { do: 'history', path })).versions.length);
  assert.equal((await call(f, { do: 'restore', path, rev: 1 })).rev, 4);
  const info = await call(f, { do: 'read', path });
  assert.equal(info.size, data.length);
  if (live) {
    const r = await fetch(info.stretches[0].link, { redirect: 'error' });
    assert.equal(r.status, 200);
    assert(Buffer.from(await r.arrayBuffer()).equals(data));
  }
  console.log('host 16 MiB binary write, rename, remove, history, restore, read: ok');
}

// Measure both the visible round trip and time on Cloudflare, with SQL billing
// counts. /time forwards the *same* binary frame to the same hibernating socket.
async function time(f, op, bytes, drain = async () => {}) {
  const start = performance.now();
  const [m] = await Promise.all([request(f, 'time&who=writer', bytes), drain()]);
  const row = { op, ...JSON.parse(m), rtt: Math.round(performance.now() - start) };
  if (op) console.log(JSON.stringify(row));
  return row;
}
async function measure() {
  const f = fresh(), writer = await connect(f, 'writer');
  let number = 0, start = 0;
  const add = async (n, size, op) => {
    const data = randomBytes(n * size);
    const p = push(writer.facts, { n, start, number: ++number, data });
    start += n;
    return time(f, op, p.bytes, () => writer.news(number, true));
  };
  await time(f, 'baseline');
  for (const n of [1, 100, 2000]) await add(n, 64, `push ${n} x 64 B`);
  await add(1, 102400, 'push 100 KiB');
  const before = await status(f);
  const bulk = await add(10000, 80, 'push 10000 x 80 B');
  assert(bulk.written >= 20000);
  assert((await status(f)).bytes > before.bytes);
  writer.close();
}

async function install() {
  if (!live) return;
  const f = fresh(), writer = await connect(f, 'writer');
  const data = randomBytes(10000 * 1024);
  const { pack, url } = await slot(writer, data);
  const start = performance.now();
  const r = await fetch(url, { method: 'PUT', body: data, redirect: 'error',
    headers: { 'x-amz-checksum-sha256': sha(data).toString('base64') } });
  await r.body?.cancel(); assert.equal(r.status, 200);
  console.log('10,000 KiB direct upload ms', Math.round(performance.now() - start));
  const p = push(writer.facts, { folders: 100, n: 10000, data, pack });
  const row = await time(f, 'install 100 dirs, 10000 files', p.bytes, () => writer.news(1, true));
  assert(row.written >= 20200);
  assert.equal((await call(f, { do: 'status' })).bytes, data.length);
  writer.close();
}

async function fanout() {
  const f = fresh(), writer = await connect(f, 'writer'), others = [];
  let start = 0, number = 0;
  for (const count of [1, 10, 50]) {
    const next = Array.from({ length: count - others.length }, (_, i) => connect(f, `peer${others.length + i}`));
    others.push(...await Promise.all(next));
    const bytes = push(writer.facts, { start, number: ++number, n: 100 }).bytes;
    let sizes;
    await time(f, `news 100 x ${count}`, bytes, async () => {
      sizes = await Promise.all([writer.news(number, true), ...others.map(p => p.news(number))]);
    });
    assert(sizes[1] > 5000 && sizes.slice(1).every(n => n === sizes[1]));
    start += 100;
  }
  for (const p of [writer, ...others]) p.close();
}

async function listing() {
  const f = fresh(), writer = await connect(f, 'writer');
  let start = 0, number = 0;
  async function fill(n) {
    const p = push(writer.facts, { start, n, number: ++number });
    writer.send(p.bytes); await writer.news(number, true); start += n;
  }
  async function list(n) {
    let total = 0, elapsed = 0, read = 0, ms = 0, requests = 0, bytes = 0;
    let done = false;
    while (!done) {
      const after = total ? nameAt(total - 1) : '';
      const row = await time(f, null, load(after), async () => {
        const reply = await writer.take(4);
        bytes += reply.buf.length;
        assert.equal(reply.num(), 1); assert.equal(reply.num(), 1); assert.equal(reply.num(), 1);
        assert.equal(reply.bytes().toString(), after);
        done = !!reply.num();
        const count = reply.num(); assert(count > 0 || done);
        let pos = reply.i;
        for (let i = 0; i < count; i++) {
          pos = reply.buf.indexOf(nameAt(total++), pos);
          assert(pos >= 0, 'missing or out of order name');
        }
      });
      elapsed += row.rtt; read += row.read; ms += row.ms; requests++;
    }
    assert.equal(total, n);
    assert(read >= 2 * n);
    console.log(JSON.stringify({ op: `list ${n}`, requests, read, bytes, ms, rtt: elapsed, memory: (await status(f)).memory }));
  }
  await fill(10000); await list(10000);
  const reader = await connect(f, 'reader'); reader.close(); await reader.closed();
  // An hour's workload, one revision per minute. Age the timestamps in
  // SQLite rather than sleeping between pushes. The log itself is real.
  for (let i = 0; i < 60; i++) await fill(600);
  await request(f, 'hour');
  const begin = performance.now();
  const caught = await connect(f, 'reader', reader.facts);
  let bytes = 0;
  for (let rev = 2; rev <= number; rev++) bytes += await caught.news(rev);
  assert.equal(caught.facts.head, 61);
  const rtt = Math.round(performance.now() - begin);
  assert(bytes > 3e6 && bytes <= 4.1 * 1024 ** 2, `unexpected catch-up ${bytes}`);
  console.log(JSON.stringify({ op: 'Hello + 1 hour', bytes, rtt, memory: (await status(f)).memory }));
  caught.close();
  await fill(4000); await list(50000);
  await movingList(f, writer, number);
  writer.close();
}

// E3: the names already loaded plus intervening News must give the tree
// of the last page. The expected names come only from our writes.
async function movingList(f, peer, rev) {
  const want = new Map(), seen = new Map();
  for (let i = 0; i < 50000; i++) want.set(nameAt(i), peer.facts.ino + i);
  let after = '', pages = 0;
  async function rename(path, to) {
    assert(want.has(path) && !want.has(to));
    assert.equal((await call(f, { do: 'rename', path, to })).rev, ++rev);
    want.set(to, want.get(path)); want.delete(path);
    for (const [name, ino] of (await peer.take(2)).renameNews(rev)) {
      if (name > after) continue;
      if (ino === null) seen.delete(name); else seen.set(name, ino);
    }
  }
  for (;;) {
    peer.send(load(after, 9000));
    const r = await peer.take(4);
    assert.equal(r.num(), 1); assert.equal(r.num(), 1); assert.equal(r.num(), 1);
    assert.equal(r.bytes().toString(), after);
    const done = r.num(), count = r.num();
    assert(count || done);
    for (let i = 0; i < count; i++) {
      const name = r.bytes().toString(); r.num(); // born
      assert(name > after && !seen.has(name), 'repeated or out-of-order name');
      seen.set(name, r.emptyFile()); after = name;
      assert.equal(r.num(), 1); assert.equal(r.num(), 0); // empty extents
    }
    assert.equal(r.i, r.buf.length);
    pages++;
    if (done) break;
    // Move the cursor itself to the end and an unseen file to the start.
    await rename(after, `z-${pages}`);
    await rename(nameAt(50000 - pages), `a-${pages}`);
  }
  assert(pages > 1);
  assert.equal(seen.size, want.size);
  for (const [name, ino] of want) assert.equal(seen.get(name), ino, name);
  assert.equal((await call(f, { do: 'status' })).rev, rev);
  console.log(`E3: 50000 names in ${pages} pages, renames across each boundary, revision ${rev}: ok`);
}

async function large() {
  const f = fresh(), maker = await connect(f), other = await connect(f, 'other');
  const n = 11000, data = randomBytes(n * 90);
  const bytes = push(maker.facts, { n, data, long: true }).bytes;
  assert(bytes.length >= 4 << 20);
  maker.send(bytes); await maker.news(1, true);
  const first = await other.take(2);
  assert(first.buf.length >= 1 << 20);
  while (true) {
    const part = await other.take(2); assert.equal(part.num(), 1);
    part.num(); part.num(); part.num();
    if (part.num()) break;
  }
  console.log('WS bytes in/out', bytes.length, first.buf.length, 'wasm', (await status(f)).memory);
  maker.close(); other.close();
}

async function memory() {
  const f = fresh();
  assert.equal(await rev(f), 0);
  for (const loop of ['warm', 'cold', 'trap']) {
    const m = JSON.parse(await request(f, `time&loop=${loop}`));
    assert(m.ms > 1); assert.equal(m.memory, m.before);
    console.log(JSON.stringify({ op: loop, ...m }));
  }
}

const tests = { version, large, memory, sockets, replay, pressure, restore, gap, retention, keeps, historyLimit, space, bucket, latency, host, hibernate, measure, install, fanout, listing };
await until(async () => {
  try { return (await fetch(`${base}/status`, { signal: AbortSignal.timeout(1000) })).status === 401; } catch { return false; }
});
for (const name of process.argv.length > 3 ? process.argv.slice(3) : Object.keys(tests)) {
  try {
    if (live && name === 'split') await restore(true);
    else if (live && name === 'upgrade') await upgrade();
    else if (live && name === 'expiry') await expiry();
    else await tests[name]();
  } finally {
    for (const ws of opened) ws.terminate();
    for (const f of folders) await request(f, 'purge');
    folders.clear();
  }
}
