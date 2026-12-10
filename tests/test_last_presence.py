# -*- coding: utf-8 -*-
"""آخرین حضور مچ‌بند: وقتی خارج از دید است، آخرین دید و موقعیت نشان داده و در هشدار ثبت می‌شود.

    python3 tests/test_last_presence.py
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
GW = "gw-last-1"
MAC = "f3:b6:d6:b7:47:d7"
AGO = 900.0  # مچ‌بند ۱۵ دقیقه پیش آخرین بار دیده شد


def check(label, cond):
    print(("OK  " if cond else "FAIL"), "—", label)
    if not cond:
        raise SystemExit(1)


fixture_dir = tempfile.mkdtemp(prefix="last-presence-")
bridge.DB_PATH = os.path.join(fixture_dir, "live.db")
bridge.PHOTOS_DIR = os.path.join(fixture_dir, "photos")

with patch.object(bridge.time, "time", return_value=NOW - AGO):
    bridge.ingest(f"roztash/{GW}/status", json.dumps({
        "gw": GW, "zone": "سالن A", "fw": "0.5.7", "online": True, "rssi": -60,
        "uptime_s": 10, "bands_seen": 1, "adv_seen": 1}), recv_ts=NOW - AGO)
    bridge.ingest(f"roztash/{GW}/presence", json.dumps({
        "gw": GW, "ts": 1, "bands": [{"mac": MAC, "rssi": -70}], "n": 1}),
        recv_ts=NOW - AGO)
ok, err = bridge.upsert_employee({"mac": MAC, "name": "رضا محمدی"})
check("کارکن ثبت شد", ok and not err)

snap = bridge.snapshot(now=NOW)
emp = {x["mac"]: x for x in snap["employees"]}[MAC]
check("مچ‌بند خارج از دید است", emp["present"] is False)
check("آخرین حضور گیت‌وی ثبت است", (emp.get("last_presence") or {}).get("gw") == GW)
check("آخرین حضور زمان دارد", emp.get("last_seen") is not None)
check("سن آخرین حضور درست است", abs((emp.get("last_seen_age_s") or 0) - AGO) < 1)

# هشدار اندازه‌گیری: مچ‌بند خارج از دید → آخرین موقعیت در رکورد هشدار
c = bridge.db()
person = dict(emp, status="warn", issues=["measure_unavailable"], scan_allowed=True)
opened = bridge.operational_alert_policy.sync(c, [person], [], NOW)
c.commit()
check("هشدار تازه باز شد", len(opened) == 1)
view = bridge.operational_alert_policy.view(c, NOW)
alert = view["alerts_active"][0]
check("هشدار آخرین موقعیت را دارد", alert["last_location"] == GW or alert["last_location"] == "سالن A")
check("هشدار زمان آخرین حضور را دارد", alert["last_seen"] is not None)
check("مکان هشدار همان آخرین موقعیت است", alert["location"] == alert["last_location"])

# همان هشدار در سیکل بعد باز می‌ماند و رکورد تازه نمی‌سازد
opened_again = bridge.operational_alert_policy.sync(c, [person], [], NOW + 2)
c.commit()
check("هشدار تکراری ساخته نمی‌شود", opened_again == [])
print("نتیجه: همهٔ بررسی‌ها پاس شدند")

# مسیر همگام‌سازی پل: هشدار تازه برای کارکن دیگری، با خط لاگ آخرین موقعیت
MAC2 = "f3:b6:d6:b7:47:d8"
ok, err = bridge.upsert_employee({"mac": MAC2, "name": "مریم احمدی"})
person2 = dict(emp, mac=MAC2, name="مریم احمدی", status="warn",
               issues=["measure_unavailable"], scan_allowed=True,
               last_presence=dict(emp["last_presence"]))
view2 = bridge._sync_operational_alerts(c, [person, person2], [], NOW + 4)
check("پل هشدار تازه را از مسیر همگام‌سازی ثبت کرد", len(view2["alerts_active"]) == 2)

# ساعت دقیق آخرین حضور (نه «۱۵ دقیقه پیش») برای کارت و داشبورد
check("آخرین حضور زمان ISO دارد", (emp.get("last_presence") or {}).get("seen_at") is not None)
sys.path.insert(0, os.path.join(ROOT, "src"))
from datetime import datetime  # noqa: E402
from components import common  # noqa: E402
stamp = datetime.now().astimezone().replace(hour=9, minute=5, second=0, microsecond=0)
check("امروز فقط ساعت نمایش داده می‌شود", common.clock_text(stamp.isoformat()) == "۰۹:۰۵")
from datetime import timedelta  # noqa: E402
older = (stamp - timedelta(days=2)).isoformat()
check("روز دیگر تاریخ هم نمایش داده می‌شود", "-" in common.clock_text(older)
      and common.clock_text(older).endswith(common.fa_num(stamp.strftime("%H:%M"))))
check("مقدار خالی خط تیره است", common.clock_text(None) == "—")
