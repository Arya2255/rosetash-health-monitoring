# -*- coding: utf-8 -*-
"""تست دود صفحهٔ چند گیت‌وی: ساخت کنترل‌ها با داده و بدون پل (بدون نمایش واقعی).

اجرا: python tests/test_multi_gateway_view.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import flet as ft  # noqa: E402

import views.multi_gateway as view  # noqa: E402

MAC1 = "aa:bb:cc:dd:ee:01"


class FakeApp:
    def __init__(self, state):
        self.state = state
        self.snacks = []
        self.renders = 0
        self.routes = []

    def snack(self, msg):
        self.snacks.append(msg)

    def render(self):
        self.renders += 1

    def go(self, view_name, emp=None):
        self.routes.append(view_name)


def _walk(control):
    """همهٔ کنترل‌های زیرمجموعه را پیمایش می‌کند."""
    found = [control]
    children = []
    for attr in ("controls", "content"):
        value = getattr(control, attr, None)
        if isinstance(value, list):
            children.extend(value)
        elif value is not None:
            children.append(value)
    for child in children:
        if hasattr(child, "__dict__") or hasattr(child, "controls"):
            found.extend(_walk(child))
    return found


def _texts(control):
    return [c.value for c in _walk(control) if isinstance(c, ft.Text) and isinstance(c.value, str)]


def _bridge_doc():
    """پاسخ GET واقعی پل (کلیدهای همان قرارداد)."""
    return {
        "ok": True,
        "now_s": 100.0,
        "settings": {"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3,
                     "move_hysteresis_db": 6.0},
        "effective": {"max_conn": 3, "build_cap": 10},
        "round_deadline_s": 600,
        "round": 4,
        "open": False,
        "samples": [{"gw": "gw-a", "mac": MAC1, "rssi": -60, "t_s": 99.0}],
        "last": {"round": 3, "bands": {MAC1: "not_worn"}, "unassigned": {},
                 "assignment": {"gw-a": [MAC1]}, "silent_gateways": [],
                 "missing_gateways": [], "timed_out": False, "move_alerts": []},
    }


GATEWAYS = [{"gw": "gw-a", "label": "ورودی", "x": 0.2, "y": 0.3}]
ALERTS = [{"type": "gas_detected", "gw": "gw-a"}]


def _patch_live(gateways=GATEWAYS, alerts=ALERTS):
    view.live_gateways = lambda: gateways
    view.live_status = lambda: {"alerts_active": alerts}


def test_view_without_bridge_shows_notice() -> None:
    view.multi_gateway_state = lambda: None
    _patch_live(gateways=None, alerts=[])
    app = FakeApp({"logged_in": True, "role": "admin"})
    root = view.multi_gateway_view(app)
    texts = _texts(root)
    assert any("پل در دسترس نیست" in t for t in texts)
    assert not any("نقشهٔ مچ‌بندها" in t for t in texts)


def test_view_with_bridge_shows_all_sections() -> None:
    view.multi_gateway_state = lambda: _bridge_doc()
    _patch_live()
    app = FakeApp({"logged_in": True, "role": "admin", "admin_email": "a@b.c"})
    root = view.multi_gateway_view(app)
    texts = _texts(root)
    assert "تنظیمات چند گیت‌وی" in texts
    assert "نقشهٔ مچ‌بندها" in texts
    assert "نتیجهٔ آخرین دور" in texts
    assert any(t.startswith("هشدارها") for t in texts)
    assert "نشت گاز در گیت‌وی gw-a" in texts
    assert "روی دست نیست" in texts or any("روی دست نیست" in t for t in texts)
    assert any("سقف مؤثر روی گیت‌وی: 3" in t for t in texts)
    assert any(isinstance(c, ft.Image) for c in _walk(root))


def test_view_editable_only_for_logged_in_manager() -> None:
    view.multi_gateway_state = lambda: _bridge_doc()
    _patch_live()
    app = FakeApp({"logged_in": False, "role": "admin"})
    root = view.multi_gateway_view(app)
    buttons = [c for c in _walk(root) if isinstance(c, ft.Button)
               and getattr(c, "content", None) == "ذخیره تنظیمات"]
    assert buttons and buttons[0].disabled is True


def main() -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"OK   {test.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {test.__name__}: {exc!r}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
