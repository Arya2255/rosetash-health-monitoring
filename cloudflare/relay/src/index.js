// رلهٔ ابری روزتاش — Cloudflare Worker + D1
// نقش: «صندوق پستی» بین رایانهٔ کارخانه (میزبان) و اپ اندروید/دسکتاپ.
//
// - میزبان با هدر Authorization: Bearer <HOST_TOKEN> وضعیت جاری و هشدارها را
//   می‌فرستد و دستورهای گوشی را می‌خواند.
// - کاربر (اپ) با ورود کد یک‌بارمصرف ایمیل، توکن نشست می‌گیرد و وضعیت/هشدار را
//   می‌خواند و دستور می‌فرستد.
//
// همه چیز بدون وضعیت در حافظه است (stateless Worker) و در D1 ذخیره می‌شود.

const JSON_HEADERS = { "content-type": "application/json; charset=utf-8" };
const ALLOWED_COMMANDS = new Set(["alarm_on", "alarm_off", "measure_temp", "ack_alert", "reload"]);
const OTP_TTL_S = 300;
const OTP_MAX_ATTEMPTS = 5;
const DEFAULT_SESSION_TTL_S = 7 * 24 * 3600;
const HOST_ONLINE_WINDOW_S = 90;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

function error(message, status = 400, extra = {}) {
  return json({ ok: false, error: message, ...extra }, status);
}

function nowS() {
  return Math.floor(Date.now() / 1000);
}

async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function randomHex(bytes = 32) {
  const buf = new Uint8Array(bytes);
  crypto.getRandomValues(buf);
  return [...buf].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function randomOtp() {
  const buf = new Uint32Array(1);
  crypto.getRandomValues(buf);
  return String(100000 + (buf[0] % 900000));
}

/** مقایسهٔ زمان‌ثابت برای توکن‌های ثابت */
function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function bearer(request) {
  const raw = request.headers.get("authorization") || "";
  const match = /^Bearer\s+(.+)$/i.exec(raw.trim());
  return match ? match[1].trim() : "";
}

async function readJson(request) {
  try {
    const text = await request.text();
    if (!text) return {};
    const doc = JSON.parse(text);
    return doc && typeof doc === "object" ? doc : {};
  } catch {
    return null;
  }
}

async function setMeta(db, key, value) {
  await db.prepare("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value")
    .bind(key, String(value)).run();
}

async function getMeta(db, key, fallback = "") {
  const row = await db.prepare("SELECT value FROM meta WHERE key = ?").bind(key).first();
  return row ? row.value : fallback;
}

async function requireHost(request, env) {
  const given = bearer(request);
  const expected = env.HOST_TOKEN || "";
  if (!expected) return { ok: false, response: error("relay_not_configured", 503) };
  if (!timingSafeEqual(given, expected)) return { ok: false, response: error("invalid_host_token", 401) };
  return { ok: true };
}

async function requireApp(request, env) {
  const given = bearer(request);
  if (!given) return { ok: false, response: error("missing_token", 401) };
  const hash = await sha256Hex(given);
  const row = await env.DB.prepare("SELECT email, role, expires_at FROM sessions WHERE token_hash = ?")
    .bind(hash).first();
  if (!row) return { ok: false, response: error("invalid_token", 401) };
  if (Number(row.expires_at) <= nowS()) {
    await env.DB.prepare("DELETE FROM sessions WHERE token_hash = ?").bind(hash).run();
    return { ok: false, response: error("expired_token", 401) };
  }
  return { ok: true, user: { email: row.email, role: row.role } };
}

function normalizeEmail(value) {
  return String(value || "").trim().toLowerCase();
}

// ── ورود با کد یک‌بارمصرف ────────────────────────────────────────────────────

async function sendOtpEmail(env, email, code) {
  // اگر RESEND_API_KEY تنظیم شده باشد، Worker خودش ایمیل را می‌فرستد.
  if (env.RESEND_API_KEY && env.MAIL_FROM) {
    const resp = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { authorization: `Bearer ${env.RESEND_API_KEY}`, "content-type": "application/json" },
      body: JSON.stringify({
        from: env.MAIL_FROM,
        to: [email],
        subject: "کد تأیید ورود — سامانه پایش سلامت رزتاش",
        text: `کد تأیید ورود شما: ${code}\nاین کد ۵ دقیقه اعتبار دارد.`,
      }),
    });
    return resp.ok;
  }
  return false;
}

async function authRequestOtp(request, env) {
  const body = await readJson(request);
  if (!body) return error("invalid_json");
  const email = normalizeEmail(body.email);
  if (!email || !email.includes("@")) return error("invalid_email");

  const user = await env.DB.prepare("SELECT email, role, name, active FROM users WHERE email = ?")
    .bind(email).first();
  if (!user || !Number(user.active)) return error("not_allowed", 403);

  const code = randomOtp();
  const expiresAt = nowS() + OTP_TTL_S;
  await env.DB.prepare(
    "INSERT INTO otp_codes(email, code_hash, expires_at, attempts, created_at) VALUES(?, ?, ?, 0, ?) " +
    "ON CONFLICT(email) DO UPDATE SET code_hash = excluded.code_hash, expires_at = excluded.expires_at, " +
    "attempts = 0, created_at = excluded.created_at"
  ).bind(email, await sha256Hex(code), expiresAt, nowS()).run();

  let delivered = "host";
  if (await sendOtpEmail(env, email, code)) {
    delivered = "resend";
  } else {
    // میزبان ایمیل را با SMTP خودش می‌فرستد (کد در صف دستورها می‌رود)
    await env.DB.prepare(
      "INSERT INTO commands(kind, payload, status, created_by, created_at) VALUES('send_otp', ?, 'pending', 'relay', ?)"
    ).bind(JSON.stringify({ email, code }), nowS()).run();
  }
  return json({ ok: true, delivered, expires_in: OTP_TTL_S });
}

async function authVerify(request, env) {
  const body = await readJson(request);
  if (!body) return error("invalid_json");
  const email = normalizeEmail(body.email);
  const code = String(body.code || "").trim();
  if (!email || !/^\d{6}$/.test(code)) return error("invalid_request");

  const row = await env.DB.prepare(
    "SELECT code_hash, expires_at, attempts FROM otp_codes WHERE email = ?").bind(email).first();
  if (!row) return error("otp_not_requested", 400);
  if (Number(row.expires_at) < nowS()) {
    await env.DB.prepare("DELETE FROM otp_codes WHERE email = ?").bind(email).run();
    return error("otp_expired", 400);
  }
  if (Number(row.attempts) >= OTP_MAX_ATTEMPTS) {
    await env.DB.prepare("DELETE FROM otp_codes WHERE email = ?").bind(email).run();
    return error("too_many_attempts", 429);
  }
  const candidate = await sha256Hex(code);
  if (!timingSafeEqual(candidate, row.code_hash)) {
    await env.DB.prepare("UPDATE otp_codes SET attempts = attempts + 1 WHERE email = ?").bind(email).run();
    return error("wrong_code", 400);
  }

  const user = await env.DB.prepare("SELECT email, role, name, active FROM users WHERE email = ?")
    .bind(email).first();
  if (!user || !Number(user.active)) return error("not_allowed", 403);

  await env.DB.prepare("DELETE FROM otp_codes WHERE email = ?").bind(email).run();

  const token = randomHex(32);
  const ttl = Number(env.SESSION_TTL_S || DEFAULT_SESSION_TTL_S);
  const expiresAt = nowS() + ttl;
  await env.DB.prepare(
    "INSERT INTO sessions(token_hash, email, role, created_at, expires_at) VALUES(?, ?, ?, ?, ?)"
  ).bind(await sha256Hex(token), email, user.role, nowS(), expiresAt).run();

  return json({
    ok: true, token, email: user.email, role: user.role, name: user.name || "",
    expires_at: expiresAt,
  });
}

async function authLogout(request, env) {
  const given = bearer(request);
  if (given) {
    await env.DB.prepare("DELETE FROM sessions WHERE token_hash = ?").bind(await sha256Hex(given)).run();
  }
  return json({ ok: true });
}

// ── API میزبان ───────────────────────────────────────────────────────────────

async function hostPushState(request, env) {
  const body = await readJson(request);
  if (!body) return error("invalid_json");
  const allowed = ["snapshot", "map", "gateways"];
  const now = nowS();
  for (const key of allowed) {
    if (body[key] === undefined) continue;
    const text = JSON.stringify(body[key]);
    if (text.length > 1_800_000) return error("state_too_large", 413, { key });
    await env.DB.prepare(
      "INSERT INTO state(key, json, updated_at) VALUES(?, ?, ?) " +
      "ON CONFLICT(key) DO UPDATE SET json = excluded.json, updated_at = excluded.updated_at"
    ).bind(key, text, now).run();
  }
  await setMeta(env.DB, "host_seen", now);
  return json({ ok: true, server_time: now });
}

async function hostPushAlerts(request, env) {
  const body = await readJson(request);
  if (!body || !Array.isArray(body.alerts)) return error("invalid_alerts");
  let inserted = 0;
  for (const alert of body.alerts.slice(0, 50)) {
    const uid = String(alert.uid || "").trim();
    if (!uid) continue;
    const result = await env.DB.prepare(
      "INSERT OR IGNORE INTO alerts(uid, level, title, body, employee, gateway, created_at) " +
      "VALUES(?, ?, ?, ?, ?, ?, ?)"
    ).bind(
      uid, String(alert.level || "warn"), String(alert.title || "").slice(0, 200),
      String(alert.body || "").slice(0, 500), String(alert.employee || "").slice(0, 120),
      String(alert.gateway || "").slice(0, 120), Number(alert.created_at || nowS()),
    ).run();
    if (result?.meta?.changes) inserted += 1;
  }
  return json({ ok: true, inserted });
}

async function hostTakeCommands(request, env) {
  const rows = await env.DB.prepare(
    "SELECT id, kind, payload, created_at FROM commands WHERE status = 'pending' ORDER BY id LIMIT 20"
  ).all();
  const items = rows.results || [];
  const now = nowS();
  for (const item of items) {
    await env.DB.prepare("UPDATE commands SET status = 'taken', taken_at = ? WHERE id = ? AND status = 'pending'")
      .bind(now, item.id).run();
  }
  return json({ ok: true, commands: items, server_time: now });
}

async function hostCommandDone(request, env) {
  const body = await readJson(request);
  if (!body || body.id === undefined) return error("invalid_request");
  await env.DB.prepare(
    "UPDATE commands SET status = 'done', done_at = ?, result = ? WHERE id = ?"
  ).bind(nowS(), JSON.stringify(body.ok ? { ok: true, result: body.result ?? null }
    : { ok: false, error: String(body.error || "failed") }), Number(body.id)).run();
  return json({ ok: true });
}

async function hostSyncUsers(request, env) {
  const body = await readJson(request);
  if (!body || !Array.isArray(body.users)) return error("invalid_users");
  const seen = new Set();
  for (const user of body.users.slice(0, 500)) {
    const email = normalizeEmail(user.email);
    if (!email) continue;
    seen.add(email);
    await env.DB.prepare(
      "INSERT INTO users(email, role, name, active) VALUES(?, ?, ?, 1) " +
      "ON CONFLICT(email) DO UPDATE SET role = excluded.role, name = excluded.name, active = 1"
    ).bind(email, String(user.role || "viewer"), String(user.name || "").slice(0, 120)).run();
  }
  const existing = await env.DB.prepare("SELECT email FROM users").all();
  for (const row of existing.results || []) {
    if (!seen.has(row.email)) {
      await env.DB.prepare("UPDATE users SET active = 0 WHERE email = ?").bind(row.email).run();
    }
  }
  return json({ ok: true, users: seen.size });
}

// ── API اپ ───────────────────────────────────────────────────────────────────

async function appState(env) {
  const rows = await env.DB.prepare("SELECT key, json, updated_at FROM state").all();
  const out = {};
  const updated = {};
  for (const row of rows.results || []) {
    try { out[row.key] = JSON.parse(row.json); } catch { out[row.key] = null; }
    updated[row.key] = Number(row.updated_at);
  }
  const hostSeen = Number(await getMeta(env.DB, "host_seen", "0"));
  const now = nowS();
  return json({
    ok: true,
    server_time: now,
    host_online: hostSeen > 0 && now - hostSeen <= HOST_ONLINE_WINDOW_S,
    host_seen: hostSeen,
    updated,
    snapshot: out.snapshot ?? null,
    map: out.map ?? null,
    gateways: out.gateways ?? null,
  });
}

async function appAlerts(request, env, url) {
  const since = Number(url.searchParams.get("since") || 0);
  const rows = await env.DB.prepare(
    "SELECT uid, level, title, body, employee, gateway, created_at, acked_at, acked_by " +
    "FROM alerts WHERE created_at > ? ORDER BY created_at DESC LIMIT 100"
  ).bind(since).all();
  return json({ ok: true, alerts: rows.results || [], server_time: nowS() });
}

async function appAckAlert(request, env, user) {
  const body = await readJson(request);
  if (!body || !body.uid) return error("invalid_request");
  const result = await env.DB.prepare(
    "UPDATE alerts SET acked_at = ?, acked_by = ? WHERE uid = ? AND acked_at IS NULL"
  ).bind(nowS(), user.email, String(body.uid)).run();
  return json({ ok: true, acked: Boolean(result?.meta?.changes) });
}

async function appCreateCommand(request, env, user) {
  const body = await readJson(request);
  if (!body || !ALLOWED_COMMANDS.has(String(body.kind || ""))) return error("invalid_command");
  const payload = JSON.stringify(body.payload && typeof body.payload === "object" ? body.payload : {});
  if (payload.length > 4000) return error("payload_too_large", 413);
  const result = await env.DB.prepare(
    "INSERT INTO commands(kind, payload, status, created_by, created_at) VALUES(?, ?, 'pending', ?, ?)"
  ).bind(String(body.kind), payload, user.email, nowS()).run();
  return json({ ok: true, id: result?.meta?.last_row_id ?? null });
}

async function appListCommands(env) {
  const rows = await env.DB.prepare(
    "SELECT id, kind, payload, status, created_by, created_at, taken_at, done_at, result " +
    "FROM commands ORDER BY id DESC LIMIT 20"
  ).all();
  return json({ ok: true, commands: rows.results || [] });
}

async function appSavePushToken(request, env, user) {
  const body = await readJson(request);
  const token = String(body?.token || "").trim();
  if (token.length < 20 || token.length > 512) return error("invalid_push_token");
  const platform = String(body?.platform || "android").slice(0, 20);
  const now = nowS();
  await env.DB.prepare(
    "INSERT INTO push_tokens(token, email, platform, created_at, updated_at) VALUES(?, ?, ?, ?, ?) " +
    "ON CONFLICT(token) DO UPDATE SET email = excluded.email, updated_at = excluded.updated_at"
  ).bind(token, user.email, platform, now, now).run();
  return json({ ok: true });
}

// ── مسیریابی ─────────────────────────────────────────────────────────────────

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, "") || "/";
  const method = request.method.toUpperCase();

  if (method === "GET" && path === "/api/health") {
    return json({ ok: true, name: env.RELAY_NAME || "rozetash-relay", time: nowS() });
  }

  // احراز هویت کاربران
  if (method === "POST" && path === "/api/auth/otp") return authRequestOtp(request, env);
  if (method === "POST" && path === "/api/auth/verify") return authVerify(request, env);
  if (method === "POST" && path === "/api/auth/logout") return authLogout(request, env);

  // میزبان
  if (path.startsWith("/api/host/")) {
    const auth = await requireHost(request, env);
    if (!auth.ok) return auth.response;
    if (method === "POST" && path === "/api/host/state") return hostPushState(request, env);
    if (method === "POST" && path === "/api/host/alerts") return hostPushAlerts(request, env);
    if (method === "GET" && path === "/api/host/commands") return hostTakeCommands(request, env);
    if (method === "POST" && path === "/api/host/commands/done") return hostCommandDone(request, env);
    if (method === "POST" && path === "/api/host/users") return hostSyncUsers(request, env);
    return error("not_found", 404);
  }

  // اپ
  if (path.startsWith("/api/app/")) {
    const auth = await requireApp(request, env);
    if (!auth.ok) return auth.response;
    if (method === "GET" && path === "/api/app/state") return appState(env);
    if (method === "GET" && path === "/api/app/alerts") return appAlerts(request, env, url);
    if (method === "POST" && path === "/api/app/alerts/ack") return appAckAlert(request, env, auth.user);
    if (method === "POST" && path === "/api/app/commands") return appCreateCommand(request, env, auth.user);
    if (method === "GET" && path === "/api/app/commands") return appListCommands(env);
    if (method === "POST" && path === "/api/app/push-token") return appSavePushToken(request, env, auth.user);
    return error("not_found", 404);
  }

  return error("not_found", 404);
}

export default {
  async fetch(request, env) {
    try {
      return await route(request, env);
    } catch (err) {
      console.error("relay error", err && err.stack ? err.stack : err);
      return error("internal_error", 500);
    }
  },
};
