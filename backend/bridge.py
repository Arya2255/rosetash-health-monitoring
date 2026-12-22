#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""پل زندهٔ روزتاش — MQTT → SQLite → HTTP JSON API.

مصرف‌کننده‌ها:
  - src/data.py — حالت زندهٔ برنامهٔ فلت با GET /api/snapshot
  - ابزارهای دمو و عیب‌یابی با GET /health و /api/events
  - بخش «کارکنان» برنامه — دفتر کارکنان با GET/POST/DELETE /api/employees
    و ادغام زندهٔ آن‌ها در snapshot["employees"]
  - بخش «مچ‌بندها» برنامه — دفتر مچ‌بندها با GET/POST/DELETE /api/bands و
    فهرست ادغام‌شدهٔ مچ‌بندهای شناخته‌شده در snapshot["bands_known"]
  - بخش «تعاریف پایه» — GET/POST/DELETE /api/catalogs (شرکت، واحد، خط، سمت)
  - بخش «گیت‌وی‌ها» — دفتر گیت‌وی‌ها با GET/POST/DELETE /api/gateways و
    ادغامش با وضعیت زنده در snapshot["map_gateways"] (تعریف و چیدمان روی نقشه)
  - عکس پرسنلی کارکنان — GET /api/photo/<mac>؛ فایل‌ها در state/photos/
  - آماده‌سازی گیتوی — GET /api/netinfo: وای‌فای فعلی سیستم + پیشنهاد آدرس MQTT
    (include_pass=1 رمز وای‌فای را هم می‌دهد؛ فقط روی 127.0.0.1 سرو می‌شود)

قواعد طراحی:
  - فقط کتابخانهٔ استاندارد پایتون
  - اشتراک MQTT با mosquitto_sub به‌عنوان زیرفرایند و حلقهٔ بازاتصال
  - TTL حضور ۶۰ ثانیه — هماهنگ با فریمور گیت‌وی
  - TTL سلامت ۱۵ دقیقه — برای نمایش آخرین اندازه‌گیری
  - TTL حیاتی‌ها ۱ ساعت — باتری و اطلاعات دستگاه دیرتر کهنه می‌شوند
  - گیتوی آنلاین اگر status آن کمتر از ۱۸۰ ثانیه پیش رسیده باشد
  - دفتر کارکنان: نگاشت مک مچ‌بند ↔ کارکن (کلید = مک)؛ snapshot هر کارکن
    ثبت‌شده و هر مچ‌بند ثبت‌نشدهٔ در دید را با دادهٔ زنده ادغام می‌کند
  - فیلدهای پروندهٔ پزشکی و عکس پرسنلی اختیاری‌اند؛ عکس فقط JPG/PNG/WebP
    تا سقف PHOTO_MAX_BYTES و در پوشهٔ کنار پایگاه داده ذخیره می‌شود
  - دفتر گیت‌وی‌ها: نگاشت گیت‌وی فیزیکی ↔ نقطهٔ نقشه (کلید = شناسهٔ gw، همان
    که در config.json برد و موضوع MQTT می‌آید)؛ موقعیت x/y نسبی ۰..۱ است و
    نبودشان یعنی «هنوز روی نقشه چیده نشده»
"""
from __future__ import annotations

import base64
import asyncio
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

# Auto-discovery for zero-config networking
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))
import applog
from tools import gateway_discovery
from tools.discovery_udp import DISCOVERY_PORT, DiscoveryServer
if __package__:
    from .band_lease import LeaseTable, LEASE_DEFAULTS, normalize_lease_settings
    from .scan_logic import scan_logic
    from . import battery_alerts as battery_policy
    from . import staff_alerts as staff_alert_policy
    from . import manual_measurements as measurement_policy
    from . import operational_alerts as operational_alert_policy
    from . import gateway_diagnostics as diagnostic_policy
    from . import gateway_temp_measure as temp_measure_policy
    from . import wifi_update as wifi_update_policy
else:  # Direct script execution and legacy ``import bridge`` callers.
    from band_lease import LeaseTable, LEASE_DEFAULTS, normalize_lease_settings
    from scan_logic import scan_logic
    import battery_alerts as battery_policy
    import staff_alerts as staff_alert_policy
    import manual_measurements as measurement_policy
    import operational_alerts as operational_alert_policy
    import gateway_diagnostics as diagnostic_policy
    import gateway_temp_measure as temp_measure_policy
    import wifi_update as wifi_update_policy

claim_battery = battery_policy.claim
observe_battery = battery_policy.observe
pending_battery_rows = battery_policy.pending_rows
record_battery_publish = battery_policy.record_publish
record_battery_result = battery_policy.record_result
visible_battery_alerts = battery_policy.visible_alerts
from admin_roles import (can_manage_employee_scanning, can_manage_gateways,
                         can_manage_employee_schedules, can_delete_employees, get_role)
from personnel import STAFF_GROUP_LABELS
from alert_contacts import alert_recipients, gas_recipients
import bale_alerts
from employee_schedule import (DAY_KEYS, MAX_ACTIVE_MACS, TEHRAN, active_employee_macs,
                               eligible_employee, is_scheduled,
                               next_schedule_transition, normalize_schedule)
from bridge_auth import verify_request

MQTT_HOST = os.environ.get("ROZTASH_MQTT_HOST", "127.0.0.1")
MQTT_PORT = os.environ.get("ROZTASH_MQTT_PORT", "1884")
MQTT_TOPIC = os.environ.get("ROZTASH_MQTT_TOPIC", "roztash/#")
HTTP_HOST = os.environ.get("ROZTASH_BRIDGE_HOST", "127.0.0.1")
HTTP_PORT = int(os.environ.get("ROZTASH_BRIDGE_PORT", "8726"))
HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ROZTASH_BRIDGE_DB", os.path.join(HERE, "state", "live.db"))
PHOTOS_DIR = os.path.join(os.path.dirname(DB_PATH), "photos")
PHOTO_MAX_BYTES = 1_600_000  # سقف فایل عکس پرسنلی — بزرگ‌تر از این رد می‌شود
CATALOG_KINDS = ("company", "unit", "line", "role")

PRESENCE_TTL = float(os.environ.get("ROZTASH_PRESENCE_TTL", "60"))
# یک درخواست دستی، پنجرهٔ اسکن کوتاه برای همان یک مچ‌بند می‌دهد؛ بدون شیفت.
MANUAL_GRANT_S = 90
_manual_grants: dict[str, tuple[float, float]] = {}  # mac -> (start, expires)
HEALTH_TTL = float(os.environ.get("ROZTASH_HEALTH_TTL", "900"))
VITALS_TTL = float(os.environ.get("ROZTASH_VITALS_TTL", "3600"))
GATEWAY_ONLINE_TTL = float(os.environ.get("ROZTASH_GATEWAY_ONLINE_TTL", "180"))
GATEWAY_DISCOVERY_TTL = 120.0
EVENTS_KEEP = 3000
HEALTH_KEEP = 5000
VITALS_KEEP = 2000

# آستانه‌های وضعیت کارکن — پیش‌فرض محافظه‌کارانه؛ کاربر از تنظیمات تغییر می‌دهد
# و در جدول monitoring_settings با کلید thr_<نام> ذخیره می‌شود.
THRESHOLD_DEFAULTS = {
    "hr_warn_high": 105.0,    # ضربان میانگین بالای این عدد → هشدار
    "hr_warn_low": 50.0,      # ضربان میانگین زیر این عدد → هشدار
    "hr_danger_high": 120.0,  # از این عدد به بالا → اضطراری
    "hr_danger_low": 45.0,    # تا این عدد → اضطراری
    "spo2_warn": 94.0,        # اکسیژن ≤ این عدد → هشدار
    "spo2_danger": 92.0,      # اکسیژن < این عدد → اضطراری
    "battery_warn": 20.0,     # درصد باتری ≤ این عدد → هشدار
    "no_data_minutes": 30.0,  # بیش از این مدت بدون اندازه‌گیری موفق → هشدار بی‌داده
}
THRESHOLD_LIMITS = {
    "hr_warn_high": (60.0, 200.0), "hr_warn_low": (30.0, 100.0),
    "hr_danger_high": (60.0, 220.0), "hr_danger_low": (20.0, 100.0),
    "spo2_warn": (70.0, 100.0), "spo2_danger": (50.0, 100.0),
    "battery_warn": (5.0, 50.0), "no_data_minutes": (5.0, 240.0),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, gw TEXT, kind TEXT, mac TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS gateways(
  gw TEXT PRIMARY KEY, zone TEXT, fw TEXT, ip TEXT, rssi REAL,
  uptime_s REAL, bands_seen REAL, adv_seen REAL, last_seen REAL, payload TEXT,
  temperature REAL, humidity REAL);
CREATE TABLE IF NOT EXISTS bands(
  mac TEXT PRIMARY KEY, gw TEXT, rssi REAL, seen_at REAL, address_type INTEGER);
CREATE TABLE IF NOT EXISTS band_observations(
  mac TEXT NOT NULL, gw TEXT NOT NULL, rssi REAL NOT NULL, seen_at REAL NOT NULL,
  address_type INTEGER, PRIMARY KEY(mac,gw));
CREATE INDEX IF NOT EXISTS idx_band_observations_seen ON band_observations(seen_at);
CREATE TABLE IF NOT EXISTS health(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, gw TEXT, mac TEXT, state TEXT, fail TEXT, wearing INTEGER,
  ended INTEGER, bpm TEXT, n INTEGER, avg REAL, payload TEXT);
CREATE INDEX IF NOT EXISTS idx_health_ts ON health(ts);
CREATE TABLE IF NOT EXISTS vitals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL, gw TEXT, mac TEXT, battery INTEGER, dev_fw TEXT, dev_hw TEXT,
  dev_maker TEXT, spo2_ack INTEGER, hrv_ack INTEGER, steps INTEGER,
  spo2_raw TEXT, hrv_raw TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS idx_vitals_ts ON vitals(ts);
CREATE INDEX IF NOT EXISTS idx_health_mac_ts ON health(mac, ts);
CREATE INDEX IF NOT EXISTS idx_vitals_mac_ts ON vitals(mac, ts);
CREATE TABLE IF NOT EXISTS employees(
  mac TEXT PRIMARY KEY, name TEXT NOT NULL, dept TEXT, role TEXT, shift TEXT,
  staff_group TEXT NOT NULL DEFAULT 'employee',
  note TEXT, conditions TEXT, medications TEXT, photo TEXT,
  company TEXT, line TEXT, age INTEGER, weekly_schedule TEXT NOT NULL DEFAULT '{}',
  scan_paused INTEGER NOT NULL DEFAULT 0, scan_pause_by TEXT, scan_pause_at REAL,
  scan_resume_at REAL,
  schedule_updated_by TEXT, schedule_updated_at REAL, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS monitoring_settings(
  key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_by TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS employee_photos(
  mac TEXT PRIMARY KEY, ext TEXT NOT NULL, data BLOB NOT NULL, updated_at REAL);
CREATE TABLE IF NOT EXISTS band_registry(
  mac TEXT PRIMARY KEY, label TEXT, note TEXT, created_at REAL, updated_at REAL,
  inactive_since REAL);
CREATE TABLE IF NOT EXISTS catalogs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, name TEXT NOT NULL, parent_id INTEGER,
  created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS gateway_registry(
  gw TEXT PRIMARY KEY, label TEXT, zone TEXT, kind TEXT,
  x REAL, y REAL, note TEXT, mac TEXT, created_at REAL, updated_at REAL,
  has_dht INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS network_gateway_observations(
  gw TEXT PRIMARY KEY, mac TEXT NOT NULL, fw TEXT NOT NULL, ip TEXT NOT NULL,
  transport TEXT NOT NULL, mqtt_connected INTEGER NOT NULL, seen_at REAL NOT NULL);
"""

_lock = threading.Lock()
# قفل موقت مچ‌بند روی گیت‌وی (فقط در حافظه؛ ری‌استارت پل از نو می‌سازد)
_band_leases = LeaseTable()
# شروع اسکن هر مچ‌بند از رویداد scan_started فرم‌ور؛ since = زمان دریافت پل.
# فقط در حافظه و زیر _lock. مهلت: بعد از این مدت بدون نتیجه، «در حال اسکن» تمام است.
SCAN_TIMEOUT_S = float(os.environ.get("ROZTASH_SCAN_TIMEOUT_S", "30"))
_scan_started: dict[str, dict] = {}
_db: sqlite3.Connection | None = None
_started_at = time.time()


def log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[bridge {ts}] {msg}"
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        # A frozen Windows worker can inherit a legacy redirected stdout codec.
        # Logging occurs after DB commits and must never abort the HTTP response.
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        try:
            print(line.encode(encoding, "backslashreplace").decode(encoding), flush=True)
        except (OSError, ValueError):
            pass
    except (OSError, ValueError):
        pass
    low = str(msg).lower()
    if any(word in low for word in ("error", "fail", "traceback", "exception", "timeout")):
        try:
            import telemetry
            telemetry.capture_message(line, level="error", extra={"component": "bridge"})
        except Exception:
            pass


def db() -> sqlite3.Connection:
    global _db
    if _db is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        _db = sqlite3.connect(DB_PATH, check_same_thread=False)
        _db.row_factory = sqlite3.Row
        _db.execute("PRAGMA journal_mode=WAL")
        _db.executescript(SCHEMA)
        battery_policy.ensure_schema(_db)
        staff_alert_policy.ensure_schema(_db)
        measurement_policy.ensure_schema(_db)
        operational_alert_policy.ensure_schema(_db)
        diagnostic_policy.ensure_schema(_db)
        battery_policy.set_warn_percent(int(_thresholds(_db)["battery_warn"]))
        temp_measure_policy.ensure_schema(_db)
        # Backfill real prior sightings for upgrades where a retained LWT had
        # already reset gateways.last_seen before alert tracking existed.
        _db.execute(
            "INSERT INTO operational_gateway_state(gw,ever_seen,last_seen) "
            "SELECT gw,1,last_seen FROM gateways WHERE last_seen>0 "
            "ON CONFLICT(gw) DO UPDATE SET ever_seen=1,"
            "last_seen=max(COALESCE(operational_gateway_state.last_seen,0),excluded.last_seen)"
        )
        for event in _db.execute("SELECT gw,ts,payload FROM events WHERE kind='status'").fetchall():
            try:
                status = json.loads(event["payload"] or "{}")
            except (ValueError, TypeError):
                continue
            if isinstance(status, dict) and status.get("online") is not False:
                operational_alert_policy.note_gateway_seen(_db, event["gw"], event["ts"])
        # مهاجرت نرم — ستون‌های تازهٔ کارکنان روی دیتابیس‌های موجود
        cols = {r[1] for r in _db.execute("PRAGMA table_info(employees)")}
        for col, coltype in (("conditions", "TEXT"), ("medications", "TEXT"),
                             ("staff_group", "TEXT NOT NULL DEFAULT 'employee'"),
                             ("photo", "TEXT"), ("company", "TEXT"),
                             ("line", "TEXT"), ("age", "INTEGER"),
                             ("weekly_schedule", "TEXT NOT NULL DEFAULT '{}'"),
                             ("scan_paused", "INTEGER NOT NULL DEFAULT 0"),
                             ("scan_pause_by", "TEXT"), ("scan_pause_at", "REAL"),
                             ("scan_resume_at", "REAL"),
                             ("schedule_updated_by", "TEXT"),
                             ("schedule_updated_at", "REAL"),
                             ("bale_id", "INTEGER"), ("birth_year", "INTEGER")):
            if col not in cols:
                _db.execute(f"ALTER TABLE employees ADD COLUMN {col} {coltype}")
        gcols = {r[1] for r in _db.execute("PRAGMA table_info(gateway_registry)")}
        if "inactive_since" not in {r[1] for r in _db.execute("PRAGMA table_info(band_registry)")}:
            _db.execute("ALTER TABLE band_registry ADD COLUMN inactive_since REAL")
        if "address_type" not in {r[1] for r in _db.execute("PRAGMA table_info(bands)")}:
            _db.execute("ALTER TABLE bands ADD COLUMN address_type INTEGER")
        if "mac" not in gcols:
            # مک برد گیت‌وی — برای تشخیص «برد اشتباه» در آماده‌سازی
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN mac TEXT")
        if "has_dht" not in gcols:
            # پرچم سنسور دما و رطوبت DHT11 روی گیت‌وی — ۰ یعنی بدون سنسور
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN has_dht INTEGER NOT NULL DEFAULT 0")
        # افست کالیبراسیون دما (℃) و رطوبت (٪): خوانش اصلاح‌شده = خام + افست؛ پیش‌فرض صفر
        if "temp_offset" not in gcols:
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN temp_offset REAL NOT NULL DEFAULT 0")
        if "humidity_offset" not in gcols:
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN humidity_offset REAL NOT NULL DEFAULT 0")
        # سنسور گاز (ماژول MQ روی DO گیت‌وی): دارد؟ و فعال است؟ — پیش‌فرض: ندارد، فعال
        if "has_gas" not in gcols:
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN has_gas INTEGER NOT NULL DEFAULT 0")
        if "gas_enabled" not in gcols:
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN gas_enabled INTEGER NOT NULL DEFAULT 1")
        # رلهٔ آژیر فقط روی یک گیت‌وی انتخاب‌شده فعال است — پیش‌فرض: هیچ‌کدام
        if "relay_enabled" not in gcols:
            _db.execute("ALTER TABLE gateway_registry ADD COLUMN relay_enabled INTEGER NOT NULL DEFAULT 0")
        # موقعیت جدا برای نقشهٔ تمام‌صفحه (fx/fy)؛ x/y همان نقشهٔ کوچک است
        for col in ("fx", "fy"):
            if col not in gcols:
                _db.execute(f"ALTER TABLE gateway_registry ADD COLUMN {col} REAL")
        gwcols = {r[1] for r in _db.execute("PRAGMA table_info(gateways)")}
        for col in ("temperature", "humidity"):
            if col not in gwcols:
                _db.execute(f"ALTER TABLE gateways ADD COLUMN {col} REAL")
        _db.execute(
            "INSERT OR IGNORE INTO band_observations(mac,gw,rssi,seen_at,address_type) "
            "SELECT mac,gw,rssi,seen_at,address_type FROM bands "
            "WHERE gw IS NOT NULL AND seen_at IS NOT NULL AND rssi >= -127 AND rssi < 0")
        _db.execute(
            "INSERT OR IGNORE INTO monitoring_settings(key,value) VALUES(?,?)",
            ("health_interval_s", "600"))
        _db.commit()
        _import_legacy_photos(_db)
    return _db


def _iso(ts: float | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


# ───────────────────────────── ingest ─────────────────────────────

def _mac_scan_eligible(c: sqlite3.Connection, mac: str, now: float) -> bool:
    """Unknown bands remain discoverable; assigned bands obey shift and pause."""
    row = c.execute("SELECT * FROM employees WHERE mac=?",
                    (_norm_mac(mac),)).fetchone()
    if row is None:
        return not _released_band(c, mac)
    if _manual_granted(c, mac, now):
        return True
    if row["staff_group"] == "hse":
        return True
    return _monitoring_state(row, now)["scan_allowed"]


def _schedule_window_start(schedule: dict, now_dt: datetime) -> datetime | None:
    """Start of the currently effective Tehran interval, if any."""
    try:
        schedule = normalize_schedule(schedule)
    except (TypeError, ValueError):
        return None
    now_dt = now_dt.astimezone(TEHRAN) if now_dt.tzinfo else now_dt.replace(tzinfo=TEHRAN)
    intervals = []
    index = (now_dt.date().weekday() + 2) % 7
    for offset in range(-8, 1):
        date = now_dt.date() + timedelta(days=offset)
        day = DAY_KEYS[(index + offset) % 7]
        for item in schedule.get(day, []):
            start = datetime.combine(date, datetime.strptime(item["start"], "%H:%M").time(), TEHRAN)
            end = datetime.combine(date, datetime.strptime(item["end"], "%H:%M").time(), TEHRAN)
            if end <= start:
                end += timedelta(days=1)
            intervals.append((start, end))
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return next((start for start, end in merged if start <= now_dt < end), None)


def _monitoring_state(row, now: float) -> dict:
    """Return effective schedule state and the freshness floor for live data."""
    try:
        schedule = normalize_schedule(json.loads(row["weekly_schedule"] or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        schedule = {}
    now_dt = datetime.fromtimestamp(now, TEHRAN)
    scheduled = bool(schedule) and is_scheduled(schedule, now_dt)
    if not schedule:
        reason = "unconfigured"
    elif bool(row["scan_paused"]):
        reason = "paused"
    elif not scheduled:
        reason = "outside_shift"
    else:
        reason = "active"
    allowed = reason == "active"
    floor = None
    if allowed:
        starts = [_schedule_window_start(schedule, now_dt)]
        for key in ("schedule_updated_at", "scan_resume_at"):
            value = row[key] if key in row.keys() else None
            if value is not None:
                starts.append(datetime.fromtimestamp(float(value), TEHRAN))
        floor = max(value.timestamp() for value in starts if value is not None)
    return {"weekly_schedule": schedule, "scheduled_now": scheduled,
            "scan_paused": bool(row["scan_paused"]), "scan_allowed": allowed,
            "monitoring_reason": reason, "data_floor": floor}


def _released_band(c: sqlite3.Connection, mac: str) -> bool:
    return c.execute("SELECT 1 FROM band_registry WHERE mac=? AND inactive_since IS NOT NULL",
                     (_norm_mac(mac),)).fetchone() is not None


def _monitoring_state_for_mac(c: sqlite3.Connection, mac: str, now: float) -> dict:
    row = c.execute("SELECT * FROM employees WHERE mac=?", (_norm_mac(mac),)).fetchone()
    if row is None:
        released = _released_band(c, mac)
        return {"weekly_schedule": {}, "scheduled_now": False, "scan_paused": False,
                "scan_allowed": not released,
                "monitoring_reason": "inactive" if released else "unconfigured",
                "data_floor": None}
    return _monitoring_state(row, now)


def _manual_eligible(c: sqlite3.Connection, mac: str) -> bool:
    """درخواست دستی به شیفت وابسته نیست؛ فقط ثبت، توقف دستی و خروج از سامانه مهم است."""
    row = c.execute("SELECT scan_paused FROM employees WHERE mac=?",
                    (_norm_mac(mac),)).fetchone()
    return row is not None and not row["scan_paused"] and not _released_band(c, mac)


def _manual_granted(c: sqlite3.Connection, mac: str, ts: float) -> bool:
    """True only inside this band's short manual scan window, and never for a paused employee."""
    window = _manual_grants.get(_norm_mac(mac))
    return window is not None and window[0] <= ts <= window[1] and _manual_eligible(c, mac)


def _manual_result_for(c: sqlite3.Connection, gw: str, doc: dict, ts: float) -> bool:
    """نتیجهٔ همبستهٔ یک درخواست دستی فعال، حتی خارج از شیفت، پذیرفته می‌شود."""
    return "request_id" in doc and measurement_policy.matching_request(c, gw, doc, ts) is not None


def _mac_data_visible(c: sqlite3.Connection, mac: str, data_ts: float, now: float,
                      *, presence: bool = False) -> bool:
    state = _monitoring_state_for_mac(c, mac, now)
    emergency = False
    if presence:
        row = c.execute("SELECT staff_group FROM employees WHERE mac=?",
                        (_norm_mac(mac),)).fetchone()
        emergency = row is not None and row["staff_group"] == "hse"
    return bool(data_ts <= now and (state["scan_allowed"] or emergency or _manual_granted(c, mac, data_ts)) and
                (state["data_floor"] is None or data_ts >= state["data_floor"]))


def _valid_rssi(value) -> bool:
    return (type(value) in (int, float) and math.isfinite(value)
            and -127 <= value < 0)


# بازه‌های منطقی سنسور DHT11 — بیرون از آن یعنی خوانش خراب است
DHT_TEMP_MIN = -40.0
DHT_TEMP_MAX = 80.0
DHT_HUM_MIN = 0.0
DHT_HUM_MAX = 100.0


def _sensor_reading(doc: dict) -> tuple[float | None, float | None]:
    """دما و رطوبت معتبر از پیام status گیت‌وی — یا (None, None).

    هر دو مقدار باید هم‌زمان موجود و در بازهٔ منطقی باشند؛ ناقص یا
    غیرمنطقی یعنی سنسور خراب است و نباید روی نقشه نمایش داده شود.
    """
    temperature = doc.get("temperature")
    humidity = doc.get("humidity")
    if type(temperature) not in (int, float) or type(humidity) not in (int, float):
        return None, None
    temperature = float(temperature)
    humidity = float(humidity)
    if not (math.isfinite(temperature) and math.isfinite(humidity)):
        return None, None
    if not (DHT_TEMP_MIN <= temperature <= DHT_TEMP_MAX):
        return None, None
    if not (DHT_HUM_MIN <= humidity <= DHT_HUM_MAX):
        return None, None
    return round(temperature, 1), round(humidity, 1)


# افست کالیبراسیون — بازهٔ مجاز: دما ±۷۰ (℃)، رطوبت ±۱۰۰ (٪)
CALIB_OFFSET_MAX = {"temp_offset": 70.0, "humidity_offset": 100.0}


def _calib_offset(value, key: str = "humidity_offset") -> float | None:
    """افست کالیبراسیون از درخواست؛ خالی = ۰. None یعنی نامعتبر."""
    if value in ("", None):
        return 0.0
    if isinstance(value, bool):
        return None
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    limit = CALIB_OFFSET_MAX[key]
    if not math.isfinite(val) or not (-limit <= val <= limit):
        return None
    return round(val, 1)


def _calibrated(raw, offset, low: float, high: float) -> float | None:
    """خوانش خام + افست برای نمایش؛ در بازهٔ فیزیکی DHT11 محدود می‌شود.

    خام همان مقداری است که پیش‌تر اعتبارسنجی شده؛ خود افست هیچ خوانش
    سالمی را رد نمی‌کند، فقط نتیجه را در بازهٔ فیزیکی نگه می‌دارد.
    """
    if raw is None:
        return None
    return round(min(max(float(raw) + float(offset or 0.0), low), high), 1)


def _gas_detected(lv, has_gas: bool, gas_enabled: bool, now: float) -> bool:
    """نشت گاز فقط وقتی معتبر است که گیت‌وی سنسور دارد، فعال است و آنلاین است."""
    if lv is None or not has_gas or not gas_enabled or not lv["last_seen"]:
        return False
    age = now - lv["last_seen"]
    if not 0 <= age <= GATEWAY_ONLINE_TTL:
        return False
    try:
        payload = json.loads(lv["payload"] or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(payload, dict) and payload.get("gas_detected") is True


def _calibration_fields(lv, temp_offset, humidity_offset) -> dict:
    """خام، افست و اصلاح‌شدهٔ دما/رطوبت برای نمایش (اصلاح = خام + افست)."""
    raw_t = lv["temperature"] if lv is not None else None
    raw_h = lv["humidity"] if lv is not None else None
    t_off = float(temp_offset or 0.0)
    h_off = float(humidity_offset or 0.0)
    return {"temperature_raw": raw_t, "humidity_raw": raw_h,
            "temp_offset": t_off, "humidity_offset": h_off,
            "temperature": _calibrated(raw_t, t_off, DHT_TEMP_MIN, DHT_TEMP_MAX),
            "humidity": _calibrated(raw_h, h_off, DHT_HUM_MIN, DHT_HUM_MAX)}


def _fresh_bands(c: sqlite3.Connection, now: float, *, installed_only=False) -> dict:
    """Strongest fresh observation per band; lexical gateway ID breaks ties.

    Registered installed gateways take precedence over discovery-only receivers.
    The latter can still expose unassigned bands, but cannot supply a map point.
    """
    rows = c.execute(
        "SELECT b.*,g.zone,g.x,g.y,g.kind FROM band_observations b "
        "LEFT JOIN gateway_registry g ON g.gw=b.gw "
        "WHERE b.seen_at >= ? AND b.seen_at <= ? "
        "ORDER BY CASE WHEN g.kind='installed' THEN 0 ELSE 1 END,b.rssi DESC,b.gw",
        (now - PRESENCE_TTL, now))
    winners = {}
    for row in rows:
        if (installed_only and row["kind"] != "installed") or not _valid_rssi(row["rssi"]):
            continue
        if _mac_data_visible(c, row["mac"], row["seen_at"], now, presence=True):
            winners.setdefault(row["mac"], dict(row))
    return winners


def _band_location(b) -> dict | None:
    if not b or b.get("kind") != "installed" or b["x"] is None or b["y"] is None:
        return None
    return {"gw": b["gw"], "zone": b["zone"], "x": b["x"], "y": b["y"],
            "rssi": b["rssi"], "seen_at": _iso(b["seen_at"])}


# آخرین وضعیت رله و گاز که گیت‌وی گزارش کرده — برای لاگ کردن تغییرها.
_flag_seen: dict[tuple[str, str], bool] = {}
_FLAG_LABELS = {"alarm_on": "رلهٔ آژیر", "gas_detected": "سنسور گاز"}


def _log_gateway_flag_change(gw: str, doc: dict) -> None:
    """هر تغییر رله/گاز را که گیت‌وی گزارش می‌کند یک‌بار در لاگ می‌نویسد (برای عیب‌یابی سیم‌کشی)."""
    for key, label in _FLAG_LABELS.items():
        if not isinstance(doc.get(key), bool):
            continue
        value = doc[key]
        if _flag_seen.get((gw, key)) != value:
            _flag_seen[(gw, key)] = value
            log(f"{label} gw={gw}: {'روشن' if value else 'خاموش'} (گزارش گیت‌وی)")


def ingest(topic: str, payload: str, recv_ts: float | None = None) -> None:
    """یک پیام MQTT را در پایگاه داده ثبت می‌کند.

    recv_ts برای تست قابل تزریق است؛ در اجرای واقعی زمان دریافت پیام است
    که عملاً با زمان انتشار فرق محسوسی ندارد.
    """
    ts = recv_ts if recv_ts is not None else time.time()
    parts = topic.split("/")
    gw = parts[1] if len(parts) > 1 else "?"
    leaf = parts[-1] if parts else "?"
    if leaf in ("scan-policy", "cmd"):
        return
    try:
        doc = json.loads(payload)
    except Exception:
        doc = {}
    if not isinstance(doc, dict):
        return

    with _lock:
        c = db()
        if doc.get("replayed") is True and leaf in ("health", "vitals", "event"):
            # Arrival time cannot be used as measurement time after an offline queue.
            mac = _norm_mac(doc.get("mac"))
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "offline_replay", mac or None, payload))
            c.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - ?", (EVENTS_KEEP,))
            c.commit()
            return
        if leaf == "diagnostic":
            # Owner-only diagnostics are correlated responses, never employee
            # presence, health or vitals observations. Results are not replayed.
            diagnostic_policy.record_result(c, gw, doc, ts)
            return
        if leaf == "temp":
            # پاسخ اختصاصی اندازه‌گیری دما/رطوبت — همبسته با request_id
            if temp_measure_policy.record_result(c, gw, doc, ts):
                # خوانش تازه مستقیم در جدول گیت‌وی‌ها هم ذخیره می‌شود تا
                # نشانگر نقشه بدون انتظار برای پیام status بعدی به‌روز شود.
                temperature, humidity = _sensor_reading(doc)
                if temperature is not None and humidity is not None:
                    log(f"temp reply gw={gw} temperature={temperature} humidity={humidity}")
                    c.execute(
                        "INSERT INTO gateways(gw,temperature,humidity) VALUES(?,?,?) "
                        "ON CONFLICT(gw) DO UPDATE SET temperature=excluded.temperature, "
                        "humidity=excluded.humidity", (gw, temperature, humidity))
            return
        if leaf == "presence":
            accepted = []
            for b in (doc.get("bands") or []):
                if not isinstance(b, dict):
                    continue
                mac = _norm_mac(b.get("mac"))
                if (not _valid_mac(mac) or not _valid_rssi(b.get("rssi"))
                        or not _mac_scan_eligible(c, mac, ts)):
                    continue
                age_ms = b.get("age_ms", 0)
                if type(age_ms) is not int or not 0 <= age_ms <= PRESENCE_TTL * 1000:
                    continue
                observed_at = ts - age_ms / 1000.0
                if not _mac_data_visible(c, mac, observed_at, ts, presence=True):
                    continue
                old = c.execute("SELECT seen_at FROM band_observations WHERE mac=? AND gw=?",
                                (mac, gw)).fetchone()
                if old is not None and old["seen_at"] > observed_at:
                    continue
                accepted.append({"mac": mac, "rssi": b.get("rssi"), "age_ms": age_ms})
                c.execute(
                    "INSERT INTO band_observations(mac,gw,rssi,seen_at,address_type) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(mac,gw) DO UPDATE SET rssi=excluded.rssi, "
                    "seen_at=excluded.seen_at,address_type=excluded.address_type",
                    (mac, gw, b["rssi"], observed_at, b.get("address_type")))
                c.execute(
                    "INSERT INTO bands(mac,gw,rssi,seen_at,address_type) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(mac) DO UPDATE SET gw=excluded.gw, rssi=excluded.rssi, "
                    "seen_at=excluded.seen_at, address_type=excluded.address_type "
                    "WHERE excluded.seen_at >= bands.seen_at",
                    (mac, gw, b.get("rssi"), observed_at, b.get("address_type")))
            # مچ‌بندی که گیت‌وی به آن وصل است (اندازه‌گیری سلامت) تبلیغ نمی‌کند،
            # پس از ۶۰ ثانیه از فهرست حضور می‌افتاد و «قطع اتصال» نشان داده می‌شد.
            # اتصال فعلی خودش دلیل حضور است: زمان دیدنش را تازه می‌کنیم.
            connected = _norm_mac(doc.get("connected_mac")) if doc.get("connected_mac") else ""
            if (connected and _valid_mac(connected) and connected not in {a["mac"] for a in accepted}
                    and _mac_scan_eligible(c, connected, ts)
                    and _mac_data_visible(c, connected, ts, ts, presence=True)):
                c.execute("UPDATE band_observations SET seen_at=? WHERE mac=? AND gw=? AND seen_at<?",
                          (ts, connected, gw, ts))
                c.execute("UPDATE bands SET gw=?, seen_at=? WHERE mac=? AND seen_at<?",
                          (gw, ts, connected, ts))
                accepted.append({"mac": connected, "rssi": None, "age_ms": 0, "connected": True})
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "presence", None,
                       json.dumps({"bands": accepted}, ensure_ascii=False)))
        elif leaf == "status":
            # پیام LWT (آفلاین) نه فیلدها را بازنویسی می‌کند نه تازگی می‌سازد —
            # وگرنه بازپخش retained بعد از ری‌استارت پل، گیت‌وی را آنلاین جلوه می‌دهد.
            if doc.get("online") is False:
                c.execute(
                    "INSERT INTO gateways(gw,last_seen) VALUES(?,0.0) "
                    "ON CONFLICT(gw) DO UPDATE SET last_seen=0.0", (gw,))
            else:
                operational_alert_policy.note_gateway_seen(c, gw, ts)
                # دما/رطوبت فقط وقتی پذیرفته می‌شود که هر دو با هم و در بازهٔ
                # منطقی باشند؛ مقدار ناقص یا بیرون از بازه دور ریخته می‌شود.
                temperature, humidity = _sensor_reading(doc)
                if temperature is not None and humidity is not None:
                    log(f"sensor gw={gw} temperature={temperature} humidity={humidity}")
                c.execute(
                    "INSERT INTO gateways(gw,zone,fw,ip,rssi,uptime_s,bands_seen,adv_seen,"
                    "last_seen,payload,temperature,humidity) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(gw) DO UPDATE SET zone=excluded.zone, fw=excluded.fw, "
                    "ip=excluded.ip, rssi=excluded.rssi, uptime_s=excluded.uptime_s, "
                    "bands_seen=excluded.bands_seen, adv_seen=excluded.adv_seen, "
                    "last_seen=excluded.last_seen, payload=excluded.payload, "
                    "temperature=excluded.temperature, humidity=excluded.humidity",
                    (gw, doc.get("zone"), doc.get("fw"), doc.get("ip"), doc.get("rssi"),
                     doc.get("uptime_s"), doc.get("bands_seen"), doc.get("adv_seen"), ts, payload,
                     temperature, humidity))
            _log_gateway_flag_change(gw, doc)
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "status", None, payload))
        elif leaf == "health":
            mac = _norm_mac(doc.get("mac"))
            manual = _manual_result_for(c, gw, {**doc, "mac": mac}, ts)
            if not _valid_mac(mac) or not (manual or _mac_data_visible(c, mac, ts, ts)):
                return
            if "request_id" in doc and not measurement_policy.record_health(
                    c, gw, {**doc, "mac": mac}, ts):
                return
            c.execute(
                "INSERT INTO health(ts,gw,mac,state,fail,wearing,ended,bpm,n,avg,payload) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (ts, gw, mac, doc.get("state"), doc.get("fail"),
                 1 if doc.get("wearing") else 0, 1 if doc.get("ended") else 0,
                 json.dumps(doc.get("bpm") or []), doc.get("n"), doc.get("avg"), payload))
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "health", mac, payload))
            log(f"health gw={gw} mac={mac} state={doc.get('state')} fail={doc.get('fail')} "
                f"wearing={doc.get('wearing')} ended={doc.get('ended')} "
                f"bpm={doc.get('bpm')} n={doc.get('n')} avg={doc.get('avg')}")
        elif leaf == "vitals":
            mac = _norm_mac(doc.get("mac"))
            manual = _manual_result_for(c, gw, {**doc, "mac": mac}, ts)
            if not _valid_mac(mac) or not (manual or _mac_data_visible(c, mac, ts, ts)):
                return
            if "request_id" in doc and not measurement_policy.matching_request(
                    c, gw, {**doc, "mac": mac}, ts):
                return
            level = doc.get("battery")
            if not battery_policy.valid_percent(level):
                level = None
            if c.execute("SELECT mac FROM employees WHERE mac=?", (mac,)).fetchone():
                observe_battery(c, mac, gw, level, ts)
            c.execute(
                "INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,"
                "spo2_ack,hrv_ack,steps,spo2_raw,hrv_raw,payload) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ts, gw, mac, level, doc.get("dev_fw"),
                 doc.get("dev_hw"), doc.get("dev_maker"),
                 1 if doc.get("spo2_ack") else 0, 1 if doc.get("hrv_ack") else 0,
                 doc.get("steps"), json.dumps(doc.get("spo2_raw") or []),
                 json.dumps(doc.get("hrv_raw") or []), payload))
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "vitals", mac, payload))
            log(f"vitals gw={gw} mac={mac} battery={level} "
                f"spo2={_decode_spo2(doc.get('spo2_raw'))} spo2_raw={doc.get('spo2_raw')} "
                f"hrv_raw={doc.get('hrv_raw')} steps={doc.get('steps')} "
                f"spo2_ack={doc.get('spo2_ack')} hrv_ack={doc.get('hrv_ack')}")
            if manual:
                measurement_policy.record_spo2(c, gw, {**doc, "mac": mac},
                                               _decode_spo2(doc.get("spo2_raw")), ts)
        elif leaf == "event" and doc.get("type") == "scan_paused":
            # توقف اسکن زمان‌بندی‌شده: دستبند قطع‌شده دیگر در حال اسکن نیست
            mac = _norm_mac(doc.get("mac"))
            if _valid_mac(mac):
                _scan_started.pop(mac, None)
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, "scan_paused", mac if _valid_mac(mac) else None, payload))
        elif leaf == "event" and doc.get("type") == "scan_started":
            # شروع موفق اسکن. پیام بازپخش‌شدهٔ صف آفلاین بالاتر کنار گذاشته شد.
            mac = _norm_mac(doc.get("mac"))
            if _valid_mac(mac):
                _scan_started[mac] = {"gw": gw, "since": ts}
                c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                          (ts, gw, "scan_started", mac, payload))
        else:
            mac = _norm_mac(doc.get("mac"))
            if mac and not _valid_mac(mac):
                return
            manual_event = _manual_result_for(c, gw, {**doc, "mac": mac}, ts)
            if mac and not manual_event and not _mac_data_visible(c, mac, ts, ts):
                if leaf != "event" or not staff_alert_policy.accepts_result(c, gw, {**doc, "mac": mac}):
                    return
            if leaf == "event":
                record_battery_result(c, gw, {**doc, "mac": mac}, ts)
                staff_alert_policy.record_result(c, gw, {**doc, "mac": mac}, ts)
                measurement_policy.record_result(c, gw, {**doc, "mac": mac}, ts)
                if doc.get("reason") == "manual_measure":
                    log(f"manual {doc.get('type')} gw={gw} mac={mac or '-'} "
                        f"detail={doc.get('detail') or '-'}")
            c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
                      (ts, gw, doc.get("type", leaf), mac or None, payload))
        # هرس سبک
        c.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - ?", (EVENTS_KEEP,))
        c.execute("DELETE FROM health WHERE id <= (SELECT MAX(id) FROM health) - ?", (HEALTH_KEEP,))
        c.execute("DELETE FROM vitals WHERE id <= (SELECT MAX(id) FROM vitals) - ?", (VITALS_KEEP,))
        c.commit()
    if leaf in ("status", "presence", "health", "vitals", "event"):
        _scan_policy_wake.set()


# ─────────────────── دفتر کارکنان — نگاشت مک مچ‌بند ↔ کارکن ───────────────────
# رابطهٔ هر مچ‌بند با صاحبش این‌جاست: کلید = مک مچ‌بند. ثبت، ویرایش و حذف
# از برنامه (بخش «کارکنان») یا با curl انجام می‌شود؛ snapshot دفتر را با
# دادهٔ زنده ادغام می‌کند تا بخش کارکنان برنامه از دادهٔ نمایشی جدا شود.

_MAC_HEX = set("0123456789abcdef")


def _norm_mac(raw) -> str:
    """یکسان‌سازی مک — حروف کوچک، شش بایت با جداکنندهٔ دونقطه."""
    s = str(raw or "").strip().lower().replace("-", ":").replace(" ", "")
    if ":" not in s and len(s) == 12:  # f3b6d6b747d7 → f3:b6:…
        s = ":".join(s[i:i + 2] for i in range(0, 12, 2))
    return s


def _valid_mac(s: str) -> bool:
    parts = s.split(":")
    return (len(parts) == 6 and
            all(len(p) == 2 and all(ch in _MAC_HEX for ch in p) for p in parts))


def upsert_employee(doc: dict) -> tuple[bool, str]:
    """ثبت یا ویرایش کارکن — کلید، مک مچ‌بند است؛ فقط نام الزامی است.

    ویرایش جزئی است: هر فیلدی که در درخواست نیامده باشد مقدار قبلی‌اش
    می‌ماند؛ فرستادن رشتهٔ خالی یعنی پاک‌کردن همان فیلد. فیلدهای پروندهٔ
    پزشکی و عکس پرسنلی اختیاری‌اند.
    """
    doc = dict(doc or {})
    mac = _norm_mac(doc.get("mac"))
    name = str(doc.get("name") or "").strip()
    if not _valid_mac(mac):
        return False, "invalid mac"
    if "name" in doc and not name:
        return False, "name required"
    if "staff_group" in doc and doc["staff_group"] not in STAFF_GROUP_LABELS:
        return False, "invalid staff group"
    # شناسهٔ عددی بله: فقط برای سرپرست، HSE و سرشیفت؛ "" یعنی پاک‌کردن، غایب یعنی دست‌نخورده
    bale_new = None
    if "bale_id" in doc:
        raw_bale = str(doc.get("bale_id") or "").strip()
        if raw_bale and not re.fullmatch(r"[0-9]{3,15}", raw_bale):
            return False, "invalid bale id"
        bale_new = int(raw_bale) if raw_bale else 0

    # عکس پرسنلی: data URI → ذخیرهٔ فایل؛ "" → پاک‌کردن؛ غایب → دست‌نخورده
    photo_new = None  # None یعنی «دست نزن»
    if "photo" in doc:
        raw_photo = str(doc.get("photo") or "")
        if not raw_photo:
            photo_new = ""
        else:
            ok_photo, res = _store_photo(mac, raw_photo)
            if not ok_photo:
                return False, res
            photo_new = res

    # سن: عدد ۱ تا ۱۲۰؛ "" → پاک‌کردن؛ غایب → دست‌نخورده
    age_new = None  # None یعنی «دست نزن»
    if "age" in doc:
        raw_age = str(doc.get("age") or "").strip()
        if not raw_age:
            age_new = 0
        else:
            try:
                age_new = int(float(raw_age))
            except (TypeError, ValueError):
                return False, "invalid age"
            if not 1 <= age_new <= 120:
                return False, "invalid age"
    # سال تولد شمسی (منبع حقیقت)؛ "" یا نامعتبر → پاک‌کردن، غایب → دست‌نخورده
    birth_new = None
    if "birth_year" in doc:
        raw_by = str(doc.get("birth_year") or "").strip()
        birth_new = int(raw_by) if raw_by.isdigit() and 1300 <= int(raw_by) <= 1500 else 0

    now = time.time()
    with _lock:
        c = db()
        row = c.execute("SELECT * FROM employees WHERE mac=?", (mac,)).fetchone()
        if "name" not in doc:
            name = str(row["name"] or "") if row is not None else ""
        if not name:
            return False, "name required"

        def pick(key: str) -> str:
            if key in doc:
                return str(doc.get(key) or "").strip()
            return str((row[key] if row is not None else "") or "").strip()

        if photo_new is None:
            photo_val = str((row["photo"] if row is not None else "") or "")
        else:
            photo_val = photo_new
            if photo_new == "":
                _delete_photos(mac)
        if age_new is None:
            age_val = int((row["age"] if row is not None else 0) or 0)
        else:
            age_val = age_new
        schedule_val = str((row["weekly_schedule"] if row is not None else "{}") or "{}")
        paused = int(row["scan_paused"] if row is not None else 0)
        pause_by = row["scan_pause_by"] if row is not None else None
        pause_at = row["scan_pause_at"] if row is not None else None
        resume_at = row["scan_resume_at"] if row is not None else now
        schedule_by = row["schedule_updated_by"] if row is not None else None
        schedule_at = row["schedule_updated_at"] if row is not None else None
        c.execute(
            "INSERT INTO employees(mac,name,dept,role,shift,note,conditions,"
            "medications,photo,company,line,age,weekly_schedule,scan_paused,"
            "scan_pause_by,scan_pause_at,scan_resume_at,schedule_updated_by,schedule_updated_at,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(mac) DO UPDATE SET name=excluded.name, "
            "dept=excluded.dept, role=excluded.role, shift=excluded.shift, "
            "note=excluded.note, conditions=excluded.conditions, "
            "medications=excluded.medications, photo=excluded.photo, "
            "company=excluded.company, line=excluded.line, age=excluded.age, "
            "updated_at=excluded.updated_at",
            (mac, name, pick("dept"), pick("role"), pick("shift"), pick("note"),
             pick("conditions"), pick("medications"), photo_val,
             pick("company"), pick("line"), age_val, schedule_val, paused,
             pause_by, pause_at, resume_at, schedule_by, schedule_at, now, now))
        if birth_new is not None:
            c.execute("UPDATE employees SET birth_year=? WHERE mac=?", (birth_new or None, mac))
        if "staff_group" in doc:
            c.execute("UPDATE employees SET staff_group=? WHERE mac=?", (doc["staff_group"], mac))
        if bale_new is not None:
            c.execute("UPDATE employees SET bale_id=? WHERE mac=?", (bale_new or None, mac))
        if "staff_group" in doc and doc["staff_group"] not in STAFF_BALE_GROUPS:
            c.execute("UPDATE employees SET bale_id=NULL WHERE mac=?", (mac,))
        c.execute("UPDATE band_registry SET inactive_since=NULL WHERE mac=?", (mac,))
        c.commit()
    log(f"employee saved mac={mac} name={name!r}")
    _scan_policy_wake.set()
    return True, ""


MAP_REFRESH_DEFAULT_S = 2
MAP_REFRESH_MIN_S = 1
MAP_REFRESH_MAX_S = 300


def _map_refresh_s(c: sqlite3.Connection) -> int:
    """فاصلهٔ نمایش به‌روزرسانی نقشه (ثانیه) — تنظیم کاربر، پیش‌فرض ۲."""
    row = c.execute("SELECT value FROM monitoring_settings WHERE key='map_refresh_s'").fetchone()
    value = MAP_REFRESH_DEFAULT_S
    if row is not None:
        try:
            value = int(float(row["value"]))
        except (TypeError, ValueError):
            value = MAP_REFRESH_DEFAULT_S
    return max(MAP_REFRESH_MIN_S, min(MAP_REFRESH_MAX_S, value))


MEASURE_ATTEMPTS_DEFAULT = 5
MEASURE_ATTEMPTS_MIN = 1
MEASURE_ATTEMPTS_MAX = 5


def _measure_attempts(c: sqlite3.Connection) -> int:
    """بیشترین تعداد تلاش گیت‌وی برای یک مچ‌بند در یک نوبت (پیش‌فرض ۵)."""
    row = c.execute("SELECT value FROM monitoring_settings WHERE key='measure_attempts'").fetchone()
    value = MEASURE_ATTEMPTS_DEFAULT
    if row is not None:
        try:
            value = int(float(row["value"]))
        except (TypeError, ValueError):
            value = MEASURE_ATTEMPTS_DEFAULT
    return max(MEASURE_ATTEMPTS_MIN, min(MEASURE_ATTEMPTS_MAX, value))


def _monitoring_settings(c: sqlite3.Connection) -> dict:
    row = c.execute("SELECT * FROM monitoring_settings WHERE key='health_interval_s'").fetchone()
    return {"health_interval_s": int(row["value"]), "map_refresh_s": _map_refresh_s(c),
            "measure_attempts": _measure_attempts(c),
            "lease": _lease_params(c),
            "updated_by": row["updated_by"], "updated_at": row["updated_at"]}


def monitoring_settings() -> dict:
    with _lock:
        settings = _monitoring_settings(db())
        settings["thresholds"] = _thresholds(db())
        settings["policy_delivery"] = {gw: dict(value) for gw, value in _scan_policy_last.items()}
    return {"ok": True, **settings}


LEASE_PARAM_KEYS = {"hysteresis_db": "lease_hysteresis_db",
                   "hold_s": "lease_hold_s", "ttl_s": "lease_ttl_s"}


def _lease_params(c: sqlite3.Connection) -> dict:
    """مقادیر مالکیت/جابه‌جایی؛ کلید ناموجود = پیش‌فرض."""
    out = dict(LEASE_DEFAULTS)
    for key, db_key in LEASE_PARAM_KEYS.items():
        row = c.execute("SELECT value FROM monitoring_settings WHERE key=?", (db_key,)).fetchone()
        if row is not None:
            try:
                out[key] = int(row["value"])
            except (TypeError, ValueError):
                pass
    return out


def _check_lease_settings(raw) -> tuple[bool, str, dict]:
    params, err = normalize_lease_settings(raw)
    if params is None:
        return False, err or "invalid lease settings", {}
    return True, "", params


def _store_lease_settings(c: sqlite3.Connection, params: dict, actor: str) -> None:
    for key, value in params.items():
        c.execute("INSERT INTO monitoring_settings(key,value,updated_by,updated_at) "
                  "VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                  "updated_by=excluded.updated_by,updated_at=excluded.updated_at",
                  (LEASE_PARAM_KEYS[key], str(value), actor, time.time()))
        log(f"lease setting {key}={value} by {actor}")


def _thresholds(c: sqlite3.Connection) -> dict:
    """آستانه‌های ذخیرهٔ کاربر؛ کلید ناموجود = پیش‌فرض."""
    out = dict(THRESHOLD_DEFAULTS)
    for key in THRESHOLD_DEFAULTS:
        row = c.execute("SELECT value FROM monitoring_settings WHERE key=?",
                        ("thr_" + key,)).fetchone()
        if row is not None:
            try:
                out[key] = float(row["value"])
            except (TypeError, ValueError):
                pass
    return out


def _check_thresholds(doc) -> tuple[bool, str, dict]:
    if not isinstance(doc, dict):
        return False, "invalid thresholds", {}
    out = {}
    for key, (low, high) in THRESHOLD_LIMITS.items():
        raw = doc.get(key)
        if isinstance(raw, bool) or raw is None:
            return False, "invalid thresholds", {}
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return False, "invalid thresholds", {}
        if not low <= value <= high:
            return False, "threshold out of range", {}
        out[key] = value
    if out["hr_danger_low"] > out["hr_warn_low"] or out["hr_warn_high"] > out["hr_danger_high"]:
        return False, "threshold order invalid", {}
    if out["spo2_danger"] > out["spo2_warn"]:
        return False, "threshold order invalid", {}
    return True, "", out


def set_monitoring_settings(doc: dict) -> tuple[bool, str]:
    actor = str(doc.get("actor") or "").strip().lower()
    if not can_manage_employee_scanning(get_role(actor) if actor else ""):
        return False, "forbidden"
    has_interval = "health_interval_s" in doc
    has_thresholds = "thresholds" in doc
    has_map_refresh = "map_refresh_s" in doc
    has_attempts = "measure_attempts" in doc
    has_lease = "lease" in doc
    if not (has_interval or has_thresholds or has_map_refresh or has_attempts or has_lease):
        return False, "invalid health interval"
    interval = doc.get("health_interval_s")
    if has_interval and (type(interval) is not int or not 60 <= interval <= 86400):
        return False, "invalid health interval"
    map_refresh = doc.get("map_refresh_s")
    if has_map_refresh and (type(map_refresh) is not int
                            or not MAP_REFRESH_MIN_S <= map_refresh <= MAP_REFRESH_MAX_S):
        return False, "invalid map refresh"
    attempts = doc.get("measure_attempts")
    if has_attempts and (type(attempts) is not int
                         or not MEASURE_ATTEMPTS_MIN <= attempts <= MEASURE_ATTEMPTS_MAX):
        return False, "invalid measure attempts"
    lease_params = {}
    if has_lease:
        ok, err, lease_params = _check_lease_settings(doc.get("lease"))
        if not ok:
            return False, err
    values = {}
    if has_thresholds:
        ok, err, values = _check_thresholds(doc.get("thresholds"))
        if not ok:
            return False, err
    with _lock:
        c = db()
        if has_interval:
            c.execute("UPDATE monitoring_settings SET value=?,updated_by=?,updated_at=? "
                      "WHERE key='health_interval_s'", (str(interval), actor, time.time()))
        if has_map_refresh:
            c.execute("INSERT INTO monitoring_settings(key,value,updated_by,updated_at) "
                      "VALUES('map_refresh_s',?,?,?) ON CONFLICT(key) DO UPDATE SET "
                      "value=excluded.value,updated_by=excluded.updated_by,"
                      "updated_at=excluded.updated_at",
                      (str(map_refresh), actor, time.time()))
            log(f"map refresh set to {map_refresh}s by {actor}")
        if has_attempts:
            c.execute("INSERT INTO monitoring_settings(key,value,updated_by,updated_at) "
                      "VALUES('measure_attempts',?,?,?) ON CONFLICT(key) DO UPDATE SET "
                      "value=excluded.value,updated_by=excluded.updated_by,"
                      "updated_at=excluded.updated_at",
                      (str(attempts), actor, time.time()))
            log(f"measure attempts set to {attempts} by {actor}")
        if has_lease:
            _store_lease_settings(c, lease_params, actor)
            _band_leases.hysteresis_db = lease_params["hysteresis_db"]
            _band_leases.hold_s = lease_params["hold_s"]
            _band_leases.ttl_s = lease_params["ttl_s"]
        for key, value in values.items():
            c.execute("INSERT INTO monitoring_settings(key,value,updated_by,updated_at) "
                      "VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
                      "updated_by=excluded.updated_by,updated_at=excluded.updated_at",
                      ("thr_" + key, repr(value), actor, time.time()))
            log(f"threshold changed {key}={value} by {actor}")
        c.commit()
    if values:
        battery_policy.set_warn_percent(int(values["battery_warn"]))
    _scan_policy_wake.set()
    return True, ""


def employee_scan_policy(now: float | None = None) -> dict:
    """Fail closed on overflow; assign each expected health scan to one receiver."""
    now = now if now is not None else time.time()
    now_dt = datetime.fromtimestamp(now, TEHRAN)
    with _lock:
        c = db()
        employees = []
        transitions = []
        for row in c.execute("SELECT * FROM employees ORDER BY mac"):
            state = _monitoring_state(row, now)
            employees.append({**dict(row), "weekly_schedule": state["weekly_schedule"]})
            transition = next_schedule_transition(state["weekly_schedule"], now_dt)
            if transition:
                transitions.append(transition.timestamp())
        manual_macs = []
        for grant_mac, (_start, expires) in list(_manual_grants.items()):
            if expires <= now:
                _manual_grants.pop(grant_mac, None)
            elif _manual_eligible(c, grant_mac):
                manual_macs.append(grant_mac)
                transitions.append(expires)
        manual_macs = sorted(manual_macs)
        error = None
        emergency_macs = sorted({r["mac"] for r in c.execute(
            "SELECT mac FROM employees WHERE staff_group='hse' AND mac IS NOT NULL")})
        try:
            health_active = sorted(active_employee_macs(employees, now_dt, limit=MAX_ACTIVE_MACS))
            # The gateway sees the union for presence, but only on-duty bands
            # belong in the ordinary-command list shared by all gateways.
            active = sorted(set(health_active) | set(manual_macs))
            if len(set(active) | set(emergency_macs)) > MAX_ACTIVE_MACS:
                raise ValueError("too many active employee wristbands")
        except ValueError as exc:
            active, health_active, manual_macs, emergency_macs, error = [], [], [], [], str(exc)
        transition = min(transitions) if transitions else None
        remaining = transition - now if transition is not None else 90
        lease = max(1, min(90, math.floor(remaining)))
        # Whole-second firmware leases cannot safely cross a fractional boundary.
        if remaining < 1:
            active, health_active, manual_macs = [], [], []
        installed = [r["gw"] for r in c.execute(
            "SELECT gw FROM gateway_registry WHERE kind='installed' ORDER BY gw")]
        health_by_gateway = {gw: [] for gw in installed}
        winners = _fresh_bands(c, now, installed_only=True)
        # Health candidates: fresh, online, installed receivers. A band seen by any
        # manual-capable receiver goes only to capable ones (same rule as before).
        health_candidates: dict[str, list] = {}
        health_capable: dict[str, bool] = {}
        for row in c.execute(
                "SELECT b.mac,b.gw,b.rssi,b.seen_at,g.payload FROM band_observations b "
                "JOIN gateway_registry r ON r.gw=b.gw AND r.kind='installed' "
                "JOIN gateways g ON g.gw=b.gw "
                "WHERE b.seen_at BETWEEN ? AND ? AND g.last_seen BETWEEN ? AND ?",
                (now - PRESENCE_TTL, now, now - GATEWAY_ONLINE_TTL, now)):
            if not (_valid_rssi(row["rssi"]) and _mac_data_visible(
                    c, row["mac"], row["seen_at"], now, presence=True)):
                continue
            try:
                caps = json.loads(row["payload"] or "{}")
            except (TypeError, ValueError):
                caps = {}
            capable = isinstance(caps, dict) and caps.get("manual_measurement") is True
            health_candidates.setdefault(row["mac"], []).append(
                (row["gw"], row["rssi"], row["seen_at"], capable))
            health_capable[row["mac"]] = health_capable.get(row["mac"], False) or capable
        for mac, rows in health_candidates.items():
            if health_capable.get(mac):
                rows = [r for r in rows if r[3]]
            health_candidates[mac] = [r[:3] for r in rows]
        capable_fresh = {}
        for observation in c.execute(
                "SELECT b.mac,b.gw,g.last_seen,g.payload,b.rssi FROM band_observations b "
                "JOIN gateway_registry r ON r.gw=b.gw AND r.kind='installed' "
                "JOIN gateways g ON g.gw=b.gw "
                "WHERE b.seen_at BETWEEN ? AND ? "
                "AND g.last_seen BETWEEN ? AND ? "
                "ORDER BY b.mac,b.rssi DESC,b.gw",
                (now - PRESENCE_TTL, now, now - GATEWAY_ONLINE_TTL, now)):
            try:
                capabilities = json.loads(observation["payload"] or "{}")
            except (TypeError, ValueError):
                capabilities = {}
            if (isinstance(capabilities, dict)
                    and capabilities.get("manual_measurement") is True):
                capable_fresh.setdefault(observation["mac"], observation["gw"])
        last_seen = {}
        for row in c.execute(
                "SELECT b.mac,b.gw FROM band_observations b JOIN gateway_registry g ON g.gw=b.gw "
                "WHERE g.kind='installed' AND b.seen_at<=? ORDER BY b.seen_at DESC,b.rssi DESC,b.gw", (now,)):
            last_seen.setdefault(row["mac"], row["gw"])
        manual_by_gateway = {gw: [] for gw in installed}
        leased = _band_leases.assign(now, {mac: health_candidates[mac] for mac in health_active
                                           if mac in health_candidates})
        for mac in health_active:
            # Bands with no fresh sighting keep the old fallback: last known receiver,
            # else the first installed one, so an absent expected scan is still routed.
            gw = leased.get(mac) or last_seen.get(mac) or (installed[0] if installed else None)
            if gw in health_by_gateway:
                health_by_gateway[gw].append(mac)
        for mac in manual_macs:
            # Band scheduled now: its lease owner alone measures it. A second receiver
            # would open a second BLE link to the same band.
            # Unknown band (off-shift, never seen): offer it to every installed receiver.
            known = (leased.get(mac) or capable_fresh.get(mac)
                     or winners.get(mac, {}).get("gw") or last_seen.get(mac))
            for gw in ([known] if known else installed):
                if gw in manual_by_gateway:
                    manual_by_gateway[gw].append(mac)
        settings = _monitoring_settings(c)
        interval = settings["health_interval_s"]
        attempts = settings["measure_attempts"]
    return {"v": 1, "active_macs": active, "health_macs": health_active,
            "health_by_gateway": health_by_gateway,
            "manual_by_gateway": manual_by_gateway, "manual_macs": manual_macs,
            "emergency_macs": emergency_macs,
            "health_interval_s": interval, "measure_attempts": attempts,
            "generated_at": now, "lease_s": lease,
            "next_transition_at": transition, "error": error, "allow_unassigned": False}


def set_employee_monitoring(doc: dict) -> tuple[bool, str]:
    """Update an employee scan schedule or explicit pause, with role checks."""
    doc = dict(doc or {})
    mac = _norm_mac(doc.get("mac"))
    actor = str(doc.get("actor") or "").strip().lower()
    if not _valid_mac(mac):
        return False, "invalid mac"
    role = get_role(actor) if actor else ""
    if not can_manage_employee_scanning(role):
        return False, "forbidden"
    if "weekly_schedule" in doc and not can_manage_employee_schedules(role):
        return False, "forbidden"
    has_schedule = "weekly_schedule" in doc
    has_pause = "scan_paused" in doc
    if not has_schedule and not has_pause:
        return False, "no monitoring changes"
    try:
        schedule_json = (json.dumps(normalize_schedule(doc["weekly_schedule"]),
                                    ensure_ascii=False) if has_schedule else None)
    except (TypeError, ValueError):
        return False, "invalid schedule"
    if has_pause and type(doc["scan_paused"]) is not bool:
        return False, "invalid scan state"
    now = time.time()
    with _lock:
        c = db()
        row = c.execute("SELECT mac,scan_paused FROM employees WHERE mac=?", (mac,)).fetchone()
        if row is None:
            return False, "not found"
        assignments, values = [], []
        if has_schedule:
            assignments.extend(("weekly_schedule=?", "schedule_updated_by=?",
                                "schedule_updated_at=?"))
            values.extend((schedule_json, actor, now))
        if has_pause:
            paused = int(bool(doc["scan_paused"]))
            assignments.extend(("scan_paused=?", "scan_pause_by=?", "scan_pause_at=?"))
            values.extend((paused, actor if paused else None, now if paused else None))
            if not paused and row["scan_paused"]:
                assignments.append("scan_resume_at=?")
                values.append(now)
        assignments.append("updated_at=?")
        values.extend((now, mac))
        c.execute("UPDATE employees SET " + ",".join(assignments) + " WHERE mac=?", values)
        c.commit()
    _scan_policy_wake.set()
    applog.info("پایش کارکن تغییر کرد — فیلدهای %s، نقش %s",
                ",".join(k for k in ("weekly_schedule" if has_schedule else None,
                                     "scan_paused" if has_pause else None) if k), role)
    return True, ""


def remove_employee(mac) -> tuple[bool, str]:
    """Remove the employee and release its band atomically into inactive stock."""
    mac = _norm_mac(mac)
    if not _valid_mac(mac):
        return False, "invalid mac"
    with _lock:
        c = db()
        emp_row = c.execute("SELECT name FROM employees WHERE mac=?", (mac,)).fetchone()
        if emp_row is None:
            return False, "not found"
        emp_name = emp_row[0] or ""
        now = time.time()
        with c:
            c.execute("INSERT INTO band_registry(mac,label,note,created_at,updated_at,inactive_since) "
                      "VALUES(?, '', '', ?, ?, ?) ON CONFLICT(mac) DO UPDATE SET "
                      "inactive_since=excluded.inactive_since,updated_at=excluded.updated_at",
                      (mac, now, now, now))
            c.execute("DELETE FROM employees WHERE mac=?", (mac,))
            # MAC is the current assignment key; do not relabel an old person's
            # health/observation records as the next wearer of this band.
            for table in ("battery_alert_state", "health", "vitals", "events",
                          "bands", "band_observations", "manual_measurements"):
                c.execute("DELETE FROM " + table + " WHERE mac=?", (mac,))
    _delete_photos(mac)
    log(f"employee removed mac={mac} name={emp_name!r}")
    _scan_policy_wake.set()
    return True, ""


_ble_discovery_lock = threading.Lock()


def discover_bands_for_admin(actor: str) -> list[dict]:
    """Run a short local-adapter scan, never for a secondary administrator."""
    if not actor or get_role(actor) != "owner":
        raise PermissionError("forbidden")
    if not _ble_discovery_lock.acquire(blocking=False):
        raise RuntimeError("جست‌وجوی بلوتوث دیگری در حال اجراست؛ چند لحظه صبر کنید")
    try:
        from ble_discovery import discover_nearby
        return asyncio.run(discover_nearby())
    finally:
        _ble_discovery_lock.release()


def employees_list() -> list[dict]:
    """دفتر خام کارکنان — بدون ادغام دادهٔ زنده (برای API)."""
    with _lock:
        rows = db().execute("SELECT * FROM employees ORDER BY name").fetchall()
    return [dict(r) for r in rows]


# ─────────────────── عکس پرسنلی — ذخیره روی دیسک، سرو با HTTP ───────────────────

_PHOTO_MIME = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
_PHOTO_MAGIC = {
    "jpg": lambda b: b[:3] == b"\xff\xd8\xff",
    "png": lambda b: b[:8] == b"\x89PNG\r\n\x1a\n",
    "webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP",
}


def _photo_stem(mac: str) -> str:
    return mac.replace(":", "-")



def _delete_photos(mac: str) -> None:
    """عکس یک مچ‌بند را از پایگاه داده پاک می‌کند."""
    conn = db()
    try:
        conn.execute("DELETE FROM employee_photos WHERE mac=?", (_norm_mac(mac),))
        conn.commit()
    except sqlite3.Error:
        pass


def _store_photo(mac: str, data_uri: str) -> tuple[bool, str]:
    """ذخیرهٔ عکس از data URI — (ok، خطا یا نام فایل ذخیره‌شده)."""
    try:
        head, _, b64 = data_uri.partition(",")
        mime = head.split(";", 1)[0][len("data:"):].strip().lower()
        ext = _PHOTO_MIME.get(mime)
        if not ext or not b64:
            return False, "bad photo"
        raw = base64.b64decode(b64.strip(), validate=True)
    except Exception:
        return False, "bad photo"
    if len(raw) > PHOTO_MAX_BYTES:
        return False, "photo too large"
    if not _PHOTO_MAGIC[ext](raw):
        return False, "bad photo"
    fname = f"{_photo_stem(mac)}.{ext}"
    conn = db()
    try:
        # یک ردیف برای هر کارکن؛ فرمت قبلی (مثلاً png) با همین ردیف جایگزین می‌شود.
        conn.execute("INSERT OR REPLACE INTO employee_photos(mac,ext,data,updated_at)"
                     " VALUES(?,?,?,?)",
                     (_norm_mac(mac), ext, sqlite3.Binary(raw), time.time()))
        conn.commit()
    except sqlite3.Error:
        return False, "photo save failed"
    return True, fname



def _import_legacy_photos(conn) -> None:
    """یک‌بار: عکس‌های فایلی نسخه‌های قبلی را وارد پایگاه داده می‌کند.

    بعد از این، برنامه هیچ پوشهٔ عکسی لازم ندارد؛ فایل‌های قدیمی دست‌نخورده می‌مانند.
    """
    legacy = os.path.join(os.path.dirname(DB_PATH), "photos")
    try:
        rows = conn.execute("SELECT mac, photo FROM employees"
                            " WHERE photo IS NOT NULL AND photo != ''").fetchall()
    except sqlite3.Error:
        return
    for mac, fname in rows:
        fname = str(fname)
        ext = fname.rsplit(".", 1)[-1].lower()
        if ext not in _PHOTO_MIME.values():
            continue
        if conn.execute("SELECT 1 FROM employee_photos WHERE mac=?", (mac,)).fetchone():
            continue
        try:
            with open(os.path.join(legacy, os.path.basename(fname)), "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        if len(raw) > PHOTO_MAX_BYTES or not _PHOTO_MAGIC.get(ext, lambda b: False)(raw):
            continue
        conn.execute("INSERT INTO employee_photos(mac,ext,data,updated_at) VALUES(?,?,?,?)",
                     (mac, ext, sqlite3.Binary(raw), time.time()))
    conn.commit()


def get_photo(mac) -> tuple[bytes, str] | None:
    """عکس پرسنلی کارکن از پایگاه داده — (بایت، نوع محتوا) یا None."""
    mac = _norm_mac(mac)
    with _lock:
        row = db().execute("SELECT ext, data FROM employee_photos WHERE mac=?",
                           (mac,)).fetchone()
    if row is None:
        return None
    mime = {"jpg": "image/jpeg", "png": "image/png",
            "webp": "image/webp"}.get(str(row["ext"] or ""), "application/octet-stream")
    return bytes(row["data"]), mime


def upsert_band(doc: dict) -> tuple[bool, str]:
    """ثبت/ویرایش مچ‌بند در دفتر — ویرایش جزئی مثل کارکنان."""
    doc = dict(doc or {})
    mac = _norm_mac(doc.get("mac"))
    if not _valid_mac(mac):
        return False, "invalid mac"
    now = time.time()
    with _lock:
        c = db()
        row = c.execute("SELECT * FROM band_registry WHERE mac=?",
                        (mac,)).fetchone()

        def pick(key: str) -> str:
            if key in doc:
                return str(doc.get(key) or "").strip()
            return str((row[key] if row is not None else "") or "").strip()

        label, note = pick("label"), pick("note")
        c.execute(
            "INSERT INTO band_registry(mac,label,note,created_at,updated_at) "
            "VALUES(?,?,?,?,?) ON CONFLICT(mac) DO UPDATE SET "
            "label=excluded.label, note=excluded.note, "
            "updated_at=excluded.updated_at",
            (mac, label, note, now, now))
        c.commit()
    log(f"band saved mac={mac} label={label!r}")
    return True, ""


def remove_band(mac) -> tuple[bool, str]:
    """حذف مچ‌بند از دفتر — اگر به کارکنی تخصیص دارد، رد می‌شود."""
    mac = _norm_mac(mac)
    if not _valid_mac(mac):
        return False, "invalid mac"
    with _lock:
        c = db()
        emp = c.execute("SELECT name FROM employees WHERE mac=?",
                        (mac,)).fetchone()
        if emp is not None:
            return False, "assigned"
        band_row = c.execute("SELECT label FROM band_registry WHERE mac=?", (mac,)).fetchone()
        band_label = (band_row[0] if band_row is not None else "") or ""
        cur = c.execute("DELETE FROM band_registry WHERE mac=?", (mac,))
        c.commit()
    if cur.rowcount == 0:
        return False, "not found"
    log(f"band removed mac={mac} label={band_label!r}")
    return True, ""


def bands_list() -> list[dict]:
    """دفتر خام مچ‌بندها — بدون ادغام دادهٔ زنده (برای API)."""
    with _lock:
        rows = db().execute(
            "SELECT * FROM band_registry ORDER BY label, mac").fetchall()
    return [dict(r) for r in rows]


# ─────────────── تعاریف پایه — شرکت (با زیرشرکت)، واحد، خط، سمت ───────────────
# فهرست‌های پیش‌تعریف برای فرم کارکن. مقدار ذخیره‌شده روی کارکن متن است؛
# اینجا فقط گزینه‌های پیشنهادی نگهداری می‌شوند. شرکت می‌تواند والد داشته
# باشد (زیرشرکت‌ها زیر همان والد گروه می‌شوند).


def upsert_catalog(doc: dict) -> tuple[bool, str]:
    """افزودن/ویرایش یک تعریف پایه — id برای ویرایش، نبودش برای افزودن."""
    doc = dict(doc or {})
    kind = str(doc.get("kind") or "").strip()
    name = str(doc.get("name") or "").strip()
    if kind not in CATALOG_KINDS:
        return False, "invalid kind"
    if not name:
        return False, "name required"
    parent_id = None
    if doc.get("parent_id") not in (None, "", 0, "0"):
        try:
            parent_id = int(str(doc.get("parent_id")))
        except (TypeError, ValueError):
            return False, "invalid parent"
    now = time.time()
    with _lock:
        c = db()
        cid = doc.get("id")
        if cid in (None, "", 0, "0"):
            dup = c.execute(
                "SELECT id FROM catalogs WHERE kind=? AND name=? AND "
                "COALESCE(parent_id,0)=COALESCE(?,0)",
                (kind, name, parent_id)).fetchone()
            if dup:
                return False, "duplicate"
            cur = c.execute(
                "INSERT INTO catalogs(kind,name,parent_id,created_at,updated_at) "
                "VALUES(?,?,?,?,?)", (kind, name, parent_id, now, now))
            c.commit()
            new_id = cur.lastrowid
        else:
            try:
                cid = int(cid)
            except (TypeError, ValueError):
                return False, "invalid id"
            row = c.execute("SELECT * FROM catalogs WHERE id=?",
                            (cid,)).fetchone()
            if row is None:
                return False, "not found"
            if parent_id == cid:
                return False, "invalid parent"
            dup = c.execute(
                "SELECT id FROM catalogs WHERE kind=? AND name=? AND id!=? AND "
                "COALESCE(parent_id,0)=COALESCE(?,0)",
                (kind, name, cid, parent_id)).fetchone()
            if dup:
                return False, "duplicate"
            c.execute("UPDATE catalogs SET name=?, parent_id=?, updated_at=? "
                      "WHERE id=?", (name, parent_id, now, cid))
            c.commit()
            new_id = cid
    log(f"catalog saved kind={kind} id={new_id} name={name!r}")
    return True, ""


def remove_catalog(cid) -> tuple[bool, str]:
    """حذف یک تعریف پایه — والدی که زیرمجموعه دارد حذف نمی‌شود."""
    try:
        cid = int(cid)
    except (TypeError, ValueError):
        return False, "invalid id"
    with _lock:
        c = db()
        row = c.execute("SELECT * FROM catalogs WHERE id=?", (cid,)).fetchone()
        if row is None:
            return False, "not found"
        kids = c.execute("SELECT COUNT(*) FROM catalogs WHERE parent_id=?",
                         (cid,)).fetchone()[0]
        if kids:
            return False, "has children"
        c.execute("DELETE FROM catalogs WHERE id=?", (cid,))
        c.commit()
    log(f"catalog removed id={cid}")
    return True, ""


def catalogs_list() -> dict:
    """تعاریف پایه به تفکیک نوع — خوراک فرم کارکن و بخش «تعاریف پایه»."""
    with _lock:
        rows = db().execute(
            "SELECT * FROM catalogs ORDER BY kind, name").fetchall()
    out = {kind: [] for kind in CATALOG_KINDS}
    for r in rows:
        out.setdefault(r["kind"], []).append(dict(r))
    return out


# ─────────────── دفتر گیت‌وی‌ها — تعریف، منطقه و چیدمان روی نقشه ───────────────
# نگاشت گیت‌وی فیزیکی ↔ نقطهٔ نقشه: کلید = شناسهٔ گیت‌وی (همان که در
# config.json برد می‌آید و در موضوع MQTT می‌نشیند؛ نمونه: gw-test-1). گیت‌وی
# پیشنهادی دیگر نداریم؛ هر گیت‌وی تعریف‌شده نصب‌شده است. موقعیت x/y نسبی است —
# ۰..۱ از چپ/بالا؛ نبودشان یعنی «هنوز روی نقشه چیده نشده».

_GW_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
GW_KINDS = ("installed",)
_POS_UNSET = object()  # نگهبان «دست نزن» برای x/y


def _norm_gw(raw) -> str:
    """یکسان‌سازی شناسهٔ گیت‌وی — حروف کوچک، فاصله → خط تیره."""
    return str(raw or "").strip().lower().replace(" ", "-")


def _valid_gw(s: str) -> bool:
    return bool(_GW_RE.match(s))


def _next_gw_id(c: sqlite3.Connection) -> str:
    """شناسهٔ تازهٔ خودکار gw-۱، gw-۲… — کوچک‌ترین شمارهٔ بلااستفاده."""
    used = {r[0] for r in c.execute("SELECT gw FROM gateway_registry")}
    n = 1
    while f"gw-{n}" in used:
        n += 1
    return f"gw-{n}"


def _pos_of(doc: dict, key: str):
    """x/y از درخواست — _POS_UNSET یعنی دست نزن؛ None یعنی پاک کن؛ عدد ۰..۱."""
    if key not in doc:
        return _POS_UNSET
    raw = doc.get(key)
    if raw in ("", None):
        return None
    val = float(raw)  # TypeError/ValueError بالادست به «موقعیت نامعتبر» تبدیل می‌شود
    if not (0.0 <= val <= 1.0):
        raise ValueError("position range")
    return val


def upsert_gateway(doc: dict) -> tuple[bool, str]:
    """ثبت/ویرایش گیت‌وی در دفتر — ویرایش جزئی مثل بقیهٔ دفترها.

    شناسهٔ خالی = ساخت خودکار (gw-۱، gw-۲…). x/y نسبی ۰..۱ ذخیره می‌شوند؛
    رشتهٔ خالی برای x/y یعنی «برداشتن از نقشه»، نبودنشان یعنی دست‌نزدن.
    """
    doc = dict(doc or {})
    try:
        x_new, y_new = _pos_of(doc, "x"), _pos_of(doc, "y")
        fx_new, fy_new = _pos_of(doc, "fx"), _pos_of(doc, "fy")
    except (TypeError, ValueError):
        return False, "invalid position"
    kind_new = None  # None یعنی دست نزن
    if "kind" in doc:
        kind_new = str(doc.get("kind") or "").strip() or "installed"
        if kind_new not in GW_KINDS:
            return False, "invalid kind"

    now = time.time()
    with _lock:
        c = db()
        gw = _norm_gw(doc.get("gw"))
        row = None
        if gw:
            if not _valid_gw(gw):
                return False, "invalid gw"
            row = c.execute("SELECT * FROM gateway_registry WHERE gw=?",
                            (gw,)).fetchone()
        else:
            gw = _next_gw_id(c)

        def pick(key: str) -> str:
            if key in doc:
                return str(doc.get(key) or "").strip()
            return str((row[key] if row is not None else "") or "").strip()

        label = pick("label") or gw  # نام خالی = خود شناسه
        # ردیف قدیمی «پیشنهادی» بدون تغییر نوع، همان نوع قبلی را نگه می‌دارد (روی نقشه نمی‌آید)
        kind = kind_new or str((row["kind"] if row is not None else "") or "") or "installed"
        x_val = (row["x"] if row is not None else None) if x_new is _POS_UNSET else x_new
        y_val = (row["y"] if row is not None else None) if y_new is _POS_UNSET else y_new
        fx_val = (row["fx"] if row is not None else None) if fx_new is _POS_UNSET else fx_new
        fy_val = (row["fy"] if row is not None else None) if fy_new is _POS_UNSET else fy_new
        mac = pick("mac").lower()
        # پرچم سنسور دما/رطوبت — نبودنش در سند یعنی «دست نزن» و مقدار قبلی می‌ماند
        if "has_dht" in doc:
            raw_dht = doc.get("has_dht")
            if type(raw_dht) is bool:
                has_dht = 1 if raw_dht else 0
            elif raw_dht in (0, 1):
                has_dht = int(raw_dht)
            else:
                return False, "invalid has_dht"
        else:
            has_dht = int(row["has_dht"]) if (row is not None and row["has_dht"] is not None) else 0
        flags = {}
        for key, default in (("has_gas", 0), ("gas_enabled", 1), ("relay_enabled", 0)):
            if key in doc:
                raw = doc.get(key)
                if isinstance(raw, bool) or raw in (0, 1):
                    flags[key] = 1 if raw else 0
                else:
                    return False, f"invalid {key}"
            else:
                flags[key] = (int(row[key]) if (row is not None and row[key] is not None) else default)
        # افست دما (±۷۰) / رطوبت (±۱۰) — نبودنش یعنی دست‌نزن؛ خارج از بازه یا غیرعدد رد می‌شود
        offsets = {}
        for key in ("temp_offset", "humidity_offset"):
            if key in doc:
                offsets[key] = _calib_offset(doc.get(key), key)
                if offsets[key] is None:
                    return False, f"invalid {key}"
            else:
                offsets[key] = (float(row[key] or 0.0)
                                if (row is not None and row[key] is not None) else 0.0)
        c.execute(
            "INSERT INTO gateway_registry(gw,label,zone,kind,x,y,fx,fy,note,mac,has_dht,"
            "temp_offset,humidity_offset,has_gas,gas_enabled,relay_enabled,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(gw) DO UPDATE SET label=excluded.label, "
            "zone=excluded.zone, kind=excluded.kind, x=excluded.x, y=excluded.y, "
            "fx=excluded.fx, fy=excluded.fy, "
            "note=excluded.note, mac=excluded.mac, has_dht=excluded.has_dht, "
            "temp_offset=excluded.temp_offset, humidity_offset=excluded.humidity_offset, "
            "has_gas=excluded.has_gas, gas_enabled=excluded.gas_enabled, "
            "relay_enabled=excluded.relay_enabled, updated_at=excluded.updated_at",
            (gw, label, pick("zone"), kind, x_val, y_val, fx_val, fy_val, pick("note"), mac, has_dht,
             offsets["temp_offset"], offsets["humidity_offset"],
             flags["has_gas"], flags["gas_enabled"], flags["relay_enabled"], now, now))
        if flags["relay_enabled"]:
            # یک رلهٔ آژیر در کل سیستم: گیت‌وی تازه، بقیه را خاموش می‌کند
            c.execute("UPDATE gateway_registry SET relay_enabled=0 WHERE gw<>? AND relay_enabled=1", (gw,))
        c.commit()
    log(f"gateway saved gw={gw} label={label!r}")
    if fx_new is not _POS_UNSET or fy_new is not _POS_UNSET:
        log(f"gateway fullscreen position gw={gw} fx={fx_val} fy={fy_val}")
    _scan_policy_wake.set()
    return True, ""


def remove_gateway(gw) -> tuple[bool, str]:
    """حذف گیت‌وی از دفتر — اگر دوباره در شبکه دیده شود، «تعریف‌نشده» می‌ماند."""
    gw = _norm_gw(gw)
    if not _valid_gw(gw):
        return False, "invalid gw"
    with _lock:
        c = db()
        cur = c.execute("DELETE FROM gateway_registry WHERE gw=?", (gw,))
        c.commit()
    if cur.rowcount == 0:
        return False, "not found"
    log(f"gateway removed gw={gw}")
    _scan_policy_wake.set()
    return True, ""


_LEGACY_HIDDEN_LOGGED = False


def _is_listed_gateway_row(row) -> bool:
    """فقط گیت‌وی‌های نصب‌شده نشان داده می‌شوند.

    ردیف‌های قدیمیِ «پیشنهادی» در دیتابیس می‌مانند (حذف نمی‌شوند) ولی دیگر
    در فهرست، نقشه یا API ظاهر نمی‌شوند.
    """
    global _LEGACY_HIDDEN_LOGGED
    if str(row["kind"] or "") == "installed":
        return True
    if not _LEGACY_HIDDEN_LOGGED:
        _LEGACY_HIDDEN_LOGGED = True
        log(f"gateways: legacy non-installed row hidden gw={row['gw']!r} kind={row['kind']!r}")
    return False


def gateways_registry_list() -> list[dict]:
    """دفتر گیت‌وی‌ها — بدون ادغام وضعیت زنده (برای API). ردیف‌های قدیمی پیشنهادی حذف می‌شوند."""
    with _lock:
        rows = db().execute(
            "SELECT * FROM gateway_registry ORDER BY created_at, gw").fetchall()
    return [dict(r) for r in rows if _is_listed_gateway_row(r)]


STAFF_BALE_GROUPS = ("hse", "supervisor", "shift_leader")


def _staff_bale_targets(c: sqlite3.Connection) -> list[dict]:
    """سرپرست، HSE و سرشیفتی که شناسهٔ بله دارند: [{email, id}] برای ارسال هشدار."""
    out, seen = [], set()
    for row in c.execute(
            "SELECT name,bale_id FROM employees WHERE bale_id>0 AND staff_group IN (?,?,?)",
            STAFF_BALE_GROUPS).fetchall():
        if row["bale_id"] in seen:
            continue
        seen.add(row["bale_id"])
        out.append({"email": row["name"] or "", "id": int(row["bale_id"])})
    return out


_UNREGISTERED_LOGGED: set[str] = set()


def _log_unregistered_once(gw: str, source: str) -> None:
    """یک بار در هر اجرا ثبت می‌کند که گیت‌وی تعریف‌نشده پنهان مانده."""
    if gw in _UNREGISTERED_LOGGED:
        return
    _UNREGISTERED_LOGGED.add(gw)
    log(f"gateways: unregistered {source} gateway hidden gw={gw!r}")


def _gateways_view(c: sqlite3.Connection, now: float) -> list[dict]:
    """ادغام دفتر گیت‌وی‌ها با وضعیت زنده — خوراک بخش «گیت‌وی‌ها» و نقشه.

    ردیف‌های دفتر با وضعیت زنده (آنلاین، نسخهٔ فریم‌ور، آخرین تماس، IP)
    غنی می‌شوند. گیت‌وی‌های تعریف‌نشده (زنده یا دیده‌شده در شبکه) برنمی‌گردند،
    چون هر پیام وضعیت یا اسکن شبکه آن‌ها را دوباره می‌آورد.
    """
    live = {r["gw"]: r for r in c.execute("SELECT * FROM gateways")}
    network = {r["gw"]: r for r in c.execute(
        "SELECT * FROM network_gateway_observations WHERE seen_at BETWEEN ? AND ?",
        (now - GATEWAY_DISCOVERY_TTL, now))}
    reg = c.execute(
        "SELECT * FROM gateway_registry ORDER BY created_at, gw").fetchall()
    rows = []
    for r in reg:
        if not _is_listed_gateway_row(r):
            continue
        gw = r["gw"]
        lv = live.pop(gw, None)
        age = (now - lv["last_seen"]) if (lv is not None and lv["last_seen"]) else None
        rows.append({
            "gw": gw, "label": r["label"], "zone": r["zone"], "kind": r["kind"],
            "mac": r["mac"], "x": r["x"], "y": r["y"], "fx": r["fx"], "fy": r["fy"],
            "note": r["note"], "registered": True,
            "has_dht": bool(r["has_dht"]),
            "has_gas": bool(r["has_gas"]),
            "gas_enabled": bool(r["gas_enabled"]),
            "relay_enabled": bool(r["relay_enabled"]),
            "gas_detected": _gas_detected(lv, bool(r["has_gas"]), bool(r["gas_enabled"]), now),
            "live": lv is not None,
            "online": bool(lv is not None and age is not None
                           and 0 <= age <= GATEWAY_ONLINE_TTL),
            "fw": lv["fw"] if lv is not None else None,
            "ip": lv["ip"] if lv is not None else None,
            "adv_seen": lv["adv_seen"] if lv is not None else None,
            "last_seen": _iso(lv["last_seen"]) if lv is not None else None,
            "age_s": round(age, 1) if age is not None else None,
            **_calibration_fields(lv, r["temp_offset"], r["humidity_offset"]),
        })
    for gw in sorted(live):
        _log_unregistered_once(gw, "live")
    for row in rows:
        observation = network.pop(row["gw"], None)
        if observation is not None:
            row.update(_gateway_network_fields(observation))
    for gw in sorted(network):
        _log_unregistered_once(gw, "network")
    return rows


def _gateway_network_fields(observation: sqlite3.Row) -> dict:
    # The network interface MAC can differ from the serial provisioning identity.
    return {"network_seen": True, "network_ip": observation["ip"],
            "network_mac": observation["mac"], "network_fw": observation["fw"],
            "network_transport": observation["transport"],
            "network_mqtt_connected": bool(observation["mqtt_connected"]),
            "network_seen_at": _iso(observation["seen_at"])}


# ───────── آمادهسازی گیتوی — وایفای و آدرس سیستم ─────────
# خوراک صفحهٔ «آمادهسازی گیتوی»: ssid (و اختیاری رمز) وایفای همین سیستم +
# پیشنهاد آدرس MQTT که گیتوی تازه باید بشناسد. همه‌چیز «بهترین تلاش» است —
# نبود ابزار سیستمی یعنی رشتهٔ خالی، نه خطا.


def _child_process_options() -> dict:
    """Keep CLI children quiet in a windowed Windows bundle."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _run_cmd(args: list[str], timeout: float = 8.0) -> str | None:
    """اجرای یک فرمان سیستمی کوتاه — متن یا None؛ هرگز استثنا نمی‌دهد."""
    try:
        res = subprocess.run(args, capture_output=True, timeout=timeout,
                             **_child_process_options())
        return (res.stdout or b"").decode("utf-8", errors="replace")
    except Exception:
        return None


def _current_wifi() -> dict:
    """ssid/رمز وایفای فعال سیستم — nmcli روی لینوکس، netsh روی ویندوز."""
    ssid, psk, source = "", "", ""
    if sys.platform.startswith("win"):
        out = _run_cmd(["netsh", "wlan", "show", "interfaces"])
        if out:
            for line in out.splitlines():
                line = line.strip()
                if line.startswith("SSID") and not line.startswith("BSSID") \
                        and ":" in line:
                    ssid = line.split(":", 1)[1].strip()
                    break
        if ssid:
            source = "netsh"
            prof = _run_cmd(["netsh", "wlan", "show", "profile",
                             f"name={ssid}", "key=clear"])
            if prof:
                for line in prof.splitlines():
                    line = line.strip()
                    if line.startswith("Key Content") and ":" in line:
                        psk = line.split(":", 1)[1].strip()
                        break
    else:
        # مسیر سریع و بدون اسکن: «nmcli dev wifi» برای فهرست شبکهها اسکن
        # زنده میزند و چند ثانیه طول میکشد — با تایمآوت ۴ ثانیهای اپ
        # بیمعنی بود. بهجایش: دستگاه وایفای متصل از dev status + SSID از
        # iw (netlink).
        iface = ""
        dev = _run_cmd(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE",
                        "dev", "status"])
        if dev:
            for line in dev.splitlines():
                parts = line.rsplit(":", 2)
                if len(parts) == 3 and parts[1] == "wifi" \
                        and parts[2] == "connected":
                    iface = parts[0]
                    break
        if iface:
            source = "nmcli"
            link = _run_cmd(["iw", "dev", iface, "link"])
            if link:
                for line in link.splitlines():
                    line = line.strip()
                    if line.startswith("SSID:"):
                        ssid = line.split(":", 1)[1].strip()
                        break
            if not ssid:  # ابزار iw نبود — نام پروفایل اتصال فعال
                gen = _run_cmd(["nmcli", "-t", "-g", "GENERAL.CONNECTION",
                                "dev", "show", iface])
                ssid = (gen or "").strip()
            conn = _run_cmd(["nmcli", "-t", "-f", "NAME,TYPE,ACTIVE",
                             "connection", "show", "--active"])
            name = ""
            if conn:
                for line in conn.splitlines():
                    if ":802-11-wireless:yes" in line:
                        name = line.split(":", 1)[0]
                        break
            if name:
                psk = (_run_cmd(["nmcli", "-s", "-g",
                                 "802-11-wireless-security.psk",
                                 "connection", "show", name]) or "").strip()
    return {"ssid": ssid, "pass": psk, "source": source}


def _host_ip_candidates() -> list[dict]:
    """آدرس‌های IPv4 محلی این سیستم — حدس آدرس وصل‌شدن گیتوی‌ها."""
    cands: list[dict] = []
    if sys.platform.startswith("win"):
        out = _run_cmd(["powershell", "-NoProfile", "-Command",
                        "Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress,PrefixLength | ConvertTo-Json -Compress"])
        try:
            rows = json.loads(out or "[]")
            if isinstance(rows, dict):
                rows = [rows]
            for row in rows:
                ip = str(row.get("IPAddress", ""))
                if ip and not ip.startswith("127.") and ip != "0.0.0.0":
                    cands.append({"iface": str(row.get("InterfaceAlias", "")),
                                  "ip": ip, "prefix": str(row.get("PrefixLength", ""))})
        except (ValueError, TypeError, AttributeError):
            pass
        out = None
    else:
        out = _run_cmd(["ip", "-o", "-4", "addr", "show"])
    if out:
        for line in out.splitlines():
            parts = line.split()
            try:
                iface = parts[1].rstrip(":")
                addr = parts[3]
                ip, prefix = addr.split("/", 1)
            except (IndexError, ValueError):
                continue
            if iface == "lo" or ip.startswith("127."):
                continue
            cands.append({"iface": iface, "ip": ip, "prefix": prefix})
    # مسیر پیش‌فرض — کارساز روی همهٔ OSها (از جمله ویندوز)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127.") and all(c["ip"] != ip for c in cands):
            cands.append({"iface": "default", "ip": ip, "prefix": ""})
    except Exception:
        pass
    return cands


def _suggest_mqtt_host(cands: list[dict]) -> str:
    """آدرسی که این سیستم از دید گیتوی دارد — هم‌سابنتِ گیتوی‌های زندهٔ اخیر."""
    try:
        with _lock:
            rows = db().execute(
                "SELECT ip FROM gateways WHERE ip IS NOT NULL AND last_seen > ? "
                "ORDER BY last_seen DESC LIMIT 5",
                (time.time() - 3600,)).fetchall()
    except Exception:
        rows = []
    for r in rows:
        gw_ip = str(r["ip"] or "")
        if gw_ip.count(".") != 3:
            continue
        net = gw_ip.rsplit(".", 1)[0]
        for c in cands:
            if c["ip"].rsplit(".", 1)[0] == net:
                return c["ip"]
    for c in cands:
        if c.get("iface") == "default":
            return c["ip"]
    return cands[0]["ip"] if cands else ""


def netinfo(include_pass: bool = False) -> dict:
    """وای‌فای سیستم + پیشنهاد آدرس MQTT برای صفحهٔ آماده‌سازی گیتوی."""
    wifi = _current_wifi()
    cands = _host_ip_candidates()
    doc = {
        "ok": True,
        "hostname": socket.gethostname(),
        "ssid": wifi["ssid"],
        "wifi_source": wifi["source"],
        "mqtt_host": _suggest_mqtt_host(cands),
        "mqtt_port": MQTT_PORT,
        "candidates": cands,
    }
    if include_pass:
        doc["pass"] = wifi["pass"]
    return doc


def _decode_spo2(spo2_raw) -> int | None:
    """اکسیژن خون از نخستین بایت فریم خام (0A,B2) — همان قاعدهٔ SDK خود اپ."""
    for raw in spo2_raw or []:
        try:
            first = int(str(raw).split(":", 1)[1][0:2], 16)
        except Exception:
            continue
        if 70 <= first <= 100:
            return first
    return None


def _gateway_online(c, gw: str, now: float) -> bool:
    row = c.execute("SELECT last_seen FROM gateways WHERE gw=?", (gw,)).fetchone()
    return (row is not None and bool(row["last_seen"])
            and 0 <= now - row["last_seen"] <= GATEWAY_ONLINE_TTL)


def _any_gateway_online(c, now: float) -> bool:
    return any(bool(r["last_seen"]) and 0 <= now - r["last_seen"] <= GATEWAY_ONLINE_TTL
               for r in c.execute("SELECT last_seen FROM gateways"))


SPO2_DISPLAY_MIN = 92


def _spo2_display(c: sqlite3.Connection, mac: str, latest) -> int | None:
    """اکسیژن برای نمایش روی کارت: مقدار زیر ۹۲ نمایش داده نمی‌شود و همان
    مقدار قابل‌نمایش قبلی می‌ماند تا دوباره ۹۲ یا بالاتر بیاید.

    فقط نمایش است؛ هشدارها و وضعیت کارکن با همان مقدار واقعی (vitals.spo2)
    کار می‌کنند.
    """
    if latest is None:
        return None
    try:
        value = int(latest)
    except (TypeError, ValueError):
        return None
    if value >= SPO2_DISPLAY_MIN:
        return value
    for r in c.execute(
            "SELECT spo2_raw FROM vitals WHERE mac=? AND spo2_raw IS NOT NULL "
            "AND spo2_raw != '[]' ORDER BY ts DESC, id DESC LIMIT 100", (mac,)):
        try:
            raw = json.loads(r["spo2_raw"] or "[]")
        except (TypeError, ValueError):
            continue
        prior = _decode_spo2(raw)
        if prior is not None and prior >= SPO2_DISPLAY_MIN:
            return prior
    return None


def _no_data_state(c, mac: str, now: float, floor: float, minutes: float) -> tuple[bool, bool]:
    """(بی‌داده، بی‌ارتباط) برای مچ‌بند کارکنی که باید پایش شود.

    ساعت بی‌داده از آخرین اندازه‌گیری موفق یا شروع شیفت فعلی (هرکدام دیرتر) می‌شمارد.
    اگر گیت‌وی آخرین دیدِ مچ‌بند (یا هیچ گیت‌وی‌ای) گزارش نداده باشد، «بی‌ارتباط» است.
    """
    row = c.execute("SELECT ts FROM health WHERE mac=? AND state='done' AND n>0 "
                    "ORDER BY ts DESC,id DESC LIMIT 1", (mac,)).fetchone()
    since = max(row["ts"] if row else 0.0, floor or 0.0)
    if now - since <= minutes * 60:
        return False, False
    band = c.execute("SELECT gw FROM bands WHERE mac=?", (mac,)).fetchone()
    if band is not None and band["gw"]:
        silent = not _gateway_online(c, band["gw"], now)
    else:
        silent = not _any_gateway_online(c, now)
    return True, silent


def _prior_readings(c, mac: str, floor: float, health_done: bool) -> dict:
    """خوانش موفق قبلی ضربان و اکسیژن در همین شیفت — برای تأیید هشدار."""
    prior = {"avg": None, "spo2": None}
    rows = [r for r in c.execute(
        "SELECT ts, avg FROM health WHERE mac=? AND state='done' AND n>0 "
        "ORDER BY ts DESC,id DESC LIMIT 2", (mac,)) if r["ts"] >= (floor or 0.0)]
    if health_done and len(rows) >= 2:
        prior["avg"] = rows[1]["avg"]
    spo2_vals = []
    for r in c.execute(
            "SELECT spo2_raw FROM vitals WHERE mac=? AND ts>=? AND spo2_raw IS NOT NULL "
            "AND spo2_raw != '[]' ORDER BY ts DESC,id DESC LIMIT 20", (mac, floor or 0.0)):
        try:
            raw = json.loads(r["spo2_raw"] or "[]")
        except (TypeError, ValueError):
            continue
        value = _decode_spo2(raw)
        if value is not None:
            spo2_vals.append(value)
            if len(spo2_vals) == 2:
                break
    if len(spo2_vals) == 2:
        prior["spo2"] = spo2_vals[1]
    return prior


def _repeats(value, met) -> bool:
    """خوانش قبلی وقتی همان شرط را داشته باشد، تکرار تأییدکننده است."""
    return value is not None and bool(met(value))


# کدهایی که فقط اطلاع‌اند و وضعیت کارکن را هشدار نمی‌کنند
_INFO_ISSUES = {"measure_retry"}


def _employee_status(present: bool, health: dict | None, vitals: dict | None,
                     th: dict | None = None, *, prior: dict | None = None,
                     no_data: bool = False, gateway_silent: bool = False,
                     attempt: dict | None = None,
                     max_attempts: int = MEASURE_ATTEMPTS_DEFAULT,
                     before_due: bool = False):
    """وضعیت کارکن از دادهٔ واقعی — (status، فهرست کدهای مشکل).

    off = مچ‌بند در دید هیچ گیت‌ویی نیست؛ warn/danger از ضربان، اکسیژن،
    باتری و وضعیت اندازه‌گیری می‌آید. «قرمز فقط برای وضعیت اضطراری».

    prior = خوانش موفق قبلی {avg, spo2}: ضربان و اکسیژن وقتی «تأیید شده» هستند
    که خوانش قبلی هم همان شرط را داشته باشد؛ وگرنه کد «…_unconfirmed».
    وضعیت اضطراری همیشه قرمز می‌ماند، فقط برچسب تأیید نشده می‌گیرد.
    باتری از battery_alerts می‌آید و منطق تأیید جدا ندارد.
    no_data / gateway_silent: بی‌داده، یا بی‌ارتباط (گیت‌وی گزارش نداده).
    attempt = آخرین تلاش {attempt, result}: تلاش ناموفقِ پیش از رسیدن به
    سقف تلاش‌ها (max_attempts) هیچ موردی به issues اضافه نمی‌کند و کارت
    کارکن عادی می‌ماند؛ فقط «از دید خارج شد» (lost) ثبت می‌شود.
    """
    th = th or THRESHOLD_DEFAULTS
    issues: list[str] = []
    if gateway_silent:
        issues.append("gateway_silent")
    elif no_data and not before_due:
        # تا نوبت بعدی تلاش اسکن (last scan + health interval) هشدار بی‌داده
        # نمایش داده نمی‌شود؛ بعد از آن، منطق قبلی (no_data_minutes) اعمال می‌شود.
        issues.append("no_data")
    if attempt:
        result = attempt.get("result")
        # تلاش‌های ناموفقِ میانی (پیش از رسیدن به سقف) هیچ نوشته‌ای روی کارت
        # کارکن یا داشبورد نمی‌گذارند؛ فقط «خارج شدن از دید» ثبت می‌شود.
        if result == "lost":
            issues.append("measure_lost")
    if not present:
        alarms = [i for i in issues if i not in _INFO_ISSUES]
        return ("warn" if alarms else "off"), issues
    prior = prior or {}
    prev_avg, prev_spo2 = prior.get("avg"), prior.get("spo2")
    avg = None
    if health and health.get("state") == "done" and health.get("n"):
        raw_avg = health.get("avg")
        if raw_avg is not None:
            try:
                avg = float(raw_avg)
            except (TypeError, ValueError):
                avg = None
    spo2 = (vitals or {}).get("spo2")
    battery = (vitals or {}).get("battery")
    if avg is not None and avg >= th["hr_warn_high"]:
        confirmed = _repeats(prev_avg, lambda v: v >= th["hr_warn_high"])
        issues.append("hr_high" if confirmed else "hr_high_unconfirmed")
    if avg is not None and avg <= th["hr_warn_low"]:
        confirmed = _repeats(prev_avg, lambda v: v <= th["hr_warn_low"])
        issues.append("hr_low" if confirmed else "hr_low_unconfirmed")
    if spo2 is not None and spo2 <= th["spo2_warn"]:
        confirmed = _repeats(prev_spo2, lambda v: v <= th["spo2_warn"])
        issues.append("spo2_low" if confirmed else "spo2_low_unconfirmed")
    if battery is not None and battery <= th["battery_warn"]:
        issues.append("battery_low")
    if (health and health.get("state") == "done"
            and health.get("wearing") is False):
        issues.append("not_wearing")
    # تلاش ناموفق تا رسیدن به سقف فقط اطلاع است؛ هشدار measure_fail فقط برای شکست نهایی.
    retrying = bool(attempt and attempt.get("result") == "fail"
                    and isinstance(attempt.get("attempt"), int)
                    and 1 <= attempt["attempt"] < max_attempts)
    if (health and health.get("state") != "done" and not retrying
            and str(health.get("fail") or "none") != "none"):
        issues.append("measure_fail")
    danger = ((spo2 is not None and spo2 < th["spo2_danger"])
              or (avg is not None and avg >= th["hr_danger_high"])
              or (avg is not None and avg <= th["hr_danger_low"]))
    if danger:
        return "danger", issues
    alarms = [i for i in issues if i not in _INFO_ISSUES]
    return ("warn" if alarms else "ok"), issues


def _last_row(c: sqlite3.Connection, table: str, mac: str, now: float,
              extra: str = ""):
    """آخرین ردیف یک مچ‌بند، بدون محدودیت زمانی؛ فقط اگر دید مجاز باشد.

    کارت کارکن سن داده را جداگانه نشان می‌دهد، پس داده‌های قدیمی‌تر پاک نمی‌شوند.
    """
    if table not in ("health", "vitals"):
        raise ValueError(table)
    r = c.execute(f"SELECT * FROM {table} WHERE mac=? {extra} ORDER BY ts DESC LIMIT 1",
                  (mac,)).fetchone()
    if r is None or not _mac_data_visible(c, r["mac"], r["ts"], now):
        return None
    return r


def _employee_vitals(c: sqlite3.Connection, v, now: float) -> dict | None:
    """حیاتی‌های آخرین پنجرهٔ مچ‌بند — با پُر کردن اکسیژن/HRV از پنجرهٔ قبل.

    مثل بخش vitals در snapshot: پنجره‌های بدون مرحله نباید قرائت قبلی را
    پاک کنند.
    """
    if v is None:
        return None
    spo2_raw = json.loads(v["spo2_raw"] or "[]")
    hrv_raw = json.loads(v["hrv_raw"] or "[]")
    spo2_ack, hrv_ack = bool(v["spo2_ack"]), bool(v["hrv_ack"])
    readings_ts = v["ts"]
    if not (spo2_raw or hrv_raw or spo2_ack or hrv_ack):
        back = c.execute(
            "SELECT * FROM vitals WHERE gw=? AND mac=? AND "
            "(spo2_ack=1 OR hrv_ack=1 OR spo2_raw != '[]' OR hrv_raw != '[]') "
            "ORDER BY ts DESC LIMIT 1", (v["gw"], v["mac"])).fetchone()
        if back and _mac_data_visible(c, v["mac"], back["ts"], now):
            spo2_ack, hrv_ack = bool(back["spo2_ack"]), bool(back["hrv_ack"])
            spo2_raw = json.loads(back["spo2_raw"] or "[]")
            hrv_raw = json.loads(back["hrv_raw"] or "[]")
            readings_ts = back["ts"]
    return {
        "battery": v["battery"], "dev_fw": v["dev_fw"],
        "spo2": _decode_spo2(spo2_raw), "spo2_ack": spo2_ack,
        "hrv_ack": hrv_ack, "hrv_frames": len(hrv_raw),
        "ts": _iso(v["ts"]), "age_s": round(now - v["ts"], 1),
        "readings_age_s": round(now - readings_ts, 1),
    }


def _gateway_zone_map(c: sqlite3.Connection) -> dict:
    """نام منطقهٔ هر گیت‌وی: اول ثبت گیت‌وی، و اگر خالی بود، نامی که خود گیت‌وی گزارش کرده.

    گیت‌وی‌ای که در ثبت گیت‌وی‌ها منطقه ندارد، با نام منطقهٔ پیام وضعیتش نشان داده می‌شود.
    """
    zones = {r["gw"]: r["zone"] for r in c.execute(
        "SELECT gw, zone FROM gateways WHERE zone IS NOT NULL AND zone <> ''")}
    for r in c.execute("SELECT gw, zone FROM gateway_registry "
                       "WHERE kind='installed' AND zone IS NOT NULL AND zone <> ''"):
        zones[r["gw"]] = r["zone"]
    return zones


def _last_presence_map(c: sqlite3.Connection) -> dict:
    """آخرین دید ثبت‌شدهٔ هر مچ‌بند، حتی وقتی الان خارج از دید گیت‌وی‌هاست."""
    zones = _gateway_zone_map(c)
    out = {}
    for r in c.execute("SELECT mac,gw,rssi,seen_at FROM bands WHERE seen_at IS NOT NULL"):
        out[_norm_mac(r["mac"])] = {"gw": r["gw"], "zone": zones.get(r["gw"]),
                                    "rssi": r["rssi"], "seen_epoch": float(r["seen_at"])}
    return out


def _last_presence_view(entry, now: float) -> dict | None:
    if not entry:
        return None
    return {"gw": entry["gw"], "zone": entry["zone"], "rssi": entry["rssi"],
            "seen_at": _iso(entry["seen_epoch"]), "seen_epoch": entry["seen_epoch"],
            "age_s": round(now - entry["seen_epoch"], 1)}


def _scan_due(c: sqlite3.Connection, mac: str, now: float, interval: float,
              floor: float, no_data_minutes: float) -> float:
    """زمان نوبت بعدی تلاش اسکن مچ‌بند.

    آخرین ردیف سلامت (موفق یا ناموفق) + فاصلهٔ اندازه‌گیری؛ اگر هنوز هیچ ردیفی
    نیست، مثل قبل از مهلت «بی‌داده» شروع می‌شود. تا این زمان باید هشدار بی‌داده
    نمایش داده نشود.
    """
    row = c.execute("SELECT MAX(ts) AS ts FROM health WHERE mac=?", (mac,)).fetchone()
    last = row["ts"] if row is not None and row["ts"] else None
    if last is None:
        return (floor or 0.0) + no_data_minutes * 60
    return last + interval


def _failed_attempt_streak(c: sqlite3.Connection, mac: str, now: float) -> int:
    """تعداد ردیف‌های پیاپیِ اندازه‌گیری ناموفق این مچ‌بند (از تازه‌ترین به بالا).

    هر تلاش ناموفق در یک دور یک ردیف health می‌نویسد؛ پس شمارش پیاپیِ ردیف‌های
    ناموفق، شمارهٔ تلاشِ جاری است — مستقل از ترتیب رسیدنِ پیام‌های health و
    measure_attempt و مستقل از نسخهٔ فریم‌ور. تا رسیدن به سقف تلاش‌ها، شکست
    نهایی روی داشبورد/کارت نشان داده نمی‌شود.
    """
    streak = 0
    for r in c.execute("SELECT state FROM health WHERE mac=? AND ts>=? "
                       "ORDER BY ts DESC, id DESC", (mac, now - HEALTH_TTL)):
        if r["state"] == "done":
            break
        streak += 1
    return streak


def _employees_view(c: sqlite3.Connection, now: float) -> list[dict]:
    """ادغام دفتر کارکنان با دادهٔ زنده — خوراک بخش «کارکنان» برنامه.

    مبنای فهرست: همهٔ کارکنان ثبت‌شده + مچ‌بندهای ثبت‌نشدهٔ در دید.
    """
    reg = {r["mac"]: r for r in c.execute("SELECT * FROM employees")}
    breg = {r["mac"]: r for r in c.execute("SELECT mac, label FROM band_registry")}
    thresholds = _thresholds(c)
    max_attempts = _measure_attempts(c)
    last_map = _last_presence_map(c)
    seen = _fresh_bands(c, now)
    zones = _gateway_zone_map(c)
    health_latest = {}
    for r in c.execute("SELECT * FROM health WHERE ts >= ? ORDER BY ts DESC",
                       (now - HEALTH_TTL,)):
        if _mac_data_visible(c, r["mac"], r["ts"], now):
            health_latest.setdefault(r["mac"], r)
    # آخرین اندازه‌گیری موفق ضربان و آخرین باتری ثبت‌شده: حتی اگر اندازه‌گیری
    # بعدی ناموفق باشد، کارت کارکن این مقادیر را نگه می‌دارد (با سن آن‌ها).
    attempts = {}
    attempt_events = {}
    for r in c.execute("SELECT * FROM events WHERE ts >= ? AND kind IN "
                       "('measure_unavailable','measure_ok','measure_fail','measure_attempt') "
                       "ORDER BY ts DESC,id DESC", (now - HEALTH_TTL,)):
        if _mac_data_visible(c, r["mac"], r["ts"], now):
            if r["kind"] == "measure_attempt":
                attempt_events.setdefault(r["mac"], r)
            else:
                attempts.setdefault(r["mac"], r)

    fresh = {m for m, b in seen.items()
             if b["seen_at"] >= now - PRESENCE_TTL
             and _mac_scan_eligible(c, m, now)}
    rows = []
    for mac in sorted(set(reg) | fresh):
        e = reg.get(mac)
        b = seen.get(mac)
        present = mac in fresh
        monitoring = _monitoring_state_for_mac(c, mac, now)
        active = monitoring["scan_allowed"]
        h = health_latest.get(mac) if active else None
        health = None
        if h:
            health = {
                "state": h["state"], "fail": h["fail"],
                "wearing": bool(h["wearing"]), "ended": bool(h["ended"]),
                "bpm": json.loads(h["bpm"] or "[]"), "n": h["n"], "avg": h["avg"],
                "ts": _iso(h["ts"]), "age_s": round(now - h["ts"], 1),
            }
        # آخرین مقادیر هر مچ‌بند بدون محدودیت زمانی: تا اندازه‌گیری جدید بیاید روی کارت می‌ماند
        vitals = _employee_vitals(c, _last_row(c, "vitals", mac, now), now) if active else None
        last_ok_health = None
        ok_h = (_last_row(c, "health", mac, now, "AND state='done' AND n>0")
                if active else None)
        if ok_h is not None:
            last_ok_health = {"avg": ok_h["avg"], "n": ok_h["n"],
                              "ts": _iso(ok_h["ts"]), "age_s": round(now - ok_h["ts"], 1)}
        bat = (_last_row(c, "vitals", mac, now, "AND battery IS NOT NULL")
               if active else None)
        if bat is not None:
            if vitals is None:
                vitals = {"battery": None, "dev_fw": None, "spo2": None, "spo2_ack": False,
                          "hrv_ack": False, "hrv_frames": 0, "ts": None, "age_s": None,
                          "readings_age_s": None}
            if vitals.get("battery") is None:
                vitals["battery"] = bat["battery"]
                vitals["battery_age_s"] = round(now - bat["ts"], 1)
        floor = monitoring.get("data_floor") or 0.0
        no_data = gateway_silent = False
        interval = due_at = None
        before_due = False
        if active and e is not None:
            no_data, gateway_silent = _no_data_state(
                c, mac, now, floor, thresholds["no_data_minutes"])
            interval = float(_monitoring_settings(c)["health_interval_s"])
            due_at = _scan_due(c, mac, now, interval, floor,
                               thresholds["no_data_minutes"])
            before_due = now < due_at
        prior, attempt_info = {}, None
        if active and e is not None:
            prior = _prior_readings(c, mac, floor, bool(h and h["state"] == "done"))

        # سرکوبِ تلاش‌های ناموفقِ میانی نباید به ترتیب رسیدنِ دو پیامِ جدا
        # (health و measure_attempt) یا نسخهٔ فریم‌ور وابسته باشد: رویداد
        # measure_attempt گاهی پیش از پیام health می‌رسد و فریم‌ور قدیمی
        # اصلاً نمی‌فرستد. شمارهٔ تلاش را از شمارش پیاپیِ ردیف‌های ناموفق
        # health می‌گیریم؛ رویداد measure_attempt فقط برای «خارج شدن از دید».
        ae = attempt_events.get(mac) if active else None
        ae_result = None
        if ae is not None:
            try:
                ae_result = json.loads(ae["payload"] or "{}").get("result")
            except (TypeError, ValueError):
                ae_result = None
        if active and ae_result == "lost":
            attempt_info = {"result": "lost"}
        elif (active and h is not None and h["state"] != "done"
                and str(h["fail"] or "none") != "none"):
            attempt_info = {"attempt": _failed_attempt_streak(c, mac, now),
                            "result": "fail"}
        status, issues = _employee_status(present, health, vitals, thresholds, prior=prior,
                                          no_data=no_data, gateway_silent=gateway_silent,
                                          attempt=attempt_info, max_attempts=max_attempts)
        last = _last_presence_view(last_map.get(mac), now)
        rows.append({
            "mac": mac,
            "registered": e is not None,
            "name": e["name"] if e else None,
            "dept": e["dept"] if e else None,
            "role": e["role"] if e else None,
            "shift": e["shift"] if e else None,
            "staff_group": e["staff_group"] if e else None,
            "bale_id": e["bale_id"] if e else None,
            "weekly_schedule": monitoring["weekly_schedule"],
            "scheduled_now": monitoring["scheduled_now"],
            "scan_allowed": active if e else False,
            "monitoring_reason": monitoring["monitoring_reason"],
            "scan_paused": bool(e["scan_paused"]) if e else False,
            "scan_pause_by": e["scan_pause_by"] if e else None,
            "scan_pause_at": e["scan_pause_at"] if e else None,
            "note": e["note"] if e else None,
            "company": e["company"] if e else None,
            "line": e["line"] if e else None,
            "age": (e["age"] if (e is not None and e["age"]) else None),
            "birth_year": (e["birth_year"] if (e is not None and e["birth_year"]) else None),
            "conditions": e["conditions"] if e else None,
            "medications": e["medications"] if e else None,
            "band_label": ((breg[mac]["label"] or None)
                           if (mac in breg and breg[mac]["label"]) else None),
            "photo": (f"/api/photo/{mac}?v={int(e['updated_at'] or 0)}"
                      if (e is not None and e["photo"]) else None),
            "present": present,
            "rssi": b["rssi"] if b else None,
            "gw": b["gw"] if b else None,
            "zone": zones.get(b["gw"]) if b else None,
            "location": _band_location(b),
            # وقتی مچ‌بند خارج از دید است، آخرین دید ثبت‌شده نشان داده می‌شود
            "last_seen": _iso(b["seen_at"]) if b else (last["seen_at"] if last else None),
            "last_seen_age_s": (round(now - b["seen_at"], 1) if b
                                else (last["age_s"] if last else None)),
            "last_presence": last,
            "health": health,
            "last_ok_health": last_ok_health,
            "vitals": vitals,
            "spo2_display": _spo2_display(c, mac, (vitals or {}).get("spo2")),
            "status": status,
            "issues": issues,
            "scan_due_at": _iso(due_at) if due_at else None,
            "scan_interval_s": interval,
            "scan_before_due": before_due,
        })
    return rows


def _bands_known_view(c: sqlite3.Connection, now: float) -> list[dict]:
    """فهرست ادغام‌شدهٔ مچ‌بندهای شناخته‌شده — خوراک بخش «مچ‌بندها».

    اجتماع سه منبع: دفتر مچ‌بندها، مچ‌بندهای در دید گیتوی‌ها، و مچ‌بندهای
    تخصیص‌داده‌شده به کارکنان. هر ردیف وضعیت دید و صاحبش را دارد.
    """
    reg = {r["mac"]: r for r in c.execute("SELECT * FROM band_registry")}
    historical = {r["mac"]: r for r in c.execute("SELECT * FROM bands")}
    seen = _fresh_bands(c, now)
    zones = _gateway_zone_map(c)
    emp = {r["mac"]: r["name"] for r in c.execute("SELECT mac, name FROM employees")}
    rows = []
    for mac in sorted(set(reg) | set(historical) | set(emp)):
        b = seen.get(mac)
        in_view = bool(b is not None and b["seen_at"] >= now - PRESENCE_TTL
                       and _mac_scan_eligible(c, mac, now))
        entry = reg.get(mac)
        rows.append({
            "mac": mac,
            "label": (entry["label"] or None) if entry is not None else None,
            "note": (entry["note"] or None) if entry is not None else None,
            "registered": entry is not None,
            "in_view": in_view,
            "rssi": b["rssi"] if (b is not None and in_view) else None,
            "gw": b["gw"] if (b is not None and in_view) else None,
            "zone": zones.get(b["gw"]) if (b is not None and in_view) else None,
            "last_seen": _iso(b["seen_at"]) if b is not None else None,
            "last_seen_age_s": (round(now - b["seen_at"], 1)
                                if b is not None else None),
            "employee_name": emp.get(mac),
            "assignment_status": "active" if mac in emp else "inactive",
            "monitoring_active": bool(mac in emp and _mac_scan_eligible(c, mac, now)),
        })
    # ترتیب: تخصیص‌دار، در دید، ثبت‌شده، بی‌دید — سپس برچسب/مک
    rows.sort(key=lambda r: (r["employee_name"] is None, not r["in_view"],
                             not r["registered"], r["label"] or "\uffff",
                             r["mac"]))
    return rows


# ───────────────────────────── snapshot ─────────────────────────────

def snapshot(now: float | None = None) -> dict:
    """تصویر کامل وضعیت زنده برای لایهٔ دادهٔ برنامه."""
    now = now if now is not None else time.time()
    with _lock:
        c = db()
        gws = []
        for r in c.execute("SELECT * FROM gateways ORDER BY gw"):
            age = (now - r["last_seen"]) if r["last_seen"] else None
            gws.append({
                "gw": r["gw"], "zone": r["zone"], "fw": r["fw"], "ip": r["ip"],
                "rssi": r["rssi"], "uptime_s": r["uptime_s"], "adv_seen": r["adv_seen"],
                "online": bool(age is not None and age <= GATEWAY_ONLINE_TTL),
                "last_seen": _iso(r["last_seen"]), "age_s": round(age, 1) if age is not None else None,
            })
        bands = [{
            "mac": r["mac"], "gw": r["gw"], "rssi": r["rssi"], "seen_at": _iso(r["seen_at"]),
            "age_s": round(now - r["seen_at"], 1),
        } for r in _fresh_bands(c, now).values()]
        health = []
        seen_pairs = set()
        for r in c.execute("SELECT * FROM health WHERE ts >= ? ORDER BY ts DESC",
                           (now - HEALTH_TTL,)):
            if not _mac_data_visible(c, r["mac"], r["ts"], now):
                continue
            key = (r["gw"], r["mac"])
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            health.append({
                "gw": r["gw"], "mac": r["mac"], "state": r["state"], "fail": r["fail"],
                "wearing": bool(r["wearing"]), "ended": bool(r["ended"]),
                "bpm": json.loads(r["bpm"] or "[]"), "n": r["n"], "avg": r["avg"],
                "ts": _iso(r["ts"]), "age_s": round(now - r["ts"], 1),
            })
        events = [{
            "ts": _iso(r["ts"]), "gw": r["gw"], "kind": r["kind"], "mac": r["mac"],
            "employee_name": r["employee_name"],
        } for r in c.execute("SELECT e.*,p.name AS employee_name FROM events e "
                             "LEFT JOIN employees p ON p.mac=e.mac ORDER BY e.id DESC LIMIT 50")
            if r["kind"] != "measure_unavailable" or _mac_data_visible(c, r["mac"], r["ts"], now)]
        vitals = []
        seen_pairs = set()
        for r in c.execute("SELECT * FROM vitals WHERE ts >= ? ORDER BY ts DESC",
                           (now - VITALS_TTL,)):
            if not _mac_data_visible(c, r["mac"], r["ts"], now):
                continue
            key = (r["gw"], r["mac"])
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            v = {
                "gw": r["gw"], "mac": r["mac"], "battery": r["battery"],
                "dev_fw": r["dev_fw"], "dev_hw": r["dev_hw"], "dev_maker": r["dev_maker"],
                "spo2_ack": bool(r["spo2_ack"]), "hrv_ack": bool(r["hrv_ack"]),
                "steps": r["steps"],
                "spo2_raw": json.loads(r["spo2_raw"] or "[]"),
                "hrv_raw": json.loads(r["hrv_raw"] or "[]"),
                "ts": _iso(r["ts"]), "age_s": round(now - r["ts"], 1),
            }
            # مراحل اکسیژن و HRV هر چند پنجره یک‌بار اجرا می‌شوند؛ پنجره‌های بدون آن‌ها
            # نباید وضعیت را پاک کنند — از تازه‌ترین ردیفی که قرائت داشته پر می‌شود.
            if not (v["spo2_raw"] or v["hrv_raw"] or v["spo2_ack"] or v["hrv_ack"]):
                back = c.execute(
                    "SELECT * FROM vitals WHERE gw=? AND mac=? AND "
                    "(spo2_ack=1 OR hrv_ack=1 OR spo2_raw != '[]' OR hrv_raw != '[]') "
                    "ORDER BY ts DESC LIMIT 1", (r["gw"], r["mac"])).fetchone()
                if back and back["ts"] >= now - VITALS_TTL and _mac_data_visible(c, r["mac"], back["ts"], now):
                    v["spo2_ack"] = bool(back["spo2_ack"])
                    v["hrv_ack"] = bool(back["hrv_ack"])
                    v["spo2_raw"] = json.loads(back["spo2_raw"] or "[]")
                    v["hrv_raw"] = json.loads(back["hrv_raw"] or "[]")
                    v["vitals_ts"] = _iso(back["ts"])
                    v["vitals_age_s"] = round(now - back["ts"], 1)
            vitals.append(v)
        employees = _employees_view(c, now)
        map_gateways = _gateways_view(c, now)
        operational_alerts = _sync_operational_alerts(c, employees, map_gateways, now)
        manual_rows = []
        manual_by_mac = measurement_policy.latest_by_mac(c, now)
        for employee in employees:
            measurement = manual_by_mac.get(employee["mac"])
            if (measurement is not None and employee["registered"]
                    and _manual_eligible(c, employee["mac"])):
                employee["manual_measurement"] = measurement
                manual_rows.append(measurement)
        battery_alert_rows = visible_battery_alerts(
            c, now, lambda mac, at, current: current - at <= VITALS_TTL
            and _mac_data_visible(c, mac, at, current))
        bands_known = _bands_known_view(c, now)
        catalogs = {kind: [] for kind in CATALOG_KINDS}
        for r in c.execute("SELECT * FROM catalogs ORDER BY kind, name"):
            catalogs.setdefault(r["kind"], []).append(dict(r))
    return {
        "ok": True, "fetched_at": _iso(now), "now": now,
        "presence_ttl": PRESENCE_TTL, "health_ttl": HEALTH_TTL,
        "vitals_ttl": VITALS_TTL,
        "gateways": gws, "bands": bands, "health": health, "vitals": vitals,
        "employees": employees, "bands_known": bands_known,
        "catalogs": catalogs, "map_gateways": map_gateways,
        "events": events, "battery_alerts": battery_alert_rows,
        "manual_measurements": manual_rows,
        **operational_alerts,
    }


def _sync_operational_alerts(c, employees, gateways, now):
    with c:
        measurement_policy.expire(c, now)
        opened = operational_alert_policy.sync(c, employees, gateways, now)
        for rec in opened or ():
            if rec.get("mac"):
                log(f"alert opened type={rec['type']} severity={rec['severity']} "
                    f"emp={rec['emp']} mac={rec['mac']} location={rec['location']} "
                    f"last_location={rec.get('last_location') or '-'} "
                    f"last_seen={_iso(rec['last_seen']) if rec.get('last_seen') else '-'}")
        return operational_alert_policy.view(c, now)


# ───────────────────────────── MQTT ─────────────────────────────

SCAN_POLICY_PREFIX = "scan-policy"
_SCAN_POLICY_REFRESH_S = 5
_scan_policy_lock = threading.Lock()
_scan_policy_wake = threading.Event()
_scan_policy_cleared: set[str] = set()
_scan_policy_last: dict[str, dict] = {}


def gateway_ids() -> list[str]:
    """All known receiver topics, including receivers needing an empty revoke."""
    with _lock:
        rows = db().execute(
            "SELECT gw FROM gateway_registry UNION SELECT gw FROM gateways "
            "UNION SELECT gw FROM band_observations").fetchall()
    return sorted({str(row["gw"]) for row in rows if row["gw"] and _valid_gw(row["gw"])})


def publish_scan_policies() -> dict[str, str]:
    """Clear legacy retained permissions once, then send fresh non-retained leases."""
    results = {}
    with _scan_policy_lock:
        current_gateways = sorted(set(gateway_ids()) | set(_scan_policy_last))
        for gw in current_gateways:
            topic = f"roztash/{gw}/{SCAN_POLICY_PREFIX}"
            clear_error = None
            if gw not in _scan_policy_cleared:
                try:
                    cleared, detail = publish(topic, "", retained=True)
                except Exception as exc:
                    cleared, detail = False, str(exc)
                if cleared:
                    _scan_policy_cleared.add(gw)
                else:
                    clear_error = "retained clear failed: " + detail
            # Re-evaluate after slow I/O and between gateways: never renew an old shift.
            policy = employee_scan_policy()
            payload = {key: policy[key] for key in
                       ("v", "active_macs", "emergency_macs", "health_interval_s",
                        "measure_attempts", "lease_s", "generated_at")}
            payload["health_macs"] = policy["health_by_gateway"].get(gw, [])
            payload["manual_macs"] = policy["manual_by_gateway"].get(gw, [])
            try:
                ok, detail = publish(topic, json.dumps(payload, separators=(",", ":")), retained=False)
            except Exception as exc:
                ok, detail = False, str(exc)
            error = clear_error or (None if ok else detail)
            results[gw] = error or "sent"
            with _lock:
                previous = _scan_policy_last.get(gw, {})
                _scan_policy_last[gw] = {"attempted_at": time.time(),
                    "sent_at": time.time() if ok else previous.get("sent_at"),
                    "ok": ok and clear_error is None, "error": error,
                    "policy_error": policy["error"], "retained_cleared": gw in _scan_policy_cleared}
    return results


_battery_dispatch_lock = threading.Lock()


def dispatch_battery_alerts(now: float | None = None) -> dict:
    """Try pending episodes outside the DB lock; ACKs alone confirm vibration."""
    results = {}
    with _battery_dispatch_lock:
        moment = time.time() if now is None else now
        with _lock:
            candidates = [row["mac"] for row in pending_battery_rows(db(), moment)]
        for mac in candidates:
            moment = time.time() if now is None else now
            with _lock:
                c = db()
                row = c.execute("SELECT * FROM battery_alert_state WHERE mac=?", (mac,)).fetchone()
                if row is None or not row["active"] or row["confirmed_at"] is not None:
                    continue
                retry_window_over = (row["first_attempt_at"] is not None
                                     and moment - row["first_attempt_at"] >= battery_policy.RETRY_WINDOW_SECONDS)
                if row["attempts"] >= battery_policy.MAX_ATTEMPTS or retry_window_over:
                    if row["delivery_status"] != "failed":
                        c.execute("UPDATE battery_alert_state SET delivery_status='unconfirmed',"
                                  "last_error='ack_not_received' WHERE mac=?", (mac,))
                    c.commit()
                    continue
                if (row["next_attempt_at"] > moment or moment - row["sample_at"] > VITALS_TTL
                        or not _mac_data_visible(c, mac, row["sample_at"], moment)):
                    continue
                # After any attempt keep retries on the same receiver; its dedupe cache
                # prevents a lost ACK from triggering a second physical vibration.
                gw = row["last_gateway"] if row["attempts"] else None
                if not gw:
                    gw = _fresh_bands(c, moment, installed_only=True).get(mac, {}).get("gw")
                observation = (c.execute("SELECT b.seen_at FROM band_observations b "
                                        "JOIN gateway_registry g ON g.gw=b.gw "
                                        "WHERE b.mac=? AND b.gw=? AND g.kind='installed'",
                                        (mac, gw)).fetchone() if gw else None)
                status = c.execute("SELECT last_seen,payload FROM gateways WHERE gw=?", (gw,)).fetchone() if gw else None
                error = None
                if (observation is None or not 0 <= moment - observation["seen_at"] <= PRESENCE_TTL
                        or not _mac_data_visible(c, mac, observation["seen_at"], moment)):
                    error = "band_unavailable"
                elif status is None or not status["last_seen"] or not 0 <= moment - status["last_seen"] <= GATEWAY_ONLINE_TTL:
                    error = "gateway_unavailable"
                else:
                    try:
                        capabilities = json.loads(status["payload"] or "{}")
                    except (TypeError, ValueError):
                        capabilities = {}
                    if not isinstance(capabilities, dict) or capabilities.get("vibration_request_id") is not True:
                        error = "gateway_update_required"
                    elif capabilities.get("scan_policy_ready") is not True:
                        error = "policy_unavailable"
                if error:
                    c.execute("UPDATE battery_alert_state SET last_error=? WHERE mac=?", (error, mac))
                    c.commit()
                    continue
                # The firmware's command queue has one slot. Don't flood one receiver.
                busy = c.execute("SELECT 1 FROM battery_alert_state WHERE mac!=? AND last_gateway=? "
                                 "AND active=1 AND confirmed_at IS NULL AND attempts>0 "
                                 "AND delivery_status IN ('dispatching','awaiting_ack') AND next_attempt_at>?",
                                 (mac, gw, moment)).fetchone()
                staff_busy = c.execute(
                    "SELECT 1 FROM staff_alert_delivery WHERE gateway=? AND status='awaiting_ack' "
                    "AND next_attempt_at>? AND attempts<? "
                    "AND (? - COALESCE(first_attempt_at,?))<? LIMIT 1",
                    (gw, moment, staff_alert_policy.MAX_ATTEMPTS, moment, moment,
                     staff_alert_policy.RETRY_WINDOW_SECONDS)).fetchone()
                if busy or staff_busy:
                    continue
                request = claim_battery(c, row, gw, moment)
                c.commit()
            if request is None:
                continue
            try:
                ok, detail = publish(f"roztash/{gw}/cmd", json.dumps(request, separators=(",", ":")), retained=False)
            except Exception:
                ok, detail = False, "publish_failed"
            with _lock:
                record_battery_publish(db(), request, gw, moment, ok)
                db().commit()
            results[mac] = "sent" if ok else "publish_failed"
    return results


_staff_alert_dispatch_lock = threading.Lock()


# هشدار سرپرست‌ها و HSE: تعداد ویبره در هر هشدار (بیشتر از ۳). گیت‌وی‌های با
# فرمور قدیمی‌تر فقط تا سقف خودشان ویبره می‌کنند (ارسال = کمتر از این دو).
STAFF_VIBRATION_REPEATS = 10
_FIRMWARE_MAX_VIBRATION_REPEATS = 3   # فرمور قدیمی: سقف ۳ پالس


def _vibration_limit(capabilities: dict) -> int:
    """سقف پالس ویبره‌ای که فرمور گیت‌وی گزارش کرده است."""
    value = capabilities.get("vibration_repeats")
    if value is True:
        return _FIRMWARE_MAX_VIBRATION_REPEATS
    if isinstance(value, int) and not isinstance(value, bool):
        return max(1, min(int(value), STAFF_VIBRATION_REPEATS))
    return 0


def _bale_place(person: dict) -> str:
    """موقعیت برای پیام بله: زون فعلی اگر در دید است، وگرنه آخرین دید با ساعت."""
    if not isinstance(person, dict):
        return ""
    zone = str(person.get("zone") or "").strip()
    if zone and person.get("location"):
        return f"{zone} (در دید گیت‌وی)"
    last = person.get("last_presence") if isinstance(person.get("last_presence"), dict) else {}
    place = str(last.get("zone") or last.get("gw") or "").strip()
    epoch = last.get("seen_epoch")
    if not place:
        return ""
    if isinstance(epoch, (int, float)) and epoch > 0:
        return f"{place} — ساعت {datetime.fromtimestamp(epoch).strftime('%H:%M')}"
    return place


def _start_bale_notify(episodes: dict, names: dict, extra: list | None = None,
                       places: dict | None = None) -> None:
    """هشدار بله در رشتهٔ جدا؛ حلقهٔ هشدار منتظر شبکه نمی‌ماند."""
    def _run():
        try:
            bale_alerts.notify_new_episodes(episodes, names, extra=extra or (),
                                            places_by_mac=places or {})
        except Exception:
            applog.warning("ارسال هشدار به بله ناموفق بود")
    threading.Thread(target=_run, name="bale-notify", daemon=True).start()


def dispatch_alert_notifications(now: float | None = None) -> dict:
    """Deliver current alert episodes through durable, correlated gateway commands."""
    moment = time.time() if now is None else now
    results = {}
    with _staff_alert_dispatch_lock:
        policy = employee_scan_policy(moment)
        with _lock:
            c = db()
            employees = _employees_view(c, moment)
            gateways_now = _gateways_view(c, moment)
            # Keep alert episodes and request expiry current with no UI open.
            _sync_operational_alerts(c, employees, gateways_now, moment)
            gas_gateways = [r["gw"] for r in gateways_now
                            if r.get("registered") and r.get("gas_detected") is True]
            episodes = staff_alert_policy.sync_episodes(
                c, employees, moment, gas_gateways=gas_gateways)
            staff_targets = _staff_bale_targets(c)
            _start_bale_notify({k: dict(v) for k, v in episodes.items()
                                if v["source_group"] != "gateway"}, {
                str(e.get("mac") or "").lower(): str(e.get("name") or "")
                for e in employees if e.get("name")}, staff_targets, {
                str(e.get("mac") or "").lower(): _bale_place(e) for e in employees})
            by_mac = {str(row.get("mac") or "").lower(): row for row in employees}
            for episode in episodes.values():
                if episode["source_group"] == "gateway":
                    # نشت گاز: همهٔ مچ‌بندهای HSE، سرپرست و سرشیفت
                    staff_alert_policy.add_recipients(
                        c, episode, gas_recipients(employees), moment)
                    continue
                source = by_mac.get(episode["source_mac"])
                if source:
                    staff_alert_policy.add_recipients(
                        c, episode, alert_recipients(source, employees), moment)

            fresh = _fresh_bands(c, moment, installed_only=True)
            rows = c.execute(
                "SELECT d.*,e.opened_at FROM staff_alert_delivery d "
                "JOIN staff_alert_episode e ON e.id=d.episode_id "
                "WHERE e.closed_at IS NULL AND d.status IN ('pending','failed','unconfirmed','awaiting_ack') "
                "AND d.next_attempt_at<=? ORDER BY e.opened_at,d.target_mac", (moment,)).fetchall()
            used_gateways, claims = set(), []
            for row in rows:
                target, group = row["target_mac"], row["target_group"]
                expired = (row["attempts"] >= staff_alert_policy.MAX_ATTEMPTS or
                    (row["first_attempt_at"] is not None and
                     moment-row["first_attempt_at"] >= staff_alert_policy.RETRY_WINDOW_SECONDS))
                if expired and row["status"] != "unconfirmed":
                    c.execute("UPDATE staff_alert_delivery SET status='unconfirmed',last_error='ack_not_received' "
                              "WHERE request_id=? AND status!='confirmed'", (row["request_id"],))
                    row = c.execute("SELECT * FROM staff_alert_delivery WHERE request_id=?",
                                    (row["request_id"],)).fetchone()
                if row["status"] == "unconfirmed":
                    # The gateway may still have this request in its duplicate
                    # cache. Do not move the same request to another gateway.
                    continue
                if group == "hse":
                    allowed = target in policy["emergency_macs"]
                else:
                    allowed = target in policy["active_macs"]
                if not allowed:
                    continue
                gw = row["gateway"] or (fresh.get(target) or {}).get("gw")
                if not gw or gw in used_gateways:
                    continue
                status = c.execute("SELECT last_seen,payload FROM gateways WHERE gw=?", (gw,)).fetchone()
                if status is None or not status["last_seen"] or not 0 <= moment-status["last_seen"] <= GATEWAY_ONLINE_TTL:
                    continue
                try:
                    capabilities = json.loads(status["payload"] or "{}")
                except (TypeError, ValueError):
                    capabilities = {}
                if (not isinstance(capabilities, dict)
                        or capabilities.get("scan_policy_ready") is not True
                        or capabilities.get("vibration_request_id") is not True
                        or _vibration_limit(capabilities) < _FIRMWARE_MAX_VIBRATION_REPEATS):
                    continue
                observed = c.execute("SELECT seen_at FROM band_observations WHERE mac=? AND gw=?",
                                     (target, gw)).fetchone()
                if observed is None or not 0 <= moment-observed["seen_at"] <= PRESENCE_TTL:
                    continue
                waiting = c.execute(
                    "SELECT 1 FROM staff_alert_delivery WHERE gateway=? AND request_id!=? "
                    "AND status='awaiting_ack' AND next_attempt_at>? AND attempts<? "
                    "AND (? - COALESCE(first_attempt_at,?))<? LIMIT 1",
                    (gw, row["request_id"], moment, staff_alert_policy.MAX_ATTEMPTS,
                     moment, moment, staff_alert_policy.RETRY_WINDOW_SECONDS)).fetchone()
                if waiting:
                    continue
                battery_busy = c.execute(
                    "SELECT 1 FROM battery_alert_state WHERE last_gateway=? AND active=1 "
                    "AND confirmed_at IS NULL AND attempts>0 AND delivery_status IN ('dispatching','awaiting_ack') "
                    "AND next_attempt_at>? LIMIT 1", (gw, moment)).fetchone()
                if battery_busy:
                    continue
                repeats = min(STAFF_VIBRATION_REPEATS, _vibration_limit(capabilities))
                c.execute("UPDATE staff_alert_delivery SET attempts=attempts+1,gateway=?,status='awaiting_ack',"
                          "next_attempt_at=?,first_attempt_at=COALESCE(first_attempt_at,?),sent_at=?,last_error=NULL,"
                          "required_pulses=? WHERE request_id=?",
                          (gw,moment+staff_alert_policy.RETRY_SECONDS,moment,moment,repeats,row["request_id"]))
                claims.append((row,gw,repeats))
                used_gateways.add(gw)
            c.commit()
        for row,gw,repeats in claims:
            request={"action":"vibrate","mac":row["target_mac"],"request_id":row["request_id"],
                     "reason":"staff_alert","ttl_s":60,"repeats":repeats,
                     "completed_pulses":row["completed_pulses"]}
            if row["target_group"]=="hse": request["emergency"]=True
            try:
                ok,detail=publish(f"roztash/{gw}/cmd",json.dumps(request,separators=(",",":")),retained=False)
            except Exception as exc:
                ok,detail=False,str(exc)
            if not ok:
                with _lock:
                    c=db()
                    c.execute("UPDATE staff_alert_delivery SET status='failed',last_error=? WHERE request_id=? "
                              "AND status NOT IN ('confirmed','closed','cancelled')",
                              (str(detail)[:160],row["request_id"]))
                    c.commit()
            results[row["target_mac"]]="sent" if ok else "publish_failed"
    return results


def scan_policy_loop() -> None:
    while True:
        _scan_policy_wake.clear()
        started = time.monotonic()
        try:
            results = publish_scan_policies()
            for gw, result in results.items():
                if result != "sent":
                    log(f"scan policy not delivered to {gw}: {result}")
            dispatch_battery_alerts()
            try:
                dispatch_gas_siren()
            except Exception as exc:
                log(f"gas siren dispatch failed: {exc!r}")
            dispatch_alert_notifications()
            policy = employee_scan_policy()
            transition = policy["next_transition_at"]
            delay = max(0.05, _SCAN_POLICY_REFRESH_S - (time.monotonic() - started))
            if transition is not None:
                delay = min(delay, max(0.05, transition - time.time()))
        except Exception as exc:
            log(f"scan policy refresh failed: {exc!r}")
            delay = _SCAN_POLICY_REFRESH_S
        _scan_policy_wake.wait(delay)


def subscriber_loop() -> None:
    cmd = [os.environ.get("ROZTASH_MOSQUITTO_SUB") or "mosquitto_sub",
           "-h", MQTT_HOST, "-p", str(MQTT_PORT),
           "-t", MQTT_TOPIC, "-F", "%t %p"]
    while True:
        p = None
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                 encoding="utf-8", errors="replace",
                                 **_child_process_options())
            log(f"subscribed {MQTT_TOPIC} on {MQTT_HOST}:{MQTT_PORT}")
            for line in p.stdout:  # type: ignore[union-attr]
                line = line.rstrip("\n")
                if not line:
                    continue
                topic, _, payload = line.partition(" ")
                try:
                    ingest(topic, payload)
                except Exception as exc:  # یک پیام بد، بقیه را نخواباند
                    log(f"ingest error on {topic}: {exc!r}")
        except FileNotFoundError:
            log("mosquitto_sub not found — retry in 30s")
            time.sleep(30)
            continue
        except Exception as exc:
            log(f"subscriber error: {exc!r}")
        finally:
            if p is not None:
                p.kill()
        time.sleep(2)


# ──────────────────────── فرمان‌های خروجی (vibrate) ────────────────────────

ACTIONS = {"vibrate"}


def publish(topic: str, payload: str, retained: bool = False) -> tuple[bool, str]:
    """انتشار یک پیام روی بروکر — برای فرمان‌ها و سیاست اسکن retained."""
    try:
        cmd = [os.environ.get("ROZTASH_MOSQUITTO_PUB") or "mosquitto_pub",
               "-h", MQTT_HOST, "-p", str(MQTT_PORT)]
        if retained:
            cmd.append("-r")
        cmd.extend(["-t", topic, "-m", payload])
        p = subprocess.run(
            cmd,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=5, **_child_process_options())
        if p.returncode == 0:
            ok, err = True, "sent"
        else:
            ok, err = False, (p.stderr or p.stdout or "mosquitto_pub failed").strip()[:200]
    except Exception as exc:  # noqa: BLE001 — هر خطای اجرا به پاسخ برمی‌گردد
        ok, err = False, repr(exc)[:200]
    try:
        import telemetry
        parts = topic.split("/")
        shape = ("roztash/<gw>/" + parts[2]) if len(parts) >= 3 and parts[0] == "roztash" else topic[:60]
        props = {"topic": shape, "ok": ok, "retained": bool(retained)}
        if not ok:
            props["error"] = err[:160]
        telemetry.track("bridge_mqtt_publish", props)
    except Exception:
        pass
    return ok, err


def _gateway_caps(payload) -> dict:
    try:
        caps = json.loads(payload or "{}")
    except (TypeError, ValueError):
        return {}
    return caps if isinstance(caps, dict) else {}


def request_measurement(doc: dict, now: float | None = None) -> tuple[bool, str, dict]:
    """Queue one authenticated manual request; publication is not a result.

    Shifts do not apply. The band gets a short scan window (MANUAL_GRANT_S) and the
    policy is published before the command. An on-shift band must have been seen
    recently; an off-shift band is offered to every ready installed receiver.
    """
    moment = time.time() if now is None else now
    actor = str(doc.get("actor") or "").strip().lower()
    if not actor or not can_manage_employee_scanning(get_role(actor)):
        return False, "forbidden", {}
    mac = _norm_mac(doc.get("mac"))
    if not _valid_mac(mac):
        return False, "invalid mac", {}
    vitals = doc.get("vitals", True)  # manual requests always include SpO2 after heart rate
    if type(vitals) is not bool:
        return False, "invalid measurement", {}
    with _lock:
        c = db()
        employee = c.execute("SELECT * FROM employees WHERE mac=?", (mac,)).fetchone()
        if employee is None:
            return False, "not found", {}
        if not _manual_eligible(c, mac):
            return False, "employee monitoring is paused", {}
        monitoring = _monitoring_state(employee, moment)
        earliest = max(moment - PRESENCE_TTL, monitoring["data_floor"] or 0)
        observations = c.execute(
            "SELECT b.gw FROM band_observations b "
            "JOIN gateway_registry r ON r.gw=b.gw AND r.kind='installed' "
            "WHERE b.mac=? AND b.seen_at BETWEEN ? AND ? "
            "ORDER BY b.rssi DESC,b.gw", (mac, earliest, moment)).fetchall()
        if monitoring["scan_allowed"] and not observations:
            return False, "band unavailable", {}
        seen_order = [row["gw"] for row in observations]
        gateways = c.execute(
            "SELECT r.gw,g.last_seen,g.payload FROM gateway_registry r "
            "JOIN gateways g ON g.gw=r.gw WHERE r.kind='installed' ORDER BY r.gw").fetchall()
        online = [row for row in gateways if row["last_seen"] and
                  0 <= moment-row["last_seen"] <= GATEWAY_ONLINE_TTL]
        if not online:
            return False, "gateway unavailable", {}
        capable = [row for row in online if _gateway_caps(row["payload"]).get("manual_measurement") is True]
        if not capable:
            return False, "gateway update required", {}
        ready = [row["gw"] for row in capable
                 if _gateway_caps(row["payload"]).get("scan_policy_ready") is True]
        if not ready:
            return False, "gateway policy unavailable", {}
        preferred = [gw for gw in seen_order if gw in ready] + [gw for gw in ready if gw not in seen_order]
        with c:
            measurement_policy.expire(c, moment)
        active = c.execute("SELECT request_id FROM manual_measurements WHERE mac=? "
                           "AND status IN ('pending','queued','started') LIMIT 1", (mac,)).fetchone()
        if active:
            return False, "measurement already pending", {"request_id":active["request_id"]}
    with _lock:
        _manual_grants[mac] = (moment, moment + MANUAL_GRANT_S)
    try:
        publish_scan_policies()
    except Exception:
        pass
    policy = employee_scan_policy(moment)
    assigned = {gw for gw, macs in policy["manual_by_gateway"].items() if mac in macs}
    gw = next((candidate for candidate in preferred if candidate in assigned), None)
    if gw is None:
        with _lock:
            _manual_grants.pop(mac, None)
        return False, "assigned gateway unavailable", {}
    with _lock:
        c = db()
        request_id = "measure-" + uuid.uuid4().hex
        c.execute("INSERT INTO manual_measurements(request_id,mac,gateway,actor,requested_at,"
                  "expires_at,status,detail,updated_at) VALUES(?,?,?,?,?,?,'pending','',?)",
                  (request_id, mac, gw, actor, moment, moment + 120, moment))
        c.commit()
    payload = {"action":"measure","mac":mac,"request_id":request_id,"ttl_s":60,"vitals":vitals}
    try:
        ok, detail = publish(f"roztash/{gw}/cmd", json.dumps(payload,separators=(",",":")), retained=False)
    except Exception:
        ok, detail = False, "publish failed"
    with _lock:
        c = db()
        if not ok:
            c.execute("UPDATE manual_measurements SET status='failed',detail='publish failed',updated_at=? "
                      "WHERE request_id=? AND status='pending'", (moment,request_id))
        c.commit()
    return ok, "" if ok else "publish failed", {"gw":gw,"request_id":request_id,"status":"pending"}


def discover_network_gateways(*, actor: str, now: float | None = None):
    """Perform bounded LAN UDP discovery and persist observations, not online state."""
    actor = str(actor or "").strip().lower()
    if not actor or not can_manage_gateways(get_role(actor)):
        return False, "forbidden", []
    try:
        rows = gateway_discovery.discover_gateways(candidates=_host_ip_candidates(), timeout_s=2.0)
    except (OSError, RuntimeError, ValueError) as exc:
        log(f"gateway network discovery failed: {type(exc).__name__}")
        return False, "network discovery failed", []
    moment = time.time() if now is None else float(now)
    with _lock:
        c = db()
        c.execute("DELETE FROM network_gateway_observations WHERE seen_at<?",
                  (moment - GATEWAY_DISCOVERY_TTL,))
        for row in rows:
            c.execute(
                "INSERT INTO network_gateway_observations(gw,mac,fw,ip,transport,mqtt_connected,seen_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(gw) DO UPDATE SET "
                "mac=excluded.mac,fw=excluded.fw,ip=excluded.ip,transport=excluded.transport,"
                "mqtt_connected=excluded.mqtt_connected,seen_at=excluded.seen_at",
                (row["gw"], row["mac"], row["fw"], row["ip"], row["transport"],
                 int(row["mqtt_connected"]), moment),
            )
        c.commit()
    return True, "", rows


def acknowledge_live_alert(doc: dict, now: float | None = None):
    actor = str(doc.get("actor") or "").strip().lower()
    if not actor or not can_manage_employee_scanning(get_role(actor)):
        return False, "forbidden"
    alert_id = doc.get("id")
    with _lock:
        c = db()
        ok, error = operational_alert_policy.acknowledge(
            c, alert_id, actor, time.time() if now is None else now)
        c.commit()
    return ok, error


def gateway_alarm(doc: dict) -> tuple[bool, str, dict]:
    """روشن/خاموش کردن آژیر (رلهٔ گیت‌وی) — فرمان به roztash/<gw>/cmd.

    فقط منتشر می‌شود؛ پاسخ گیت‌وی روی رویداد alarm_on/alarm_off می‌آید.
    برمی‌گرداند: (ok، متن خطا، اطلاعات).
    """
    actor = str((doc or {}).get("actor") or "").strip().lower()
    if not actor or not can_manage_gateways(get_role(actor)):
        return False, "forbidden", {}
    gw = str((doc or {}).get("gw") or "").strip().lower()
    state = (doc or {}).get("state")
    if state not in ("on", "off"):
        return False, "invalid state", {}
    with _lock:
        row = db().execute("SELECT gw, label, relay_enabled FROM gateway_registry WHERE gw=?", (gw,)).fetchone()
    if row is None:
        return False, "not found", {}
    if not row["relay_enabled"]:
        return False, "relay not enabled", {"gw": gw}
    ok, err = _publish_alarm(gw, state, actor)
    if not ok:
        return False, err, {"gw": gw}
    if (doc or {}).get("notify") is True:
        _start_manual_bale(row[1] or gw, state, actor)
    return True, "", {"gw": gw, "state": state}


def gateway_wifi_update(doc: dict) -> tuple[bool, str, dict]:
    """حالت آپدیت وای‌فای: هات‌اسپات موقت + پنل وب OTA روی گیت‌وی.

    state=on → با رمز ثابتِ کاربر (که برنامه در بدنهٔ امضاشده می‌فرستد)
    فرمان wifi_ap منتشر می‌شود؛ گیتوی تا duration_s ثانیه AP و پنل
    (192.168.4.1) را باز می‌کند. state=off → همان AP را می‌بندد.
    رمز روی گیتوی ذخیره نمی‌شود و در لاگ نمی‌رود.
    """
    actor = str((doc or {}).get("actor") or "").strip().lower()
    if not actor or not can_manage_gateways(get_role(actor)):
        return False, "forbidden", {}
    gw = str((doc or {}).get("gw") or "").strip().lower()
    if not wifi_update_policy.valid_gw(gw):
        return False, "invalid gw", {}
    state = str((doc or {}).get("state") or "on").strip().lower()
    if state not in ("on", "off"):
        return False, "invalid state", {}
    with _lock:
        row = db().execute("SELECT gw, label FROM gateway_registry WHERE gw=?", (gw,)).fetchone()
    if row is None:
        return False, "not found", {}
    info = {"gw": gw, "state": state}
    if state == "on":
        try:
            duration_s = wifi_update_policy.clamp_duration((doc or {}).get("duration_s"))
        except ValueError:
            return False, "invalid duration", {}
        password = str((doc or {}).get("password") or "")
        if not wifi_update_policy.valid_password(password):
            return False, "invalid password", {}
        request_id = "wu-" + uuid.uuid4().hex[:16]
        info.update({
            "ssid": wifi_update_policy.ap_ssid(gw),
            "duration_s": duration_s,
            "request_id": request_id,
            "ip": wifi_update_policy.AP_IP,
            "password_set": True,
        })
        command = wifi_update_policy.build_command(
            "on", ssid=str(info["ssid"]), password=password,
            duration_s=duration_s, request_id=request_id)
    else:
        command = wifi_update_policy.build_command("off")
    try:
        sent, detail = publish(
            f"roztash/{gw}/cmd",
            json.dumps(command, separators=(",", ":")), retained=False)
    except Exception:
        sent, detail = False, "publish failed"
    if not sent:
        log(f"wifi_ap {state} NOT sent gw={gw} by={actor}: {detail}")
        return False, "publish failed", info
    log(f"wifi_ap {state} requested gw={gw} by={actor}")
    return True, "", info


def _start_manual_bale(label: str, state: str, actor: str) -> None:
    """پیام اختیاری بله برای فرمان دستی آژیر (فقط وقتی کاربر تیک زده باشد)."""
    word = "روشن" if state == "on" else "خاموش"
    text = f"آژیر دستی {word} شد — {label}\nفرمان توسط {actor} داده شد."

    def _run():
        try:
            sent = bale_alerts.notify_text(text, kind="آژیر دستی")
            log(f"manual siren {state} Bale notice sent to {sent} admin(s)")
        except Exception:
            applog.warning("ارسال پیام آژیر دستی به بله ناموفق بود")
    threading.Thread(target=_run, name="bale-manual", daemon=True).start()


# گیت‌وی‌هایی که برای تشخیص گاز فعلی آژیرشان را روشن کرده‌ایم (فقط در حافظه).
_gas_siren_latched: set[str] = set()


def _publish_alarm(gw: str, state: str, actor: str) -> tuple[bool, str]:
    command = {"action": "alarm", "state": state}
    try:
        sent, _detail = publish(
            f"roztash/{gw}/cmd",
            json.dumps(command, separators=(",", ":")), retained=False)
    except Exception:
        sent = False
    if not sent:
        log(f"alarm {state} NOT sent gw={gw} by={actor}: publish failed")
        return False, "publish failed"
    log(f"alarm {state} requested gw={gw} by={actor}")
    return True, ""


def _start_gas_bale(label: str, extra: list | None = None, zone: str = "") -> None:
    place = f"\nآخرین موقعیت: {zone or 'نامشخص'}"
    text = f"هشدار نشت گاز — {label}{place}\nآژیر گیت‌وی به‌صورت خودکار روشن شد."

    def _run():
        try:
            sent = bale_alerts.notify_text(text, kind="نشت گاز", extra=extra or ())
            log(f"gas Bale notice sent to {sent} admin(s)")
        except Exception:
            applog.warning("ارسال هشدار گاز به بله ناموفق بود")
    threading.Thread(target=_run, name="bale-gas", daemon=True).start()


def dispatch_gas_siren(now: float | None = None) -> dict:
    """آژیر خودکار گاز: با اولین تشخیص نشت، آژیر گیت‌وی یک‌بار روشن و هشدار بله می‌رود.

    تا وقتی گاز تشخیص داده می‌شود آژیر دوباره فرستاده نمی‌شود. با قطع گاز قفل آزاد
    می‌شود تا تشخیص بعدی دوباره آژیر بزند. خاموش‌کردن آژیر فقط دستی است.
    اگر فرمان نرسد، در چرخهٔ بعد دوباره امتحان می‌شود.
    """
    moment = time.time() if now is None else now
    with _lock:
        rows = [r for r in _gateways_view(db(), moment) if r.get("registered")]
    detected = {r["gw"]: r for r in rows if r.get("gas_detected") is True}
    with _lock:
        staff_targets = _staff_bale_targets(db())
    for gw in list(_gas_siren_latched):
        if gw not in detected:
            _gas_siren_latched.discard(gw)
            log(f"gas cleared gw={gw}")
    actions = {}
    for gw, row in detected.items():
        if gw in _gas_siren_latched:
            continue
        if not row.get("online"):
            actions[gw] = "offline"
            log(f"gas detected gw={gw}: gateway offline, auto siren not sent")
            continue
        ok, err = _publish_alarm(gw, "on", "auto-gas")
        if not ok:
            actions[gw] = err
            continue
        _gas_siren_latched.add(gw)
        actions[gw] = "on"
        log(f"gas detected gw={gw}: auto siren ON")
        _start_gas_bale(row.get("label") or gw, staff_targets, row.get("zone") or "")
    return actions


def scan_board(now: float | None = None) -> dict:
    """جدول اسکن مچ‌بندها (فقط خواندنی).

    برای هر مچ‌بند: گیت‌وی مالک اسکن (و از چه زمانی)، گیت‌وی‌هایی که همین حالا
    می‌بینندش، اسکن برنامه‌ریزی‌شده، و نتیجهٔ آخر. برای هر گیت‌وی: مچ‌بندهای
    برنامه‌ریزی‌شده و مالک‌شده، ظرفیت، و تعداد نتیجه‌های یک ساعت اخیر.

    «در حال اسکن» فقط بعد از رویداد scan_started فرم‌ور و تا SCAN_TIMEOUT_S
    ثانیه، یا تا رسیدن نتیجه، نشان داده می‌شود. بدون آن رویداد: «منتظر اسکن».
    """
    now = now if now is not None else time.time()
    # این فراخوانی قفل داخلی دارد؛ پس باید بیرون از _lock باشد.
    policy = employee_scan_policy(now)
    planned_by_gw = policy.get("health_by_gateway") or {}
    planned_gw = {mac: gw for gw, macs in planned_by_gw.items() for mac in macs}
    with _lock:
        c = db()
        owners = _band_leases.owners()
        resumed_seen: set[str] = set()
        for m in [m for m, v in _scan_started.items() if now - v["since"] > 3600]:
            del _scan_started[m]
        scans = {m: dict(v) for m, v in _scan_started.items()}
        names = {r["mac"]: r["name"] for r in c.execute("SELECT mac,name FROM employees WHERE mac IS NOT NULL")}
        registry = {r["gw"]: r["label"] for r in c.execute(
            "SELECT gw,label FROM gateway_registry WHERE kind='installed' ORDER BY gw")}
        live = {r["gw"]: r["last_seen"] for r in c.execute("SELECT gw,last_seen FROM gateways")}
        seen: dict[str, list] = {}
        for r in c.execute(
                "SELECT mac,gw,rssi,seen_at FROM band_observations WHERE seen_at BETWEEN ? AND ?",
                (now - PRESENCE_TTL, now)):
            seen.setdefault(r["mac"], []).append(
                {"gw": r["gw"], "rssi": r["rssi"], "seen_at": r["seen_at"]})
        last = {r["mac"]: dict(r) for r in c.execute(
            "SELECT h.ts,h.gw,h.mac,h.state,h.fail,h.n,h.avg FROM health h "
            "JOIN (SELECT mac,MAX(ts) AS ts FROM health GROUP BY mac) m "
            "ON h.mac=m.mac AND h.ts=m.ts")}
        results = [dict(r) for r in c.execute(
            "SELECT ts,gw,mac,state,fail,n,avg FROM health ORDER BY ts DESC LIMIT 30")]
        counts: dict[tuple, int] = {}
        for r in c.execute(
                "SELECT gw,state,COUNT(*) AS k FROM health WHERE ts>=? GROUP BY gw,state",
                (now - 3600,)):
            counts[(r["gw"], r["state"])] = r["k"]
        # آخرین رویداد توقف/ادامهٔ هر گیت‌وی: اگر آخرین‌اش توقف باشد، اسکن معلق است
        pauses: dict[str, dict] = {}
        for r in c.execute(
                "SELECT ts,gw,kind,mac FROM events WHERE kind IN ('scan_paused','scan_resumed') "
                "AND ts>=? ORDER BY id DESC LIMIT 300", (now - 900,)):
            if r["gw"] in pauses or r["gw"] in resumed_seen:
                continue
            if r["kind"] == "scan_paused":
                pauses[r["gw"]] = {"ts": r["ts"], "mac": r["mac"]}
            else:
                resumed_seen.add(r["gw"])
        manual_active = [dict(r) for r in c.execute(
            "SELECT mac,gateway,status,requested_at FROM manual_measurements "
            "WHERE status IN ('pending','queued','started') AND expires_at>?", (now,))]
        logic_gateways = [{"gw": gw, "label": registry.get(gw) or gw,
                           "online": bool(live.get(gw) and 0 <= now - live[gw] <= GATEWAY_ONLINE_TTL)}
                          for gw in sorted(set(registry) | set(planned_by_gw))]
    macs = sorted(set(planned_gw) | set(owners) | set(seen) | set(scans))
    bands = []
    for mac in macs:
        owner = owners.get(mac)
        plan = planned_gw.get(mac)
        res = last.get(mac)
        since = owner["since"] if owner else None
        scan = scans.get(mac)
        scan_active = scan is not None and now - scan["since"] <= SCAN_TIMEOUT_S
        if scan and res and res["ts"] >= scan["since"]:
            # نتیجهٔ بعد از شروع، اسکن را تمام می‌کند
            state = "done" if res["state"] == "done" else "failed"
        elif scan_active:
            state = "scanning"
        elif plan is None and owner is None and scan is None:
            state = "off_duty"
        elif res and (since is None or res["ts"] >= since):
            state = "done" if res["state"] == "done" else "failed"
        else:
            # بدون رویداد شروع (یا مهلت گذشته و بی‌نتیجه) حدس نمی‌زنیم
            state = "waiting"
        bands.append({
            "scan_started_at": scan["since"] if scan_active else None,
            "mac": mac, "name": names.get(mac),
            "owner_gw": owner["gw"] if owner else None,
            "owner_since": since,
            "owner_held_s": (round(now - since) if since else None),
            "planned_gw": plan,
            "seen_by": sorted(seen.get(mac, []), key=lambda s: -(s["rssi"] or -999)),
            "state": state,
            "last_result": res,
        })
    gateways = []
    for gw in sorted(set(registry) | set(planned_by_gw)):
        last_seen = live.get(gw)
        gateways.append({
            "gw": gw, "label": registry.get(gw) or gw,
            "online": bool(last_seen and 0 <= now - last_seen <= GATEWAY_ONLINE_TTL),
            "planned": list(planned_by_gw.get(gw, [])),
            "owned": sorted(m for m, o in owners.items() if o["gw"] == gw),
            "capacity": _band_leases.capacity,
            "done_1h": counts.get((gw, "done"), 0),
            "failed_1h": counts.get((gw, "failed"), 0),
        })
    logic = scan_logic(now, gateways=logic_gateways, planned=planned_by_gw, owners=owners,
                       scans={m: s for m, s in scans.items() if now - s["since"] <= SCAN_TIMEOUT_S},
                       seen=seen, pauses=pauses, manuals=manual_active, names=names)
    return {"ok": True, "generated_at": now, "bands": bands, "gateways": gateways,
            "results": results, "logic": logic, "lease": _lease_params(db())}


def gateway_temp_measure(doc: dict, now: float | None = None):
    """درخواست دما و رطوبت یک گیت‌وی — با پرچم has_dht و مهلت مشخص.

    برمی‌گرداند: (ok، متن خطا، اطلاعات). خطاهای ممکن:
    forbidden، unauthorized، not found، gateway no temp sensor،
    gateway measure busy، gateway temp timeout.
    """
    moment = time.time() if now is None else float(now)
    actor = str((doc or {}).get("actor") or "").strip().lower()
    if not actor or not can_manage_gateways(get_role(actor)):
        return False, "forbidden", {}
    gw = str((doc or {}).get("gw") or "").strip().lower()
    with _lock:
        c = db()
        row = c.execute("SELECT * FROM gateway_registry WHERE gw=?", (gw,)).fetchone()
        if row is None:
            return False, "not found", {}
        if not row["has_dht"]:
            return False, "gateway no temp sensor", {"gw": gw}
        ok, error, created = temp_measure_policy.create(
            c, actor=actor, gw=gw, now=moment)
    if not ok:
        return False, error, created
    command = created["command"]
    try:
        sent, detail = publish(
            f"roztash/{gw}/cmd",
            json.dumps(command, separators=(",", ":")), retained=False)
    except Exception:
        sent, detail = False, "publish failed"
    if not sent:
        with _lock:
            temp_measure_policy.publish_failed(db(), created["request_id"], moment)
        # فرمان منتشر نشد ⇒ پاسخی هم نمی‌رسد؛ همان خطای مهلت گزارش می‌شود.
        return False, "gateway temp timeout", {"gw": gw}
    log(f"temp measure requested gw={gw} request={created['request_id']}")
    # تا مهلت مقرر منتظر پاسخ گیت‌وی می‌مانیم (حدود ۱۰ ثانیه)
    deadline = moment + 10.0
    while True:
        time.sleep(0.25)
        with _lock:
            ok, error, info = temp_measure_policy.status(
                db(), created["request_id"], time.time())
        if not ok:
            return False, error, {}
        if info.get("status") == "done":
            with _lock:
                reg = db().execute(
                    "SELECT temp_offset,humidity_offset FROM gateway_registry WHERE gw=?",
                    (gw,)).fetchone()
            cal = _calibration_fields(
                {"temperature": info.get("temperature"), "humidity": info.get("humidity")},
                reg["temp_offset"] if reg else 0.0, reg["humidity_offset"] if reg else 0.0)
            return True, "", {"gw": gw, "request_id": created["request_id"], **cal}
        if info.get("status") == "failed":
            return False, "gateway temp timeout", {"gw": gw}
        if time.time() >= deadline:
            with _lock:
                temp_measure_policy.expire(db(), time.time())
                db().commit()
            return False, "gateway temp timeout", {"gw": gw}


def gateway_diagnostic(doc: dict, now: float | None = None):
    """Start or poll one owner-only gateway diagnostic without changing policy."""
    moment = time.time() if now is None else float(now)
    actor = str((doc or {}).get("actor") or "").strip().lower()
    if not actor or not can_manage_gateways(get_role(actor)):
        return False, "forbidden", {}
    action = str((doc or {}).get("action") or "").strip()
    if action == "status":
        with _lock:
            return diagnostic_policy.status(db(), (doc or {}).get("request_id"), moment)
    with _lock:
        ok, error, info, command_doc = diagnostic_policy.create(
            db(), actor=actor, action=action, gw=(doc or {}).get("gw"),
            mac=(doc or {}).get("mac"), now=moment)
    if not ok:
        return False, error, info
    try:
        sent, _detail = publish(
            f"roztash/{info['gw']}/cmd",
            json.dumps(command_doc, separators=(",", ":")), retained=False)
    except Exception:
        sent = False
    if not sent:
        with _lock:
            info = diagnostic_policy.publish_failed(db(), info["request_id"], moment)
        return False, "publish failed", info
    return True, "", info


def command(doc: dict) -> tuple[bool, str, dict]:
    """فرمان را روی roztash/<gw>/cmd منتشر می‌کند؛ گیت‌وی همان مچ‌بند را می‌فرستد.

    برمی‌گرداند: (ok، متن خطا، اطلاعات مسیر). مچ‌بند ناشناس باشد، سراغ
    تازه‌ترین گیت‌وی می‌رود.
    """
    action = str((doc or {}).get("action") or "").strip()
    mac = str((doc or {}).get("mac") or "").strip().lower()
    gw = str((doc or {}).get("gw") or "").strip()
    emergency = bool((doc or {}).get("emergency"))
    if action not in ACTIONS:
        return False, "unknown action", {}
    with _lock:
        if not gw:
            row = db().execute("SELECT gw FROM bands WHERE mac = ?",
                               (mac,)).fetchone()
            if row:
                gw = row["gw"]
        if not gw:
            row = db().execute(
                "SELECT gw FROM gateways ORDER BY last_seen DESC LIMIT 1"
            ).fetchone()
            if row:
                gw = row["gw"]
    if not gw:
        return False, "no gateway known yet", {}
    if not emergency:
        try:
            policy = employee_scan_policy()
        except ValueError:
            return False, "gateway scan capacity exceeded", {}
    else:
        policy = {"active_macs": []}
    with _lock:
        assigned = db().execute("SELECT mac,staff_group FROM employees WHERE mac=?", (mac,)).fetchone()
    if emergency and (assigned is None or assigned["staff_group"] != "hse"):
        return False, "emergency vibration is only for HSE", {}
    if not emergency and assigned is not None and mac not in policy["health_macs"]:
        return False, "employee monitoring is paused or outside scheduled hours", {}
    topic = f"roztash/{gw}/cmd"
    command_doc = {"action": action, "mac": mac}
    if emergency:
        command_doc["emergency"] = True
    payload = json.dumps(command_doc, ensure_ascii=False)
    ok, detail = publish(topic, payload)
    log(f"command {action} mac={mac or '-'} gw={gw}: {detail}")
    return ok, ("" if ok else detail), {"gw": gw, "topic": topic, "payload": payload}


# ───────────────────────────── HTTP ─────────────────────────────

class Server(ThreadingHTTPServer):
    """سرور HTTP — خطای قطع ناگهانی کلاینت را یک‌خطی لاگ می‌کند.

    مرورگر وقتی تب را می‌بندد وسط پاسخ سوکت را قطع می‌کند؛ بدون این،
    هر بار یک traceback کامل وارد لاگ می‌شود.
    """

    def handle_error(self, request, client_address) -> None:  # noqa: N802 — امضای والد
        exc = sys.exc_info()[1]
        log(f"client error from {client_address[0]}: {type(exc).__name__}: {exc}")


class Handler(BaseHTTPRequestHandler):
    server_version = "roztash-bridge/0.2"

    def _send(self, code: int, doc: dict) -> None:
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        try:
            if (getattr(self, "command", "") or "").upper() in ("POST", "PUT", "DELETE", "PATCH"):
                import telemetry
                telemetry.track("bridge_http_write", {
                    "method": self.command.upper(),
                    "path": (self.path or "").split("?", 1)[0][:120],
                    "status": int(code), "ok": 200 <= int(code) < 300})
        except Exception:
            pass

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(200, {"ok": True, "db": DB_PATH,
                             "uptime_s": round(time.time() - _started_at, 1)})
        elif path == "/api/snapshot":
            self._send(200, snapshot())
        elif path == "/api/events":
            snap = snapshot()
            self._send(200, {"ok": True, "events": snap["events"]})
        elif path == "/api/employees":
            self._send(200, {"ok": True, "employees": employees_list()})
        elif path == "/api/monitoring":
            self._send(200, {"ok": True, "scan_policy": employee_scan_policy()})
        elif path == "/api/monitoring/settings":
            self._send(200, monitoring_settings())
        elif path == "/api/bands":
            self._send(200, {"ok": True, "bands": bands_list()})
        elif path == "/api/bands/scan":
            actor = verify_request("GET", self.path, b"", self.headers)
            if not actor:
                self._send(401, {"ok": False, "error": "unauthorized"})
                return
            try:
                devices = discover_bands_for_admin(actor)
            except PermissionError:
                self._send(403, {"ok": False, "error": "forbidden"})
                return
            except RuntimeError as exc:
                self._send(503, {"ok": False, "error": str(exc)})
                return
            self._send(200, {"ok": True, "devices": devices})
        elif path == "/api/catalogs":
            self._send(200, {"ok": True, "catalogs": catalogs_list()})
        elif path == "/api/gateways":
            self._send(200, {"ok": True, "gateways": gateways_registry_list()})
        elif path == "/api/scan-board":
            self._send(200, scan_board())
        elif path == "/api/netinfo":
            qs = parse_qs(urlparse(self.path).query)
            self._send(200, netinfo(include_pass=qs.get(
                "include_pass", ["0"])[0] == "1"))
        elif path.startswith("/api/photo/"):
            self._send_photo(unquote(path[len("/api/photo/"):]))
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def _send_photo(self, mac: str) -> None:
        got = get_photo(mac)
        if got is None:
            self._send(404, {"ok": False, "error": "no photo"})
            return
        data, mime = got
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path not in ("/api/command", "/api/measurements", "/api/alerts/ack",
                        "/api/gateways/diagnostics", "/api/gateways/measure",
                        "/api/gateways/alarm", "/api/gateways/wifi_ap",
                        "/api/gateways/discover", "/api/employees", "/api/monitoring", "/api/monitoring/settings",
                        "/api/bands", "/api/catalogs", "/api/gateways"):
            self._send(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length < 0:
                raise ValueError("invalid content length")
            if length > 8_000_000:  # عکس پرسنلی base64 هم جا می‌شود
                self._send(413, {"ok": False, "error": "body too large"})
                return
            body = self.rfile.read(length)
            doc = json.loads(body or b"{}")
            if not isinstance(doc, dict):
                raise ValueError("body must be an object")
        except Exception:
            self._send(400, {"ok": False, "error": "bad json body"})
            return
        if path in ("/api/monitoring", "/api/monitoring/settings", "/api/measurements",
                    "/api/gateways/diagnostics", "/api/gateways/measure",
                    "/api/gateways/alarm", "/api/gateways/wifi_ap",
                    "/api/alerts/ack", "/api/gateways/discover"):
            actor = verify_request("POST", self.path, body, self.headers)
            if not actor or doc.get("actor") != actor:
                self._send(401, {"ok": False, "error": "unauthorized"})
                return
        if path == "/api/measurements":
            ok, err, info = request_measurement(doc)
            self._send(200 if ok else (403 if err == "forbidden" else 400),
                       {"ok":ok,"error":err or None,"info":info})
        elif path == "/api/gateways/alarm":
            ok, err, info = gateway_alarm(doc)
            code = 200 if ok else (403 if err == "forbidden" else
                   (404 if err == "not found" else 400))
            self._send(code, {"ok": ok, "error": err or None, "info": info})
        elif path == "/api/gateways/wifi_ap":
            ok, err, info = gateway_wifi_update(doc)
            code = 200 if ok else (403 if err == "forbidden" else
                   (404 if err == "not found" else
                    (503 if err == "publish failed" else 400)))
            self._send(code, {"ok": ok, "error": err or None, "info": info})
        elif path == "/api/gateways/measure":
            ok, err, info = gateway_temp_measure(doc)
            code = 200 if ok else (403 if err == "forbidden" else
                   (404 if err == "not found" else
                    (409 if err == "gateway measure busy" else
                     (504 if err == "gateway temp timeout" else 400))))
            self._send(code, {"ok": ok, "error": err or None, "info": info})
        elif path == "/api/gateways/diagnostics":
            ok, err, info = gateway_diagnostic(doc)
            code = 200 if ok else (403 if err == "forbidden" else
                   (409 if err == "diagnostic busy" else (404 if err == "not found" else 400)))
            self._send(code, {"ok":ok,"error":err or None,"info":info})
        elif path == "/api/alerts/ack":
            ok, err = acknowledge_live_alert(doc)
            self._send(200 if ok else (403 if err == "forbidden" else 400),
                       {"ok":ok,"error":err or None})
        elif path == "/api/gateways/discover":
            ok, err, rows = discover_network_gateways(actor=str(doc.get("actor") or ""))
            self._send(200 if ok else (403 if err == "forbidden" else 503),
                       {"ok":ok,"error":err or None,"gateways":rows})
        elif path == "/api/command":
            ok, err, info = command(doc)
            self._send(200 if ok else 400,
                       {"ok": ok, "info": info, "error": err or None})
        elif path == "/api/bands":
            ok, err = upsert_band(doc)
            self._send(200 if ok else 400, {"ok": ok, "error": err or None})
        elif path == "/api/catalogs":
            ok, err = upsert_catalog(doc)
            self._send(200 if ok else 400, {"ok": ok, "error": err or None})
        elif path == "/api/gateways":
            ok, err = upsert_gateway(doc)
            self._send(200 if ok else 400, {"ok": ok, "error": err or None})
        elif path == "/api/monitoring":
            ok, err = set_employee_monitoring(doc)
            code = 200 if ok else (403 if err == "forbidden" else 400)
            self._send(code, {"ok": ok, "error": err or None})
        elif path == "/api/monitoring/settings":
            ok, err = set_monitoring_settings(doc)
            code = 200 if ok else (403 if err == "forbidden" else 400)
            self._send(code, {"ok": ok, "error": err or None})
        else:
            ok, err = upsert_employee(doc)
            self._send(200 if ok else 400, {"ok": ok, "error": err or None})

    def do_DELETE(self) -> None:  # noqa: N802
        # دو سبک پذیرفته می‌شود: ?کلید=… و /<کلید> — برای کارکن، مچ‌بند،
        # تعاریف پایه و گیت‌وی‌ها
        path = self.path.split("?", 1)[0]
        qs = parse_qs(urlparse(self.path).query)
        if path.startswith("/api/employees/"):
            key, kind = unquote(path[len("/api/employees/"):]), "employees"
        elif path.startswith("/api/bands/"):
            key, kind = unquote(path[len("/api/bands/"):]), "bands"
        elif path.startswith("/api/catalogs/"):
            key, kind = unquote(path[len("/api/catalogs/"):]), "catalogs"
        elif path.startswith("/api/gateways/"):
            key, kind = unquote(path[len("/api/gateways/"):]), "gateways"
        elif path in ("/api/employees", "/api/bands"):
            key, kind = (qs.get("mac") or [""])[0], path.rsplit("/", 1)[1]
        elif path == "/api/catalogs":
            key, kind = (qs.get("id") or [""])[0], "catalogs"
        elif path == "/api/gateways":
            key, kind = (qs.get("gw") or [""])[0], "gateways"
        else:
            self._send(404, {"ok": False, "error": "not found"})
            return
        if kind == "employees":
            actor = verify_request("DELETE", self.path, b"", self.headers)
            if not actor:
                self._send(401, {"ok": False, "error": "unauthorized"})
                return
            if not can_delete_employees(get_role(actor)):
                self._send(403, {"ok": False, "error": "forbidden"})
                return
            ok, err = remove_employee(key)
            code = 200 if ok else (400 if err == "invalid mac" else 404)
        elif kind == "bands":
            ok, err = remove_band(key)
            code = 200 if ok else (
                400 if err == "invalid mac" else
                409 if err == "assigned" else 404)
        elif kind == "gateways":
            ok, err = remove_gateway(key)
            code = 200 if ok else (400 if err == "invalid gw" else 404)
        else:
            ok, err = remove_catalog(key)
            code = 200 if ok else (
                400 if err == "invalid id" else
                409 if err == "has children" else 404)
        self._send(code, {"ok": ok, "error": err or None})

    def log_message(self, format: str, *args) -> None:  # noqa: A002 — امضای والد
        return


def main() -> None:
    db()  # Finish schema setup before either worker can access the connection.
    try:
        import telemetry
        telemetry.install("bridge", version=applog.app_version())
    except Exception:
        pass
    
    # Start discovery server for zero-config networking
    discovery_server = DiscoveryServer(MQTT_HOST, int(MQTT_PORT))
    threading.Thread(target=discovery_server.start, daemon=True).start()
    log(f"discovery server started on port {DISCOVERY_PORT}")
    
    threading.Thread(target=subscriber_loop, daemon=True).start()
    threading.Thread(target=scan_policy_loop, daemon=True).start()
    srv = Server((HTTP_HOST, HTTP_PORT), Handler)
    log(f"http on http://{HTTP_HOST}:{HTTP_PORT}  db={DB_PATH}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        discovery_server.stop()
        log("bye")


if __name__ == "__main__":
    main()
