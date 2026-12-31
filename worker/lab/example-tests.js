// The example that people copy (../example): it starts, lets in who may come, and sends away who may not any more.
import WebSocket from 'ws';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { setTimeout as wait } from 'node:timers/promises';
import { Frame, hello } from './wire-tests.js';

const base = process.argv[2];
const soon = (ws, event) => once(ws, event, { signal: AbortSignal.timeout(5000) });
const as = token => ({ Authorization: `Bearer ${token}` });
const post = async (token, body) => {
  const r = await fetch(`${base}/team`, { method: 'POST', headers: as(token), body: JSON.stringify(body) });
  return r.ok ? r.json() : r.status;
};
const dial = () => new WebSocket(`${base}/team`.replace('http', 'ws'), { headers: as('b') });
const status = async ws => {
  const [, r] = await soon(ws, 'unexpected-response');
  return r.statusCode;
};

for (let i = 0; ; i++) {
  const r = await fetch(`${base}/team`).catch(() => null);
  if (r) { assert.equal(r.status, 401); break; }
  assert(i < 200, 'the example does not start');
  await wait(100);
}
assert.equal(await post('constructor', { do: 'status' }), 401);
assert.equal(await post('b', { allow: 'alice', access: 'write' }), 403);
assert.equal(await status(dial()), 403);

assert.deepEqual(await post('a', { allow: 'alice', access: 'write' }), {});
const alice = dial();
await soon(alice, 'open');
const heard = [];
const credits = [];
alice.on('message', (bytes, binary) => {
  const frame = binary && new Frame(bytes);
  heard.push(frame ? frame.num() : 'text');
  if (heard.at(-1) === 3) credits.push(frame.credit());
});
alice.send(hello());
const until = async n => { for (let i = 0; heard.length < n; i++) { assert(i < 100, `heard only ${heard}`); await wait(50); } };
await until(1);
assert.equal(heard[0], 0, 'no Welcome');
assert.deepEqual(await post('a', { do: 'mkdir', path: 'notes' }), { rev: 1 });
await until(2);
assert.equal(heard[1], 2, 'no News');
assert.equal((await post('a', { do: 'list', path: '' })).names[0].name, 'notes');

// Another right is said at once, without an end of the connection (A8).
assert.deepEqual(await post('a', { allow: 'alice', access: 'read' }), {});
await until(3);
assert.deepEqual([credits[0].write, credits[0].more, credits[0].bytes], [0, 0, 0]);
assert.ok(credits[0].count > 0); // numbers it gets all the same (B10)
assert(credits[0].freeBytes > 0);
assert.deepEqual(await post('a', { allow: 'alice', access: 'write' }), {});
await until(4);
assert.deepEqual([credits[1].write, credits[1].more, credits[1].count > 0, credits[1].bytes > 0], [1, 0, true, true]);
assert.deepEqual(heard, [0, 2, 3, 3]); assert.equal(alice.readyState, WebSocket.OPEN);

const gone = soon(alice, 'close');
assert.deepEqual(await post('a', { allow: 'alice' }), {});
await gone;
assert.equal(await status(dial()), 403);
console.log('the example works');
