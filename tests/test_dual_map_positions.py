# -*- coding: utf-8 -*-
"""دو مجموعه موقعیت: نقشهٔ کوچک (x/y) و تمام‌صفحه (fx/fy) جدا از هم.

- ثبت fx/fy موقعیت x/y را عوض نمی‌کند و برعکس.
- خالی‌کردن fx/fy فقط تمام‌صفحه را پاک می‌کند.
- در تمام‌صفحه تا وقتی fx/fy نیست، x/y نشان داده می‌شود.

اجرا: python tests/test_dual_map_positions.py
"""
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import bridge  # noqa: E402
import views.map as m  # noqa: E402


def _row(gw):
    return next(r for r in bridge.gateways_registry_list() if r["gw"] == gw)


def main() -> None:
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="dual-pos-"), "live.db")
    ok, err = bridge.upsert_gateway({"gw": "gw-zorof", "label": "zorof",
                                     "kind": "installed", "x": 0.30, "y": 0.40})
    assert ok, err

    ok, err = bridge.upsert_gateway({"gw": "gw-zorof", "fx": 0.62, "fy": 0.55})
    assert ok, err
    r = _row("gw-zorof")
    assert abs(r["x"] - 0.30) < 1e-9 and abs(r["y"] - 0.40) < 1e-9, r
    assert abs(r["fx"] - 0.62) < 1e-9 and abs(r["fy"] - 0.55) < 1e-9, r

    ok, err = bridge.upsert_gateway({"gw": "gw-zorof", "x": 0.10, "y": 0.20})
    assert ok, err
    r = _row("gw-zorof")
    assert abs(r["fx"] - 0.62) < 1e-9 and abs(r["fy"] - 0.55) < 1e-9, r

    ok, _ = bridge.upsert_gateway({"gw": "gw-zorof", "fx": 1.5, "fy": 0.5})
    assert not ok, "fx خارج بازه باید رد شود"

    ok, err = bridge.upsert_gateway({"gw": "gw-zorof", "fx": "", "fy": ""})
    assert ok, err
    r = _row("gw-zorof")
    assert r["fx"] is None and r["fy"] is None, r
    assert abs(r["x"] - 0.10) < 1e-9, r

    # ── نمایش: تمام‌صفحه اول fx/fy، وگرنه x/y ──
    small_only = {"x": 0.3, "y": 0.4, "fx": None, "fy": None}
    assert m._pos(small_only, fullscreen=False) == (0.3, 0.4)
    assert m._pos(small_only, fullscreen=True) == (0.3, 0.4)
    both = {"x": 0.3, "y": 0.4, "fx": 0.62, "fy": 0.55}
    assert m._pos(both, fullscreen=False) == (0.3, 0.4)
    assert m._pos(both, fullscreen=True) == (0.62, 0.55)
    none = {"x": None, "y": None, "fx": None, "fy": None}
    assert m._pos(none, fullscreen=True) is None
    assert m._pos(none, fullscreen=False) is None
    print("OK - dual map positions checks passed")


if __name__ == "__main__":
    main()
