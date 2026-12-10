# -*- coding: utf-8 -*-
"""شکل پین گیت‌وی روی نقشه: گاز = مربع، رله = حلقهٔ نارنجی، هر دو = مربع با حلقه.

بدون پل و بدون رابط گرافیکی:
    uv run python tests/test_map_gateway_shapes.py
"""
import os
import sys

os.environ["ROZTASH_LIVE"] = "0"
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.map as m  # noqa: E402


def _pin(has_gas, relay):
    item = {"gw": "gw-1", "label": "تست", "kind": "installed", "registered": True,
            "x": 0.5, "y": 0.5, "online": True,
            "has_gas": has_gas, "relay_enabled": relay}
    holder = m._gw_marker(1, item, 800, 600)
    return holder.content.controls[0]


def _ring(pin):
    return pin.border is not None and pin.border.top.color == m._RELAY_COLOR


# plain: circle, white border
p = _pin(False, False)
assert p.border_radius == int(round(m._PIN * m._pin_scale(800))) // 2 and not _ring(p)
assert not _ring(p)
# gas only: square corners, no ring
p = _pin(True, False)
assert p.border_radius == 4 and not _ring(p), (p.border_radius, p.border)
# relay only: circle with amber ring
p = _pin(False, True)
assert p.border_radius != 4 and _ring(p)
# gas + relay: square with amber ring
p = _pin(True, True)
assert p.border_radius == 4 and _ring(p)
print("OK: map gateway pin shapes")
