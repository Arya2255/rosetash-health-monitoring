// تست‌های رلهٔ ابری روزتاش — اجرا: node --test cloudflare/relay/test/
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import worker from "../src/index.js";
import { makeEnv, call } from "./d1.js";

const here = path.dirname(fileURLToPath(import.meta.url));
const schema = readFileSync(path.join(here, "..", "schema.sql"), "utf8");

function boot(extra = {}) {
  const { env, db } = makeEnv(extra);
  db.exec(schema);
  return { env, db };
}

async function loginAsHosmed(env) {
  const sync = await call(worker, env, "/api/host/users", {
    method: "POST", token: env.HOST_TOKEN,
    body: { users: [{ email: "Admin@Example.com", role: "owner", name: "مدیر" }] },
  });
  assert.equal(sync.status, 200);
  const req = await call(worker, env, "/api/auth/otp", { method: "POST", body: { email: "admin@example.com" } });
  assert.equal(req.status, 200);
  const queued = await (await call(worker, env, "/api/host/commands", { token: env.HOST_TOKEN })).json();
  const otpCmd = queued.commands.find((c) => c.kind === "send_otp");
  assert.ok(otpCmd, "دستور send_otp باید در صف میزبان باشد");
  const code = JSON.parse(otpCmd.payload).code;
  const verify = await call(worker, env, "/api/auth/verify", {
    method: "POST", body: { email: "admin@example.com", code },
  });
  assert.equal(verify.status, 200);
  const doc = await verify.json();
  return { token: doc.token, code };
}

test("health بدون احراز هویت جواب می‌دهد", async () => {
  const { env } = boot();
  const res = await call(worker, env, "/api/health");
  assert.equal(res.status, 200);
  const doc = await res.json();
  assert.equal(doc.ok, true);
  assert.equal(doc.name, "rozetash-relay-test");
});

test("نقاط میزبان بدون توکن یا با توکن غلط رد می‌شوند", async () => {
  const { env } = boot();
  const noToken = await call(worker, env, "/api/host/state", { method: "POST", body: { snapshot: {} } });
  assert.equal(noToken.status, 401);
  const wrong = await call(worker, env, "/api/host/state",
    { method: "POST", token: "nope", body: { snapshot: {} } });
  assert.equal(wrong.status, 401);
});

test("نقاط اپ بدون نشست باز نمی‌شوند", async () => {
  const { env } = boot();
  for (const p of ["/api/app/state", "/api/app/alerts", "/api/app/commands"]) {
    const res = await call(worker, env, p);
    assert.equal(res.status, 401, p);
  }
});

test("جریان ورود: ایمیل مجاز → کد در صف میزبان → کد غلط رد → کد درست توکن می‌دهد", async () => {
  const { env } = boot();
  const sync = await call(worker, env, "/api/host/users", {
    method: "POST", token: env.HOST_TOKEN,
    body: { users: [{ email: "Admin@Example.com", role: "owner", name: "مدیر" }] },
  });
  assert.equal(sync.status, 200);

  // ایمیل غیرمجاز
  const denied = await call(worker, env, "/api/auth/otp", { method: "POST", body: { email: "x@y.com" } });
  assert.equal(denied.status, 403);

  const req = await call(worker, env, "/api/auth/otp", { method: "POST", body: { email: "admin@example.com" } });
  assert.equal(req.status, 200);
  const queue = await (await call(worker, env, "/api/host/commands", { token: env.HOST_TOKEN })).json();
  const otpCmd = queue.commands.find((c) => c.kind === "send_otp");
  assert.ok(otpCmd);
  const payload = JSON.parse(otpCmd.payload);
  assert.equal(payload.email, "admin@example.com");
  assert.match(payload.code, /^\d{6}$/);

  const wrong = await call(worker, env, "/api/auth/verify", {
    method: "POST", body: { email: "admin@example.com", code: "000000" === payload.code ? "111111" : "000000" },
  });
  assert.equal(wrong.status, 400);
  assert.equal((await wrong.json()).error, "wrong_code");

  const ok = await call(worker, env, "/api/auth/verify", {
    method: "POST", body: { email: "admin@example.com", code: payload.code },
  });
  assert.equal(ok.status, 200);
  const doc = await ok.json();
  assert.ok(doc.token && doc.token.length >= 32);
  assert.equal(doc.role, "owner");

  // توکن کار می‌کند
  const state = await call(worker, env, "/api/app/state", { token: doc.token });
  assert.equal(state.status, 200);

  // خروج، توکن را باطل می‌کند
  await call(worker, env, "/api/auth/logout", { method: "POST", token: doc.token });
  const after = await call(worker, env, "/api/app/state", { token: doc.token });
  assert.equal(after.status, 401);
});

test("بعد از ۵ تلاش غلط، کد باطل می‌شود", async () => {
  const { env } = boot();
  await call(worker, env, "/api/host/users", {
    method: "POST", token: env.HOST_TOKEN,
    body: { users: [{ email: "a@b.com", role: "owner", name: "" }] },
  });
  await call(worker, env, "/api/auth/otp", { method: "POST", body: { email: "a@b.com" } });
  const queue = await (await call(worker, env, "/api/host/commands", { token: env.HOST_TOKEN })).json();
  const code = JSON.parse(queue.commands.find((c) => c.kind === "send_otp").payload).code;
  const bad = code === "000000" ? "111111" : "000000";
  for (let i = 0; i < 5; i += 1) {
    const res = await call(worker, env, "/api/auth/verify", { method: "POST", body: { email: "a@b.com", code: bad } });
    assert.equal(res.status, 400);
  }
  const sixth = await call(worker, env, "/api/auth/verify", { method: "POST", body: { email: "a@b.com", code } });
  assert.equal(sixth.status, 429);
});

test("وضعیت جاری و وضعیت آنلاین میزبان", async () => {
  const { env, db } = boot();
  const push = await call(worker, env, "/api/host/state", {
    method: "POST", token: env.HOST_TOKEN,
    body: {
      snapshot: { employees: [{ mac: "aa", hr: 72 }], generated_at: 1700000000 },
      map: { image: "factory-map.png", gateways: [{ id: "gw1", x: 10, y: 20 }] },
      gateways: [{ id: "gw1", online: true }],
    },
  });
  assert.equal(push.status, 200);

  const { token } = await loginAsHosmed(env);
  const state = await (await call(worker, env, "/api/app/state", { token })).json();
  assert.equal(state.host_online, true);
  assert.equal(state.snapshot.employees[0].hr, 72);
  assert.equal(state.map.image, "factory-map.png");
  assert.equal(state.gateways[0].online, true);

  // قلب قدیمی → آفلاین
  db.prepare("UPDATE meta SET value = ? WHERE key = 'host_seen'").run(String(Math.floor(Date.now() / 1000) - 600));
  const stale = await (await call(worker, env, "/api/app/state", { token })).json();
  assert.equal(stale.host_online, false);
});

test("هشدارها: تکرار حذف می‌شود، تأیید یک‌بار اثر دارد", async () => {
  const { env } = boot();
  const { token } = await loginAsHosmed(env);
  const alert = {
    uid: "a1", level: "critical", title: "ضربان بالا", body: "کارمند ۱ — ۱۵۰",
    employee: "کارمند ۱", gateway: "gw1", created_at: 1700000000,
  };
  const first = await (await call(worker, env, "/api/host/alerts", {
    method: "POST", token: env.HOST_TOKEN, body: { alerts: [alert, { ...alert, uid: "a2" }] },
  })).json();
  assert.equal(first.inserted, 2);
  const again = await (await call(worker, env, "/api/host/alerts", {
    method: "POST", token: env.HOST_TOKEN, body: { alerts: [alert] },
  })).json();
  assert.equal(again.inserted, 0);

  const list = await (await call(worker, env, "/api/app/alerts?since=0", { token })).json();
  assert.equal(list.alerts.length, 2);

  const ack = await (await call(worker, env, "/api/app/alerts/ack", {
    method: "POST", token, body: { uid: "a1" },
  })).json();
  assert.equal(ack.acked, true);
  const ackAgain = await (await call(worker, env, "/api/app/alerts/ack", {
    method: "POST", token, body: { uid: "a1" },
  })).json();
  assert.equal(ackAgain.acked, false);

  const after = await (await call(worker, env, "/api/app/alerts?since=0", { token })).json();
  const row = after.alerts.find((a) => a.uid === "a1");
  assert.ok(row.acked_at > 0);
  assert.equal(row.acked_by, "admin@example.com");
});

test("دستور از گوشی: صف → برداشتن میزبان → نتیجه", async () => {
  const { env } = boot();
  const { token } = await loginAsHosmed(env);
  const bad = await call(worker, env, "/api/app/commands",
    { method: "POST", token, body: { kind: "rm -rf" } });
  assert.equal(bad.status, 400);

  const created = await (await call(worker, env, "/api/app/commands", {
    method: "POST", token, body: { kind: "alarm_on", payload: { gateway: "gw1" } },
  })).json();
  assert.ok(created.id);

  const taken = await (await call(worker, env, "/api/host/commands", { token: env.HOST_TOKEN })).json();
  const cmd = taken.commands.find((c) => c.kind === "alarm_on");
  assert.ok(cmd);
  assert.equal(JSON.parse(cmd.payload).gateway, "gw1");

  const done = await call(worker, env, "/api/host/commands/done", {
    method: "POST", token: env.HOST_TOKEN, body: { id: cmd.id, ok: true, result: "relay=on" },
  });
  assert.equal(done.status, 200);

  const list = await (await call(worker, env, "/api/app/commands", { token })).json();
  const row = list.commands.find((c) => c.id === cmd.id);
  assert.equal(row.status, "done");
  assert.equal(JSON.parse(row.result).result, "relay=on");
});

test("توکن اعلان (FCM) ذخیره می‌شود و توکن کوتاه رد می‌شود", async () => {
  const { env } = boot();
  const { token } = await loginAsHosmed(env);
  const short = await call(worker, env, "/api/app/push-token", { method: "POST", token, body: { token: "abc" } });
  assert.equal(short.status, 400);
  const ok = await call(worker, env, "/api/app/push-token", {
    method: "POST", token, body: { token: "f".repeat(40), platform: "android" },
  });
  assert.equal(ok.status, 200);
  const count = env.DB.prepare("SELECT COUNT(*) AS n FROM push_tokens").first();
  const row = await count;
  assert.equal(Number(row.n), 1);
});
