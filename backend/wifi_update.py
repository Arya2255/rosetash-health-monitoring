# -*- coding: utf-8 -*-
"""حالت آپدیت وای‌فای گیتوی — منطق خالص (بدون I/O).

پل با فرمان `wifi_ap` روی `roztash/<gw>/cmd` از گیتوی می‌خواهد یک هات‌اسپات
موقت WPA2 باز کند که پنل وب (نسخهٔ فعلی + آپلود OTA روی 192.168.4.1) را
سرویس می‌دهد. ssid از شناسهٔ گیتوی ساخته می‌شود و رمز یک‌بارمصرف در پل تولید
و به همان فرمان فرستاده می‌شود (روی گیتوی ذخیره نمی‌شود). خاموش‌کردن با state=off
یا انقضای مدت انجام می‌شود.
"""
from __future__ import annotations

import re
import secrets

DEFAULT_DURATION_S = 600
MIN_DURATION_S = 60
MAX_DURATION_S = 3600
AP_IP = "192.168.4.1"
SSID_PREFIX = "Rosetash-"
SSID_MAX = 32
PASSWORD_LEN = 8
# بدون کاراکترهای گیج‌کننده (i/l/o/0/1) تا روی موبایل راحت تایپ شود.
_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
_GW_RE = re.compile(r"\A[a-z0-9][a-z0-9._-]{0,22}\Z")


def valid_gw(gw: str) -> bool:
    return bool(_GW_RE.match(str(gw or "")))


def clamp_duration(value) -> int:
    """مدت باز بودن AP را در بازهٔ مجاز برمی‌گرداند؛ مقدار پیش‌فرض ۶۰۰ ثانیه."""
    if value is None or value == "":
        return DEFAULT_DURATION_S
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("invalid duration")
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        raise ValueError("invalid duration")
    if isinstance(value, float) and seconds != value:
        raise ValueError("invalid duration")
    if not (MIN_DURATION_S <= seconds <= MAX_DURATION_S):
        raise ValueError("invalid duration")
    return seconds


def ap_ssid(gw: str) -> str:
    """نام هات‌اسپات از شناسهٔ گیتوی: Rosetash-<gw> (حداکثر ۳۲ کاراکتر)."""
    return (SSID_PREFIX + str(gw or "").strip().lower())[:SSID_MAX]


def valid_password(value: str) -> bool:
    """رمز ثابت واردشده توسط کاربر: ۸..۶۳ نویسهٔ چاپی ASCII بدون فاصله."""
    text = value or ""
    if len(text) < 8 or len(text) > 63:
        return False
    return not any(ord(c) <= 0x20 or ord(c) > 0x7e for c in text)


def generate_password(length: int = PASSWORD_LEN) -> str:
    """رمز تصادفی (برای تست/ابزار) — جریان اصلی رمز ثابتِ واردشده توسط کاربر است."""
    length = max(8, min(63, int(length)))
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def build_command(state: str, *, ssid: str = "", password: str = "",
                  duration_s: int | None = None, request_id: str = "") -> dict:
    """بدنهٔ فرمان MQTT برای roztash/<gw>/cmd."""
    state = str(state or "").strip().lower()
    if state == "off":
        return {"action": "wifi_ap", "state": "off"}
    if state != "on":
        raise ValueError("invalid state")
    if not password or not (8 <= len(password) <= 63):
        raise ValueError("invalid password")
    cmd = {"action": "wifi_ap", "state": "on"}
    if ssid:
        cmd["ssid"] = ssid
    cmd["password"] = password
    cmd["duration_s"] = clamp_duration(
        DEFAULT_DURATION_S if duration_s is None else duration_s)
    if request_id:
        cmd["request_id"] = request_id
    return cmd
