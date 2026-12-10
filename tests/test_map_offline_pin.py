# -*- coding: utf-8 -*-
"""نقطهٔ گیت‌وی روی نقشه وقتی آفلاین می‌شود باید طوسی شود (نه سبز).

اجرا: python tests/test_map_offline_pin.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.map as m  # noqa: E402
from theme import OK  # noqa: E402

_GRAY = m._DISCOVERED


def _item(**kw):
    base = {"gw": "gw-1", "label": "سالن", "x": 0.25, "y": 0.5,
            "kind": "installed", "registered": True, "live": True}
    base.update(kw)
    return base


def _pin_color(item):
    holder = m._gw_marker(1, item, 520, 300)
    return holder.content.controls[0].bgcolor


def _row_color(item):
    return m._gw_row(1, item).controls[0].bgcolor


def main() -> None:
    # ── آنلاین: سبز ──
    assert _pin_color(_item(online=True)) == OK
    assert _row_color(_item(online=True)) == OK

    # ── آفلاین (تعریف‌شده، داده زنده ولی کهنه): طوسی ──
    assert _pin_color(_item(online=False)) == _GRAY
    assert _row_color(_item(online=False)) == _GRAY

    # ── تعریف‌شده ولی هرگز دیده نشده (بدون وضعیت زنده): طوسی ──
    assert _pin_color(_item(online=False, live=False)) == _GRAY

    # ── کشف‌شده از شبکه: طوسی (بدون تغییر) ──
    assert _pin_color(_item(registered=False, online=True)) == _GRAY

    # ── لاگ فقط هنگام تغییر وضعیت (نه در هر بازخوانی ۲ ثانیه‌ای) ──
    calls = []
    real_info = m.applog.info
    m.applog.info = lambda msg, *args: calls.append(msg % args)
    try:
        m._LAST_ONLINE.clear()
        m._log_online_change(_item(gw="gw-log", online=True))   # اولین دیدن: بدون لاگ
        m._log_online_change(_item(gw="gw-log", online=True))   # بدون تغییر: بدون لاگ
        m._log_online_change(_item(gw="gw-log", online=False))  # تغییر: یک لاگ
        m._log_online_change(_item(gw="gw-log", online=False))  # تکراری: بدون لاگ
        m._log_online_change(_item(gw="gw-log", online=True))   # برگشت: یک لاگ
    finally:
        m.applog.info = real_info
    assert len(calls) == 2, calls
    assert "gw-log" in calls[0] and "آفلاین" in calls[0], calls
    assert "gw-log" in calls[1] and "آنلاین" in calls[1], calls

    print("OK - offline gateway pin checks passed")


if __name__ == "__main__":
    main()
