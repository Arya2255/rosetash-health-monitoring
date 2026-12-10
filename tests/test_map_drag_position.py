# -*- coding: utf-8 -*-
"""پین گیت‌وی هنگام چیدن روی نقشهٔ کوچک، بعد از بزرگ‌کردن همان نقطهٔ تصویر را نشان دهد.

Flet جابه‌جایی را از شروع کشیدن (تجمعی) می‌دهد؛ اگر هر رویداد جداگانه جمع
شود، پین بیش‌ازحد جابه‌جا و موقعیت ذخیره‌شده اشتباه می‌شود.

اجرا: python tests/test_map_drag_position.py
"""
import os
import sys
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import flet as ft  # noqa: E402
import views.map as m  # noqa: E402

_SAVED = []
_ROWS = [{"gw": "gw-d", "label": "سالن", "kind": "installed", "registered": True,
          "x": 0.30, "y": 0.40, "online": True, "live": True}]


def _fake_live(force=False):
    return {"ok": True, "bands": [], "gateways": [],
            "map_gateways": [dict(r) for r in _ROWS]}


def _fake_save(doc):
    _SAVED.append(dict(doc))
    for r in _ROWS:  # دفتر پل: موقعیت ذخیره‌شده در ردیف بعدی دیده می‌شود
        if r["gw"] == doc["gw"]:
            r["x"], r["y"] = doc["x"], doc["y"]
    return True, ""


m.live_status = _fake_live
m.save_gateway = _fake_save


class _Page:
    def __init__(self, w, h):
        self.width, self.height = w, h

    def update(self):
        pass


class _App:
    def __init__(self, fullscreen):
        self.state = {"map_fullscreen": fullscreen, "map_edit": True,
                      "role": "owner", "view": "map"}
        self.page = _Page(1280, 900)

    def render(self):
        pass

    def snack(self, msg):
        pass

    def go(self, v):
        pass


def _walk(c, cls, out):
    if isinstance(c, cls):
        out.append(c)
    for attr in ("controls", "content"):
        v = getattr(c, attr, None)
        if v is None:
            continue
        for x in (v if isinstance(v, list) else [v]):
            if isinstance(x, ft.Control):
                _walk(x, cls, out)
    return out


def _ev(dx, dy):
    d = types.SimpleNamespace(x=dx, y=dy)
    return types.SimpleNamespace(local_delta=d, global_delta=d)


def main() -> None:
    # ── ۱) کشیدن در حالت کوچک: جابه‌جایی تجمعی یک بار اعمال شود ──
    app = _App(False)
    root = m.map_view(app)
    W, H = m._display_size(app, False)
    gd = _walk(root, ft.GestureDetector, [])[0]
    gd.on_pan_start(_ev(0, 0))
    for step in (10, 20, 30, 40):          # نشانگر به +۴۰، +۲۰ پیکسل رسیده
        gd.on_pan_update(_ev(step, step / 2))
    gd.on_pan_end(_ev(40, 20))
    saved = _SAVED[-1]
    assert abs(saved["x"] - round(0.30 + 40 / W, 4)) < 1e-4, (saved, W)
    assert abs(saved["y"] - round(0.40 + 20 / H, 4)) < 1e-4, (saved, H)

    # ── ۲) بزرگ‌کردن: نشانگر روی همان نقطهٔ تصویر بماند ──
    app2 = _App(True)
    root2 = m.map_view(app2)
    W2, H2 = m._display_size(app2, True)
    pins = [c for s in _walk(root2, ft.Stack, []) for c in s.controls
            if isinstance(c, ft.Container) and c.left is not None and c.tooltip]
    pin = pins[0]
    pin_px = int(round(m._PIN * m._pin_scale(W2)))  # همان گردکردن نشانگر
    assert abs((pin.left + 60) - saved["x"] * W2) < 1e-6, (pin.left, saved["x"] * W2)
    assert abs((pin.top + pin_px / 2) - saved["y"] * H2) < 1e-6, (pin.top, saved["y"] * H2)

    # ── ۳) جابه‌جایی: global_delta ترجیح دارد؛ local تنها جایگزین ──
    assert m._delta_xy(types.SimpleNamespace(
        global_delta=types.SimpleNamespace(x=5, y=6),
        local_delta=types.SimpleNamespace(x=1, y=1))) == (5.0, 6.0)

    print("OK - map drag position checks passed")


if __name__ == "__main__":
    main()
