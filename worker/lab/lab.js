// Test controls are only reachable with the admin token on lab-<uuid> objects.
import module from '../cloud.wasm';
import { sqlImports } from '../sql.js';

export class Lab {
  boot = crypto.randomUUID();
  read = 0;
  written = 0;
  alarms = 0;
  attempts = 0;
  timing = {};
  constructor(ctx, env) {
    this.ctx = ctx;
    this.local = !!env.LOCAL;
    const storage = ctx.storage;
    this.storage = {
      sql: { exec: (...args) => {
        const c = storage.sql.exec(...args);
        if (this.fail === 'sql' && c.rowsWritten && args[0].includes('rosfs_meta')) {
          storage.sql.exec('INSERT INTO rosfs_meta (id) VALUES (1)');
        }
        return { raw: () => c.raw(), close: () => {
          this.read += c.rowsRead;
          this.written += c.rowsWritten;
          c.close?.();
        } };
      } },
      transactionSync: fn => storage.transactionSync(() => {
        const result = fn();
        // B2: fail *after* writes and staging sends, before COMMIT.
        if (this.fail === 'trap') {
          // A real Blood trap: no such instance handle.
          const env = Object.fromEntries(WebAssembly.Module.imports(module).map(({ name }) => [name, () => 0]));
          new WebAssembly.Instance(module, { env }).exports.rosfs_event(0n, 4, 0n, 1n, 0n, 0, 0, 0, 0, 0, 0);
        }
        return result;
      }),
      setAlarm: at => storage.setAlarm(at),
    };
  }
  access(who) { return who === this.denied ? null : who === this.reader ? 'read' : 'write'; }
  sockets() {
    const peers = this.ctx.getWebSockets('rosfs');
    if (this.linger) return peers.map(ws => ws.deserializeAttachment().session === 1 ? {
      deserializeAttachment: () => ws.deserializeAttachment(), bufferedAmount: 0,
      send: data => ws.send(data), close() {},
    } : ws);
    if (!this.faults) return peers;
    return peers.map(ws => {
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
    });
  }
  async send(url, init) {
    this.attempts++;
    const start = Date.now();
    const r = this.local ? new Response(null, { status: init.method === 'HEAD' ? 404 : 200 }) : await fetch(url, init);
    this.timing[init.method] = Date.now() - start;
    if (this.wrong && init.method === 'HEAD') return new Response(null, { headers: { 'Content-Length': '0' } });
    if (this.hold && init.method === 'PUT' && r.ok) {
      await new Promise(resolve => { this.release = resolve; });
      this.release = null;
    }
    return r;
  }
  async probe(fs, req, params, who) {
    const storage = this.ctx.storage, op = params.get('test');
    switch (op) {
      case 'status': return Response.json({ boot: this.boot, waiting: !!this.release, id: `${this.ctx.id}`,
        pongs: this.ctx.getWebSockets('rosfs').filter(ws => this.ctx.getWebSocketAutoResponseTimestamp(ws)).length,
        bytes: storage.sql.databaseSize, memory: fs.memory, read: this.read, written: this.written,
        alarms: this.alarms, attempts: this.attempts });
      case 'purge': {
        // End a disposable test filesystem. Exercise the real DELETE action
        // and its completion before throwing away these tables.
        await fs.call('', { do: 'status' });
        storage.sql.exec('UPDATE rosfs_pack SET live=0, at=0');
        // B10, A11: what was there before a restore is kept for 30 days, and nobody goes back here any more.
        storage.sql.exec('UPDATE rosfs_meta SET restored=0');
        await fs.alarm();
        if (storage.sql.exec('SELECT id FROM rosfs_pack LIMIT 1').toArray().length) throw Error('DELETE failed');
        await storage.deleteAlarm();
        await storage.deleteAll();
        break;
      }
      case 'exact': {
        const view = (p, n) => new Uint8Array(wasm.memory.buffer, p, n);
        const env = { ...sqlImports(storage.sql, view), rosfs_action() {}, rosfs_authorize: () => 0, rosfs_random: () => 1n };
        const wasm = new WebAssembly.Instance(module, { env }).exports;
        wasm.__wasm_call_ctors?.();
        if (wasm.rosfs_check_sql()) throw Error('SQL values changed');
        break;
      }
      case 'get': {
        const info = await fs.call('', { do: 'read', path: await req.text() });
        const start = Date.now();
        const r = await fetch(info.stretches[0].link, { redirect: 'manual' });
        if (!r.ok) throw Error('GET failed');
        const data = await r.arrayBuffer();
        this.timing.GET = Date.now() - start;
        const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', data));
        return Response.json({ timing: this.timing, sha: Array.from(hash, n => n.toString(16).padStart(2, '0')).join('') });
      }
      case 'linger': this.linger = true; break;
      case 'wrong': this.wrong = true; break;
      case 'hold': this.hold = true; break;
      case 'release': this.hold = false; this.release?.(); break;
      case 'faults': this.faults = true; return Response.json(this.sockets().map(ws => ws.bufferedAmount));
      case 'deny': this.denied = who; break;
      case 'read-only': this.reader = who; break;
      case 'time': {
        // The calling Worker times the round trip to the DO: its clock
        // advances even for a synchronous read. Send to real sockets.
        const bytes = await req.arrayBuffer();
        const read = this.read, written = this.written;
        const loop = params.get('loop');
        if (loop) {
          const count = loop === 'warm' ? 100000 : 1000;
          await fs.call('', { do: 'status' });
          const before = fs.memory;
          for (let i = 0; i < count; i++) {
            if (loop === 'trap') {
              this.fail = 'trap';
              try { await fs.call('', { do: 'status' }); }
              catch (e) { if (!(e instanceof WebAssembly.RuntimeError)) throw e; }
              finally { this.fail = null; }
              if (fs.memory) throw Error('trapped instance kept');
            } else {
              const target = loop === 'cold' ? this.fresh() : fs;
              if ((await target.call('', { do: 'status' })).rev !== 0) throw Error('wrong status');
            }
          }
          await fs.call('', { do: 'status' });
          return Response.json({ count, before, memory: fs.memory });
        }
        if (bytes.byteLength) {
          const ws = this.sockets().find(x => x.deserializeAttachment().who === who);
          if (!ws) throw Error('no socket');
          await fs.message(ws, bytes);
          await storage.sync();
        }
        return Response.json({ read: this.read - read, written: this.written - written, memory: fs.memory });
      }
      // Age only the clocks. The real alarm decides what dies and what goes.
      case 'expire':
        storage.sql.exec('UPDATE rosfs_log SET at=?', Date.now() - 31 * 86400000);
        await fs.alarm(); break;
      case 'waiting':
        storage.sql.exec('UPDATE rosfs_pack SET at=? WHERE live IS NULL', Date.now() - 25 * 3600000);
        storage.sql.exec('UPDATE rosfs_pack SET at=? WHERE live=0', Date.now() - 23 * 3600000);
        await fs.alarm(); break;
      case 'day':
        storage.sql.exec('UPDATE rosfs_pack SET at=? WHERE live=0', Date.now() - 25 * 3600000);
        await fs.alarm(); break;
      case 'away':
        storage.sql.exec('UPDATE rosfs_client SET seen=? WHERE live=0', Date.now() - (params.has('recent') ? 9 : 11) * 60000);
        break;
      case 'hour':
        // One revision a minute. This affects only the ages, not the edits.
        storage.sql.exec('UPDATE rosfs_log SET at=?-60000*((SELECT head FROM rosfs_meta)-rev)', Date.now());
        break;
      case 'mark': return new Response(await storage.getCurrentBookmark());
      case 'rewind': await storage.onNextSessionRestoreBookmark(await req.text()); this.ctx.abort(); break;
      case 'restored': await fs.restored(); break;
      case 'alarm': await storage.setAlarm(Date.now() + 100); break;
      case 'call': return Response.json(await fs.call(who, await req.json()));
      case 'trap': case 'sql':
        this.fail = op;
        try { return Response.json(await fs.call(who, { do: 'mkdir', path: 'never' })); }
        finally { this.fail = null; }
      case 'revoke': this.denied = who; await fs.revoke(who); break;
      case 'forget': await fs.forget(Number(params.get('client'))); break;
      default: return new Response(null, { status: 404 });
    }
    return new Response();
  }
}
