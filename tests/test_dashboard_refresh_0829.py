"""نسخهٔ ۰.۸.۲۹: داشبورد کارت کارکنی را که تغییری نکرده دوباره نمی‌سازد (بدون لرزش و سفیدی عکس).

    python -m unittest tests.test_dashboard_refresh_0829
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
from theme import DANGER_BG  # noqa: E402
import views.dashboard as dashboard  # noqa: E402

MAC = "aa:bb:cc:dd:ee:01"
MAC2 = "aa:bb:cc:dd:ee:02"
EMP = {
    "mac": MAC, "registered": True, "name": "کارکن آزمایشی", "dept": "تولید",
    "status": "ok", "present": True, "last_seen_age_s": 7.0, "zone": "سالن",
    "health": {"state": "done", "n": 3, "avg": 83, "age_s": 8},
    "vitals": {"battery": 80, "spo2": 98, "battery_age_s": 4.0}, "issues": [],
}
EMP2 = dict(EMP, mac=MAC2, name="کارکن دوم", last_seen_age_s=3.0)


def walk(control):
    yield control
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        yield from walk(content)
    for child in getattr(control, "controls", []) or []:
        yield from walk(child)


def _find_tag(control, tag):
    if getattr(control, "data", None) == tag:
        return control
    children = list(getattr(control, "controls", None) or [])
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        children.append(content)
    for child in children:
        found = _find_tag(child, tag)
        if found is not None:
            return found
    return None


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


class DashboardRefreshTests(unittest.TestCase):
    def poll_once(self, app, new_doc):
        """یک تازه‌سازی حلقه را اجرا می‌کند و بعد می‌ایستد."""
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

    def test_unchanged_employee_keeps_the_same_card_control(self):
        app, grid = self.build(doc(EMP, EMP2))
        before = {id(c) for c in grid.controls}
        # سن‌های «چند ثانیه پیش» هر تازه‌سازی عوض می‌شوند؛ کارت نباید دوباره ساخته شود
        self.poll_once(app, doc(dict(EMP, last_seen_age_s=7.9, health=dict(EMP["health"], age_s=13),
                                     vitals=dict(EMP["vitals"], battery_age_s=9.0)), EMP2))
        after = {id(c) for c in grid.controls}
        self.assertEqual(len(grid.controls), 2)
        self.assertEqual(before, after)

    def test_changed_employee_updates_in_place_and_others_stay(self):
        app, grid = self.build(doc(EMP, EMP2))
        first_card, second_card = grid.controls[0], grid.controls[1]
        self.poll_once(app, doc(dict(EMP, status="danger"), EMP2))
        # کارت تغییر کرده هم همان کنترل قبلی می‌ماند و درجا به‌روز می‌شود؛
        # بازسازی کارت، عکس پروفایل را دوباره می‌سازد و لحظه‌ای سفید می‌کند.
        self.assertIs(grid.controls[0], first_card)
        self.assertIs(grid.controls[1], second_card)
        self.assertEqual(first_card.bgcolor, DANGER_BG)

    def test_seen_text_updates_in_place_and_card_is_kept(self):
        app, grid = self.build(doc(EMP))
        first = grid.controls[0]
        self.poll_once(app, doc(dict(EMP, last_seen_age_s=12.0)))
        self.assertIs(grid.controls[0], first)
        seen = _find_tag(first, "emp:seen")
        self.assertEqual(seen.value, "۱۲ ثانیه پیش")

    def test_removed_employee_is_dropped_from_grid(self):
        app, grid = self.build(doc(EMP, EMP2))
        self.poll_once(app, doc(EMP))
        self.assertEqual(len(grid.controls), 1)


if __name__ == "__main__":
    unittest.main()
