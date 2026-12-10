# -*- coding: utf-8 -*-
"""مانیتور USB گیت‌وی ESP32 — فقط خواندن، بدون ریست برد.

برنامه هر چند ثانیه پورت‌های سریال را می‌بیند. اگر برد ESP32 (با VID
شناخته‌شده) وصل باشد، پورت را فقط برای خواندن باز می‌کند (DTR/RTS خاموش،
تا برد ریست نشود) و خطوط وضعیت فرمور را می‌خواند:

    [gw] boot — fw ...        راه‌اندازی و نسخهٔ فرمور
    [eth] DHCP IP: ...        آی‌پی شبکه
    [eth] cable link up/…     وضعیت کابل شبکه
    [gw] broker: host:port    بروکر MQTT
    [dht] temp=.. hum=..      دما و رطوبت
    [manual] …                رخدادهای اندازه‌گیری دستی

هر خط خام در فایل `esp32-usb.log` (کنار سایر لاگ‌ها) ذخیره می‌شود و با
خروجی zip برای پشتیبانی می‌رود. فقط تغییرهای مهم در لاگ اصلی ثبت می‌شوند.

قفل پورت: فلش و خواندن مشخصات برد (esptool) پورت را می‌خواهند. با
`exclusive()` مانیتور پورت را آزاد می‌کند و تا پایان کار دوباره باز نمی‌کند.

غیرفعال‌سازی: ROZTASH_USB_MONITOR=0
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime

import applog

BAUD = 115200
SCAN_S = 3.0           # فاصلهٔ بررسی پورت‌ها
READ_TIMEOUT_S = 0.5
MAX_LINE = 2048        # سقف طول یک خط؛ بیشتر از آن دور ریخته می‌شود
EXCLUSIVE_WAIT_S = 10.0   # تا این مدت منتظر آزاد شدن پورت از مانیتور می‌مانیم
EXCL_WAIT_S = 60.0       # فلش طولانی است؛ تا یک دقیقه صبر کن تا کار قبلی تمام شود
EXCLUSIVE_SETTLE_S = 0.3  # ویندوز بعد از بستن پورت کمی وقت می‌خواهد
POLL_S = 0.1
LOG_NAME = "esp32-usb.log"
RAW_MAX_BYTES = 512 * 1024
RAW_BACKUPS = 2
DHT_FAIL_NOTE_S = 300  # خطای پیاپی سنسور را هر ۵ دقیقه یک‌بار ثبت کن

# VIDهای رایج برد ESP32: Espressif (USB داخلی S3)، CP210x، CH340، FTDI
ESP_VIDS = {0x303A: "Espressif", 0x10C4: "CP210x", 0x1A86: "CH340", 0x0403: "FTDI"}

_RULES = [
    (re.compile(r"\[gw\] boot — fw (\S+)"), "boot"),
    (re.compile(r"\[gw\] ready"), "ready"),
    (re.compile(r"\[gw\] valid configuration required"), "no_config"),
    (re.compile(r"\[gw\] broker: (\S+?):(\d+) \(([^)]*)\)"), "broker"),
    (re.compile(r"\[eth\] cable link up"), "eth_up"),
    (re.compile(r"\[eth\] cable disconnected"), "eth_down"),
    (re.compile(r"\[eth\] DHCP IP: (\S+)"), "ip"),
    (re.compile(r"\[eth\] DHCP address lost"), "ip_lost"),
    (re.compile(r"\[dht\] temp=(-?[\d.]+) hum=(-?[\d.]+)"), "dht"),
    (re.compile(r"\[dht\] read failed"), "dht_fail"),
    (re.compile(r"\[manual\] (.+)"), "manual"),
]

_LOCK = threading.RLock()
_STATUS = {
    "state": "stopped", "port": "", "vendor": "", "fw_version": "",
    "ready": False, "eth_link": "", "ip": "", "broker": "",
    "temp": None, "hum": None, "dht_at": "", "last_line_at": "",
    "boot_at": "", "error": "",
}
_thread = None
_stop = threading.Event()
_port_open = False    # مانیتور همین نسخه الان پورت را باز دارد؟
_raw_logger = None
_last_note = {}       # کلید → زمان آخرین یادداشت (برای جلوگیری از شلوغی)


# ─────────────────────── تجزیهٔ خط ───────────────────────


def feed_lines(data: bytes, buffer: bytes = b"") -> tuple[list[str], bytes]:
    """بایت‌های خواندهٔ پورت را به خط کامل تبدیل می‌کند؛ باقیماندهٔ ناقص را برمی‌گرداند."""
    buf = buffer + data
    parts = buf.split(b"\n")
    rest = parts.pop()
    if len(rest) > MAX_LINE:
        rest = b""
    lines = []
    for raw in parts:
        text = raw.decode("utf-8", errors="replace").strip("\r \t")
        if text:
            lines.append(text[:MAX_LINE])
    return lines, rest


def parse_line(line: str) -> tuple[str, dict]:
    """نوع خط و داده‌های آن؛ خط ناشناخته ("", {}) است."""
    for pattern, kind in _RULES:
        m = pattern.search(line)
        if not m:
            continue
        if kind == "boot":
            return kind, {"fw": m.group(1)}
        if kind == "broker":
            return kind, {"host": m.group(1), "port": m.group(2), "how": m.group(3)}
        if kind == "ip":
            return kind, {"ip": m.group(1)}
        if kind == "dht":
            return kind, {"temp": float(m.group(1)), "hum": float(m.group(2))}
        if kind == "manual":
            return kind, {"text": m.group(1)}
        return kind, {}
    return "", {}


def pick_port(ports) -> dict | None:
    """پورت برد ESP32؛ USB داخلی Espressif اولویت دارد. ports: [{device, vid, description}]."""
    best = None
    for p in ports:
        vid = p.get("vid")
        if vid not in ESP_VIDS:
            continue
        if vid == 0x303A:
            return p
        best = best or p
    return best


# ─────────────────────── وضعیت و ثبت ───────────────────────


def status() -> dict:
    with _LOCK:
        doc = dict(_STATUS)
    doc["log_file"] = LOG_NAME
    return doc


def _set(**kw) -> None:
    with _LOCK:
        _STATUS.update(kw)


def _raw_path() -> str:
    return os.path.join(applog.log_dir(), LOG_NAME)


def _raw(line: str) -> None:
    """خط خام فرمور را در فایل مخصوص می‌نویسد (با مهر زمان)."""
    global _raw_logger
    try:
        if _raw_logger is None:
            os.makedirs(applog.log_dir(), exist_ok=True)
            logger = logging.getLogger("roztash.esp32_usb")
            logger.setLevel(logging.INFO)
            logger.propagate = False
            handler = logging.handlers.RotatingFileHandler(
                _raw_path(), maxBytes=RAW_MAX_BYTES, backupCount=RAW_BACKUPS,
                encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
            _raw_logger = logger
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _raw_logger.info("%s %s", stamp, applog.redact_text(line))
    except Exception:
        pass


def _note_once(key: str, every_s: float) -> bool:
    now = time.monotonic()
    with _LOCK:
        last = _last_note.get(key)
        if last is not None and now - last < every_s:
            return False
        _last_note[key] = now
    return True


def apply_line(line: str) -> None:
    """یک خط را هم در فایل خام، هم در وضعیت و هم (در صورت مهم بودن) در لاگ اصلی ثبت می‌کند."""
    _raw(line)
    kind, data = parse_line(line)
    _set(last_line_at=datetime.now().strftime("%H:%M:%S"))
    if not kind:
        return
    if kind == "boot":
        _set(fw_version=data["fw"], boot_at=datetime.now().strftime("%H:%M:%S"),
             ready=False)
        applog.info("ESP32 USB: گیت‌وی راه‌اندازی شد — فریمور %s", data["fw"])
    elif kind == "ready":
        _set(ready=True)
        applog.info("ESP32 USB: گیت‌وی آماده است")
    elif kind == "no_config":
        _set(ready=False)
        applog.warn("ESP32 USB: پیکربندی گیت‌وی روی برد نیست؛ باید از برنامه ثبت و فلش شود")
    elif kind == "broker":
        _set(broker=f"{data['host']}:{data['port']}")
        applog.info("ESP32 USB: بروکر MQTT %s:%s (%s)", data["host"], data["port"], data["how"])
    elif kind == "eth_up":
        _set(eth_link="up")
        applog.info("ESP32 USB: کابل شبکه وصل شد")
    elif kind == "eth_down":
        _set(eth_link="down", ip="")
        applog.warn("ESP32 USB: کابل شبکه قطع شد")
    elif kind == "ip":
        with _LOCK:
            changed = _STATUS.get("ip") != data["ip"]
            _STATUS["ip"] = data["ip"]
        if changed:
            applog.info("ESP32 USB: آی‌پی گیت‌وی %s", data["ip"])
    elif kind == "ip_lost":
        _set(ip="")
        applog.warn("ESP32 USB: آی‌پی گیت‌وی گم شد (DHCP)")
    elif kind == "dht":
        _set(temp=data["temp"], hum=data["hum"],
             dht_at=datetime.now().strftime("%H:%M:%S"))
    elif kind == "dht_fail":
        if _note_once("dht_fail", DHT_FAIL_NOTE_S):
            applog.warn("ESP32 USB: خواندن سنسور دما/رطوبت ناموفق بود")
    elif kind == "manual":
        applog.info("ESP32 USB: اندازه‌گیری دستی — %s", data["text"][:160])


# ─────────────────────── قفل پورت برای فلش ───────────────────────
#
# برنامه چند بار اجرا می‌شود (پنجرهٔ دسکتاپ + سرور وب/تونل) و هر نسخه مانیتور
# خودش را دارد؛ پس قفل باید بین فرایندها باشد، نه فقط داخل یک فرایند.
# دو قفل فایل در پوشهٔ لاگ:
#   EXCL — یک کار خارجی (فلش، خواندن مشخصات) در حال انجام است؛ مانیتورها پورت را رها کنند.
#   PORT — پورت را یک مانیتور یا کار خارجی باز دارد.
# قفل با بسته شدن فرایند خودکار آزاد می‌شود، پس فایل «قفل مانده» نداریم.

EXCL_LOCK_NAME = "esp32-usb-exclusive.lock"
PORT_LOCK_NAME = "esp32-usb-port.lock"
OTHER_PROCESS_MSG = "پورت در اختیار نسخهٔ دیگری از برنامه یا کار دیگری است (فلش، مانیتور سریال)"


def _try_lock(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt  # type: ignore
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # type: ignore
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd: int) -> None:
    try:
        if os.name == "nt":
            import msvcrt  # type: ignore
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl  # type: ignore
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def _acquire(name: str, wait_s: float) -> int | None:
    """قفل را می‌گیرد و fd آن را برمی‌گرداند.

    None یعنی فایل قفل ساخته نشد (پوشهٔ لاگ نوشتنی نیست)؛ آن‌وقت هماهنگی ممکن نیست
    و کار بی‌قفل ادامه می‌یابد. اگر کس دیگری نگه داشته باشد و تا wait_s آزاد نشود،
    TimeoutError می‌دهد.
    """
    deadline = time.monotonic() + wait_s
    path = os.path.join(applog.log_dir(), name)
    while True:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            fd = os.open(path, os.O_RDWR | os.O_CREAT)
        except OSError:
            return None
        if _try_lock(fd):
            return fd
        os.close(fd)
        if time.monotonic() >= deadline:
            raise TimeoutError(name)
        time.sleep(POLL_S)


def _release(fd: int | None) -> None:
    if fd is None:
        return
    _unlock(fd)
    try:
        os.close(fd)
    except OSError:
        pass


def _excl_requested() -> bool:
    """یک کار خارجی الان قفل EXCL را دارد؟ اگر نداشت، قفل را همان لحظه آزاد می‌کنیم."""
    try:
        fd = _acquire(EXCL_LOCK_NAME, 0)
    except TimeoutError:
        return True
    _release(fd)
    return False


@contextmanager
def exclusive(reason: str = ""):
    """پورت را برای کار خارجی (فلش، خواندن مشخصات) آزاد و تا پایان کار قفل نگه می‌دارد.

    مانیتور (در هر نسخهٔ برنامه) با دیدن قفل EXCL پورت را می‌بندد و تا آزاد شدن
    دوباره باز نمی‌کند.
    """
    try:
        excl = _acquire(EXCL_LOCK_NAME, EXCL_WAIT_S)
    except TimeoutError:
        applog.warn("ESP32 USB: کار خارجی دیگری هنوز در حال انجام است؛ ادامه می‌دهیم")
        excl = None
    port = None
    try:
        port = _acquire(PORT_LOCK_NAME, EXCLUSIVE_WAIT_S)
    except TimeoutError:
        applog.warn("ESP32 USB: پورت بعد از %s ثانیه آزاد نشد؛ کار ادامه می‌یابد",
                    EXCLUSIVE_WAIT_S)
    _set(state="paused")
    time.sleep(EXCLUSIVE_SETTLE_S)  # ویندوز بعد از بستن پورت کمی وقت می‌خواهد
    if reason:
        applog.info("ESP32 USB: پورت برای «%s» آزاد شد", reason)
    try:
        yield
    finally:
        _release(port)
        _release(excl)
        _set(state="no_port")  # حلقه در اسکن بعدی وضعیت واقعی را می‌گیرد


# ─────────────────────── حلقهٔ مانیتور ───────────────────────


def _ports() -> list[dict]:
    from serial.tools import list_ports  # type: ignore
    out = []
    for p in list_ports.comports():
        out.append({"device": str(p.device), "vid": p.vid,
                    "description": str(p.description or "")})
    return out


def _read_session(serial_mod, dev: str, vendor: str) -> None:
    global _port_open
    if _excl_requested():
        return
    try:
        port_fd = _acquire(PORT_LOCK_NAME, 0)
    except TimeoutError:
        _set(state="busy", port=dev, vendor=vendor, error=OTHER_PROCESS_MSG)
        if _note_once("other:" + dev, 60):
            applog.warn("ESP32 USB: %s — %s", dev, OTHER_PROCESS_MSG)
        return
    ser = None
    try:
        try:
            ser = serial_mod.Serial()
            ser.port = dev
            ser.baudrate = BAUD
            ser.timeout = READ_TIMEOUT_S
            ser.dtr = False   # بدون این، باز شدن پورت ممکن است برد را ریست کند
            ser.rts = False
            ser.open()
        except Exception as exc:
            msg = str(exc)
            low = msg.lower()
            busy = "busy" in low or "denied" in low or "access" in low
            _set(state="busy" if busy else "error", port=dev, vendor=vendor,
                 error=("پورت مشغول است (برنامهٔ دیگری آن را باز کرده)" if busy
                        else "پورت باز نشد: " + msg[:160]))
            if _note_once("open:" + dev + str(busy), 60):
                applog.warn("ESP32 USB: %s — %s", dev, _STATUS["error"])
            return

        _port_open = True
        _set(state="reading", port=dev, vendor=vendor, error="")
        applog.info("ESP32 USB: پورت %s (%s) باز شد؛ فقط خواندن", dev, vendor)
        buf = b""
        try:
            while not _stop.is_set():
                if _excl_requested():  # کار خارجی پورت را خواسته: همین‌جا رها کن
                    break
                chunk = ser.read(256)
                if chunk:
                    lines, buf = feed_lines(chunk, buf)
                    for line in lines:
                        apply_line(line)
        except Exception as exc:
            _set(error="اتصال USB قطع شد: " + str(exc)[:160])
            applog.warn("ESP32 USB: ارتباط با %s قطع شد — %s", dev, str(exc)[:160])
        _set(state="no_port", ready=False, eth_link="", ip="")
    finally:
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
        _port_open = False
        _release(port_fd)


def _run() -> None:
    try:
        import serial as serial_mod  # type: ignore
    except ImportError:
        _set(state="no_pyserial",
             error="کتابخانهٔ pyserial نصب نیست؛ مانیتور USB کار نمی‌کند")
        applog.warn("ESP32 USB: pyserial نصب نیست؛ مانیتور USB غیرفعال شد")
        return
    last_dev = None
    while not _stop.is_set():
        if _excl_requested():  # فلش یا خواندن مشخصات در همین یا نسخهٔ دیگر در حال کار است
            time.sleep(0.3)
            continue
        try:
            port = pick_port(_ports())
        except Exception as exc:
            _set(state="error", error="فهرست پورت‌ها خوانده نشد: " + str(exc)[:120])
            time.sleep(SCAN_S)
            continue
        if port is None:
            if last_dev is not None:
                applog.warn("ESP32 USB: برد از %s جدا شد", last_dev)
                last_dev = None
            _set(state="no_port", port="", vendor="", ready=False, eth_link="",
                 ip="", error="")
            time.sleep(SCAN_S)
            continue
        if last_dev != port["device"]:
            applog.info("ESP32 USB: برد ESP32 روی %s پیدا شد", port["device"])
            last_dev = port["device"]
        _read_session(serial_mod, port["device"], ESP_VIDS.get(port["vid"], ""))
        time.sleep(SCAN_S)


def start() -> bool:
    """مانیتور را در پس‌زمینه شروع می‌کند؛ دوباره صدا زدنش بی‌اثر است."""
    global _thread
    if os.environ.get("ROZTASH_USB_MONITOR", "1") == "0":
        _set(state="disabled")
        return False
    with _LOCK:
        if _thread is not None and _thread.is_alive():
            return True
        _stop.clear()
        _thread = threading.Thread(target=_run, name="esp32-usb-monitor", daemon=True)
    _thread.start()
    return True


def stop() -> None:
    _stop.set()
