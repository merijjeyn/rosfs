import { DurableObject } from 'cloudflare:workers';
import { RosFS } from '../rosfs.js';
import { Lab } from './lab.js';

const utf8 = new TextEncoder();
function authorized(request, token) {
  const actual = utf8.encode(request.headers.get('Authorization') || '');
  const expected = utf8.encode(`Bearer ${token}`);
  return token && actual.length === expected.length && crypto.subtle.timingSafeEqual(actual, expected);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const upgrade = request.headers.get('Upgrade') === 'websocket';
    const name = url.pathname.slice(1);
    const lab = /^lab-[a-f0-9-]{36}$/.test(name) && url.searchParams.has('test');
    if (!authorized(request, upgrade && !lab ? env.TOKEN : env.ADMIN)) return new Response(null, { status: 401 });
    if (!/^[a-zA-Z0-9_-]{1,128}$/.test(name) || (!lab && url.search)) return new Response(null, { status: 400 });
    if (!upgrade && request.method !== 'POST') return new Response(null, { status: 405 });
    const folder = env.FOLDERS.getByName(name);
    const headers = new Headers(request.headers);
    headers.delete('Authorization');
    const start = Date.now();
    try {
      const response = await folder.fetch(new Request(request, { headers }));
      const probe = lab && url.searchParams.get('test');
      if (probe === 'restore' || probe === 'restored') {
        const out = new Headers(response.headers);
        out.set('X-RosFS-Front', env.CF_VERSION_METADATA.id);
        return new Response(response.body, { status: response.status, headers: out, webSocket: response.webSocket });
      }
      if (!upgrade && response.ok && probe === 'time') {
        return Response.json({ ...await response.json(), ms: Date.now() - start });
      }
      return response;
    } catch { return new Response('object restarted', { status: 503 }); }
  },
};

export class Folder extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.lab = new Lab(ctx, env);
    this.lab.fresh = limits => new RosFS({
      limits,
      storage: this.lab.storage,
      sockets: () => this.lab.sockets(),
      authorize: who => this.lab.access(who),
      bucket: { endpoint: 'https://t3.storage.dev', bucket: 'rosfs-lab', aws_region: 'auto',
        prefix: `cloud-test/${ctx.id}/`, access: env.AWS_ACCESS_KEY_ID, secret: env.AWS_SECRET_ACCESS_KEY },
      send: (url, init) => this.lab.send(url, init),
    });
    this.fs = this.lab.fresh();
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  async fetch(request) {
    const params = new URL(request.url).searchParams;
    const who = params.get('who') || 'lab';
    if (request.headers.get('Upgrade') === 'websocket') {
      const [client, server] = Object.values(new WebSocketPair());
      this.ctx.acceptWebSocket(server, params.get('test') === 'restore' ? ['rosfs', 'restore'] : ['rosfs']);
      try { this.fs.connect(server, who); }
      catch { server.close(1011); return new Response(null, { status: 500 }); }
      return new Response(null, { status: 101, webSocket: client });
    }
    try {
      if (params.get('test') === 'limits') {
        if (this.fs.memory || this.lab.sockets().length) return new Response(null, { status: 409 });
        this.fs = this.lab.fresh(params.has('space') ? { bytes: 65536, files: 65536 } : { history: 4096 });
        return new Response();
      }
      if (params.has('test')) {
        const reply = await this.lab.probe(this.fs, request, params, who);
        if (params.get('test') === 'restored') reply.headers.set('X-RosFS-Object', this.env.CF_VERSION_METADATA.id);
        return reply;
      }
      const bytes = new Uint8Array(await request.arrayBuffer());
      const newline = bytes.indexOf(10);
      const line = newline < 0 ? bytes : bytes.subarray(0, newline);
      const json = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(line));
      const data = newline < 0 ? undefined : bytes.subarray(newline + 1);
      return Response.json(await this.fs.call('', json, data));
    } catch (e) {
      if (params.has('test')) return Response.json({ error: e.name, message: e.message }, { status: 500 });
      return new Response(null, { status: e instanceof SyntaxError ? 400 : 500 });
    }
  }

  async webSocketMessage(ws, data) {
    try {
      // Report the build handling Hello, not the one that accepted the upgrade.
      if (this.ctx.getTags(ws).includes('restore') && !ws.deserializeAttachment().session) {
        ws.send(JSON.stringify({ object: this.env.CF_VERSION_METADATA.id }));
      }
      await this.fs.message(ws, data);
    } catch { ws.close(1011); }
  }
  webSocketClose(ws) {
    try { ws.close(1000); } catch { /* already closed */ }
    return this.fs.close(ws);
  }
  webSocketError(ws) { return this.fs.close(ws); }
  async alarm() { await this.fs.alarm(); this.lab.alarms++; }
}
