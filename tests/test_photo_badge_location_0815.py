# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۱۵: انتخاب عکس کارکن، عدد منوی هشدارها، و آخرین موقعیت در پیام بله.

    python3 tests/test_photo_badge_location_0815.py
"""
import inspect
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0815-")

import flet as ft  # noqa: E402
import bale_alerts  # noqa: E402
import bridge  # noqa: E402


def test_flet_file_picker_is_awaitable_so_handler_must_await():
    # اگر این روزی false شود، باید کد انتخاب عکس دوباره بررسی شود
    assert inspect.iscoroutinefunction(ft.FilePicker.pick_files)


def test_photo_handler_awaits_picker():
    src = open(os.path.join(_HERE, "..", "src", "components", "employee_form.py"),
               encoding="utf-8").read()
    assert "files = await fp.pick_files(" in src
    assert "async def _pick(e):" in src


def test_bale_message_has_last_location():
    text = bale_alerts._message({"issue": "spo2_low", "opened_at": 0}, "علی", "سالن فیلتر — ساعت ۱۲:۳۰")
    assert "آخرین موقعیت: سالن فیلتر — ساعت ۱۲:۳۰" in text, text


def test_bale_message_without_location_says_unknown():
    text = bale_alerts._message({"issue": "spo2_low", "opened_at": 0}, "", "")
    assert "آخرین موقعیت: نامشخص" in text


def test_bale_place_prefers_zone_in_view_then_last_seen_time():
    now_zone = bridge._bale_place({"zone": "سالن A", "location": {"gw": "gw-1"}})
    assert now_zone == "سالن A (در دید گیت‌وی)", now_zone
    last = bridge._bale_place({"zone": None, "location": None,
                               "last_presence": {"zone": "انبار", "seen_epoch": 1_700_000_000}})
    assert last.startswith("انبار — ساعت "), last
    assert bridge._bale_place({"last_presence": None}) == ""


def test_gas_bale_text_includes_zone():
    sent = []
    old = bridge.bale_alerts.notify_text
    old_thread = bridge.threading.Thread

    class _Now:
        def __init__(self, target, name=None, daemon=None):
            self.target = target

        def start(self):
            self.target()

    try:
        bridge.bale_alerts.notify_text = lambda text, kind="", extra=(): sent.append(text) or 1
        bridge.threading.Thread = _Now
        bridge._start_gas_bale("gw-21", [], "سالن فیلتر")
    finally:
        bridge.bale_alerts.notify_text = old
        bridge.threading.Thread = old_thread
    assert "آخرین موقعیت: سالن فیلتر" in sent[0], sent


def test_nav_badge_counts_open_and_acknowledged_only():
    import main as main_mod
    class _Fake:
        alerts_active = [{"status": "open"}, {"status": "acknowledged"}, {"status": "closed"}]
    assert main_mod.App._alert_count(_Fake()) == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
