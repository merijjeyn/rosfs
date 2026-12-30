import { DurableObject } from 'cloudflare:workers';
import { RosFS } from '../rosfs.js';
import { exercise } from './bucket.js';
import { measure, meter } from './measure.js';

const utf8 = new TextEncoder();
export default {
  async fetch(request, env) {
    const actual = utf8.encode(request.headers.get('Authorization') || '');
    const expected = utf8.encode(`Bearer ${env.TOKEN}`);
    if (!env.TOKEN || actual.length !== expected.length || !crypto.subtle.timingSafeEqual(actual, expected)) {
      return new Response(null, { status: 401 });
    }
    const folder = env.FOLDERS.getByName(new URL(request.url).searchParams.get('folder') || 'example');
    const headers = new Headers(request.headers);
    headers.delete('Authorization');
    // Workers time can stand still for a whole read-only loop. Measure across
    // the object call, which is I/O even when the step itself needs no I/O.
    const start = Date.now();
    try {
      const response = await folder.fetch(new Request(request, { headers }));
      if (response.ok && new URL(request.url).pathname === '/measure') {
        return Response.json({ ...await response.json(), ms: Date.now() - start });
      }
      return response;
    } catch { return new Response('object restarted', { status: 503 }); }
  },
};

export class Folder extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.boot = crypto.randomUUID();
    this.billing = { read: 0, written: 0 };
    this.fs = new RosFS({
      storage: meter(ctx.storage, this.billing),
      sockets: () => ctx.getWebSockets('rosfs').map(ws => this.faults ? fault(ws) : ws),
      authorize: who => who === this.readOnly ? 'read' : 'write',
      bucket: async ask => {
        // Probe mixed batches without giving the toy arbitrary bucket access.
        if (ask.method === 'HEAD' && ask.key === 'b' && ask.length === 42) return 2;
        if (ask.method === 'DELETE' && ask.key === 'c') return 1;
        if (ask.method !== 'PUT' || ask.key !== 'a') return 0;
        // Hold a completion until another socket has made progress. A lost
        // response on disconnect is fine: the real client retries the push.
        if (this.release) throw Error('already waiting');
        const gate = new Promise(resolve => { this.release = resolve; });
        try {
          const hash = await crypto.subtle.digest('SHA-256', ask.bytes);
          if (!crypto.subtle.timingSafeEqual(ask.sha256, hash)) return 0;
          if (env.AWS_ACCESS_KEY_ID) await exercise(env, ask.bytes.length, ['PUT'], ask.bytes);
          await gate;
          return 1;
        } finally {
          this.release = null;
        }
      },
    });
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  async fetch(request) {
    const url = new URL(request.url);
    const who = url.searchParams.get('who') || 'host';
    const storage = this.ctx.storage;
    if (url.pathname === '/ws' && request.headers.get('Upgrade') === 'websocket') {
      const [client, server] = Object.values(new WebSocketPair());
      this.ctx.acceptWebSocket(server, ['rosfs']);
      try { await this.fs.connect(server, who); }
      catch { server.close(1011); return new Response(null, { status: 500 }); }
      return new Response(null, { status: 101, webSocket: client });
    }
    // The rest is the lab: no SQL or counter logic in the Worker.
    try {
      switch (url.pathname) {
        case '/status': return Response.json({ boot: this.boot, waiting: !!this.release,
          pongs: this.ctx.getWebSockets('rosfs').filter(ws => this.ctx.getWebSocketAutoResponseTimestamp(ws)).length,
          bytes: storage.sql.databaseSize, memory: this.fs.memory?.buffer.byteLength });
        case '/faults': {
          this.faults = true;
          return Response.json(this.ctx.getWebSockets('rosfs').map(ws => ws.bufferedAmount));
        }
        case '/release': this.release?.(); return new Response();
        case '/read-only': this.readOnly = who; return new Response();
        case '/mark': return new Response(await storage.getCurrentBookmark());
        case '/rewind':
          await storage.onNextSessionRestoreBookmark(await request.text());
          this.ctx.abort();
          break;
        case '/restored': return new Response(await this.fs.restored());
        case '/bucket': {
          const times = [];
          for (const size of [1024, 102400, 1048576]) {
            times.push(await exercise(this.env, size, ['PUT', 'HEAD', 'GET']));
          }
          return Response.json(times);
        }
        case '/measure': return Response.json(await measure(this, url.searchParams.get('op')));
        case '/call': return new Response((await this.fs.call(who, new Uint8Array(await request.arrayBuffer()))).json);
        case '/batch': return new Response((await this.fs.call(who, utf8.encode('batch'), new Uint8Array(await request.arrayBuffer()))).data);
        case '/revoke': await this.fs.revoke(who); return new Response();
        case '/forget': await this.fs.forget(Number(url.searchParams.get('session'))); return new Response();
        default: return new Response(null, { status: 404 });
      }
    } catch (e) {
      return Response.json({ error: e.name, message: e.message }, { status: 500 });
    }
  }

  async webSocketMessage(ws, data) {
    if (typeof data === 'string') return ws.close(1003);
    try { await this.fs.message(ws, data); } catch { ws.close(1011); }
  }
  webSocketClose(ws) { return this.fs.close(ws); }
  webSocketError(ws) { return this.fs.close(ws); }
  alarm() { return this.fs.alarm(); }
}

// Lab only: the first peer is closing, the second isn't draining its queue.
function fault(ws) {
  const session = ws.deserializeAttachment().session;
  if (session > 2) return ws;
  return {
    deserializeAttachment: () => ws.deserializeAttachment(),
    bufferedAmount: session === 2 ? 8 << 20 : 0,
    send(bytes) {
      if (session === 1) throw Error('already closing');
      ws.send(bytes);
    },
    close(code) {
      ws.close(code);
      if (session === 1) throw Error('already closed');
    },
  };
}
