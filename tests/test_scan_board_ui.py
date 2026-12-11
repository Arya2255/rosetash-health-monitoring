# -*- coding: utf-8 -*-
"""صفحهٔ «جدول اسکن»: رندر وضعیت‌ها، زمان‌ها، علت خطا، و پیام نبود پل.

بدون پنجره و بدون شبکه؛ داده از تابع پل جعلی می‌آید.
اجرا: python tests/test_scan_board_ui.py
"""
import asyncio
import os
import sys
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.scan_board as sb  # noqa: E402


class FakePage:
    def __init__(self):
        self.tasks = []
        self.height = 800
        self.width = None
        self.overlay = []

    def update(self):
        pass

    def run_task(self, fn):
        self.tasks.append(fn)


class FakeApp:
    def __init__(self):
        self.page = FakePage()
        self.state = {"view": ""}

    def snack(self, msg):
        pass


def texts(ctrl, out=None):
    """متن‌های زیرشاخه؛ زیرشاخهٔ visible=False نادیده گرفته می‌شود."""
    if out is None:
        out = []
    if getattr(ctrl, "visible", None) is False:
        return out
    v = getattr(ctrl, "value", None)
    if isinstance(v, str):
        out.append(v)
    controls = getattr(ctrl, "controls", None)
    if isinstance(controls, list):
        for c in controls:
            texts(c, out)
    # جدول نتیجه‌ها: DataTable.columns/rows، DataRow.cells، DataColumn.label
    for attr in ("columns", "rows", "cells"):
        items = getattr(ctrl, attr, None)
        if isinstance(items, list):
            for c in items:
                texts(c, out)
    label = getattr(ctrl, "label", None)
    if label is not None and not isinstance(label, str):
        texts(label, out)
    content = getattr(ctrl, "content", None)
    if isinstance(content, str):
        out.append(content)
    elif content is not None:
        texts(content, out)
    return out

DOC = {
    "ok": True, "generated_at": 1_700_000_000.0,
    "gateways": [
        {"gw": "gw-a", "label": "خط یک", "online": True, "planned": ["aa:01"],
         "owned": ["aa:01"], "capacity": 3, "done_1h": 2, "failed_1h": 1},
        {"gw": "gw-b", "label": "خط دو", "online": False, "planned": [], "owned": [],
         "capacity": 3, "done_1h": 0, "failed_1h": 0},
    ],
    "bands": [
        {"mac": "aa:01", "name": "علی", "owner_gw": "gw-a", "owner_since": 1_700_000_000.0,
         "planned_gw": "gw-a", "seen_by": [{"gw": "gw-a", "rssi": -40}, {"gw": "gw-b", "rssi": -70}],
         "state": "waiting", "last_result": None},
        {"mac": "aa:04", "name": "نیلوفر", "owner_gw": "gw-a", "owner_since": 1_700_000_050.0,
         "planned_gw": "gw-a", "seen_by": [{"gw": "gw-a", "rssi": -45}],
         "state": "scanning", "scan_started_at": 1_700_000_110.0, "last_result": None},
        {"mac": "aa:02", "name": "رضا", "owner_gw": "gw-b", "owner_since": 1_700_000_100.0,
         "planned_gw": "gw-b", "seen_by": [{"gw": "gw-b", "rssi": -55}],
         "state": "failed",
         "last_result": {"ts": 1_700_000_120.0, "gw": "gw-b", "mac": "aa:02",
                         "state": "failed", "fail": "timeout", "n": 0, "avg": None}},
        {"mac": "aa:03", "name": None, "owner_gw": None, "owner_since": None,
         "planned_gw": None, "seen_by": [], "state": "off_duty", "last_result": None},
    ],
    "results": [{"ts": 1_700_000_120.0, "gw": "gw-b", "mac": "aa:02", "state": "failed",
                 "fail": "timeout", "n": 0, "avg": None}],
}


def render(doc):
    app = FakeApp()
    app.state["view"] = "scan_board"

    def stop_after_one(*_a, **_k):
        app.state["view"] = "other"  # حلقهٔ به‌روزرسانی بعد از یک دور تمام می‌شود

    app.page.update = stop_after_one
    with patch.object(sb, "live_scan_board", return_value=doc):
        root = sb.scan_board_view(app)
        for fn in app.page.tasks:
            asyncio.run(fn())
    return texts(root)


def main():
    out = render(DOC)
    joined = "\n".join(out)
    for needle in ("جدول اسکن مچ‌بندها", "خط یک", "خط دو", "علی", "رضا",
                   "منتظر اسکن", "در حال اسکن", "شروع اسکن", "ناموفق", "تمام", "زمان تمام شد", "gw-a", "gw-b"):
        assert needle in joined, (needle, out[:40])
    assert "aa:03" not in joined, "خارج از شیفت نباید در فهرست مچ‌بندها باشد"
    assert "هنوز نتیجه‌ای نیامده" in joined
    assert "آفلاین" in joined and "آنلاین" in joined
    offline = render(None)
    assert any("پل" in t and "در دسترس" in t for t in offline), offline[:10]
    print("OK - scan board UI checks passed")


if __name__ == "__main__":
    main()
