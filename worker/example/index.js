// A whole RosFS server: one Durable Object for each filesystem.
import { DurableObject } from 'cloudflare:workers';
import { RosFS } from '../rosfs.js';

// Who is asking? Put your own login here. In this example the secret TOKENS says it:
// {"<long random text>": "admin", "<another one>": "alice"}
function whoIs(request, env) {
  const token = (request.headers.get('Authorization') ?? '').replace(/^Bearer /, '');
  return new Map(Object.entries(JSON.parse(env.TOKENS))).get(token);
}

export default {
  async fetch(request, env) {
    const who = whoIs(request, env);
    if (!who) return new Response('who are you?\n', { status: 401 });
    const name = new URL(request.url).pathname.slice(1);
    if (!/^[a-z0-9-]{1,64}$/.test(name)) return new Response('no such name\n', { status: 400 });
    const folder = env.FOLDERS.getByName(name);

    // `rosfs mount wss://HOST/NAME ...`
    if (request.headers.get('Upgrade') === 'websocket') {
      return folder.fetch(request.url, { headers: { Upgrade: 'websocket', 'X-Who': who } });
    }

    // The rest is for whoever owns the folders: who may use one, and files without a mount.
    if (who !== 'admin') return new Response('only admin\n', { status: 403 });
    if (request.method !== 'POST') return new Response('POST, please\n', { status: 405 });
    const { allow, access, ...call } = await request.json();
    return Response.json(allow ? await folder.allow(allow, access) : await folder.call(call));
  },
};

export class Folder extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.fs = new RosFS({
      storage: ctx.storage,
      sockets: () => ctx.getWebSockets('rosfs'),
      authorize: who => ctx.storage.kv.get(`access:${who}`), // 'write', 'read' or nothing
      bucket: {
        endpoint: env.ENDPOINT, bucket: env.BUCKET, aws_region: env.REGION,
        prefix: `rosfs/${ctx.id}/`, access: env.ACCESS_KEY, secret: env.SECRET_KEY,
      },
    });
    // Answers a quiet connection without waking the object.
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  fetch(request) {
    const who = request.headers.get('X-Who'); // only our own Worker can set it
    if (!this.ctx.storage.kv.get(`access:${who}`)) return new Response('not yours\n', { status: 403 });
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server, ['rosfs']);
    this.fs.connect(server, who);
    return new Response(null, { status: 101, webSocket: client });
  }
  async webSocketMessage(ws, data) {
    try { await this.fs.message(ws, data); } catch { ws.close(1011); } // it connects again
  }
  webSocketClose(ws) { return this.fs.close(ws); }
  webSocketError(ws) { return this.fs.close(ws); }
  alarm() { return this.fs.alarm(); }

  async allow(who, access) {
    if (access === 'write' || access === 'read') this.ctx.storage.kv.put(`access:${who}`, access);
    else this.ctx.storage.kv.delete(`access:${who}`);
    await this.fs.revoke(who); // tells their machines, and hangs up if they may do nothing any more
    return {};
  }
  // `data` is the contents of a file, for {do: 'write', path}.
  call(request, data) { return this.fs.call('', request, data); }
}
