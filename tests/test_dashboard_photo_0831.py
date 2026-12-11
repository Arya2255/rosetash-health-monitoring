# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۳۱: به‌روزرسانی کارت داشبورد به عکس پروفایل کاری ندارد.

وقتی آماره‌های حیاتی عوض می‌شوند، کارت درجا به‌روز می‌شود و همان
CircleAvatar قبلی می‌ماند — برای همین عکس دیگر لحظه‌ای سفید نمی‌شود.
فقط وقتی خود عکس عوض شده باشد آواتار تازه ساخته می‌شود.

اجرا: python tests/test_dashboard_photo_0831.py
"""
import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import flet as ft  # noqa: E402
from components import employee_card as card_mod  # noqa: E402
from components import common as common_mod  # noqa: E402
import views.dashboard as dashboard  # noqa: E402

MAC = "aa:bb:cc:dd:ee:01"
PNG_URL = ("data:image/png;base64,"
           "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")

EMP = {
    "mac": MAC, "registered": True, "name": "کارکن آزمایشی", "dept": "تولید",
    "status": "ok", "present": True, "last_seen_age_s": 7.0, "zone": "سالن",
    "health": {"state": "done", "n": 3, "avg": 83, "age_s": 8},
    "vitals": {"battery": 80, "spo2": 98, "battery_age_s": 4.0}, "issues": [],
}


def walk(control):
    yield control
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        yield from walk(content)
    for child in getattr(control, "controls", []) or []:
        yield from walk(child)


def doc(*emps):
    return {"ok": True, "employees": list(emps), "alerts_active": []}


def fake_app():
    app = SimpleNamespace(state={"view": "dashboard", "filter": "all", "search": ""},
                          alerts_active=[], alerts_history=[], siren_on=False)
    app.page = SimpleNamespace(width=1340, height=800, update=lambda: None,
                               run_task=lambda fn, *a: app.tasks.append(fn))
    app.tasks = []
    app.go = lambda *a: None
    return app


class PhotoStableTests(unittest.TestCase):
    def poll_once(self, app, new_doc):
        calls = {"n": 0}

        async def fake_sleep(_seconds):
            calls["n"] += 1
            if calls["n"] > 1:
                app.state["view"] = "stop"

        with patch.object(dashboard, "live_status", return_value=new_doc), \
                patch.object(dashboard.asyncio, "sleep", fake_sleep):
            asyncio.run(app.tasks[-1]())

    def build(self, first):
        app = fake_app()
        with patch.object(dashboard, "live_status", return_value=first):
            view = dashboard.dashboard_view(app)
        grid = next(c for c in walk(view) if isinstance(c, ft.GridView))
        return app, grid

    def avatars(self, card):
        # آواتار دو شکل دارد: حرف اول (CircleAvatar) یا عکس واقعی (ظرف گرد + ft.Image)
        return [c for c in walk(card)
                if isinstance(c, ft.CircleAvatar)
                or (isinstance(c, ft.Container) and isinstance(c.content, ft.Image))]

    def test_vitals_change_keeps_the_same_avatar_control(self):
        app, grid = self.build(doc(EMP))
        before = self.avatars(grid.controls[0])
        self.assertEqual(len(before), 1)
        # ضربان و باتری عوض می‌شوند — عکس نباید دوباره ساخته شود
        self.poll_once(app, doc(dict(EMP, status="warn",
                                     health=dict(EMP["health"], avg=120),
                                     vitals=dict(EMP["vitals"], battery=54))))
        after = self.avatars(grid.controls[0])
        self.assertIs(after[0], before[0])

    def test_status_change_keeps_the_same_card_and_avatar(self):
        app, grid = self.build(doc(EMP))
        card_before, avatar_before = grid.controls[0], self.avatars(grid.controls[0])[0]
        self.poll_once(app, doc(dict(EMP, status="danger", issues=["hr_high"])))
        self.assertIs(grid.controls[0], card_before)
        self.assertIs(self.avatars(grid.controls[0])[0], avatar_before)

    def test_new_photo_replaces_the_avatar_only_then(self):
        with patch.object(card_mod, "photo_src", return_value=None), \
                patch.object(common_mod, "photo_src", return_value=None):
            app, grid = self.build(doc(EMP))
        before = self.avatars(grid.controls[0])
        # بدون عکس، حرف اول نام است (آواتار بدون عکس پیش‌زمینه)
        self.assertFalse(before and before[0].foreground_image_src)
        # عکس تازه + تغییر دیگر در داده (امضای کارت عوض شود) → فقط حالا آواتار تازه
        # یک عکس واقعی (PNG یک‌پیکسلی) — آواتار فقط وقتی عوض می‌شود که عکس قابل‌نمایش باشد
        with patch.object(card_mod, "photo_src", return_value=PNG_URL), \
                patch.object(common_mod, "photo_src", return_value=PNG_URL):
            self.poll_once(app, doc(dict(EMP, photo="/api/photo/new.jpg",
                                         vitals=dict(EMP["vitals"], battery=61))))
        after = self.avatars(grid.controls[0])
        self.assertEqual(len(after), 1)
        self.assertIsNot(after[0], before[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
