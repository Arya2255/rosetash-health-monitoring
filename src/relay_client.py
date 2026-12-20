# -*- coding: utf-8 -*-
"""کلاینت رلهٔ ابری روزتاش.

رله یک Worker کوچک روی کلادفلر است (`cloudflare/relay/`). این ماژول سمت
«میزبان» است: وضعیت جاری و هشدارها را به رله می‌فرستد و دستورهایی که کاربران
از اپ اندروید/وب می‌فرستند را برمی‌دارد و اجرا می‌کند.

قواعد:
  - فقط کتابخانهٔ استاندارد (مثل `live.py` و `backend/bridge.py`).
  - هیچ خطای شبکه نباید برنامهٔ اصلی را بشکند؛ همه‌جا try/except.
  - توکن رله (`HOST_TOKEN`) مثل توکن کلادفلر جدا نگه داشته می‌شود و در لاگ نمی‌رود.

متغیرهای محیطی (برای تست و استقرار روی سرور):
  ROZTASH_RELAY=1|0          روشن/خاموش کردن اتصال (پیش‌فرض: خاموش)
  ROZTASH_RELAY_URL          آدرس رله (پیش‌فرض: https://relay.rosetash-moe.ir)
  ROZTASH_RELAY_TOKEN        مقدار HOST_TOKEN (اگر نباشد از فایل پوشهٔ داده خوانده می‌شود)
"""

from __future__ import annotations

import json
import os
import threading
from typing import Any
import time
import urllib.error
import urllib.request

import applog

DEFAULT_URL = "https://relay.rosetash-moe.ir"
TOKEN_FILENAME = "rosetash-relay-token"
CONFIG_FILENAME = "relay.json"

MIN_PUSH_INTERVAL_S = 10.0
MIN_POLL_INTERVAL_S = 5.0
ERROR_LOG_EVERY_S = 300.0
TIMEOUT_S = 8.0

_state: dict[str, Any] = {
    "thread": None,
    "stop": threading.Event(),
    "last_ok": 0.0,
    "last_error": "",
    "last_error_at": 0.0,
    "pushed": 0,
    "commands": 0,
}
_lock = threading.Lock()


def _home() -> str:
    """پوشهٔ دادهٔ برنامه (برای تست با ROZTASH_CONFIG_HOME عوض می‌شود)."""
    custom = os.environ.get("ROZTASH_CONFIG_HOME")
    if custom:
        return custom
    return os.path.expanduser("~/.config/roztash")


def _token_path() -> str:
    return os.path.join(_home(), TOKEN_FILENAME)


def _config_path() -> str:
    return os.path.join(_home(), CONFIG_FILENAME)


def _read_doc(path: str) -> dict:
    try:
        with open(path, encoding="utf-8-sig") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _write_doc(path: str, doc: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=2)
    except Exception as exc:  # noqa: BLE001
        applog.warn("ذخیرهٔ تنظیمات رله ممکن نشد: %r", exc)


def token() -> str:
    """توکن رله: اول متغیر محیطی، بعد فایل پوشهٔ داده. مقدارش لاگ نمی‌شود."""
    env = (os.environ.get("ROZTASH_RELAY_TOKEN")
           or os.environ.get("ROSETASH_RELAY_TOKEN") or "").strip()
    if env:
        return env
    try:
        with open(_token_path(), encoding="utf-8-sig") as fh:
            return fh.read().strip()
    except Exception:
        return ""


def save_token(value: str) -> tuple[bool, str]:
    """توکن HOST_TOKEN را ذخیره می‌کند (نه در لاگ، نه در مخزن)."""
    raw = (value or "").strip()
    if len(raw) < 20:
        return False, "توکن خیلی کوتاه است — دوباره کپی کنید"
    if any(c.isspace() for c in raw):
        return False, "توکن نباید فاصله داشته باشد"
    try:
        os.makedirs(_home(), exist_ok=True)
        with open(_token_path(), "w", encoding="utf-8") as fh:
            fh.write(raw)
    except Exception as exc:  # noqa: BLE001
        return False, "ذخیرهٔ توکن ممکن نشد: %s" % exc
    applog.info("توکن رلهٔ ابری ذخیره شد")
    return True, "توکن رله ذخیره شد"


def clear_token() -> None:
    try:
        os.remove(_token_path())
    except Exception:
        pass


def config() -> dict:
    """تنظیمات ذخیره‌شدهٔ رله (آدرس و روشن/خاموش)."""
    doc = _read_doc(_config_path())
    env_on = os.environ.get("ROZTASH_RELAY", "")
    env_url = os.environ.get("ROZTASH_RELAY_URL", "") or os.environ.get("ROSETASH_RELAY_URL", "")
    enabled = bool(doc.get("enabled"))
    if env_on in ("1", "0", "true", "false", "yes", "no"):
        enabled = env_on in ("1", "true", "yes")
    return {
        "enabled": enabled,
        "url": (env_url or str(doc.get("url") or "")).rstrip("/"),
        "token_set": bool(token()),
    }


def save_config(url: str, enabled: bool) -> tuple[bool, str]:
    clean = (url or "").strip().rstrip("/")
    if clean and not clean.startswith("http"):
        return False, "آدرس رله باید با http یا https شروع شود"
    doc = _read_doc(_config_path())
    doc.update({"url": clean, "enabled": bool(enabled)})
    _write_doc(_config_path(), doc)
    return True, "تنظیمات رله ذخیره شد"


def status() -> dict:
    cfg = config()
    return {
        "enabled": cfg["enabled"],
        "url": cfg["url"] or DEFAULT_URL,
        "token_set": cfg["token_set"],
        "last_ok": _state["last_ok"],
        "last_error": _state["last_error"],
        "pushed": _state["pushed"],
        "commands": _state["commands"],
    }


def _request(method: str, path: str, body=None, tok: str | None = None) -> tuple[bool, dict, str]:
    cfg = config()
    base = (cfg["url"] or DEFAULT_URL).rstrip("/")
    use_token = token() if tok is None else tok
    if not use_token:
        return False, {}, "توکن رله تنظیم نشده است"
    url = base + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    # بعضی زون‌های کلادفلر (خطای ۱۰۱۰) کلاینت‌های Python-urllib را می‌بندند؛
    # پس یک هویت قابل‌شناسایی می‌فرستیم.
    request.add_header("User-Agent", "RosetashHost/%s (relay-client)" % applog.app_version())
    request.add_header("Authorization", "Bearer " + use_token)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as resp:
            raw = resp.read()
            doc = json.loads(raw or b"{}")
            return True, doc if isinstance(doc, dict) else {}, ""
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = str(exc.read().decode("utf-8", "replace"))[:200]
        except Exception:
            detail = ""
        return False, {}, "رله خطا داد (HTTP %s)%s" % (exc.code, " — " + detail if detail else "")
    except Exception as exc:  # noqa: BLE001
        return False, {}, "اتصال به رله ممکن نشد: %s" % (getattr(exc, "reason", exc) or "نامعلوم")


def _record(ok: bool, error: str = "") -> None:
    with _lock:
        if ok:
            _state["last_ok"] = time.time()
            _state["last_error"] = ""
        else:
            _state["last_error"] = error
            _state["last_error_at"] = time.time()


def _log_error(error: str) -> None:
    """خطا را حداکثر هر ۵ دقیقه در لاگ ثبت می‌کند (نه هر ثانیه)."""
    last = _state["last_error_at"]
    if time.time() - last < ERROR_LOG_EVERY_S:
        return
    applog.warn("رلهٔ ابری — %s", error)


# ── ارسال‌ها ─────────────────────────────────────────────────────────────────

def push_state(snapshot=None, map_=None, gateways=None) -> tuple[bool, str]:
    """وضعیت جاری را به رله می‌فرستد؛ هر بخش اختیاری است."""
    body = {}
    if snapshot is not None:
        body["snapshot"] = snapshot
    if map_ is not None:
        body["map"] = map_
    if gateways is not None:
        body["gateways"] = gateways
    if not body:
        return False, "چیزی برای ارسال نیست"
    try:
        ok, doc, err = _request("POST", "/api/host/state", body)
    except Exception as exc:  # noqa: BLE001
        ok, doc, err = False, {}, "خطای غیرمنتظره: %s" % exc
    _record(ok, err)
    if not ok:
        _log_error(err)
        return False, err
    with _lock:
        _state["pushed"] += 1
    return True, "ارسال شد"


def push_alerts(alerts: list) -> tuple[bool, str]:
    items = [a for a in (alerts or []) if isinstance(a, dict)][:50]
    if not items:
        return False, "هشداری برای ارسال نیست"
    ok, _doc, err = _request("POST", "/api/host/alerts", {"alerts": items})
    _record(ok, err)
    if not ok:
        _log_error(err)
        return False, err
    return True, "هشدارها ارسال شدند"


def sync_users(users: list) -> tuple[bool, str]:
    """فهرست ادمین‌های مجاز را به رله همگام می‌کند (برای ورود اپ اندروید)."""
    items = [{"email": u.get("email"), "role": u.get("role") or "viewer",
              "name": u.get("name") or ""} for u in (users or []) if u.get("email")]
    if not items:
        return False, "فهرست ادمین خالی است"
    ok, _doc, err = _request("POST", "/api/host/users", {"users": items[:500]})
    _record(ok, err)
    if not ok:
        _log_error(err)
        return False, err
    return True, "فهرست کاربران همگام شد"


def take_commands() -> list:
    ok, doc, err = _request("GET", "/api/host/commands")
    _record(ok, err)
    if not ok:
        _log_error(err)
        return []
    items = doc.get("commands")
    return items if isinstance(items, list) else []


def complete_command(command_id, ok: bool, result=None, error: str = "") -> tuple[bool, str]:
    body = {"id": int(command_id)}
    if ok:
        body["ok"] = True
        body["result"] = result
    else:
        body["ok"] = False
        body["error"] = error or "ناموفق"
    got, _doc, err = _request("POST", "/api/host/commands/done", body)
    if not got:
        _log_error(err)
        return False, err
    return True, "نتیجه ثبت شد"


# ── اجرای دستور روی میزبان ───────────────────────────────────────────────────

def handle_command(cmd: dict) -> tuple[bool, str]:
    """یک دستور را روی میزبان اجرا می‌کند.

    دستورهای پشتیبانی‌شده:
      send_otp  → ایمیل کد ورود با SMTP خود برنامه
      alarm_on / alarm_off → روشن/خاموش کردن رلهٔ آژیر گیت‌وی
    بقیهٔ نوع‌ها با پیام «پشتیبانی نمی‌شود» برگردانده می‌شوند.
    """
    kind = str((cmd or {}).get("kind") or "").strip()
    try:
        payload = json.loads((cmd or {}).get("payload") or "{}")
    except Exception:  # noqa: BLE001
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    if kind == "send_otp":
        email = str(payload.get("email") or "").strip().lower()
        code = str(payload.get("code") or "").strip()
        if not email or not code.isdigit():
            return False, "دستور send_otp ناقص است"
        try:
            from email_otp import send_otp_email
            ok, err = send_otp_email(email, code)
            if ok:
                applog.info("کد ورود برای %s ارسال شد", email)
                return True, "ایمیل کد ارسال شد"
            return False, err or "ارسال ایمیل ناموفق بود"
        except Exception as exc:  # noqa: BLE001
            return False, "ماژول ایمیل خطا داد: %s" % exc

    if kind in ("alarm_on", "alarm_off"):
        gw = str(payload.get("gateway") or "").strip()
        if not gw:
            return False, "گیت‌وی در دستور آژیر مشخص نیست"
        try:
            from live import set_gateway_alarm
            ok, msg = set_gateway_alarm(gw, kind, actor="relay", notify=False)
            return bool(ok), str(msg or "")
        except Exception as exc:  # noqa: BLE001
            return False, "فرمان آژیر خطا داد: %s" % exc

    if kind == "ack_alert":
        uid = str(payload.get("uid") or "").strip()
        if not uid:
            return False, "شناسهٔ هشدار مشخص نیست"
        try:
            from live import acknowledge_alert
            ok, msg = acknowledge_alert(uid, actor="relay")
            return bool(ok), str(msg or "")
        except Exception as exc:  # noqa: BLE001
            return False, "تأیید هشدار خطا داد: %s" % exc

    return False, "این دستور روی میزبان پشتیبانی نمی‌شود"


# ── نخ پس‌زمینه ──────────────────────────────────────────────────────────────

def start_worker(state_provider=None, users_provider=None, *,
                 push_interval_s: float = 20.0, poll_interval_s: float = 10.0) -> bool:
    """نخ پس‌زمینه: وضعیت را می‌فرستد و دستورها را برمی‌دارد."""
    cfg = config()
    if not cfg["enabled"]:
        applog.info("رلهٔ ابری خاموش است؛ نخ پس‌زمینه شروع نشد")
        return False
    if not cfg["token_set"]:
        applog.warn("رلهٔ ابری روشن است ولی توکن تنظیم نشده")
        return False
    with _lock:
        if _state["thread"] and _state["thread"].is_alive():
            return True
        _state["stop"].clear()
        thread = threading.Thread(target=_run_loop, args=(state_provider, users_provider),
                                  name="roztash-relay", daemon=True)
        _state["thread"] = thread
        thread.start()
    applog.info("نخ رلهٔ ابری شروع شد — وضعیت هر %.0f ثانیه", push_interval_s)
    return True


def stop_worker() -> None:
    _state["stop"].set()
    thread = _state.get("thread")
    if thread and thread.is_alive():
        thread.join(timeout=2.0)
    _state["thread"] = None


def _run_loop(state_provider, users_provider=None) -> None:
    """حلقهٔ نخ: push دورهٔ وضعیت + poll دستورها + همگام‌سازی کاربران."""
    push_every = max(MIN_PUSH_INTERVAL_S, float(os.environ.get("ROZTASH_RELAY_PUSH_S") or 20.0))
    poll_every = max(MIN_POLL_INTERVAL_S, float(os.environ.get("ROZTASH_RELAY_POLL_S") or 10.0))
    users_every = max(60.0, float(os.environ.get("ROZTASH_RELAY_USERS_S") or 600.0))
    next_push = 0.0
    next_poll = 0.0
    next_users = 0.0
    while not _state["stop"].is_set():
        now = time.time()
        if now >= next_push:
            next_push = now + push_every
            try:
                snapshot = map_ = gateways = None
                if callable(state_provider):
                    data = state_provider() or {}
                    snapshot = data.get("snapshot")
                    map_ = data.get("map")
                    gateways = data.get("gateways")
                if snapshot is None:
                    snapshot = {"employees": [], "generated_at": int(time.time())}
                push_state(snapshot=snapshot, map_=map_, gateways=gateways)
            except Exception as exc:  # noqa: BLE001
                _record(False, "ساخت وضعیت خطا داد: %s" % exc)
        if now >= next_poll:
            next_poll = now + poll_every
            try:
                for cmd in take_commands():
                    ok, detail = handle_command(cmd)
                    complete_command(cmd.get("id"), ok, result=detail, error=detail if not ok else "")
                    with _lock:
                        _state["commands"] += 1
                    applog.info("دستور رلهٔ ابری %s — %s", cmd.get("kind"),
                                "انجام شد" if ok else detail)
            except Exception as exc:  # noqa: BLE001
                _record(False, "برداشتن دستور خطا داد: %s" % exc)
        if users_provider is not None and now >= next_users:
            next_users = now + users_every
            try:
                users = users_provider() or []
                if users:
                    sync_users(users)
            except Exception as exc:  # noqa: BLE001
                _record(False, "همگام‌سازی کاربران خطا داد: %s" % exc)
        _state["stop"].wait(1.0)
