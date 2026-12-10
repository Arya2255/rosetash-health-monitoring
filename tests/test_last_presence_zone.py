# -*- coding: utf-8 -*-
"""آخرین مکان حضور: نام منطقهٔ گزارش‌شده توسط گیت‌وی باید بعد از قطع مچ‌بند نشان داده شود.

    python3 tests/test_last_presence_zone.py
"""
import json
import os
import sys
import tempfile
from unittest.mock import patch

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "backend"))
import bridge  # noqa: E402

NOW = 1_700_000_000.0
GW = "gw-filter-1"
MAC = "f3:b6:d6:b7:47:d9"
ZONE = "سالن فیلتر"


def check(label, cond):
    print(("OK  " if cond else "FAIL"), "—", label)
    if not cond:
        raise SystemExit(1)


fixture_dir = tempfile.mkdtemp(prefix="last-zone-")
bridge.DB_PATH = os.path.join(fixture_dir, "live.db")
bridge.PHOTOS_DIR = os.path.join(fixture_dir, "photos")

# گیت‌وی فقط با پیام وضعیت خودش منطقه را گزارش می‌کند؛ در ثبت گیت‌وی‌ها نیست
with patch.object(bridge.time, "time", return_value=NOW - 600):
    bridge.ingest(f"roztash/{GW}/status", json.dumps({
        "gw": GW, "zone": ZONE, "fw": "0.5.7", "online": True, "rssi": -60,
        "uptime_s": 10, "bands_seen": 1, "adv_seen": 1}), recv_ts=NOW - 600)
    bridge.ingest(f"roztash/{GW}/presence", json.dumps({
        "gw": GW, "ts": 1, "bands": [{"mac": MAC, "rssi": -70}], "n": 1}),
        recv_ts=NOW - 600)
ok, err = bridge.upsert_employee({"mac": MAC, "name": "علی تست"})
check("کارکن ثبت شد", ok)

snap = bridge.snapshot(now=NOW)
emp = {x["mac"]: x for x in snap["employees"]}[MAC]
last = emp.get("last_presence") or {}
check("مچ‌بند خارج از دید است", emp["present"] is False)
check("آخرین مکان نام منطقه است، نه شناسهٔ گیت‌وی", last.get("zone") == ZONE)

c = bridge.db()
person = dict(emp, status="warn", issues=["measure_unavailable"], scan_allowed=True)
bridge._sync_operational_alerts(c, [person], [], NOW)
view = bridge.operational_alert_policy.view(c, NOW)
alert = view["alerts_active"][0]
check("هشدار آخرین مکان را با نام منطقه دارد", alert["last_location"] == ZONE)
print("نتیجه: همهٔ بررسی‌ها پاس شدند")
