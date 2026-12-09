# -*- coding: utf-8 -*-
"""بزرگ‌نمایی نقشه: پین‌ها باید در هر اندازهٔ نقشه روی همان نقطهٔ تصویر بنشینند.

اجرا: python tests/test_map_zoom.py
"""
import os
import sys
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.map as m  # noqa: E402


class _Page:
    def __init__(self, width, height):
        self.width, self.height = width, height


def _app(width, height, fullscreen=False):
    return types.SimpleNamespace(page=_Page(width, height),
                                 state={"map_fullscreen": fullscreen})


def _pin_centre(holder, pin_px):
    """مرکز پین از موقعیت holder (top = cy - pin/2)."""
    return holder.top + pin_px / 2


def main() -> None:
    item = {"gw": "gw-test-1", "label": "سالن", "x": 0.25, "y": 0.5,
            "kind": "installed", "registered": True}

    # ── اندازهٔ تمام‌صفحه با نسبت تصویر ثابت و داخل صفحه ──
    for pw, ph in ((1920, 1080), (1280, 720), (1000, 1000)):
        W, H = m._display_size(_app(pw, ph, True), True)
        assert abs(W / H - m._RATIO) < 0.01, (pw, ph, W, H)
        assert W <= pw and H <= ph, (pw, ph, W, H)
    # ── حالت عادی تغییری نمی‌کند ──
    assert m._display_size(_app(1920, 1080, False), False) == m._display_size(_app(1920, 1080))

    # ── مختصات نسبی در هر اندازه روی همان نقطهٔ تصویر ──
    small = m._display_size(_app(1920, 1080))
    big = m._display_size(_app(1920, 1080, True), True)
    assert big[0] > small[0], (small, big)
    for W, H in (small, big):
        holder = m._gw_marker(1, item, W, H)
        pin_px = int(round(m._PIN * m._pin_scale(W)))
        cx = W * item["x"]
        cy = H * item["y"]
        assert abs(_pin_centre(holder, pin_px) - cy) < 1e-6, (W, H, holder.top, cy)
        # مرکز افقی: left + نصف عرض برچسب (۱۲۰) = cx
        assert abs((holder.left + 60) - cx) < 1e-6 or holder.left in (3, W - 120 - 3), (W, holder.left, cx)

    # ── پین‌ها در تمام‌صفحه بزرگ‌تر می‌شوند ──
    assert m._pin_scale(big[0]) > m._pin_scale(small[0]) >= 1.0
    assert int(round(m._PIN * m._pin_scale(big[0]))) > m._PIN

    print("OK - map zoom checks passed")


if __name__ == "__main__":
    main()
