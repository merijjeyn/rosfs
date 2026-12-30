import module from './cloud.wasm';
import { sqlImports } from './sql.js';

const utf8 = new TextEncoder(), text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
const empty = new Uint8Array();
const epoch = () => crypto.getRandomValues(new BigUint64Array(1))[0] || 1n;
function number(id) {
  if (id < 0n || !Number.isSafeInteger(Number(id))) throw Error('invalid id');
  return Number(id);
}

function disconnect(ws, code) {
  // A closing peer can reject both send and close. Never skip the next peer.
  try { ws.close(code); } catch { /* already closing */ }
}

// Only the imports below run during a step. emit copies, but has no external effect.
function start(sql, authorize) {
  let actions, asks, initial = epoch();
  const view = (p, n) => new Uint8Array(wasm.memory.buffer, p, n);
  const env = {
    ...sqlImports(sql, view),
    rosfs_authorize(p, n, action) {
      const grant = authorize(text.decode(view(p, n)), action);
      return grant === 'write' ? 2 : grant === 'read' ? 1 : 0;
    },
    rosfs_action(kind, value, m, len, p, n) {
      const id = number(value), meta = view(m, len), bytes = view(p, n);
      if (kind === 0) throw Error(text.decode(bytes));
      if (kind === 1) {
        const ids = new DataView(meta.buffer, m, len), to = [];
        for (let i = 0; i < len; i += 8) to.push(number(ids.getBigUint64(i, true)));
        actions.push({ kind, to, bytes: bytes.slice() });
      } else if (kind === 2 || kind === 4 || kind === 6) actions.push({ kind, id });
      else if (kind === 3) { actions.push({ kind, id, asks }); asks = []; }
      else if (kind === 5) actions.push({ kind, id, answer: { json: meta.slice(), data: bytes.slice() } });
      else if (kind === 7 && len >= 32) asks.push({ method: 'PUT', key: text.decode(meta.subarray(0, -32)),
        sha256: meta.slice(-32), bytes: bytes.slice() });
      else if (kind === 8) asks.push({ method: 'HEAD', key: text.decode(meta), length: id });
      else if (kind === 9) asks.push({ method: 'DELETE', key: text.decode(meta) });
      else throw Error('invalid action');
    },
  };
  const wasm = new WebAssembly.Instance(module, { env }).exports;
  wasm.__wasm_call_ctors?.();
  return {
    memory: wasm.memory,
    step(kind, { who, session }, ticket, meta, data) {
      if (typeof who !== 'string' || !who.isWellFormed()) throw Error('invalid principal');
      const name = utf8.encode(who);
      const size = Math.max(1, name.length + meta.length + data.length);
      const p = wasm.blood_alloc(size, 16) >>> 0;
      if (!p) throw Error('wasm allocation failed');
      const m = p + name.length, d = m + meta.length;
      view(p, name.length).set(name);
      view(m, meta.length).set(meta);
      view(d, data.length).set(data);
      actions = []; asks = [];
      if (wasm.rosfs_event(kind, BigInt(session), BigInt(Date.now()), BigInt(ticket), initial,
          p, name.length, m, meta.length, d, data.length) || asks.length) throw Error('event failed');
      wasm.blood_free(p, size);
      initial = 0n;
      const list = actions;
      actions = asks = undefined;
      return list;
    },
  };
}

export class RosFS {
  #core;
  #generation = 0;
  #running = false;
  #calls = new Map();
  #next = 0;
  constructor({ storage, sockets, authorize, bucket }) {
    this.storage = storage;
    this.sockets = sockets;
    this.authorize = authorize;
    this.bucket = bucket;
  }

  get memory() { return this.#core?.memory; }

  connect(socket, who) {
    if (!Number.isFinite(socket.bufferedAmount)) throw Error('runtime lacks WebSocket.bufferedAmount');
    return this.#run(1, socket, { who, session: 0 });
  }
  message(socket, data) {
    return this.#run(2, socket, socket.deserializeAttachment(), 0, empty, new Uint8Array(data));
  }
  close(socket) {
    const peer = socket.deserializeAttachment();
    if (peer) return this.#run(3, socket, peer);
  }
  alarm() { return this.#run(4, null); }
  call(who, json, data = empty) {
    const id = ++this.#next;
    const call = Promise.withResolvers();
    this.#calls.set(id, call);
    this.#run(6, null, { who, session: 0 }, id, json, data).catch(error => {
      this.#calls.delete(id);
      call.reject(error);
    });
    return call.promise;
  }
  revoke(who) { return this.#run(7, null, { who, session: 0 }); }
  forget(client) { return this.#run(8, null, undefined, client); }
  async restored() {
    const bytes = new Uint8Array(8);
    new DataView(bytes.buffer).setBigUint64(0, epoch(), true);
    await this.#run(9, null, undefined, 0, empty, bytes);
    return bytes;
  }

  async #run(kind, socket, peer = { who: '', session: 0 }, ticket = 0, meta = empty, data = empty) {
    if (this.#running) throw Error('reentrant event');
    let actions;
    this.#running = true;
    try {
      this.#core ??= start(this.storage.sql, this.authorize);
      actions = this.storage.transactionSync(() => this.#core.step(kind, peer, ticket, meta, data));
    } catch (error) {
      this.#core = undefined; // traps do not unwind Blood or release its heap
      this.#generation++;
      for (const call of this.#calls.values()) call.reject(error);
      this.#calls.clear();
      throw error;
    } finally {
      this.#running = false;
    }

    // A socket may hibernate between connect and Hello. Until the core attaches
    // a session the next message still needs the authenticated principal.
    if (kind === 1) socket.serializeAttachment(peer);

    // B7: no await from transaction to last send. A bucket result is a *new*
    // transaction with the original peer, not a continuation of this one.
    let targets, queued;
    const pending = [];
    for (const action of actions) {
      const { kind, id } = action;
      if (kind === 1 || kind === 2) {
        if (!targets) {
          const peers = this.sockets();
          targets = new Map(peers.map(ws => [ws.deserializeAttachment()?.session, ws]));
          queued = peers.reduce((sum, ws) => sum + ws.bufferedAmount, 0);
        }
        for (const target of action.to ?? [id]) {
          const ws = target ? targets.get(target) : socket;
          if (!ws) continue;
          if (kind === 2) { disconnect(ws, 1008); continue; }
          // Count bytes still queued, not the lifetime traffic. Cap an individual
          // laggard and all 50 peers together; leave room for sqlite, wasm and JS.
          const size = action.bytes.length;
          if (ws.bufferedAmount + size > (8 << 20) || queued + size > (48 << 20)) {
            disconnect(ws, 1013);
            continue;
          }
          try { ws.send(action.bytes); queued += size; } catch { disconnect(ws, 1011); }
        }
      } else if (kind === 3) pending.push(this.#request(socket, peer, id, action.asks));
      else if (kind === 4) pending.push(this.storage.setAlarm(id));
      else if (kind === 5) {
        this.#calls.get(id)?.resolve(action.answer);
        this.#calls.delete(id);
      } else if (kind === 6) {
        peer = { who: peer.who, session: id };
        socket.serializeAttachment(peer);
        targets = undefined;
      }
    }
    if (pending.length) await Promise.all(pending);
  }

  async #request(socket, peer, ticket, asks) {
    const generation = this.#generation;
    const done = await Promise.all(asks.map(ask => Promise.resolve().then(() => this.bucket(ask)).catch(() => 0)));
    // The new instance could already be using the old ticket for a different PUT.
    if (generation !== this.#generation) throw Error('lost bucket ticket');
    await this.#run(5, socket, peer, ticket, empty, Uint8Array.from(done));
  }
}
