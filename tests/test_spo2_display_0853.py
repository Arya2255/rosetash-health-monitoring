# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۵۳: نمایش اکسیژن روی کارت کارکن/داشبورد.

اگر آخرین مقدار زیر ۹۲ باشد، روی کارت نمایش داده نمی‌شود و همان مقدار
قابل‌نمایش قبلی می‌ماند تا دوباره ۹۲ یا بالاتر برسد. هشدارها و وضعیت
کارکن با مقدار واقعی کار می‌کنند و دست نمی‌خورند.

    python3 tests/test_spo2_display_0853.py
"""
import json
import os
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0853-")
import bridge  # noqa: E402

OWNER = "owner@example.test"
MAC = "aa:bb:cc:dd:ee:53"
GW = "gw-53"
fails = []


def check(cond, msg):
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        fails.append(msg)


def _fresh_db():
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="spo2-test-"), "live.db")
    bridge._db = None
    bridge.get_role = lambda email: "owner" if email == OWNER else ""
    return bridge.db()


def _gateway(c, last_seen):
    c.execute("INSERT INTO gateways(gw,last_seen) VALUES(?,?) "
              "ON CONFLICT(gw) DO UPDATE SET last_seen=excluded.last_seen", (GW, last_seen))
    c.commit()


def _vitals(c, ts, spo2):
    raw = [f"0A:{spo2:02X}00"] if spo2 is not None else []
    c.execute(
        "INSERT INTO vitals(ts,gw,mac,battery,spo2_ack,hrv_ack,steps,spo2_raw,hrv_raw,payload) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (ts, GW, MAC, 80, 1, 0, None, json.dumps(raw), "[]", "{}"))
    c.commit()


def _presence(c, ts):
    c.execute(
        "INSERT INTO band_observations(mac,gw,rssi,seen_at,address_type) VALUES(?,?,?,?,?) "
        "ON CONFLICT(mac,gw) DO UPDATE SET rssi=excluded.rssi, seen_at=excluded.seen_at",
        (MAC, GW, -60, ts, 1))
    c.commit()


FULL_WEEK = {d: [{"start": "00:00", "end": "23:59"}]
             for d in ("sat", "sun", "mon", "tue", "wed", "thu", "fri")}


def _schedule(c):
    c.execute("UPDATE employees SET weekly_schedule=? WHERE mac=?",
              (json.dumps(FULL_WEEK), MAC))
    c.commit()


def _view(c, now):
    old_mon = bridge._monitoring_state_for_mac
    old_vis = bridge._mac_data_visible
    try:
        bridge._monitoring_state_for_mac = lambda c, mac, now: {
            "scan_allowed": True, "scheduled_now": True, "monitoring_reason": "",
            "weekly_schedule": {}, "data_floor": None}
        bridge._mac_data_visible = lambda c, mac, ts, now, **kwargs: True
        rows = bridge._employees_view(c, now)
    finally:
        bridge._monitoring_state_for_mac = old_mon
        bridge._mac_data_visible = old_vis
    return next(r for r in rows if r["mac"] == MAC)


# ۱) مقدار سالم نمایش داده می‌شود
c = _fresh_db()
now = time.time()
_gateway(c, now)
_presence(c, now - 2)
ok, _ = bridge.upsert_employee({"mac": MAC, "name": "علی"})
assert ok
_schedule(c)
_vitals(c, now - 50, 98)
row = _view(c, now)
check(row["spo2_display"] == 98, f"اکسیژن ۹۸ → نمایش ۹۸ (گرفته: {row['spo2_display']})")
check((row["vitals"] or {}).get("spo2") == 98, "مقدار واقعی vitals.spo2 دست‌نخورده است")

# ۲) مقدار زیر ۹۲ تازه می‌رسد: روی کارت همان ۹۸ قبلی می‌ماند؛ هشدار/وضعیت واقعی
_vitals(c, now - 40, 88)
row = _view(c, now)
check((row["vitals"] or {}).get("spo2") == 88, "مقدار واقعی vitals.spo2 همان ۸۸ است")
check(row["spo2_display"] == 98,
      f"اکسیژن ۸۸ روی کارت نمایش داده نمی‌شود و قبلی (۹۸) می‌ماند (گرفته: {row['spo2_display']})")
check("spo2_low_unconfirmed" in row["issues"] or "spo2_low" in row["issues"],
      f"هشدار افت اکسیژن با مقدار واقعی همچنان هست: {row['issues']}")
check(row["status"] == "danger", f"وضعیت اضطراری (۸۸ < ۹۲) دست‌نخورده است: {row['status']}")

# ۳) مقدار بعدی زیر ۹۲: همچنان همان قبلی
_vitals(c, now - 30, 90)
row = _view(c, now)
check(row["spo2_display"] == 98, f"اکسیژن ۹۰ هم پنهان و قبلی مانده: {row['spo2_display']}")

# ۴) رسیدن دوباره به ۹۲ یا بالاتر: مقدار تازه نمایش داده می‌شود
_vitals(c, now - 20, 92)
row = _view(c, now)
check(row["spo2_display"] == 92, f"اکسیژن ۹۲ → نمایش ۹۲ (گرفته: {row['spo2_display']})")
_vitals(c, now - 10, 97)
row = _view(c, now)
check(row["spo2_display"] == 97, f"اکسیژن ۹۷ → نمایش ۹۷ (گرفته: {row['spo2_display']})")

# ۵) اگر هیچ مقدار ≥۹۲ در تاریخچه نبود: «—» (مقدار پایین هم نمایش داده نمی‌شود)
c2 = _fresh_db()
now = time.time()
_gateway(c2, now)
_presence(c2, now - 2)
bridge.upsert_employee({"mac": MAC, "name": "علی"})
_schedule(c2)
_vitals(c2, now - 15, 85)
row = _view(c2, now)
check((row["vitals"] or {}).get("spo2") == 85, "مقدار واقعی ۸۵ ثبت است")
check(row["spo2_display"] is None,
      f"بدون مقدار قابل‌نمایش قبلی، کارت «—» نشان می‌دهد (گرفته: {row['spo2_display']})")

print("\nFAILED:" if fails else "\nALL PASSED", fails if fails else "")
sys.exit(1 if fails else 0)
