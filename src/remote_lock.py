# -*- coding: utf-8 -*-
"""قفل از راه دور با متغیر ابری.

- آدرس وضعیت: LOCK_URL، JSON با کلید ``locked`` (true = قفل، false = کار می‌کند).
- وقتی اینترنت هست: وضعیت همان لحظه گرفته می‌شود (هر ۱۰ دقیقه).
- وقتی اینترنت نیست: آخرین وضعیت معلوم نگه داشته می‌شود و هر ۱ ساعت دوباره امتحان می‌شود.
- قاعدهٔ مهلت یک‌ماهه: اگر برنامه ۳۰ روز پیاپی نتوانست وضعیت را بخواند، قفل می‌شود
  تا وقتی که دوباره وصل شود و وضعیت false گرفته شود.
- وضعیت ذخیره‌شده فقط شامل بولین‌ها و زمان‌هاست؛ هیچ رمزی در آن نیست.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from state_paths import config_file

LOCK_URL = os.environ.get("ROZTASH_LOCK_URL") or "https://roztash-lock.bbcd3146.workers.dev/lock"
ONLINE_EVERY = 600        # ثانیه
OFFLINE_EVERY = 3600      # ثانیه
GRACE_SECONDS = 30 * 24 * 3600
STATE_FILE = str(config_file("remote_lock_state.json"))
USER_AGENT = "RoztashHealthMonitoring/0.5 (remote-lock)"


def fetch_lock_flag(url: str = LOCK_URL, timeout: float = 5) -> bool | None:
    """True/False از سرویس؛ None اگر نرسید یا پاسخ معتبر نبود."""
    try:
        # Cloudflare blocks the default Python user agent with 403; send our own.
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                   "User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read(4096).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    flag = doc.get("locked") if isinstance(doc, dict) else None
    return flag if isinstance(flag, bool) else None


def _load() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            doc = json.load(f)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except OSError:
        pass


def status(state: dict | None = None, now: float | None = None) -> dict:
    """{locked, reason} با reason در cloud / grace / None."""
    st = _load() if state is None else state
    now = time.time() if now is None else now
    if st.get("locked") is True:
        return {"locked": True, "reason": "cloud"}
    if st.get("offline"):
        base = st.get("last_ok") or st.get("first_seen") or now
        if now - float(base) >= GRACE_SECONDS:
            return {"locked": True, "reason": "grace"}
    return {"locked": False, "reason": None}


def interval(state: dict | None = None) -> int:
    st = _load() if state is None else state
    return OFFLINE_EVERY if st.get("offline") else ONLINE_EVERY


def refresh(now: float | None = None, fetcher=fetch_lock_flag) -> dict:
    """وضعیت را از ابر می‌گیرد، ذخیره می‌کند و وضعیت فعلی را برمی‌گرداند."""
    now = time.time() if now is None else now
    st = _load()
    st.setdefault("first_seen", now)
    flag = fetcher()
    if flag is None:
        st["offline"] = True
    else:
        st["offline"] = False
        st["locked"] = flag
        st["last_ok"] = now
    _save(st)
    return status(st, now)
