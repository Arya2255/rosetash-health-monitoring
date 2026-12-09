#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست قابلیت سنسور دما و رطوبت DHT11 گیت‌وی در پل.

پوشش: پرچم has_dht در دفتر گیت‌وی، ذخیره و نمایش دما/رطوبت از پیام
وضعیت، و endpoint اندازه‌گیری دستی با خطاهای مشخص.

بدون شبکه و بدون MQTT؛ فقط کتابخانهٔ استاندارد پایتون:

    python3 tests/test_gateway_temp_measure.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import bridge  # noqa: E402

NOW = 1_700_000_000.0
OWNER = "owner@example.test"


def main() -> None:
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="gw-temp-test-"), "live.db")
    # نقش‌ها در فایل تنظیمات زندگی می‌کنند — در تست، نقش owner را مستقیم
    # می‌گذاریم تا به فایل واقعی کاربر دست نخورد.
    original_get_role = bridge.get_role
    bridge.get_role = lambda email: "owner" if email == OWNER else ""

    # ── گیت‌وی بدون سنسور: درخواست باید رد شود ──
    ok, _ = bridge.upsert_gateway({"gw": "gw-plain", "label": "بدون سنسور"})
    assert ok
    row = [r for r in bridge.gateways_registry_list() if r["gw"] == "gw-plain"][0]
    assert row["has_dht"] in (0, False), row
    ok, err, _info = bridge.gateway_temp_measure({"actor": OWNER, "gw": "gw-plain"})
    assert (ok, err) == (False, "gateway no temp sensor"), (ok, err)

    # ── گیت‌وی ناشناس ──
    ok, err, _info = bridge.gateway_temp_measure({"actor": OWNER, "gw": "gw-nope"})
    assert (ok, err) == (False, "not found"), (ok, err)

    # ── فعال کردن سنسور و ذخیره‌شدن آن ──
    ok, err = bridge.upsert_gateway({"gw": "gw-dht", "label": "سالن با DHT11", "has_dht": True})
    assert ok and err == "", (ok, err)
    row = [r for r in bridge.gateways_registry_list() if r["gw"] == "gw-dht"][0]
    assert row["has_dht"] in (1, True), row

    # ── ویرایش جزئی نباید پرچم سنسور را پاک کند ──
    ok, _ = bridge.upsert_gateway({"gw": "gw-dht", "zone": "فیلتر"})
    assert ok
    row = [r for r in bridge.gateways_registry_list() if r["gw"] == "gw-dht"][0]
    assert row["has_dht"] in (1, True), row
    assert row["zone"] == "فیلتر"

    # ── خاموش کردن سنسور ──
    ok, _ = bridge.upsert_gateway({"gw": "gw-dht", "has_dht": False})
    assert ok
    row = [r for r in bridge.gateways_registry_list() if r["gw"] == "gw-dht"][0]
    assert row["has_dht"] in (0, False), row

    # ── مقدار نامعتبر پرچم ──
    ok, err = bridge.upsert_gateway({"gw": "gw-dht", "has_dht": "yes"})
    assert (ok, err) == (False, "invalid has_dht"), (ok, err)

    # ── سنسور را دوباره روشن می‌کنیم ──
    bridge.upsert_gateway({"gw": "gw-dht", "has_dht": True})

    # ── دما و رطوبت از پیام وضعیت به snapshot می‌رسد ──
    bridge.ingest("roztash/gw-dht/status", json.dumps({
        "gw": "gw-dht", "zone": "فیلتر", "fw": "0.5.6-dht11", "online": True,
        "ip": "192.168.100.5", "temperature": 24.5, "humidity": 48.0}),
        recv_ts=NOW - 5)
    snap = bridge.snapshot(now=NOW)
    mg = {r["gw"]: r for r in snap["map_gateways"]}
    assert mg["gw-dht"]["has_dht"] is True, mg["gw-dht"]
    assert mg["gw-dht"]["temperature"] == 24.5, mg["gw-dht"]
    assert mg["gw-dht"]["humidity"] == 48.0, mg["gw-dht"]

    # ── خوانش ناقص یا بیرون از بازه پذیرفته نمی‌شود ──
    bridge.ingest("roztash/gw-dht/status", json.dumps({
        "gw": "gw-dht", "online": True, "temperature": 24.5}), recv_ts=NOW - 4)
    snap = bridge.snapshot(now=NOW)
    mg = {r["gw"]: r for r in snap["map_gateways"]}
    assert mg["gw-dht"]["temperature"] is None, mg["gw-dht"]
    assert mg["gw-dht"]["humidity"] is None, mg["gw-dht"]

    bridge.ingest("roztash/gw-dht/status", json.dumps({
        "gw": "gw-dht", "online": True, "temperature": 500.0, "humidity": 10.0}),
        recv_ts=NOW - 3)
    snap = bridge.snapshot(now=NOW)
    mg = {r["gw"]: r for r in snap["map_gateways"]}
    assert mg["gw-dht"]["temperature"] is None, mg["gw-dht"]

    # ── گیت‌وی تعریف‌نشده هم دما را نشان می‌دهد، ولی پرچم سنسور ندارد ──
    bridge.ingest("roztash/gw-free/status", json.dumps({
        "gw": "gw-free", "online": True, "temperature": 19.0, "humidity": 55.0}),
        recv_ts=NOW - 2)
    snap = bridge.snapshot(now=NOW)
    mg = {r["gw"]: r for r in snap["map_gateways"]}
    assert mg["gw-free"]["registered"] is False
    assert mg["gw-free"]["has_dht"] is False
    assert mg["gw-free"]["temperature"] == 19.0

    # ── endpoint اندازه‌گیری: فرمان MQTT منتشر و پاسخ همبسته پذیرفته می‌شود ──
    published = []
    original_publish = bridge.publish
    bridge.publish = lambda topic, payload, retained=False: (
        published.append((topic, payload)) or (True, "sent"))

    try:
        # فرمان بدون پاسخ گیت‌وی باید با مهلت تمام شود
        import threading

        def answer_later():
            import time
            time.sleep(1.0)
            request_id = json.loads(published[0][1])["request_id"]
            bridge.ingest("roztash/gw-dht/temp", json.dumps({
                "gw": "gw-dht", "request_id": request_id,
                "temperature": 23.25, "humidity": 51.5}))

        worker = threading.Thread(target=answer_later, daemon=True)
        worker.start()
        ok, err, info = bridge.gateway_temp_measure(
            {"actor": OWNER, "gw": "gw-dht"})
        assert ok, (ok, err, info)
        assert err == "", err
        assert info["temperature"] == 23.2 and info["humidity"] == 51.5, info
        assert published and published[0][0] == "roztash/gw-dht/cmd", published
        command = json.loads(published[0][1])
        assert command["action"] == "measure_temp", command
        assert command["request_id"].startswith("temp-"), command
        assert command["ttl_s"] == 10, command
        worker.join(timeout=5)

        # نتیجهٔ فرمان دستی باید مستقیم در جدول گیت‌وی‌ها هم بنشیند تا
        # نشانگر نقشه بدون انتظار برای status بعدی به‌روز شود.
        snap = bridge.snapshot(now=NOW)
        mg = {r["gw"]: r for r in snap["map_gateways"]}
        assert mg["gw-dht"]["temperature"] == 23.2, mg["gw-dht"]
        assert mg["gw-dht"]["humidity"] == 51.5, mg["gw-dht"]
    finally:
        bridge.publish = original_publish

    # ── ناتوانی در انتشار فرمان ⇒ همان خطای مهلت گزارش می‌شود ──
    bridge.publish = lambda topic, payload, retained=False: (False, "broker down")
    try:
        ok, err, _info = bridge.gateway_temp_measure(
            {"actor": OWNER, "gw": "gw-dht"})
        assert (ok, err) == (False, "gateway temp timeout"), (ok, err)
    finally:
        bridge.publish = original_publish

    # ── دو درخواست هم‌زمان روی یک گیت‌وی: دومی «busy» می‌گیرد ──
    bridge.publish = lambda topic, payload, retained=False: (
        published.append((topic, payload)) or (True, "sent"))
    try:
        import threading

        def hold():
            import time
            time.sleep(3.0)

        worker = threading.Thread(target=hold, daemon=True)
        worker.start()
        # درخواست اول در یک نخ جدا
        result = {}

        def first():
            result["first"] = bridge.gateway_temp_measure(
                {"actor": OWNER, "gw": "gw-dht"})

        first_worker = threading.Thread(target=first, daemon=True)
        first_worker.start()
        import time
        time.sleep(0.7)
        ok, err, _info = bridge.gateway_temp_measure(
            {"actor": OWNER, "gw": "gw-dht"})
        assert (ok, err) == (False, "gateway measure busy"), (ok, err)
        first_worker.join(timeout=6)
        worker.join(timeout=1)
    finally:
        bridge.publish = original_publish

    # ── کنش بدون مجوز مدیریت گیت‌وی ──
    ok, err, _info = bridge.gateway_temp_measure({"actor": "", "gw": "gw-dht"})
    assert (ok, err) == (False, "forbidden"), (ok, err)
    ok, err, _info = bridge.gateway_temp_measure({"actor": "viewer@example.test", "gw": "gw-dht"})
    assert (ok, err) == (False, "forbidden"), (ok, err)

    bridge.get_role = original_get_role
    print("OK - all DHT11 temperature/humidity checks passed")


if __name__ == "__main__":
    main()
