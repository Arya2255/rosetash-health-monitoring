# -*- coding: utf-8 -*-
"""لاگ فایل‌محور برنامه — برای عیب‌یابی روی سیستم HSE.

هر اجرای برنامه یک فایل سشن می‌سازد، در پوشهٔ `logs` کنار برنامه:

    logs/app-YYYYMMDD-HHMMSS.log

قواعد فایل:
  - مهر زمانی کامل (دقیقه تا ثانیه) + سطح (info/warn/error) در هر سطر
  - چرخش حجمی: هر فایل بیش از MAX_BYTES که شد، به نسخهٔ پشتیبان می‌چرخد
  - نگهداری: فقط MAX_SESSIONS سشن آخر می‌ماند؛ قدیمی‌ترها پاک می‌شوند
  - خروجی زیپ پشتیبانی: چند سشن اخیر + فایل توضیح session-info.txt

حریم خصوصی: هیچ مقدار خام سلامت (ضربان، اکسیژن و…) در لاگ نوشته
نمی‌شود. شناسهٔ مچ‌بند در صورت نیاز با mask_mac کوتاه می‌شود و فقط
بازهٔ اول و آخر مک باقی می‌ماند.

قواعد مثل live.py: فقط کتابخانهٔ استاندارد، هرگز استثنا بیرون نمی‌دهد —
لاگ نباید خودش برنامه را زمین بزند. متغیرهای محیطی (هر دو املای
ROZTASH_* و ROSETASH_* پذیرفته می‌شود):
    ROZTASH_LOG_DIR   مسیر پوشهٔ لاگ (پیش‌فرض: logs کنار برنامه)
    ROZTASH_LOG=0     خاموش کردن کامل لاگ فایلی
"""
from __future__ import annotations

import glob
import inspect
import json
import logging
import logging.handlers
import os
import platform
import re
import socket
import sys
import threading
import zipfile
from datetime import datetime

APP_NAME = "rosetash-health-monitoring"
VERSION_FALLBACK = "0.8.3"

LOG_PREFIX = "app-"
MAX_BYTES = 256 * 1024      # سقف حجم هر فایل سشن
BACKUPS = 2                 # نسخه‌های پشتیبان چرخش داخل هر سشن
MAX_SESSIONS = 12           # تنها این تعداد سشن اخیر نگه داشته می‌شود
EXPORT_SESSIONS = 5         # zip پشتیبانی از چند سشن اخیر

_LOGGER_NAME = "roztash"
_LOCK = threading.RLock()
_SESSION = {
    "path": None, "logger": None, "disabled": False, "hooks": False,
    "started_monotonic": None, "view": "",
}
_UI_EVENT_TIMES = {}
_UI_EVENT_COUNT = 0
_UI_EVENT_LOCK = threading.Lock()

_HEADER_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \| (\w+)\s* \| (\S+) \| (.*)$")
_RANK = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
_REDACTIONS = (
    (re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+"),
     r"\1 [REDACTED]"),
    (re.compile(
        r"(?i)\b(token|secret|password|passwd|api[_-]?key|authorization|"
        r"cookie|credential)\b(\s*[:=]\s*)([\"']?)[^\s,;\"']+"),
     r"\1\2[REDACTED]"),
    (re.compile(
        r"(?i)([?&](?:access_token|refresh_token|token|secret|password|"
        r"api_key|key|code)=)[^&\s]+"),
     r"\1[REDACTED]"),
    (re.compile(r"(?i)(https?://)[^/@\s:]+:[^/@\s]+@"),
     r"\1[REDACTED]@"),
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
     "[EMAIL]"),
    # توکن بات بله: شکل «شناسه:رشته» — هرگز در لاگ یا خروجی نرود
    (re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{20,}\b"), "[BOT-TOKEN]"),
)


def redact_text(value) -> str:
    """Redact common credentials and direct identifiers from log text."""
    text = str(value)
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


class _RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact_text(super().format(record))


def _env(*names, default: str = "") -> str:
    """نخستین متغیر محیطی موجود — مثل live.py هر دو املا پذیرفته است."""
    for n in names:
        v = os.environ.get(n)
        if v is not None:
            return v
    return default


def log_dir() -> str:
    """پوشهٔ لاگ — کنار برنامه؛ با ROZTASH_LOG_DIR قابل تغییر."""
    custom = _env("ROZTASH_LOG_DIR", "ROSETASH_LOG_DIR")
    if custom:
        return os.path.abspath(os.path.expanduser(custom))
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "logs")


def app_version() -> str:
    """نسخهٔ برنامه از بستهٔ نصب‌شده — با عقب‌نشینی امن."""
    try:
        from importlib.metadata import version
        return str(version(APP_NAME))
    except Exception:
        return VERSION_FALLBACK


def _disabled() -> bool:
    return _env("ROZTASH_LOG", "ROSETASH_LOG", default="1") == "0"


def _norm_level(level) -> str:
    """یکسان‌سازی نام سطح — WARN یعنی WARNING."""
    name = str(level or "").upper()
    return "WARNING" if name == "WARN" else name


PRIVACY_RULES = [
    "۱. رمز، توکن، کلید API و توکن ربات بله هرگز در لاگ نوشته نمی‌شود.",
    "۲. مقدار فرم‌ها، ضربان، SpO2 و هر داده‌ی سلامت فرد در لاگ نیست؛ فقط نتیجه‌ی کار ثبت می‌شود.",
    "۳. نشانی ایمیل با [EMAIL] پوشانده می‌شود.",
    "۴. شناسهٔ مچ‌بند (مک) کامل در لاگ ثبت می‌شود؛ این شناسهٔ دستگاه است، نه داده‌ی سلامت.",
    "۵. نام کارکن و برچسب مچ‌بند هم در لاگ ثبت می‌شود.",
]


def mac_text(mac) -> str:
    """شناسهٔ مچ‌بند برای لاگ — کامل و با حروف بزرگ (مثال: 88:57:21:B8:AC:29)."""
    return str(mac or "").strip().upper()


def _is_backup(path: str) -> bool:
    return bool(re.search(r"\.\d+$", path))


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def session_files(directory=None):
    """فایل‌های سشن (و چرخش‌هایشان) — تازه‌ترین اول."""
    d = os.path.abspath(directory) if directory else log_dir()
    try:
        files = glob.glob(os.path.join(d, LOG_PREFIX + "*.log*"))
    except OSError:
        return []
    files = [p for p in files if os.path.isfile(p)]
    files.sort(key=_mtime, reverse=True)
    return files


def _purge_old(directory: str, keep: int = MAX_SESSIONS) -> None:
    """سشن‌های قدیمی‌تر از سقف نگهداری را بی‌سروصدا پاک می‌کند."""
    mains = [p for p in session_files(directory) if not _is_backup(p)]
    for old in mains[max(1, keep):]:
        for p in [old] + glob.glob(old + ".*"):
            try:
                os.remove(p)
            except OSError:
                pass


def _make_logger(path: str) -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=MAX_BYTES, backupCount=BACKUPS,
        encoding="utf-8", delay=True)
    handler.setFormatter(_RedactingFormatter(
        "%(asctime)s | %(levelname)-7s | %(module)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(handler)
    return logger


def setup(directory=None, force: bool = False):
    """شروع سشن لاگ — یک فایل برای هر اجرای برنامه.

    برمی‌گرداند مسیر فایل سشن یا None (اگر لاگ خاموش/ناموفق باشد).
    """
    with _LOCK:
        if _SESSION["path"] and not force:
            return _SESSION["path"]
        if _disabled():
            _SESSION.update({"path": None, "logger": None, "disabled": True})
            return None
        try:
            d = os.path.abspath(directory) if directory else log_dir()
            os.makedirs(d, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = os.path.join(d, LOG_PREFIX + ts + ".log")
            if os.path.exists(path):
                # دو اجرا در همان ثانیه — با شناسهٔ پردازه جدا شود
                path = os.path.join(d, LOG_PREFIX + ts + "-" + str(os.getpid()) + ".log")
            logger = _make_logger(path)
            for rule in PRIVACY_RULES:
                logger.info("قواعد حریم خصوصی لاگ — %s", rule)
            _SESSION.update({
                "path": path, "logger": logger, "disabled": False,
                "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "started_monotonic": __import__("time").monotonic(),
            })
            _purge_old(d, keep=MAX_SESSIONS - 1)  # جای سشن جدید هم حساب می‌شود
            return path
        except Exception:
            # لاگ هرگز نباید خودش برنامه را زمین بزند
            _SESSION.update({"path": None, "logger": None, "disabled": True})
            return None


def session_path():
    """مسیر فایل سشن جاری — None یعنی لاگ فایلی فعال نیست."""
    return _SESSION.get("path")


def set_context(view: str = "") -> None:
    """Keep the current screen name available to support diagnostics."""
    try:
        _SESSION["view"] = re.sub(r"[^A-Za-z0-9_-]", "", str(view or ""))[:40]
    except Exception:
        pass


def _ensure() -> None:
    if _SESSION.get("path") or _SESSION.get("disabled"):
        return
    setup()


def _log(level: int, msg, args=()):
    try:
        _ensure()
        logger = _SESSION.get("logger")
        if logger is not None:
            logger.log(level, msg, *args, stacklevel=3)
    except Exception:
        # لاگ نباید مسیر اصلی برنامه را بشکند
        pass


def info(msg, *args):
    """ثبت رخداد عادی."""
    _log(logging.INFO, msg, args)


def warn(msg, *args):
    """ثبت هشدار — چیزی که ارزش بررسی دارد."""
    _log(logging.WARNING, msg, args)


def warning(msg, *args):
    """Alias for the standard logging API."""
    warn(msg, *args)


def error(msg, *args):
    """ثبت خطا با جزئیات."""
    _log(logging.ERROR, msg, args)


def exception(msg, *args):
    """ثبت خطا همراه با رد کامل (traceback) — برای exception زنده."""
    try:
        _ensure()
        logger = _SESSION.get("logger")
        if logger is not None:
            logger.error(msg, *args, exc_info=True, stacklevel=2)
    except Exception:
        pass


_EVENT_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
_EVENT_FORBIDDEN = ("password", "pass", "token", "secret", "value", "phone",
                    "email", "name", "otp", "code", "pin", "key", "hr", "spo2")


def _event_value(key: str, value) -> str:
    """مقدار کوتاه و بی‌فاصلهٔ یک فیلد رویداد؛ نشانی مچ‌بند ماسک می‌شود."""
    if key.endswith("mac"):
        text = mac_text(value)
    else:
        text = redact_text(value)
    text = re.sub(r"\s+", "_", str(text).strip())
    return text[:60] or "-"


def event(section: str, action: str, ok=None, **fields) -> None:
    """یک خط ساخت‌یافته برای نتیجهٔ یک کار؛ مثلا: event("گیت‌وی", "ذخیره", ok=True, gw="gw-1").

    بخش و کار کوتاه‌اند؛ فیلدها فقط کلیدهای ساده‌اند و کلیدهای حساس
    (رمز، توکن، مقدار سلامت، نام، ایمیل…) هرگز نوشته نمی‌شوند.
    """
    try:
        result = "-" if ok is None else ("ok" if ok else "fail")
        parts = []
        for key in sorted(fields):
            k = str(key).lower()
            if not _EVENT_KEY_RE.match(k) or any(bad in k for bad in _EVENT_FORBIDDEN):
                continue
            parts.append(f"{k}={_event_value(k, fields[key])}")
        head = f"رویداد {_event_value('section', section)} / {_event_value('action', action)} — {result}"
        line = head + ("  " + " ".join(parts) if parts else "")
        if ok is False:
            warn("%s", line)
        else:
            info("%s", line)
    except Exception:
        pass


def ui_interaction(view, event_name: str, control_name: str,
                   action: str = "", target_id=None) -> None:
    """Record UI action metadata only; never include submitted values."""
    global _UI_EVENT_COUNT
    try:
        clean_view = re.sub(r"[^A-Za-z0-9_-]", "", str(view or "unknown"))[:40]
        clean_event = re.sub(r"[^A-Za-z0-9_]", "", str(event_name or ""))[:24]
        clean_control = re.sub(r"[^A-Za-z0-9_]", "", str(control_name or ""))[:40]
        clean_action = ""
        if str(action or "").startswith("diag:"):
            clean_action = re.sub(r"[^A-Za-z0-9_.:-]", "", str(action)[5:])[:48]
        elif action:
            clean_action = re.sub(r"[^A-Za-z0-9_.:-]", "", str(action))[:48]
        if not clean_event or not clean_control:
            return
        with _UI_EVENT_LOCK:
            if clean_event == "on_change":
                key = (target_id, clean_view, clean_control)
                now = __import__("time").monotonic()
                if now - _UI_EVENT_TIMES.get(key, 0.0) < 2.0:
                    return
                _UI_EVENT_TIMES[key] = now
                if len(_UI_EVENT_TIMES) > 512:
                    _UI_EVENT_TIMES.clear()
            _UI_EVENT_COUNT += 1
        info("ui-interaction view=%s event=%s control=%s action=%s value=omitted",
             clean_view, clean_event, clean_control, clean_action or "unspecified")
    except Exception:
        pass


def ui_event_count() -> int:
    with _UI_EVENT_LOCK:
        return _UI_EVENT_COUNT


def instrument_ui(root, view: str) -> int:
    """Wrap user-facing callbacks across a Flet control tree once per control."""
    callback_names = ("on_click", "on_submit", "on_change", "on_long_press")
    pending = [root]
    visited = set()
    wrapped_count = 0
    while pending:
        control = pending.pop()
        if control is None or id(control) in visited:
            continue
        visited.add(id(control))
        children = getattr(control, "controls", None)
        if isinstance(children, (list, tuple)):
            pending.extend(children)
        child = getattr(control, "content", None)
        if child is not None and not isinstance(child, (str, bytes)):
            pending.append(child)

        for event_name in callback_names:
            try:
                callback = getattr(control, event_name, None)
            except Exception:
                continue
            if not callable(callback) or getattr(callback, "_roztash_traced", False):
                continue
            control_name = type(control).__name__
            try:
                action = getattr(control, "data", "")
                if not str(action or "").startswith("diag:"):
                    icon = getattr(control, "icon", None)
                    action = ("icon:" + str(icon).rsplit(".", 1)[-1]
                              if icon else "")
            except Exception:
                action = ""
            target_id = id(control)

            def _wrap(handler, event, kind, semantic, target):
                if inspect.iscoroutinefunction(handler):
                    async def _async_handler(e):
                        ui_interaction(view, event, kind, semantic, target)
                        try:
                            return await handler(e)
                        except Exception:
                            exception("UI callback failed — view=%s event=%s control=%s",
                                      view, event, kind)
                            raise
                    wrapped = _async_handler
                else:
                    def _handler(e):
                        ui_interaction(view, event, kind, semantic, target)
                        try:
                            result = handler(e)
                        except Exception:
                            exception("UI callback failed — view=%s event=%s control=%s",
                                      view, event, kind)
                            raise
                        if inspect.isawaitable(result):
                            async def _await_result():
                                try:
                                    return await result
                                except Exception:
                                    exception(
                                        "UI callback failed — view=%s event=%s control=%s",
                                        view, event, kind)
                                    raise
                            return _await_result()
                        return result
                    wrapped = _handler
                wrapped._roztash_traced = True
                return wrapped

            try:
                setattr(control, event_name,
                _wrap(callback, event_name, control_name, action, target_id))
                wrapped_count += 1
            except Exception:
                continue
    return wrapped_count


def diagnostics_snapshot(view: str = "") -> dict:
    """Collect a non-secret local health summary for the support archive."""
    from diagnostics import collect_diagnostics
    return collect_diagnostics(view=view)


def install_hooks() -> None:
    """قلاب سراسری خطاهای نادیده‌گرفته‌شده — هیچ خطایی بی‌صدا نماند.

    خطاهای uncaught رشتهٔ اصلی و رشته‌های فرعی را در لاگ می‌نویسد و
    سپس به قلاب قبلی (نمایش پیش‌فرض پایتون) هم می‌سپارد.
    """
    with _LOCK:
        if _SESSION.get("hooks"):
            return
        _SESSION["hooks"] = True
    prev_exc = sys.excepthook

    def _hook(exc_type, exc, tb):
        try:
            _ensure()
            logger = _SESSION.get("logger")
            if logger is not None:
                logger.error("خطای نادیده‌گرفته‌شده در برنامه — %s: %s",
                             getattr(exc_type, "__name__", exc_type), exc,
                             exc_info=(exc_type, exc, tb))
        except Exception:
            pass
        try:
            prev_exc(exc_type, exc, tb)
        except Exception:
            pass

    sys.excepthook = _hook

    try:
        prev_thread = threading.excepthook

        def _thread_hook(args):
            try:
                _ensure()
                logger = _SESSION.get("logger")
                if logger is not None:
                    logger.error(
                        "خطای نادیده‌گرفته‌شده در رشتهٔ فرعی %s — %s",
                        getattr(args.thread, "name", "?"), args.exc_value,
                        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
            except Exception:
                pass
            try:
                prev_thread(args)
            except Exception:
                pass

        threading.excepthook = _thread_hook
    except Exception:
        pass


def close() -> None:
    """بستن فایل لاگ — بیشتر برای تست‌ها؛ برنامه به آن نیاز ندارد."""
    with _LOCK:
        logger = _SESSION.get("logger")
        if logger is not None:
            for h in list(logger.handlers):
                try:
                    h.close()
                except Exception:
                    pass
                logger.removeHandler(h)
        _SESSION["path"] = None
        _SESSION["logger"] = None


# ─────────────────────── خواندن برای صفحهٔ «لاگ برنامه» ───────────────────────


def tail(limit: int = 300, level=None, search: str = "",
         sessions: int = 3, directory=None):
    """آخرین خطوط لاگ — تازه‌ترین سطر اول.

    level: کمینهٔ سطح — «error» یعنی فقط خطا؛ «warn» هشدار و خطا؛
    None یعنی همه. سطرهای ادامهٔ (traceback) با سطح سطر بالای خود
    حساب می‌شوند تا با فیلتر پدرشان همراه بمانند.
    """
    limit = max(1, int(limit))
    min_rank = _RANK.get(_norm_level(level), 0)
    needle = str(search or "").strip().lower()
    out = []
    files = session_files(directory)[:max(1, int(sessions))]
    for path in files:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.readlines()
        except OSError:
            continue
        batch = []
        cur = {"ts": "", "level": None, "src": ""}
        for raw in lines:
            raw = raw.rstrip("\n")
            m = _HEADER_RE.match(raw)
            if m:
                cur = {"ts": m.group(1), "level": m.group(2).upper(),
                       "src": m.group(3)}
                msg = m.group(4)
            else:
                if not raw.strip():
                    continue
                msg = raw
            if min_rank and _RANK.get(_norm_level(cur["level"]), 0) < min_rank:
                continue
            if needle and needle not in (
                    cur["ts"] + " " + cur["src"] + " " + msg).lower():
                continue
            batch.append({"ts": cur["ts"], "level": cur["level"],
                          "src": cur["src"], "msg": msg,
                          "file": os.path.basename(path)})
        batch.reverse()
        out.extend(batch)
        if len(out) >= limit:
            break
    return out[:limit]


def stats(directory=None) -> dict:
    """خلاصهٔ پوشهٔ لاگ برای نمایش در صفحه — سشن‌ها، حجم و سشن جاری."""
    d = os.path.abspath(directory) if directory else log_dir()
    files = session_files(d)
    mains = [p for p in files if not _is_backup(p)]
    total = 0
    for p in files:
        try:
            total += os.path.getsize(p)
        except OSError:
            pass
    return {
        "dir": d,
        "sessions": len(mains),
        "files": len(files),
        "bytes": total,
        "kb": round(total / 1024.0, 1),
        "current": _SESSION.get("path"),
    }


def _session_info_text(directory: str, files) -> str:
    """فایل توضیح همراه zip پشتیبانی — خوانا حتی بیرون از برنامه."""
    try:
        ver = app_version()
    except Exception:
        ver = VERSION_FALLBACK
    return "\n".join([
        "rosetash-health-monitoring — support log export",
        "نسخهٔ برنامه: " + str(ver),
        "زمان خروجی: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "سیستم‌عامل: " + platform.platform(),
        "پایتون: " + sys.version.split()[0],
        "شناسهٔ سشن: " + os.path.basename(_SESSION.get("path") or "—"),
        "فایل‌های پیوست: " + str(len(files)),
        "",
        "هر فایل app-*.log یک اجرای برنامه است؛ تازه‌ترین سشن بیشترین مهر زمانی را دارد.",
        "سطرهای ادامه‌دار بدون مهر زمانی، بدنهٔ traceback سطر بالای خود هستند.",
    ] + [""] + PRIVACY_RULES) + "\n"


EXTRA_TAIL_BYTES = 1024 * 1024   # از هر لاگ سرویس فقط انتهای آن (حداکثر ۱ مگابایت)
BALE_LOG_LINES = 300


def _tail_bytes(path: str, limit: int = EXTRA_TAIL_BYTES):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - limit))
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None


def _extra_sources(d: str):
    """لاگ‌های سرویس‌ها (پل، وب، واسط)، گزارش ارسال بله و وضعیت قفل ابری."""
    out = []
    for p in sorted(glob.glob(os.path.join(d, "service-*.log*"))):
        if os.path.isfile(p):
            out.append((os.path.basename(p), _tail_bytes(p)))
    for p in sorted(glob.glob(os.path.join(d, "esp32-usb.log*"))):
        if os.path.isfile(p):
            out.append((os.path.basename(p), _tail_bytes(p)))
    try:
        import bale
        lines = (_tail_bytes(bale.LOG_FILE) or "").splitlines()[-BALE_LOG_LINES:]
        out.append(("bale_delivery_log.jsonl", "\n".join(lines) + "\n"))
    except Exception:
        pass
    try:
        import remote_lock
        out.append(("remote_lock_state.json", _tail_bytes(remote_lock.STATE_FILE)))
    except Exception:
        pass
    return [(name, text) for name, text in out if text is not None]


_PROBLEM_RE = re.compile(
    r"\bERROR\b|\bWARNING\b|\bCRITICAL\b|Traceback|exited|did not|failed|ناموفق|خطا", re.I)
SUMMARY_MAX_LINES = 300


def _error_summary(texts) -> str:
    """خلاصهٔ خطاها: نام فایل، شمارهٔ خط و متن، برای خواندن سریع در پشتیبانی."""
    counts = {}
    rows = []
    for name, text in texts:
        for number, line in enumerate(str(text).splitlines(), 1):
            if _PROBLEM_RE.search(line):
                counts[name] = counts.get(name, 0) + 1
                rows.append(f"{name}:{number}: {line.strip()[:400]}")
    head = ["خلاصهٔ خطاها — هر خط: فایل:شماره خط: متن",
            "تعداد خط مشکل‌دار به تفکیک فایل:"]
    head += [f"  {n}: {c}" for n, c in sorted(counts.items())] or ["  (هیچ خطای ثبت‌شده‌ای نیست)"]
    head.append("")
    if len(rows) > SUMMARY_MAX_LINES:
        head.append(f"(فقط {SUMMARY_MAX_LINES} خط آخر از {len(rows)} خط نشان داده می‌شود)")
        rows = rows[-SUMMARY_MAX_LINES:]
    return "\n".join(head + rows) + "\n"


def _usb_status() -> dict:
    try:
        import esp32_usb
        return esp32_usb.status()
    except Exception:
        return {"state": "unavailable"}


def export_zip(directory=None, sessions: int = EXPORT_SESSIONS, dest=None,
               view: str = ""):
    """zip چند سشن اخیر برای ارسال در پشتیبانی.

    برمی‌گرداند (مسیر فایل zip، تعداد فایل‌های لاگ، حجم بایت)؛
    در صورت نبود لاگ یا خطای نوشتن None برمی‌گردد.
    """
    _ensure()
    d = os.path.abspath(directory) if directory else log_dir()
    chosen = []
    mains = [p for p in session_files(d) if not _is_backup(p)]
    for m in mains[:max(1, int(sessions))]:
        chosen.append(m)
        for sib in sorted(glob.glob(m + ".*")):
            if os.path.isfile(sib):
                chosen.append(sib)
    if not chosen:
        return None, 0, 0
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = dest or os.path.join(d, "roztash-logs-" + ts + ".zip")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("session-info.txt", _session_info_text(d, chosen))
            texts = []
            for p in chosen:
                with open(p, "r", encoding="utf-8", errors="replace") as fh:
                    texts.append((os.path.basename(p), redact_text(fh.read())))
            for name, text in _extra_sources(d):
                texts.append((name, redact_text(text or "")))
            for name, text in texts:
                zf.writestr(name, text)
            zf.writestr("errors-summary.txt", _error_summary(texts))
            zf.writestr("esp32-usb-status.json", json.dumps(_usb_status(), ensure_ascii=False, indent=2))
            zf.writestr("privacy-rules.txt", "\n".join(PRIVACY_RULES) + "\n")
            zf.writestr(
                "diagnostics.json",
                json.dumps(diagnostics_snapshot(view=view), ensure_ascii=False, indent=2),
            )
        size = os.path.getsize(dest)
    except OSError:
        return None, 0, 0
    info("خروجی پشتیبانی ساخته شد — %s (%d فایل)",
         os.path.basename(dest), len(chosen))
    return dest, len(chosen), size