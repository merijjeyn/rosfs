// pkg/sqlhost/sqlhost.blood drives the cursor. Never keep a view of wasm memory:
// blood_alloc and even ordinary Blood code can grow it and detach the old buffer.
export function sqlImports(sql, view) {
  const decoder = new TextDecoder(), encoder = new TextEncoder();
  let text, args, cursor, rows, row, error;
  function finish() {
    cursor?.close?.();
    text = args = cursor = rows = row = error = undefined;
  }
  return {
    rosfs_sql_open: () => 1, // one non-null Db per wasm instance
    rosfs_sql_close: finish,
    rosfs_sql_begin(_, p, n) {
      text = decoder.decode(view(p, n));
      args = [];
      return 0;
    },
    rosfs_sql_bind(_, index, kind, number, p, n) {
      args[index - 1] = kind === -2 ? null : kind === -1 ? Number(number) : view(p, n).slice().buffer;
      return 0;
    },
    rosfs_sql_step() {
      try {
        if (!cursor) {
          cursor = sql.exec(text, ...args);
          rows = cursor.raw();
        }
        row = rows.next().value;
        return row ? row.length : 0;
      } catch (e) {
        error = e.message;
        return -1;
      }
    },
    rosfs_sql_kind(_, i) {
      const v = row[i];
      if (v === null) return -2;
      if (v instanceof ArrayBuffer) return v.byteLength;
      return Number.isSafeInteger(v) ? -1 : -3;
    },
    rosfs_sql_number: (_, i) => BigInt(row[i]),
    rosfs_sql_blob(_, i, p, n) {
      view(p, n).set(new Uint8Array(row[i]));
      return 0;
    },
    rosfs_sql_finish: finish,
    rosfs_sql_error(_, p, n) {
      return encoder.encodeInto(error, view(p, n)).written;
    },
  };
}
