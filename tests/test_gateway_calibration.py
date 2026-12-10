#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست کالیبراسیون (افست) سنسور دما و رطوبت DHT11 گیت‌وی.

پوشش:
- مهاجرت دیتابیس قدیمی، ذخیرهٔ افست، ویرایش جزئی و اعتبارسنجی ±۱۰
- اصلاح‌شده = خام + افست در snapshot (نقشه/کارت) و در اندازه‌گیری دستی
- اعتبارسنجی بازهٔ DHT11 روی خام، و محدودشدن خروجی اصلاح‌شده به بازهٔ فیزیکی
- نمایش خام/افست در کارت و راهنمای نشانگر، و فیلدهای فرم تعریف گیت‌وی

بدون شبکه و بدون MQTT:
    python tests/test_gateway_calibration.py
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

os.environ.setdefault("ROZTASH_LIVE", "0")
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
import bridge  # noqa: E402
import components.gateway_form as gateway_form  # noqa: E402
import views.gateways as gateways_view  # noqa: E402
import views.map as map_view  # noqa: E402

NOW = 1_700_000_000.0
OWNER = "owner@example.test"


def _registry(gw: str) -> dict:
    return [r for r in bridge.gateways_registry_list() if r["gw"] == gw][0]


def _map(snap: dict) -> dict:
    return {r["gw"]: r for r in snap["map_gateways"]}


def _find_by_data(root, data: str) -> list:
    """همهٔ کنترل‌های زیر root با data مشخص (داخل Row و ستون‌ها هم)."""
    found, stack = [], [root]
    while stack:
        node = stack.pop()
        if getattr(node, "data", None) == data:
            found.append(node)
        for child in (getattr(node, "controls", None) or []):
            stack.append(child)
        content = getattr(node, "content", None)
        if content is not None and not isinstance(content, str):
            stack.append(content)
    return found


def _status(gw: str, temperature, humidity, recv_ts: float) -> None:
    bridge.ingest(f"roztash/{gw}/status", json.dumps({
        "gw": gw, "zone": "فیلتر", "fw": "0.5.6-dht11", "online": True,
        "ip": "192.168.100.5", "temperature": temperature, "humidity": humidity}),
        recv_ts=recv_ts)


def check_migration_of_old_database() -> None:
    """دیتابیس قدیمی (بدون ستون‌های افست) باید بدون از دست رفتن داده مهاجرت کند."""
    folder = tempfile.mkdtemp(prefix="gw-calib-migrate-")
    path = os.path.join(folder, "live.db")
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE gateway_registry(gw TEXT PRIMARY KEY, label TEXT, zone TEXT, "
                "kind TEXT, x REAL, y REAL, note TEXT, mac TEXT, created_at REAL, "
                "updated_at REAL, has_dht INTEGER NOT NULL DEFAULT 0)")
    con.execute("INSERT INTO gateway_registry(gw,label,kind,has_dht,created_at,updated_at) "
                "VALUES('gw-old','قدیمی','installed',1,1.0,1.0)")
    con.commit()
    con.close()
    code = (
        "import sys; sys.path.insert(0, r'%s'); import bridge; "
        "bridge.DB_PATH = r'%s'; "
        "r = [x for x in bridge.gateways_registry_list() if x['gw'] == 'gw-old'][0]; "
        "print(r['has_dht'], r['temp_offset'], r['humidity_offset'], r['label'])"
    ) % (os.path.join(_HERE, "..", "backend"), path)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         encoding="utf-8", timeout=120, env=dict(os.environ, PYTHONUTF8="1"))
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.strip().split()[:3] == ["1", "0.0", "0.0"], out.stdout


def backend_checks() -> None:
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="gw-calib-test-"), "live.db")
    original_get_role = bridge.get_role
    bridge.get_role = lambda email: "owner" if email == OWNER else ""
    try:
        # ── پیش‌فرض صفر ──
        ok, err = bridge.upsert_gateway({"gw": "gw-cal", "label": "سالن", "has_dht": True})
        assert ok and err == "", (ok, err)
        row = _registry("gw-cal")
        assert row["temp_offset"] == 0 and row["humidity_offset"] == 0, row

        # ── ذخیرهٔ افست و ویرایش جزئی که افست را پاک نمی‌کند ──
        ok, err = bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": 1.5, "humidity_offset": -3})
        assert ok, err
        ok, err = bridge.upsert_gateway({"gw": "gw-cal", "zone": "فیلتر"})
        assert ok, err
        row = _registry("gw-cal")
        assert row["temp_offset"] == 1.5 and row["humidity_offset"] == -3.0, row
        assert row["zone"] == "فیلتر" and row["has_dht"] in (1, True), row

        # ── مرزهای دما ±۷۰ و رطوبت ±۱۰ پذیرفته می‌شوند؛ خالی یعنی صفر ──
        for value, expected in ((70, 70.0), (-70, -70.0), ("2.5", 2.5), ("", 0.0)):
            ok, err = bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": value})
            assert ok, (value, err)
            assert _registry("gw-cal")["temp_offset"] == expected, (value, _registry("gw-cal"))

        # ── مقدار خارج از بازه یا غیرعدد رد می‌شود و مقدار قبلی می‌ماند ──
        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": 1.5})
        for bad in (70.1, 71, -71, float("nan"), float("inf"), True, "abc", [1]):
            ok, err = bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": bad})
            assert (ok, err) == (False, "invalid temp_offset"), (bad, ok, err)
        assert _registry("gw-cal")["temp_offset"] == 1.5, _registry("gw-cal")
        ok, err = bridge.upsert_gateway({"gw": "gw-cal", "humidity_offset": 100.5})
        assert (ok, err) == (False, "invalid humidity_offset"), (ok, err)
        ok, err = bridge.upsert_gateway({"gw": "gw-cal", "humidity_offset": 101})
        assert (ok, err) == (False, "invalid humidity_offset"), (ok, err)
        assert _registry("gw-cal")["humidity_offset"] == -3.0, _registry("gw-cal")
        for edge in (100, -100):
            ok, err = bridge.upsert_gateway({"gw": "gw-cal", "humidity_offset": edge})
            assert ok and _registry("gw-cal")["humidity_offset"] == float(edge), (edge, ok, err)

        # ── خام + افست در snapshot؛ خام هم جداگانه می‌ماند ──
        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": 2.0, "humidity_offset": -2.5})
        _status("gw-cal", 21.5, 55.0, NOW - 5)
        mg = _map(bridge.snapshot(now=NOW))["gw-cal"]
        assert mg["temperature_raw"] == 21.5 and mg["humidity_raw"] == 55.0, mg
        assert mg["temperature"] == 23.5 and mg["humidity"] == 52.5, mg
        assert mg["temp_offset"] == 2.0 and mg["humidity_offset"] == -2.5, mg

        # ── خروجی اصلاح‌شده در بازهٔ فیزیکی می‌ماند ──
        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": 5, "humidity_offset": 5})
        _status("gw-cal", 79.0, 98.0, NOW - 4)
        mg = _map(bridge.snapshot(now=NOW))["gw-cal"]
        assert mg["temperature_raw"] == 79.0 and mg["humidity_raw"] == 98.0, mg
        assert mg["temperature"] == 80.0 and mg["humidity"] == 100.0, mg

        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": -10, "humidity_offset": -5})
        _status("gw-cal", -39.0, 2.0, NOW - 3)
        mg = _map(bridge.snapshot(now=NOW))["gw-cal"]
        assert mg["temperature"] == -40.0 and mg["humidity"] == 0.0, mg

        # ── اعتبارسنجی خام همچنان مقدم است: خوانش خام بیرون از بازه پذیرفته نمی‌شود ──
        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": -10, "humidity_offset": 0})
        _status("gw-cal", 85.0, 50.0, NOW - 2)
        mg = _map(bridge.snapshot(now=NOW))["gw-cal"]
        assert mg["temperature_raw"] is None and mg["temperature"] is None, mg
        assert mg["humidity_raw"] is None and mg["humidity"] is None, mg

        # ── گیت‌وی تعریف‌نشده در نقشه و فهرست نمی‌آید ──
        _status("gw-free", 19.0, 55.0, NOW - 2)
        assert "gw-free" not in _map(bridge.snapshot(now=NOW))

        # ── اندازه‌گیری دستی: خام نگه داشته و اصلاح‌شده برگردانده می‌شود ──
        bridge.upsert_gateway({"gw": "gw-cal", "temp_offset": 2.0, "humidity_offset": -2.5})
        published = []
        original_publish = bridge.publish
        bridge.publish = lambda topic, payload, retained=False: (
            published.append((topic, payload)) or (True, "sent"))

        def answer_later() -> None:
            time.sleep(0.5)
            request_id = json.loads(published[0][1])["request_id"]
            bridge.ingest("roztash/gw-cal/temp", json.dumps({
                "gw": "gw-cal", "request_id": request_id,
                "temperature": 21.0, "humidity": 50.0}))

        worker = threading.Thread(target=answer_later, daemon=True)
        try:
            worker.start()
            ok, err, info = bridge.gateway_temp_measure({"actor": OWNER, "gw": "gw-cal"})
            assert ok and err == "", (ok, err, info)
            assert info["temperature_raw"] == 21.0 and info["humidity_raw"] == 50.0, info
            assert info["temperature"] == 23.0 and info["humidity"] == 47.5, info
            assert info["temp_offset"] == 2.0 and info["humidity_offset"] == -2.5, info
        finally:
            worker.join(timeout=5)
            bridge.publish = original_publish
    finally:
        bridge.get_role = original_get_role


class _FakePage:
    def __init__(self):
        self.dialogs = []

    def show_dialog(self, dlg):
        self.dialogs.append(dlg)

    def update(self):
        pass


class _FakeApp:
    def __init__(self):
        self.page = _FakePage()
        self.snacks = []

    def snack(self, message):
        self.snacks.append(message)


def ui_checks() -> None:
    from test_gateway_temp_ui import _text_of  # noqa: E402  (same helper as the DHT11 UI test)

    item = {"gw": "gw-cal", "label": "سالن فیلتر ۱", "kind": "installed",
            "x": 0.3, "y": 0.3, "registered": True, "has_dht": True,
            "temperature": 23.5, "humidity": 52.5,
            "temperature_raw": 21.5, "humidity_raw": 55.0,
            "temp_offset": 2.0, "humidity_offset": -2.5}

    # ── کارت: خام، افست و اصلاح‌شده کنار هم ──
    card_text = _text_of(gateways_view._gw_card_row(item, actions=False))
    assert "۲۳.۵" in card_text and "۵۲.۵" in card_text, card_text
    assert "۲۱.۵" in card_text and "۵۵" in card_text, card_text
    assert "+۲.۰" in card_text and "-۲.۵" in card_text, card_text
    assert "خام" in card_text and "افست" in card_text, card_text

    # ── کارت بدون خام (داده قدیمی): فقط اصلاح‌شده، بدون بخش خام ──
    legacy = {k: v for k, v in item.items() if not k.endswith("_raw")}
    legacy_text = _text_of(gateways_view._gw_card_row(legacy, actions=False))
    assert "۲۳.۵" in legacy_text and "خام" not in legacy_text, legacy_text

    # ── نشانگر نقشه: برچسب اصلاح‌شده و راهنمای خام/افست ──
    marker = map_view._gw_marker(1, item, 1280, 714)
    assert "۲۳.۵" in _text_of(marker), _text_of(marker)
    assert "خام" in marker.tooltip and "افست" in marker.tooltip, marker.tooltip
    assert "21.5" in marker.tooltip, marker.tooltip

    # ── فرم: فیلدهای افست با مقدار فعلی ──
    original_save = gateway_form.save_gateway
    saved = {}

    def fake_save(payload):
        saved.clear()
        saved.update(payload)
        return True, ""

    gateway_form.save_gateway = fake_save
    try:
        app = _FakeApp()
        dialog = gateway_form.open_gateway_form(app, gw="gw-cal", row=item, rows=[item])
        temp_f = _find_by_data(dialog.content, "gateway:temp-offset")[0]
        hum_f = _find_by_data(dialog.content, "gateway:humidity-offset")[0]
        assert temp_f.value == "2.0" and hum_f.value == "-2.5", (temp_f.value, hum_f.value)

        # ورودی با ارقام فارسی و ممیز فارسی ⇒ عدد درست
        temp_f.value = "۲٫۵"
        hum_f.value = "−۳"
        dialog.actions[-1].on_click(None)
        assert saved.get("temp_offset") == 2.5 and saved.get("humidity_offset") == -3.0, saved

        # افست بیرون از بازه: ذخیره نمی‌شود
        saved.clear()
        temp_f.value = "71"
        dialog.actions[-1].on_click(None)
        assert saved == {}, saved

        # گیت‌وی بدون افست ذخیره‌شده: فرم صفر نشان می‌دهد
        plain = {"gw": "gw-plain", "label": "سالن ۲", "has_dht": False}
        dialog2 = gateway_form.open_gateway_form(_FakeApp(), gw="gw-plain", row=plain, rows=[plain])
        fields = [_find_by_data(dialog2.content, d)[0]
                  for d in ("gateway:temp-offset", "gateway:humidity-offset")]
        assert [f.value for f in fields] == ["0.0", "0.0"], [f.value for f in fields]
    finally:
        gateway_form.save_gateway = original_save

    # ── تجزیهٔ ورودی افست ──
    parse = gateway_form._parse_offset
    assert parse("") == 0.0 and parse("  ") == 0.0
    assert parse("2,5") == 2.5 and parse("۱۰") == 10.0 and parse("−۱٫۵") == -1.5
    assert parse("3٪") == 3.0 and parse("-10") == -10.0
    assert parse("-۱۰۰") == -100.0 and parse("100") == 100.0
    for bad in ("abc", "100.1", "-100.1", "101", "nan", "inf"):
        assert parse(bad) is None, bad
    # دما: ±۷۰ — رطوبت: ±۱۰۰
    assert parse("۷۰", 70.0) == 70.0 and parse("-70", 70.0) == -70.0 and parse("-۷۰٫۰", 70.0) == -70.0
    for bad in ("70.1", "-71", "101"):
        assert parse(bad, 70.0) is None, bad


def main() -> None:
    check_migration_of_old_database()
    backend_checks()
    ui_checks()
    print("OK - gateway calibration (offset) checks passed")


if __name__ == "__main__":
    main()
