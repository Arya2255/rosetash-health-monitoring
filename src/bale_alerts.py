# -*- coding: utf-8 -*-
"""هر هشدار جدید (یک بار) به ادمین‌های فرعی با شناسهٔ بله فرستاده می‌شود.

بدون تکرار: شناسهٔ هشدارهای ارسال‌شده در فایل کاربر نگه داشته می‌شود.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime

import applog
import bale
from admin_roles import bale_targets
from secret_store import get_bale_token
from state_paths import config_file

SEEN_FILE = str(config_file("bale_alerts_seen.json"))
_SEEN_KEEP = 1000
_LOCK = threading.Lock()


def _load_seen() -> list[str]:
    try:
        with open(SEEN_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_seen(ids: list[str]) -> None:
    try:
        os.makedirs(os.path.dirname(SEEN_FILE), exist_ok=True)
        with open(SEEN_FILE, "w", encoding="utf-8") as f:
            json.dump(ids[-_SEEN_KEEP:], f, ensure_ascii=False)
    except OSError:
        applog.warning("ذخیرهٔ فهرست هشدارهای ارسال‌شده به بله انجام نشد")


def _message(episode: dict, name: str, location: str = "") -> str:
    when = datetime.fromtimestamp(float(episode.get("opened_at") or 0)).strftime("%Y-%m-%d %H:%M")
    place = " — ".join(p for p in (episode.get("dept"), episode.get("line")) if p) or "نامشخص"
    lines = [f"هشدار: {episode.get('issue') or 'نامشخص'}", f"واحد: {place}"]
    if name:
        lines.append(f"فرد: {name}")
    lines.append(f"آخرین موقعیت: {location or 'نامشخص'}")
    lines.append(f"زمان: {when}")
    return "\n".join(lines)


def notify_new_episodes(episodes: dict, names_by_mac: dict | None = None, extra=(),
                        places_by_mac: dict | None = None) -> int:
    """هشدارهای تازه را می‌فرستد؛ تعداد ارسال‌های موفق را برمی‌گرداند.

    بار اول (فایل فهرست نیست) فقط علامت‌گذاری می‌شود؛ هشدارهای قدیمی‌تر از
    فعال‌شدن بله دوباره فرستاده نمی‌شوند. اگر ارسال قبلی هنوز در جریان باشد، این نوبت رد می‌شود.
    """
    if not _LOCK.acquire(blocking=False):
        return 0
    try:
        return _notify(episodes, names_by_mac, extra, places_by_mac)
    finally:
        _LOCK.release()


def _all_targets(extra=()) -> list[dict]:
    """ادمین‌های فرعی به‌علاوهٔ سرپرست/HSE/سرشیفت دارای شناسهٔ بله، بدون تکرار شناسه."""
    seen, out = set(), []
    for target in list(bale_targets()) + [t for t in extra or () if isinstance(t, dict)]:
        if isinstance(target.get("id"), int) and target["id"] > 0 and target["id"] not in seen:
            seen.add(target["id"])
            out.append(target)
    return out


def notify_text(text: str, kind: str = "هشدار", extra=()) -> int:
    """یک پیام ساده به همهٔ گیرنده‌های دارای شناسهٔ بله؛ تعداد موفق را برمی‌گرداند."""
    if not get_bale_token():
        return 0
    sent = 0
    targets = _all_targets(extra)
    if not targets:
        applog.warning("بله: گیرنده‌ای با شناسهٔ بله برای «%s» وجود ندارد", kind)
    for target in targets:
        if bale.send_and_log(target["id"], text, kind=kind):
            sent += 1
    return sent


def _notify(episodes: dict, names_by_mac: dict | None, extra=(), places_by_mac=None) -> int:
    if not get_bale_token():
        return 0
    targets = _all_targets(extra)
    if not targets:
        return 0
    first_run = not os.path.exists(SEEN_FILE)
    seen = _load_seen()
    seen_set = set(seen)
    sent = 0
    for episode in (episodes or {}).values():
        ep_id = str(episode.get("id") or "")
        if not ep_id or ep_id in seen_set:
            continue
        if not first_run:
            name = (names_by_mac or {}).get(str(episode.get("source_mac") or "").lower(), "")
            place = (places_by_mac or {}).get(str(episode.get("source_mac") or "").lower(), "")
            text = _message(episode, name, place)
            for target in targets:
                if bale.send_and_log(target["id"], text, kind=str(episode.get("issue") or "هشدار")):
                    sent += 1
        seen.append(ep_id)
        seen_set.add(ep_id)
    _save_seen(seen)
    return sent
