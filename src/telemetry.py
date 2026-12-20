# -*- coding: utf-8 -*-
"""تلمتری سبک روزتاش — جعبهٔ سیاه برنامه برای عیب‌یابی از راه دور.

چرا: برنامه روی رایانهٔ دیگری (اتصال به ESP32) اجرا می‌شود و تیم نمی‌تواند
سرزنده ببیند چه کلیکی شد و کجا خطا داد. این ماژول سه کار می‌کند:

  ۱) رویداد رفتار کاربر را می‌گیرد (`ui_interaction` در `applog` → این‌جا)
  ۲) خطاها و رخدادهای پشت صحنه را می‌گیرد (`applog.error/exception`،
     `remote._cf`، پل `bridge`)
  ۳) همه را روی دیسک صف می‌کند و هر وقت اینترنت بود، دسته‌ای می‌فرستد:
       - PostHog (رفتار و خطا)  →  /batch/
       - Sentry  (خطا/پیام، اختیاری با DSN)  →  /api/<project>/envelope/

قواعد مثل `applog` و `live`:
  - فقط کتابخانهٔ استاندارد (بدون وابستگی pip → بدون دردسر PyInstaller)
  - هرگز استثنا بیرون نمی‌دهد؛ تلمتری نباید برنامه را زمین بزند
  - هیچ دادهٔ سلامت/نام کارکن/مقدار فرم ثبت نمی‌شود (فقط نام کنترل و صفحه)
  - خاموش‌کردن: ROZTASH_TELEMETRY=0 یا {"enabled": false} در
    ~/.config/roztash/telemetry.json
  - کلیدها: محیط → فایل تنظیمات → پیش‌فرض داخل بیلد (کلید عمومی PostHog
    برای ارسال از کلاینت است و جایگزینی‌اش با متغیر محیطی توصیه می‌شود)

متغیرهای محیطی (هر دو املای ROZTASH_* و ROSETASH_*):
    ROZTASH_TELEMETRY=0|1
    ROZTASH_POSTHOG_KEY / ROZTASH_POSTHOG_HOST
    ROZTASH_SENTRY_DSN
    ROZTASH_TELEMETRY_QUEUE (مسیر صف — برای تست)
    ROZTASH_MACHINE_LABEL (برچسب این دستگاه، مثلاً «لپ‌تاپ-دوست»)
"""
from __future__ import annotations

import json
import os
import platform
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from urllib import request as _urlrequest

from state_paths import config_file

# ── پیش‌فرض‌های بیلد (کلید عمومی کلاینت PostHog؛ راز نیست ولی قابل جایگزینی) ──
DEFAULT_POSTHOG_KEY = "phc_mPNLbxYbmB4oKYSm8TbVFUvApAbSKDC5oJx9nZgB2M8a"
DEFAULT_POSTHOG_HOST = "https://us.i.posthog.com"
DEFAULT_SENTRY_DSN = ("https://6ec57c8fb147149ed92a46838131e237"
                      "@o4512629865644032.ingest.us.sentry.io/4512632433934336")

FLUSH_INTERVAL_S = 20.0
MIN_BACKOFF_S = 15.0
MAX_BACKOFF_S = 180.0
MAX_QUEUE = 4000
POSTHOG_BATCH = 40
HTTP_TIMEOUT_S = 12

_LOCK = threading.RLock()
_STATE = {
    "installed": False,
    "enabled": True,
    "component": "",
    "version": "",
    "distinct_id": "",
    "posthog_key": "",
    "posthog_host": DEFAULT_POSTHOG_HOST,
    "sentry_dsn": "",
    "machine": "",
    "thread": None,
    "wake": threading.Event(),
    "sent": 0,
    "dropped": 0,
    "last_ok": 0.0,
    "last_error": "",
    "flushing": False,
}


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def _config_path():
    return config_file("telemetry.json")


def _read_config() -> dict:
    try:
        with open(_config_path(), encoding="utf-8") as stream:
            doc = json.load(stream)
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _save_config(doc: dict) -> None:
    path = _config_path()
    try:
        os.makedirs(os.path.dirname(str(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(doc, stream, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _queue_path() -> str:
    custom = _env("ROZTASH_TELEMETRY_QUEUE", "ROSETASH_TELEMETRY_QUEUE")
    if custom:
        return custom
    return str(config_file("telemetry_queue.jsonl"))


def _device_id() -> str:
    path = config_file("telemetry_device_id")
    try:
        if os.path.exists(str(path)):
            with open(str(path), encoding="utf-8") as stream:
                value = stream.read().strip()
            if value:
                return value
    except Exception:
        pass
    value = uuid.uuid4().hex
    try:
        os.makedirs(os.path.dirname(str(path)), exist_ok=True)
        with open(str(path), "w", encoding="utf-8") as stream:
            stream.write(value)
    except Exception:
        pass
    return value


def install(component: str, version: str = "", enabled=None) -> bool:
    """یک‌بار در نقطهٔ ورود (اپ یا پل) صدا زده شود. هرگز استثنا نمی‌دهد."""
    try:
        doc = _read_config()
        env_flag = _env("ROZTASH_TELEMETRY", "ROSETASH_TELEMETRY")
        if env_flag:
            want = env_flag.strip().lower() in ("1", "true", "yes", "on")
        elif "enabled" in doc:
            want = bool(doc.get("enabled"))
        else:
            want = True
        if enabled is not None:
            want = bool(enabled)
        key = (_env("ROZTASH_POSTHOG_KEY", "ROSETASH_POSTHOG_KEY")
               or str(doc.get("posthog_key") or "") or DEFAULT_POSTHOG_KEY)
        host = (_env("ROZTASH_POSTHOG_HOST", "ROSETASH_POSTHOG_HOST")
                or str(doc.get("posthog_host") or "") or DEFAULT_POSTHOG_HOST)
        dsn = (_env("ROZTASH_SENTRY_DSN", "ROSETASH_SENTRY_DSN")
               or str(doc.get("sentry_dsn") or "") or DEFAULT_SENTRY_DSN)
        with _LOCK:
            _STATE.update({
                "installed": True,
                "enabled": bool(want) and bool(key or dsn),
                "component": component,
                "version": version or "",
                "posthog_key": key,
                "posthog_host": host.rstrip("/"),
                "sentry_dsn": dsn.strip(),
                "distinct_id": _device_id(),
                "machine": _env("ROZTASH_MACHINE_LABEL", "ROSETASH_MACHINE_LABEL"),
            })
            _start_thread()
        return _STATE["enabled"]
    except Exception:
        return False


def _start_thread() -> None:
    thread = _STATE.get("thread")
    if thread is not None and thread.is_alive():
        return
    thread = threading.Thread(target=_loop, name="roztash-telemetry", daemon=True)
    _STATE["thread"] = thread
    thread.start()


def _loop() -> None:
    time.sleep(3.0)
    backoff = 0.0
    while True:
        try:
            if _STATE.get("enabled") and _queued_count() > 0:
                if backoff <= 0 or time.time() >= _STATE.get("_next_try", 0.0):
                    result = flush()
                    if result.get("ok"):
                        backoff = 0.0
                    else:
                        backoff = MIN_BACKOFF_S if backoff <= 0 else min(backoff * 2, MAX_BACKOFF_S)
                        _STATE["_next_try"] = time.time() + backoff
            _STATE["wake"].wait(FLUSH_INTERVAL_S)
            _STATE["wake"].clear()
        except Exception:
            time.sleep(FLUSH_INTERVAL_S)


# ───────────────────────── صف ─────────────────────────

def _queued_count() -> int:
    try:
        with open(_queue_path(), encoding="utf-8") as stream:
            return sum(1 for line in stream if line.strip())
    except Exception:
        return 0


def _enqueue(item: dict) -> None:
    try:
        if not (_STATE.get("installed") and _STATE.get("enabled")):
            return
        path = _queue_path()
        with _LOCK:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            lines = []
            if os.path.exists(path):
                try:
                    with open(path, encoding="utf-8") as stream:
                        lines = [ln for ln in stream if ln.strip()]
                except Exception:
                    lines = []
            lines.append(json.dumps(item, ensure_ascii=False, default=str) + "\n")
            if len(lines) > MAX_QUEUE:
                _STATE["dropped"] = _STATE.get("dropped", 0) + (len(lines) - MAX_QUEUE)
                lines = lines[-MAX_QUEUE:]
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as stream:
                stream.writelines(lines)
            os.replace(tmp, path)
    except Exception:
        pass


# ───────────────────── ثبت رویداد و خطا ─────────────────────

def _clean(value, depth=0):
    if depth > 3:
        return str(value)[:200]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, dict):
        return {str(k)[:60]: _clean(v, depth + 1)
                for k, v in list(value.items())[:20]}
    if isinstance(value, (list, tuple)):
        return [_clean(v, depth + 1) for v in list(value)[:20]]
    return str(value)[:200]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def track(event: str, properties: dict | None = None) -> None:
    """یک رویداد رفتاری/تشخیصی به PostHog (و صف محلی)."""
    try:
        if not (_STATE.get("installed") and _STATE.get("enabled")):
            return
        props = {
            "component": _STATE.get("component", ""),
            "app_version": _STATE.get("version", ""),
            "device_id": _STATE.get("distinct_id", ""),
            "$lib": "roztash-telemetry",
            "python": platform.python_version(),
            "os": platform.system(),
        }
        if _STATE.get("machine"):
            props["machine"] = _STATE["machine"]
        props.update(_clean(properties or {}))
        _enqueue({"kind": "ph", "event": str(event)[:120],
                  "timestamp": _now_iso(), "properties": props})
        _STATE["wake"].set()
    except Exception:
        pass


def _sentry_payload(message: str, level: str = "error", extra: dict | None = None,
                    exc: BaseException | None = None) -> dict:
    event = {
        "event_id": uuid.uuid4().hex,
        "timestamp": _now_iso(),
        "platform": "python",
        "level": level if level in ("fatal", "error", "warning", "info", "debug") else "error",
        "release": _STATE.get("version", "") or None,
        "environment": "production",
        "tags": {"component": _STATE.get("component", ""),
                 "app_version": _STATE.get("version", "")},
        "extra": _clean(extra or {}),
        "server_name": _STATE.get("machine") or _STATE.get("distinct_id", "")[:12],
    }
    if exc is not None:
        frames = []
        tb = exc.__traceback__
        for frame in traceback.extract_tb(tb)[-30:]:
            frames.append({
                "filename": frame.filename,
                "function": frame.name,
                "lineno": frame.lineno,
                "context_line": (frame.line or "")[:300],
                "in_app": "/src/" in frame.filename.replace("\\", "/")
                          or "/backend/" in frame.filename.replace("\\", "/"),
            })
        event["exception"] = {"values": [{
            "type": type(exc).__name__,
            "value": str(exc)[:500] or type(exc).__name__,
            "stacktrace": {"frames": frames},
        }]}
        event["message"] = message or type(exc).__name__
    else:
        event["message"] = str(message)[:1000]
    if not event.get("release"):
        event.pop("release", None)
    return event


def capture_message(message: str, level: str = "error", extra: dict | None = None) -> None:
    """پیام/خطای سطح‌بالا: به Sentry (اگر DSN باشد) و به PostHog."""
    try:
        if not (_STATE.get("installed") and _STATE.get("enabled")):
            return
        text = str(message)[:1000]
        if _STATE.get("sentry_dsn"):
            _enqueue({"kind": "sentry",
                      "event": _sentry_payload(text, level, extra)})
        if level in ("fatal", "error", "warning"):
            track("app_error" if level != "warning" else "app_warning",
                  {"message": text[:400], "level": level, "detail": extra or {}})
        _STATE["wake"].set()
    except Exception:
        pass


def capture_exception(exc: BaseException | None = None, context: str = "",
                      extra: dict | None = None) -> None:
    """ثبت یک استثنای واقعی همراه stack trace."""
    try:
        if not (_STATE.get("installed") and _STATE.get("enabled")):
            return
        exc = exc or sys.exc_info()[1]
        if exc is None:
            return
        summary = f"{type(exc).__name__}: {exc}"[:500]
        message = (context + " — " + summary) if context else summary
        if _STATE.get("sentry_dsn"):
            _enqueue({"kind": "sentry",
                      "event": _sentry_payload(message, "error", extra, exc=exc)})
        track("app_exception", {
            "message": summary[:400],
            "context": context[:200],
            "where": (traceback.extract_tb(exc.__traceback__)[-1].filename
                      if exc.__traceback__ else ""),
        })
        _STATE["wake"].set()
    except Exception:
        pass


# ───────────────────────── ارسال ─────────────────────────

def _post(url: str, body: bytes, headers: dict, timeout: float = HTTP_TIMEOUT_S) -> int:
    req = _urlrequest.Request(url, data=body, method="POST")
    for key, value in headers.items():
        req.add_header(key, value)
    with _urlrequest.urlopen(req, timeout=timeout) as resp:
        resp.read(200)
        return int(resp.status)


def _parse_dsn(dsn: str):
    from urllib.parse import urlparse
    url = urlparse(dsn)
    public_key = url.username or ""
    project_id = (url.path or "").strip("/")
    host = url.hostname or ""
    scheme = url.scheme or "https"
    if not (public_key and project_id and host):
        return None
    return scheme, host, project_id, public_key


def _send_posthog(entries: list) -> int:
    host = _STATE.get("posthog_host") or DEFAULT_POSTHOG_HOST
    batch = []
    for item in entries:
        props = dict(item.get("properties") or {})
        props.setdefault("distinct_id", _STATE.get("distinct_id", ""))
        batch.append({"event": item.get("event", "unknown"),
                      "properties": props,
                      "timestamp": item.get("timestamp") or _now_iso()})
    body = json.dumps({"api_key": _STATE.get("posthog_key"), "batch": batch},
                      ensure_ascii=False).encode("utf-8")
    status = _post(host.rstrip("/") + "/batch/", body,
                   {"Content-Type": "application/json"})
    if status >= 300:
        raise RuntimeError(f"posthog HTTP {status}")
    return len(batch)


def _send_sentry(entries: list) -> int:
    parsed = _parse_dsn(_STATE.get("sentry_dsn", ""))
    if not parsed:
        return 0
    scheme, host, project_id, public_key = parsed
    lines = [json.dumps({"event_id": entries[0]["event"].get("event_id"),
                         "dsn": _STATE.get("sentry_dsn"), "sent_at": _now_iso()})]
    for item in entries:
        payload = json.dumps(item["event"], ensure_ascii=False).encode("utf-8")
        lines.append(json.dumps({"type": "event", "length": len(payload),
                                 "content_type": "application/json"}))
        lines.append(payload.decode("utf-8"))
    body = ("\n".join(lines) + "\n").encode("utf-8")
    url = f"{scheme}://{host}/api/{project_id}/envelope/"
    status = _post(url, body, {
        "Content-Type": "application/x-sentry-envelope",
        "X-Sentry-Auth": ("Sentry sentry_version=7, sentry_client=roztash-telemetry/1.0, "
                          "sentry_key=" + public_key),
    })
    if status >= 300:
        raise RuntimeError(f"sentry HTTP {status}")
    return len(entries)


def flush() -> dict:
    """صف را همین حالا بفرستد. نتیجه: {ok, sent, error}."""
    if not _STATE.get("installed") or not _STATE.get("enabled"):
        return {"ok": False, "sent": 0, "error": "تلمتری خاموش است"}
    with _LOCK:
        if _STATE.get("flushing"):
            return {"ok": False, "sent": 0, "error": "ارسال قبلی در جریان است"}
        _STATE["flushing"] = True
    try:
        path = _queue_path()
        if not os.path.exists(path):
            return {"ok": True, "sent": 0, "error": ""}
        with _LOCK:
            try:
                with open(path, encoding="utf-8") as stream:
                    raw = [ln for ln in stream if ln.strip()]
            except Exception:
                raw = []
        entries = []
        bad = 0
        for line in raw:
            try:
                entries.append(json.loads(line))
            except Exception:
                bad += 1
        ph = [e for e in entries if e.get("kind") == "ph"][:POSTHOG_BATCH]
        se = [e for e in entries if e.get("kind") == "sentry"][:POSTHOG_BATCH]
        sent_ph = sent_se = 0
        error = ""
        if ph and _STATE.get("posthog_key"):
            try:
                sent_ph = _send_posthog(ph)
            except Exception as exc:
                error = f"PostHog: {exc}"
        if se and _STATE.get("sentry_dsn"):
            try:
                sent_se = _send_sentry(se)
            except Exception as exc:
                error = (error + " | " if error else "") + f"Sentry: {exc}"
        done_ids = {id(e) for e in ph[:sent_ph]} | {id(e) for e in se[:sent_se]}
        remaining = [e for e in entries if id(e) not in done_ids]
        with _LOCK:
            if remaining:
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as stream:
                    for e in remaining:
                        stream.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
                os.replace(tmp, path)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass
            _STATE["sent"] = _STATE.get("sent", 0) + sent_ph + sent_se
            if error:
                _STATE["last_error"] = error
            else:
                _STATE["last_ok"] = time.time()
                _STATE["last_error"] = ""
        return {"ok": not error or (sent_ph + sent_se) > 0,
                "sent": sent_ph + sent_se, "error": error}
    except Exception as exc:
        with _LOCK:
            _STATE["last_error"] = f"flush: {exc}"
        return {"ok": False, "sent": 0, "error": str(exc)}
    finally:
        with _LOCK:
            _STATE["flushing"] = False


def set_enabled(value: bool) -> None:
    """روشن/خاموش کردن تلمتری از داخل برنامه (در telemetry.json ذخیره می‌شود)."""
    doc = _read_config()
    doc["enabled"] = bool(value)
    _save_config(doc)
    with _LOCK:
        _STATE["enabled"] = bool(value) and bool(
            _STATE.get("posthog_key") or _STATE.get("sentry_dsn"))
    if value and _STATE.get("installed"):
        _STATE["wake"].set()


def status() -> dict:
    sentry_ok = bool(_STATE.get("sentry_dsn"))
    return {
        "installed": bool(_STATE.get("installed")),
        "enabled": bool(_STATE.get("enabled")),
        "component": _STATE.get("component", ""),
        "version": _STATE.get("version", ""),
        "device_id": _STATE.get("distinct_id", ""),
        "queued": _queued_count(),
        "sent": _STATE.get("sent", 0),
        "dropped": _STATE.get("dropped", 0),
        "last_ok": _STATE.get("last_ok", 0.0),
        "last_error": _STATE.get("last_error", ""),
        "posthog": bool(_STATE.get("posthog_key")),
        "sentry": sentry_ok,
    }
