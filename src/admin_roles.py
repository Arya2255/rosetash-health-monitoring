# -*- coding: utf-8 -*-
"""مدیریت نقش ادمین‌ها — ادمین اصلی و ادمین‌های فرعی.

نقش‌ها:
- "owner": ادمین اصلی — دسترسی کامل، مدیریت ادمین‌های دیگر
- "viewer": ادمین فرعی — دسترسی محدود

محدودیت‌های viewer:
- پشتیبان‌گیری: ندارد
- لاگ برنامه: ندارد
- دسترسی از اینترنت: ندارد
- گیتوی‌ها: فهرست و مشاهده دارد، افزودن/حذف/ویرایش ندارد
- آماده‌سازی گیتوی‌ها: ندارد
- نقشه کارخانه: همه چیز دارد به جز چیدن روی نقشه

ورود ادمین فرعی: با یوزرنیم و پسورد ثابتی که ادمین اصلی هنگام تعریف او می‌گذارد
(بدون کد OTP). ادمین اصلی همچنان با OTP وارد می‌شود.

ذخیره‌سازی: ~/.config/roztash/admin_roles.json
"""

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime
from typing import Optional

import applog
from state_paths import config_file

# ═══════════ تنظیمات ═══════════

ROLES_FILE = str(config_file("admin_roles.json"))

# ادمین پیش‌فرض — اولین ادمین اصلی
DEFAULT_OWNER = "i.s.1377.1999@gmail.com"
_MAX_ADMIN_NAME_LENGTH = 120
# یوزرنیم ورود ادمین فرعی: حروف کوچک انگلیسی، رقم و . _ - (۳ تا ۳۲ نویسه)
_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
_MIN_PASSWORD_LENGTH = 8
_PBKDF2_ITERATIONS = 200_000

# ═══════════ توابع داخلی ═══════════

def _ensure_dir():
    """اطمینان از وجود پوشه."""
    d = os.path.dirname(ROLES_FILE)
    if d:
        os.makedirs(d, exist_ok=True)


def _read_roles() -> dict:
    """خواندن فایل نقش‌ها؛ اگر نبود، فهرست همراه EXE."""
    try:
        with open(ROLES_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return _carried_roles()


def _carried_roles() -> dict:
    """فهرست نقش‌های همراه EXE (فقط خواندن)."""
    try:
        from private_profile import embedded_text
        doc = json.loads(embedded_text("admin_roles.json") or "{}")
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _write_roles(data: dict):
    """نوشتن فایل نقش‌ها."""
    _ensure_dir()
    data["updated_at"] = datetime.now().isoformat()
    with open(ROLES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ═══════════ API عمومی ═══════════

def get_admin_name(email: str) -> str:
    """نام ثبت‌شدهٔ ادمین؛ بدون حدس نام از ایمیل یا نقش."""
    email = (email or "").strip().lower()
    if not email:
        return ""
    names = _read_roles().get("names", {})
    name = names.get(email, "") if isinstance(names, dict) else ""
    return name.strip() if isinstance(name, str) else ""


def set_admin_name(email: str, name: str) -> tuple[bool, str]:
    """ذخیرهٔ نام نمایشی در همان فایل نقش‌ها، بدون تغییر دسترسی‌ها."""
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return False, "ایمیل معتبر نیست"
    if not isinstance(name, str) or not name.strip():
        return False, "نام را وارد کنید"
    name = name.strip()
    if len(name) > _MAX_ADMIN_NAME_LENGTH:
        return False, "نام باید حداکثر ۱۲۰ نویسه باشد"
    if (any(not (ch.isprintable() or ch in "\u200c\u200d") for ch in name)
            or not any(ch.isprintable() and not ch.isspace() for ch in name)):
        return False, "نام باید در یک خط و بدون نویسهٔ کنترلی باشد"
    data = _read_roles()
    data.setdefault("names", {})[email] = name
    try:
        _write_roles(data)
    except OSError:
        return False, "نام حساب کاربری ذخیره نشد؛ دسترسی به فایل تنظیمات را بررسی کنید"
    return True, "نام حساب کاربری ذخیره شد"


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                               _PBKDF2_ITERATIONS).hex()


def set_admin_login(email: str, username: str, password: str) -> tuple[bool, str]:
    """تعریف یوزرنیم و پسورد ورود ادمین فرعی (توسط ادمین اصلی)."""
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return False, "ایمیل معتبر نیست"
    if email == DEFAULT_OWNER.lower():
        return False, "ورود ادمین اصلی با کد ایمیل انجام می‌شود"
    username = (username or "").strip().lower()
    if not _USERNAME_RE.match(username):
        return False, "یوزرنیم باید ۳ تا ۳۲ نویسهٔ انگلیسی، رقم، نقطه، خط تیره یا زیرخط باشد"
    if not isinstance(password, str) or len(password) < _MIN_PASSWORD_LENGTH:
        return False, f"پسورد باید حداقل {_MIN_PASSWORD_LENGTH} نویسه باشد"
    data = _read_roles()
    creds = data.setdefault("credentials", {})
    for other_email, cred in creds.items():
        if other_email != email and cred.get("username") == username:
            return False, "این یوزرنیم قبلاً استفاده شده است"
    salt = secrets.token_bytes(16)
    creds[email] = {"username": username, "salt": salt.hex(),
                    "hash": _hash_password(password, salt),
                    "iterations": _PBKDF2_ITERATIONS}
    try:
        _write_roles(data)
    except OSError:
        return False, "یوزرنیم و پسورد ذخیره نشد؛ دسترسی به فایل تنظیمات را بررسی کنید"
    applog.info("ورود ادمین فرعی تعریف شد — %s", email)
    return True, "یوزرنیم و پسورد ذخیره شد"


def verify_admin_login(username: str, password: str) -> str:
    """ایمیل ادمین فرعی اگر یوزرنیم و پسورد درست باشند؛ وگرنه رشتهٔ خالی."""
    username = (username or "").strip().lower()
    if not username or not isinstance(password, str) or not password:
        return ""
    creds = _read_roles().get("credentials", {})
    if not isinstance(creds, dict):
        creds = {}
    match_email, match = "", None
    for email, cred in creds.items():
        if isinstance(cred, dict) and cred.get("username") == username:
            match_email, match = email, cred
            break
    # هزینهٔ یکسان برای یوزرنیم درست و نادرست (جلوگیری از حدس از روی زمان پاسخ)
    salt = bytes.fromhex(match["salt"]) if match else b"\0" * 16
    digest = _hash_password(password, salt)
    if match is None:
        return ""
    if not hmac.compare_digest(digest, str(match.get("hash", ""))):
        return ""
    if get_role(match_email) != "viewer":
        return ""
    return match_email


def get_role(email: Optional[str]) -> str:
    """دریافت نقش ایمیل.
    
    Returns: "owner" | "viewer" | "" (اگر ایمیل نیست یا نقشی ندارد)
    """
    if not email:
        return ""
    email = email.strip().lower()
    data = _read_roles()
    
    # بررسی نقش صریح
    roles = data.get("roles", {})
    role = roles.get(email, "")
    
    # اگر نقش ندارد، ولی در فهرست ادمین‌های کلادفلر است، پیش‌فرض viewer
    if not role:
        # fallback: اگر ایمیل پیش‌فرض owner است
        if email == DEFAULT_OWNER.lower():
            return "owner"
        # ایمیل‌های جدید که نقش ندارند، viewer محسوب می‌شوند
        # (پس از لاگین موفق، نقش پیش‌فرض viewer است)
        return ""
    
    return role


def set_role(email: str, role: str) -> tuple[bool, str]:
    """تنظیم نقش ادمین.
    
    Args:
        email: ایمیل ادمین
        role: "owner" یا "viewer"
        
    Returns:
        (موفق, پیام)
    """
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return False, "ایمیل معتبر نیست"
    
    role = role.strip().lower()
    if role not in ("owner", "viewer"):
        return False, "نقش باید owner یا viewer باشد"
    
    # ادمین اصلی ثابت است — فقط viewer می‌توان اضافه کرد
    if email == DEFAULT_OWNER.lower():
        return False, "ادمین اصلی ثابت و غیرقابل تغییر است"
    
    data = _read_roles()
    if "roles" not in data:
        data["roles"] = {}
    
    # همه ادمین‌های جدید viewer هستند
    if role != "viewer":
        role = "viewer"
    
    data["roles"][email] = role
    _write_roles(data)
    applog.info("نقش ادمین تنظیم شد — %s → %s", email, role)
    return True, "ادمین فرعی اضافه شد"


def list_admins() -> list[dict]:
    """فهرست همه ادمین‌ها با نقش‌شان.
    
    Returns:
        [{email, role, label}, ...]
    """
    data = _read_roles()
    roles = data.get("roles", {})
    
    result = []
    
    # ادمین پیش‌فرض
    if DEFAULT_OWNER.lower() not in roles:
        result.append({
            "email": DEFAULT_OWNER,
            "role": "owner",
            "label": "ادمین اصلی",
        })
    
    # بقیه ادمین‌ها
    for email, role in roles.items():
        label = "ادمین اصلی" if role == "owner" else "ادمین فرعی"
        result.append({
            "email": email,
            "role": role,
            "label": label,
        })
    
    # مرتب‌سازی: owner اول
    result.sort(key=lambda x: (0 if x["role"] == "owner" else 1, x["email"]))
    
    return result


def remove_admin(email: str) -> tuple[bool, str]:
    """حذف ادمین.
    
    ادمین اصلی قابل حذف نیست.
    """
    email = (email or "").strip().lower()
    if not email:
        return False, "ایمیل نامعتبر"
    
    if email == DEFAULT_OWNER.lower():
        return False, "ادمین اصلی قابل حذف نیست"
    
    data = _read_roles()
    roles = data.get("roles", {})
    
    if email not in roles:
        return False, "این ایمیل ادمین نیست"
    
    del roles[email]
    data["roles"] = roles
    names = data.get("names", {})
    if isinstance(names, dict):
        names.pop(email, None)
    creds = data.get("credentials", {})
    if isinstance(creds, dict):
        creds.pop(email, None)
    _write_roles(data)
    applog.info("ادمین حذف شد — %s", email)
    return True, "ادمین حذف شد"


def ensure_has_role(email: str) -> str:
    """اطمینان از اینکه ایمیل نقش دارد (حتی viewer).
    
    اگر نقش ندارد و ایمیل owner پیش‌فرض است → owner
    اگر نقش ندارد → viewer (ذخیره نمی‌شود، فقط inline تعیین می‌شود)
    
    Returns: نقش نهایی
    """
    role = get_role(email)
    if role:
        return role
    
    # اگر owner پیش‌فرض است
    if email and email.strip().lower() == DEFAULT_OWNER.lower():
        return "owner"
    
    # بقیه ایمیل‌ها viewer محسوب می‌شوند
    if email:
        return "viewer"
    
    return ""


# ═══════════ قلاب دسترسی ═══════════

def can_backup(role: str) -> bool:
    """آیا می‌تواند پشتیبان‌گیری کند؟"""
    return role == "owner"


def can_view_logs(role: str) -> bool:
    """آیا می‌تواند لاگ برنامه را ببیند؟"""
    return role == "owner"


def can_manage_remote(role: str) -> bool:
    """آیا می‌تواند دسترسی از اینترنت را مدیریت کند؟"""
    return role == "owner"


def can_manage_gateways(role: str) -> bool:
    """آیا می‌تواند گیتوی‌ها را مدیریت کند؟"""
    return role == "owner"


def can_edit_map(role: str) -> bool:
    """آیا می‌تواند گیتوی را روی نقشه بچیند؟"""
    return role == "owner"


def can_manage_employee_scanning(role: str) -> bool:
    """ویرایش شیفت و مکث اسکن برای ادمین اصلی و ادمین‌های فرعی."""
    return role in ("owner", "viewer")


def can_manage_employee_schedules(role: str) -> bool:
    """تنظیم ساعات شیفت کارکنان برای همهٔ ادمین‌های مجاز."""
    return role in ("owner", "viewer")


def can_delete_employees(role: str) -> bool:
    """Both main and secondary administrators may remove employees."""
    return role in ("owner", "viewer")


def can_manage_admins(role: str) -> bool:
    """آیا می‌تواند ادمین‌های دیگر را مدیریت کند؟"""
    return role == "owner"


def can_view_settings(role: str) -> bool:
    """صفحهٔ تنظیمات فقط برای ادمین اصلی قابل مشاهده است."""
    return role == "owner"


# ═══════════ شناسهٔ بله ادمین‌ها (برای هشدار) ═══════════

_PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")
_BALE_ID_RE = re.compile(r"^[0-9]{3,15}$")


def set_admin_bale(email: str, phone: str, bale_id: str) -> tuple[bool, str]:
    """شماره تماس و شناسهٔ عددی بله یک ادمین فرعی را ذخیره می‌کند.

    شناسهٔ عددی باید ربات را یک بار با /start باز کرده باشد؛ وگرنه بله پیام نمی‌دهد.
    """
    email = (email or "").strip().lower()
    phone = (phone or "").strip().replace(" ", "")
    bale_id = (bale_id or "").strip()
    if not email or "@" not in email:
        return False, "ایمیل معتبر نیست"
    if not _PHONE_RE.match(phone):
        return False, "شماره تماس معتبر نیست"
    if not _BALE_ID_RE.match(bale_id):
        return False, "آیدی عددی بله معتبر نیست"
    data = _read_roles()
    data.setdefault("bale", {})[email] = {"phone": phone, "id": int(bale_id)}
    try:
        _write_roles(data)
    except OSError:
        return False, "اطلاعات بله ذخیره نشد؛ دسترسی به فایل تنظیمات را بررسی کنید"
    return True, "اطلاعات بله ذخیره شد"


def get_admin_bale(email: str) -> dict:
    """{phone, id} یا خالی."""
    entry = _read_roles().get("bale", {}).get((email or "").strip().lower())
    return dict(entry) if isinstance(entry, dict) else {}


def bale_targets() -> list[dict]:
    """ادمین‌های فعلی که شناسهٔ عددی بله دارند: [{email, id}].

    ادمینی که حذف شده باشد دیگر پیام نمی‌گیرد، حتی اگر شناسه‌اش در فایل مانده باشد.
    """
    data = _read_roles()
    current = {e.lower() for e in data.get("roles", {})} | {DEFAULT_OWNER.lower()}
    out = []
    for email, entry in data.get("bale", {}).items():
        if email not in current:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("id"), int) and entry["id"] > 0:
            out.append({"email": email, "id": entry["id"]})
    return sorted(out, key=lambda t: t["email"])
