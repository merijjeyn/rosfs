import WebSocket from 'ws';
import assert from 'node:assert/strict';
import { randomUUID, randomBytes } from 'node:crypto';
import { setTimeout as wait } from 'node:timers/promises';

const base = process.argv[2];
const live = base.startsWith('https:');
const headers = { Authorization: `Bearer ${process.env.TOKEN}` };
const url = (path, folder) => `${base}/${path}${path.includes('?') ? '&' : '?'}folder=${folder}`;
const post = (folder, path, body) => fetch(url(path, folder), { headers, method: 'POST', body,
  redirect: 'error', signal: AbortSignal.timeout(45000) });
async function request(folder, path, body) {
  const response = await post(folder, path, body);
  const text = await response.text();
  assert.equal(response.status, 200, `${path}: ${text.slice(0, 300)}`);
  return text;
}
const status = async folder => JSON.parse(await request(folder, 'status'));
const call = (folder, cmd) => request(folder, 'call', cmd);
async function until(fn) {
  for (let i = 0; i < 50; i++) {
    if (await fn()) return;
    await wait(100);
  }
  assert.fail('timeout');
}
async function connect(folder, who, session) {
  const ws = new WebSocket(url(`ws?who=${who}`, folder).replace(/^http/, 'ws'), { headers, handshakeTimeout: 10000 });
  const queue = [];
  ws.on('message', (bytes, binary) => queue.push({ bytes, binary }));
  const peer = {
    send: cmd => ws.send(Buffer.from(cmd)),
    async expect(want) {
      await until(() => queue.length || ws.readyState === ws.CLOSED);
      assert.ok(queue.length, `${who} disconnected`);
      const { bytes, binary } = queue.shift();
      assert.equal(binary, want !== 'pong');
      if (Buffer.isBuffer(want)) assert(bytes.equals(want));
      else assert.equal(bytes.toString(), want, `${who} expected ${want}`);
    },
    ping: () => ws.send('ping'),
    close: () => ws.close(),
    async closed() {
      await until(() => ws.readyState === ws.CLOSED);
      assert.equal(queue.length, 0, 'sent after the peer should have been closed');
    },
  };
  ws.on('open', () => peer.send('hello'));
  await peer.expect(`session:${session}`);
  return peer;
}

async function sockets() {
  const f = randomUUID();
  const a = await connect(f, 'a', 1), b = await connect(f, 'b', 2);
  assert.equal(await call(f, 'sql'), 'exact');
  const begin = async () => { a.send('put'); await until(async () => (await status(f)).waiting); };
  const release = async () => { await request(f, 'release'); await until(async () => !(await status(f)).waiting); };
  await begin();
  b.send('add');
  await b.expect('added:1');
  await release();
  await a.expect('news:1');
  await a.expect('added:2');
  b.send('get');
  await b.expect('news:2');
  await b.expect('at:2');
  console.log('SQL values, news and replies around PUT: ok');

  // B2: both failures happen after staging news and after writing the row.
  for (const cmd of ['fail', 'trap']) {
    const before = await status(f);
    assert.ok(before.memory);
    const failure = await post(f, 'call', cmd);
    assert.equal(failure.status, 500);
    const e = await failure.json();
    if (cmd === 'trap') assert.equal(e.error, 'RuntimeError');
    else assert.match(e.message, /UNIQUE constraint failed/);
    const after = await status(f);
    assert.equal(after.boot, before.boot);
    assert.equal(after.memory, undefined);
    b.send('get'); a.send('get');
    await a.expect('at:2'); await b.expect('at:2');
  }
  console.log('error/trap: no change or send, fresh wasm in same object: ok');

  const big = randomBytes(4 << 20);
  b.send(big);
  await b.expect(big.subarray(3 << 20));
  b.send('alarm');
  await b.expect('set');
  await a.expect('alarm:2'); await b.expect('alarm:2');
  console.log('4 MiB in, 1 MiB out, alarm: ok');

  await begin();
  await request(f, 'read-only?who=a');
  await release();
  await a.expect('denied');
  await request(f, 'read-only?who=nobody');
  await begin();
  const newer = await connect(f, 'a', 3);
  a.send('add');
  a.ping(); await a.expect('pong'); // both sockets still live
  await release();
  newer.send('get'); await newer.expect('at:2');
  newer.send('add'); await newer.expect('added:3'); await b.expect('news:3');
  a.ping(); await a.expect('pong');
  a.close();
  const batch = post(f, 'batch', randomBytes(1024));
  await until(async () => (await status(f)).waiting);
  assert.equal(await call(f, 'get'), 'at:3'); // newer host call, answered first
  await release();
  assert.deepEqual(new Uint8Array(await (await batch).arrayBuffer()), Uint8Array.of(1, 2, 1));
  await request(f, 'revoke?who=a'); await newer.closed();
  await request(f, 'forget?session=2'); await b.closed();
  console.log('delayed host reply, mixed bucket batch, revoke and forget: ok');

  // A trap loses all pending tickets. The old result must not reach the new core.
  const pending = await connect(f, 'c', 4);
  pending.send('put');
  await until(async () => (await status(f)).waiting);
  assert.equal((await post(f, 'call', 'trap')).status, 500);
  assert.equal(await call(f, 'get'), 'at:3');
  await release(); await pending.closed();
  assert.equal(await call(f, 'get'), 'at:3');
  // The host's principal must reach authorize unchanged, even a leading U+FEFF.
  await request(f, 'read-only?who=%EF%BB%BFb');
  assert.equal(await request(f, 'call?who=%EF%BB%BFb', 'add'), 'denied');
  console.log('permission downgrade, exact principal, stale message + stale PUT with two live sessions: ok');
}

async function pressure() {
  const f = randomUUID();
  const closing = await connect(f, 'a', 1), slow = await connect(f, 'b', 2), live = await connect(f, 'c', 3);
  const amounts = JSON.parse(await request(f, 'faults'));
  assert.equal(amounts.length, 3);
  assert(amounts.every(Number.isFinite), 'runtime lacks WebSocket.bufferedAmount');
  assert.equal(await call(f, 'add'), 'added:1');
  live.send('get');
  await live.expect('news:1'); await live.expect('at:1');
  await closing.closed(); await slow.closed();
  live.close();
  console.log('closing and over-budget sockets do not block a broadcast: ok');
}

async function hibernate() {
  const f = randomUUID(), a = await connect(f, 'a', 1);
  const before = await status(f);
  await wait(15000);
  a.ping(); await a.expect('pong');
  a.send('add'); await a.expect('added:1');
  const after = await status(f);
  assert.equal(after.pongs, 1);
  assert.notEqual(after.boot, before.boot, 'did not hibernate');
  a.close();
  console.log('automatic pong, socket and session survived; changed object instance:', after.boot !== before.boot);
}

async function measure() {
  const f = randomUUID();
  await call(f, 'init');
  const before = await status(f);
  async function run(op) {
    const t = performance.now();
    const m = JSON.parse(await request(f, `measure?op=${op}`));
    console.log(JSON.stringify({ ...m, roundTripMs: Math.round(performance.now() - t) }));
    if (op === 'get' || op === 'start' || op === 'scan') assert(m.ms > 1, 'clock did not advance');
    return m;
  }
  await run('empty');
  for (const op of ['get', 'start', 'trap']) {
    const m = await run(op);
    assert.equal(m.last, 'at:0');
    assert.equal(m.after, m.before);
  }
  for (let i = 0; i < 10; i++) {
    const m = await run(i % 2 ? 'multi' : 'write');
    assert(m.written >= 10000);
  }
  const probe = await run('probe');
  assert.equal(probe.last, 'sum:149985000');
  assert(probe.read >= 30000);
  const m = await run('scan');
  assert.equal(m.last, 'sum:499950000');
  assert(m.read >= 100000);
  const after = await status(f);
  assert(after.bytes > before.bytes);
  console.log('database bytes', before.bytes, '->', after.bytes);
}

async function restore() {
  const f = randomUUID();
  await call(f, 'init');
  assert.equal(await call(f, 'add'), 'added:1');
  if (live) {
    const mark = await request(f, 'mark');
    assert.equal(await call(f, 'add'), 'added:2');
    const old = await status(f);
    assert.equal((await post(f, 'rewind', mark)).status, 503);
    await until(async () => (await post(f, 'status')).ok);
    assert.notEqual((await status(f)).boot, old.boot);
    assert.equal(await call(f, 'get'), 'at:1');
    console.log('PITR observed by Blood: ok');
  } else console.log('cloud only: PITR');
  const epoch = async path => Buffer.from(await (await post(f, path, 'epoch')).arrayBuffer());
  const original = await epoch('call');
  assert.equal(original.length, 8);
  const next = await epoch('restored');
  assert.equal(next.length, 8);
  assert.notDeepEqual(next, Buffer.alloc(8));
  assert.notDeepEqual(next, original);
  assert.deepEqual(await epoch('call'), next, 'epoch not persisted');
  console.log('explicit restore changed epoch: ok');
}

const tests = { sockets, pressure, hibernate, measure, restore, bucket: async () => console.log(await request(randomUUID(), 'bucket')) };
await until(async () => {
  try { return (await fetch(`${base}/status`)).status === 401; } catch { return false; }
});
for (const name of process.argv.length > 3 ? process.argv.slice(3) : Object.keys(tests)) {
  if (!live && name === 'bucket') console.log(`cloud only: ${name}`);
  else await tests[name]();
}
