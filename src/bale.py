# -*- coding: utf-8 -*-
"""ارسال هشدار به پیام‌رسان بله برای ادمین‌های فرعی.

- شناسهٔ عددی هر ادمین فرعی باید ربات را یک بار با /start باز کرده باشد.
- هر ارسال (موفق یا ناموفق) در فایل لاگ کاربر ثبت می‌شود؛ توکن هرگز در لاگ نیست.
- آدرس API با ROZTASH_BALE_API قابل تغییر است (پیش‌فرض tapi.bale.ai؛ هنوز با ربات واقعی تأیید نشده).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime

import applog
from secret_store import get_bale_token
from state_paths import config_file

API_BASE = os.environ.get("ROZTASH_BALE_API") or "https://tapi.bale.ai"
TIMEOUT = 10
LOG_FILE = str(config_file("bale_delivery_log.jsonl"))
_LOG_KEEP = 500


def _redact(text: str, token: str) -> str:
    return text.replace(token, "***") if token else text


def send_message(chat_id: int, text: str) -> tuple[bool, str]:
    """یک پیام به شناسهٔ عددی می‌فرستد. خطا را بدون توکن برمی‌گرداند."""
    token = get_bale_token()
    if not token:
        return False, "توکن بله تنظیم نشده است"
    if not isinstance(chat_id, int) or isinstance(chat_id, bool) or chat_id <= 0:
        return False, "شناسهٔ عددی بله معتبر نیست"
    body = json.dumps({"chat_id": chat_id, "text": text}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/bot{token}/sendMessage", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            doc = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        return False, f"پاسخ بله: کد {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, _redact(f"ارسال انجام نشد: {type(e).__name__}", token)
    if doc.get("ok") is True:
        return True, "ارسال شد"
    return False, "بله پیام را نپذیرفت"


def _call(method: str, payload: dict | None = None):
    """یک فراخوانی API بله؛ (ok, نتیجه یا پیام خطا). توکن هرگز در پیام خطا نمی‌آید."""
    token = get_bale_token()
    if not token:
        return False, "توکن بله تنظیم نشده است"
    body = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/bot{token}/{method}", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            doc = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404):
            return False, f"بله توکن را نپذیرفت (کد {e.code}) — توکن را دوباره بررسی کنید"
        return False, f"پاسخ بله: کد {e.code}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, _redact(f"ارتباط با بله برقرار نشد: {type(e).__name__}", token)
    if doc.get("ok") is not True:
        return False, "بله درخواست را نپذیرفت"
    return True, doc.get("result")


def check_token() -> tuple[bool, str]:
    """توکن را با getMe می‌سنجد و نام ربات را برمی‌گرداند."""
    ok, res = _call("getMe", {})
    if not ok:
        return False, res
    res = res if isinstance(res, dict) else {}
    name = res.get("username") or res.get("first_name") or "بی‌نام"
    return True, f"توکن معتبر است — ربات: {name}"


def recent_users(limit: int = 20) -> tuple[bool, list[dict] | str]:
    """کسانی که اخیراً به ربات پیام داده‌اند (از جمله /start) با شناسهٔ عددی‌شان.

    اگر ربات وب‌هوک داشته باشد، Bale به‌جای این فهرست خطا می‌دهد.
    """
    ok, res = _call("getUpdates", {"limit": 100})
    if not ok:
        return False, res
    seen: dict[int, dict] = {}
    for upd in res if isinstance(res, list) else []:
        msg = (upd or {}).get("message") or {}
        chat = msg.get("chat") or {}
        cid = chat.get("id")
        if isinstance(cid, int) and not isinstance(cid, bool) and cid > 0:
            name = " ".join(p for p in (chat.get("first_name"), chat.get("last_name")) if p)
            seen[cid] = {"id": cid, "name": name or chat.get("username") or "",
                         "text": str(msg.get("text") or "")[:30]}
    return True, list(seen.values())[-limit:]


def _log(entry: dict) -> None:
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        with open(LOG_FILE, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) > _LOG_KEEP:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(lines[-_LOG_KEEP:])
    except OSError:
        applog.warning("ثبت لاگ ارسال بله انجام نشد")


def read_log(limit: int = 50) -> list[dict]:
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return []
    return list(reversed(rows[-limit:]))


def send_and_log(chat_id: int, text: str, kind: str) -> bool:
    ok, msg = send_message(chat_id, text)
    _log({"at": datetime.now().isoformat(timespec="seconds"), "chat_id": chat_id,
          "kind": kind, "status": "ok" if ok else "failed",
          "detail": "" if ok else msg})
    if ok:
        applog.info("بله: هشدار «%s» ارسال شد", kind)
    else:
        applog.warning("بله: ارسال «%s» ناموفق — %s", kind, applog.redact_text(msg))
    return ok
