// The cursor reports final billing counts only once consumed.
export function meter(storage, totals) {
  return {
    sql: { exec(...args) {
      const c = storage.sql.exec(...args);
      return { raw: () => c.raw(), close() {
        totals.read += c.rowsRead;
        totals.written += c.rowsWritten;
        c.close?.();
      } };
    } },
    transactionSync: fn => storage.transactionSync(fn),
    setAlarm: at => storage.setAlarm(at),
  };
}

export async function measure(folder, op) {
  const { fs, billing } = folder;
  if (op === 'empty') return { op };
  const count = { get: 100000, trap: 1000, write: 1, multi: 1, scan: 1, probe: 1, start: 1000 }[op];
  if (!count) throw Error('bad measurement');
  const enc = new TextEncoder(), dec = new TextDecoder();
  const cmd = enc.encode(op === 'start' ? 'get' : op);
  const before = fs.memory?.buffer.byteLength;
  let result;
  billing.written = billing.read = 0;
  for (let i = 0; i < count; i++) {
    if (op === 'start') {
      const fresh = new fs.constructor(fs);
      result = await fresh.call('host', cmd);
    } else if (op === 'trap') {
      let trapped = false;
      try { await fs.call('host', cmd); } catch (e) { trapped = e instanceof WebAssembly.RuntimeError; }
      if (!trapped || fs.memory) throw Error('did not discard trapped instance');
    } else result = await fs.call('host', cmd);
  }
  if (op === 'trap') result = await fs.call('host', enc.encode('get'));
  const last = dec.decode(result.json);
  await folder.ctx.storage.sync();
  return { op, count, ...billing, before, after: fs.memory?.buffer.byteLength, last };
}
