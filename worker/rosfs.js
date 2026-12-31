import module from './cloud.wasm';
import { sqlImports } from './sql.js';

const utf8 = new TextEncoder(), text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
const empty = new Uint8Array();
class CoreError extends Error {}
function number(id) {
  if (id < 0n || !Number.isSafeInteger(Number(id))) throw Error('invalid id');
  return Number(id);
}

function disconnect(ws, code) {
  // A closing peer can reject both send and close. Never skip the next peer.
  try { ws.close(code); } catch { /* already closing */ }
}

// Only the imports below run during a step. emit copies, but has no external effect.
function start(sql, authorize, settings) {
  let actions, asks;
  const view = (p, n) => new Uint8Array(wasm.memory.buffer, p, n);
  const env = {
    ...sqlImports(sql, view),
    rosfs_random: () => crypto.getRandomValues(new BigUint64Array(1))[0] || 1n,
    rosfs_authorize(p, n) {
      const grant = authorize(text.decode(view(p, n)));
      return grant === 'write' ? 2 : grant === 'read' ? 1 : 0;
    },
    rosfs_action(kind, value, m, len, p, n) {
      // Only bucket tickets use all 64 bits, including the sign bit.
      const id = kind === 3 ? value : number(value), bytes = view(p, n);
      if (kind === 0) throw new CoreError(text.decode(bytes));
      if (kind === 1) {
        const ids = new DataView(wasm.memory.buffer, m, len), to = [];
        for (let i = 0; i < len; i += 8) to.push(number(ids.getBigUint64(i, true)));
        actions.push({ kind, to, bytes: bytes.slice() });
      } else if (kind === 2 || kind === 4 || kind === 6) actions.push({ kind, id });
      else if (kind === 3) { actions.push({ kind, id, asks }); asks = []; }
      else if (kind === 5) actions.push({ kind, id, answer: JSON.parse(text.decode(bytes)) });
      else if (kind >= 7 && kind <= 9) {
        const [url, ...fields] = JSON.parse(text.decode(view(m, len)));
        const headers = new Headers();
        for (let i = 0; i < fields.length; i += 2) headers.set(fields[i], fields[i + 1]);
        asks.push({ url, headers, method: ['PUT', 'HEAD', 'DELETE'][kind - 7],
          body: kind === 7 ? bytes.slice() : undefined, size: id });
      } else throw Error('invalid action');
    },
  };
  const wasm = new WebAssembly.Instance(module, { env }).exports;
  wasm.__wasm_call_ctors?.();
  function alloc(size) {
    const p = wasm.blood_alloc(size, 16) >>> 0;
    if (!p) throw Error('wasm allocation failed');
    return p;
  }
  const json = utf8.encode(JSON.stringify(settings)), q = alloc(json.length);
  view(q, json.length).set(json);
  const handle = wasm.rosfs_start(q, json.length);
  if (!handle) throw Error('open failed');
  wasm.blood_free(q, json.length);
  return {
    memory: wasm.memory,
    step(kind, { who, session }, ticket, meta, data) {
      if (typeof who !== 'string' || !who.isWellFormed()) throw Error('invalid principal');
      const name = utf8.encode(who);
      const size = Math.max(1, name.length + meta.length + data.length);
      const p = alloc(size), m = p + name.length, d = m + meta.length;
      view(p, name.length).set(name);
      view(m, meta.length).set(meta);
      view(d, data.length).set(data);
      actions = []; asks = [];
      if (!wasm.rosfs_event(handle, kind, BigInt(session), BigInt(Date.now()), BigInt(ticket),
          p, name.length, m, meta.length, d, data.length) || asks.length) throw Error('event failed');
      wasm.blood_free(p, size);
      const list = actions;
      actions = asks = undefined;
      return list;
    },
  };
}

// Done in ask order: Failed 0, Ok 1, Missing 2. HEAD may lag a PUT.
async function request(send, { method, url, headers, body, size }) {
  const delays = method === 'HEAD' ? [100, 200, 400, 800, 1500, 2000] : [200, 800];
  for (let i = 0; ; i++) {
    // H4: an AbortSignal.timeout keeps the object awake even after a fast PUT.
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    try {
      const r = await send(url, { method, headers, body, redirect: 'manual', signal: controller.signal });
      await r.body?.cancel();
      if (r.ok) return method !== 'HEAD' || r.headers.get('content-length') === String(size) ? 1 : 2;
      if (r.status === 404 && method === 'DELETE') return 1;
      if (i === delays.length) return method === 'HEAD' && r.status === 404 ? 2 : 0;
      if (r.status < 500 && r.status !== 429 && r.status !== 404) return 0;
    } catch { if (i === delays.length) return 0; }
    finally { clearTimeout(timer); }
    await new Promise(resolve => setTimeout(resolve, delays[i]));
  }
}

export class RosFS {
  #core;
  #generation = 0;
  #running = false;
  #calls = new Map();
  #next = 0;
  #settings;
  constructor({ storage, sockets, authorize, bucket, limits = {}, send = fetch }) {
    if (!/^(?:[a-zA-Z0-9_-]+\/)+$/.test(bucket.prefix) || !bucket.access || !bucket.secret ||
        !bucket.endpoint.startsWith('https://')) throw Error('invalid bucket');
    for (const n of Object.values(limits)) if (!Number.isSafeInteger(n) || n < 0) throw Error('invalid limit');
    this.storage = storage;
    this.sockets = sockets;
    this.authorize = authorize;
    this.send = send;
    this.#settings = { ...bucket, bytes: limits.bytes, files: limits.files, history: limits.history };
  }

  get memory() { return this.#core?.memory.buffer.byteLength; }

  connect(socket, who) {
    if (!Number.isFinite(socket.bufferedAmount)) throw Error('runtime lacks WebSocket.bufferedAmount');
    if (!who || !who.isWellFormed()) throw Error('invalid principal');
    // A socket may hibernate before Hello attaches a session.
    socket.serializeAttachment({ who, session: 0 });
  }
  message(socket, data) {
    if (typeof data === 'string' || data.byteLength > 8 << 20) return disconnect(socket, 1003);
    return this.#run(2, socket, socket.deserializeAttachment(), 0, empty, new Uint8Array(data));
  }
  close(socket) {
    const peer = socket.deserializeAttachment();
    if (peer?.session) return this.#run(3, socket, peer);
  }
  alarm() { return this.#run(4, null); }
  call(who, json, data = empty) {
    const meta = utf8.encode(JSON.stringify(json));
    if (data.byteLength > 16 << 20 || meta.length > 1 << 20) throw Error('call too large');
    const id = ++this.#next;
    const call = Promise.withResolvers();
    this.#calls.set(id, call);
    this.#run(6, null, { who, session: 0 }, id, meta, new Uint8Array(data)).catch(error => {
      this.#calls.delete(id);
      call.reject(error);
    });
    return call.promise;
  }
  revoke(who) { return this.#run(7, null, { who, session: 0 }); }
  forget(client) { return this.#run(8, null, undefined, client); }
  restored() { return this.#run(9, null); }
  // Keep the same wasm instance for every step, but only until a step fails.
  async #run(kind, socket, peer = { who: '', session: 0 }, ticket = 0, meta = empty, data = empty) {
    if (this.#running) throw Error('reentrant event');
    let actions;
    this.#running = true;
    try {
      actions = this.storage.transactionSync(() => {
        this.#core ??= start(this.storage.sql, this.authorize, this.#settings);
        return this.#core.step(kind, peer, ticket, meta, data);
      });
    } catch (error) {
      this.#core = undefined; // traps do not unwind Blood or release its heap
      this.#generation++;
      // One diagnostic per rollback. Errors thrown by host callbacks can
      // contain names, file bytes or credentials: only the core's text is safe.
      const reason = error instanceof CoreError ? error.message :
        error instanceof WebAssembly.RuntimeError ? 'WebAssembly trap' : 'host error';
      console.error(`RosFS step failed: ${reason}`);
      for (const call of this.#calls.values()) call.reject(error);
      this.#calls.clear();
      throw error;
    } finally {
      this.#running = false;
    }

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
    const done = await Promise.all(asks.map(ask => request(this.send, ask)));
    // The new instance could already be using the old ticket for a different PUT.
    if (generation !== this.#generation) throw Error('lost bucket ticket');
    await this.#run(5, socket, peer, ticket, empty, Uint8Array.from(done));
  }
}
