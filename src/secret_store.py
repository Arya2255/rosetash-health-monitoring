# -*- coding: utf-8 -*-
"""ذخیرهٔ امن توکن‌ها (مثل توکن ربات بله) — خارج از مخزن، با DPAPI ویندوز.

ترتیب خواندن توکن بله:
  ۱. متغیر محیطی BALE_BOT_TOKEN
  ۲. فایل رمزشدهٔ کاربر ویندوز (با DPAPI؛ فقط همین کاربر ویندوز آن را می‌خواند)

قواعد:
  - مقدار توکن هرگز نمایش داده، لاگ یا در مخزن نوشته نمی‌شود.
  - UI فقط «تنظیم شده / تنظیم نشده» نشان می‌دهد.
  - روی غیرویندوز فقط متغیر محیطی پشتیبانی می‌شود.
"""
from __future__ import annotations

import os
import sys

from state_paths import config_file

BALE_ENV = "BALE_BOT_TOKEN"
_BALE_FILE = "secrets/bale_bot_token.bin"
_MAX_TOKEN_LENGTH = 200

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _dpapi(data: bytes, protect: bool) -> bytes:
        buf = ctypes.create_string_buffer(data, len(data))
        inp = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = _Blob()
        crypt = ctypes.windll.crypt32
        fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
        if not fn(ctypes.byref(inp), "roztash" if protect else None, None, None, None, 0,
                  ctypes.byref(out)):
            raise OSError("DPAPI")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
else:
    def _dpapi(data: bytes, protect: bool) -> bytes:
        raise OSError("DPAPI")


def _bale_path():
    return config_file(_BALE_FILE)


def _read_saved_bale() -> str:
    try:
        blob = _bale_path().read_bytes()
        return _dpapi(blob, protect=False).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def get_bale_token() -> str:
    """توکن بله را برمی‌گرداند. فقط برای استفاده در کد؛ هرگز نمایش داده نشود."""
    return (os.environ.get(BALE_ENV) or "").strip() or _read_saved_bale()


def bale_token_status() -> str:
    """فقط وضعیت را برمی‌گرداند؛ خود توکن هرگز."""
    return "تنظیم شده" if get_bale_token() else "تنظیم نشده"


def save_bale_token(value: str) -> tuple[bool, str]:
    """توکن را رمزشده در فایل کاربر ذخیره می‌کند."""
    token = (value or "").strip()
    if not token or len(token) > _MAX_TOKEN_LENGTH or any(c.isspace() for c in token):
        return False, "توکن معتبر نیست"
    try:
        blob = _dpapi(token.encode("utf-8"), protect=True)
        path = _bale_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    except OSError:
        return False, "ذخیرهٔ امن در این سیستم ممکن نیست"
    return True, "توکن بله ذخیره شد"


def clear_bale_token() -> tuple[bool, str]:
    try:
        _bale_path().unlink(missing_ok=True)
    except OSError:
        return False, "حذف توکن انجام نشد"
    return True, "توکن بله حذف شد"


# ── رمز حالت آپدیت وای‌فای گیتوی‌ها ───────────────────────────────────────────
# رمز ثابت هات‌اسپات AP (۸..۶۳ نویسهٔ چاپی، بدون فاصله). منبع:
#   ۱) متغیر محیطی ROZTASH_WIFI_AP_PASSWORD
#   ۲) فایل رمزشدهٔ ویندوز (DPAPI) یا فایل با دسترسی ۰۶۰۰ در پوشهٔ دادهٔ کاربر
# این رمز در هیچ لاگ/تلمتری/مخزن نوشته نمی‌شود و فقط در بدنهٔ درخواست امضاشده
# به پل می‌رسد تا در فرمان MQTT قرار بگیرد.
WIFI_AP_ENV = "ROZTASH_WIFI_AP_PASSWORD"
_WIFI_FILE = "secrets/wifi_update_password.bin"
_WIFI_MIN = 8
_WIFI_MAX = 63


def valid_wifi_ap_password(value: str) -> bool:
    text = value or ""
    if len(text) < _WIFI_MIN or len(text) > _WIFI_MAX:
        return False
    return not any(ord(c) <= 0x20 or ord(c) > 0x7e for c in text)


def _wifi_path():
    return config_file(_WIFI_FILE)


def _wifi_plain_path():
    return config_file("secrets/wifi_update_password.txt")


def get_wifi_ap_password() -> str:
    """رمز را برمی‌گرداند؛ مقدار خالی یعنی تنظیم نشده. هرگز لاگ نشود."""
    env = (os.environ.get(WIFI_AP_ENV) or "").strip()
    if env:
        return env
    try:
        return _dpapi(_wifi_path().read_bytes(), protect=False).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        pass
    try:
        return _wifi_plain_path().read_text(encoding="utf-8")
    except OSError:
        return ""


def wifi_ap_password_status() -> str:
    """فقط وضعیت؛ خود رمز هرگز نمایش داده نمی‌شود."""
    return "تنظیم شده" if get_wifi_ap_password() else "تنظیم نشده"


def save_wifi_ap_password(value: str) -> tuple[bool, str]:
    text = value or ""
    if not valid_wifi_ap_password(text):
        return False, "رمز باید ۸ تا ۶۳ نویسهٔ چاپی باشد و فاصله نداشته باشد"
    try:
        blob = _dpapi(text.encode("utf-8"), protect=True)
        path = _wifi_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    except OSError:
        # غیر ویندوز (توسعه/تست): فایل ساده با دسترسی ۰۶۰۰
        path = _wifi_plain_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            os.chmod(path, 0o600)
        except OSError:
            return False, "ذخیرهٔ رمز در این سیستم ممکن نیست"
    return True, "رمز حالت آپدیت وای‌فای ذخیره شد"


def clear_wifi_ap_password() -> tuple[bool, str]:
    _wifi_path().unlink(missing_ok=True)
    _wifi_plain_path().unlink(missing_ok=True)
    return True, "رمز حالت آپدیت وای‌فای حذف شد"
