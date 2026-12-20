// آداپتر سادهٔ D1 روی node:sqlite برای تست‌های محلی (بدون wrangler)
import { DatabaseSync } from "node:sqlite";

export class D1Adapter {
  constructor(db) {
    this.db = db;
  }

  prepare(sql) {
    const stmt = this.db.prepare(sql);
    let args = [];
    return {
      bind(...values) { args = values; return this; },
      async run() {
        const r = stmt.run(...args);
        return { success: true, meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } };
      },
      async all() {
        return { results: stmt.all(...args).map((row) => ({ ...row })) };
      },
      async first(column) {
        const row = stmt.get(...args);
        if (!row) return null;
        return column ? row[column] : { ...row };
      },
    };
  }

  async batch(statements) {
    const out = [];
    for (const stmt of statements) out.push(await stmt.run());
    return out;
  }
}

export function makeEnv(extra = {}) {
  const db = new DatabaseSync(":memory:");
  return {
    env: { DB: new D1Adapter(db), HOST_TOKEN: "test-host-token", RELAY_NAME: "rozetash-relay-test", ...extra },
    db,
  };
}

export function call(worker, env, path, { method = "GET", token, body } = {}) {
  const headers = {};
  if (body !== undefined) headers["content-type"] = "application/json";
  if (token) headers.authorization = `Bearer ${token}`;
  const request = new Request(`https://relay.test${path}`, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  return worker.fetch(request, env);
}
