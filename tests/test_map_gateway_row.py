#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ردیف گیت‌وی نقشه (views/map._gw_row) باید برای همهٔ حالت‌ها کار کند.

باگ: گیت‌وی ثبت‌شده که نصب‌شده نیست (جنس «پیشنهادی») و آنلاین نیست ولی زنده
است، به خط `sub +=` می‌رسید؛ متغیر `sub` هیچ‌وقت مقدار نگرفته بود و
UnboundLocalError می‌داد.

اجرا:
    python tests/test_map_gateway_row.py
"""
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import views.map as map_view  # noqa: E402


def _subtitle(row):
    """متن خط دوم ردیف (زیرعنوان) را برمی‌گرداند."""
    return row.controls[1].controls[1].value


class GatewayRowSubtitleTests(unittest.TestCase):
    def test_proposed_registered_live_gateway_does_not_crash(self):
        # همان حالتی که در خطای کاربر بود: ثبت‌شده، نصب‌نشده، آنلاین نیست، زنده است.
        item = {"gw": "gw-a", "kind": "proposed", "registered": True,
                "online": False, "live": True}
        row = map_view._gw_row(1, item)
        self.assertIn("آفلاین", _subtitle(row))

    def test_proposed_gateway_without_live_state_has_subtitle(self):
        item = {"gw": "gw-b", "kind": "proposed", "registered": True,
                "online": False, "live": False}
        self.assertIn("پیشنهادی", _subtitle(map_view._gw_row(2, item)))

    def test_installed_online_gateway_keeps_installed_subtitle(self):
        item = {"gw": "gw-c", "kind": "installed", "registered": True,
                "online": True, "fw": "0.5.6-dht11"}
        sub = _subtitle(map_view._gw_row(3, item))
        self.assertIn("نصب‌شده", sub)
        self.assertIn("آنلاین", sub)

    def test_discovered_unregistered_gateway_keeps_discovered_subtitle(self):
        item = {"gw": "gw-d", "kind": "installed", "registered": False,
                "online": True, "live": True}
        self.assertIn("کشف‌شده", _subtitle(map_view._gw_row(4, item)))

    def test_item_without_kind_or_gateway_id_does_not_crash(self):
        row = map_view._gw_row(5, {"registered": True, "live": True})
        self.assertIn("پیشنهادی", _subtitle(row))


if __name__ == "__main__":
    unittest.main(verbosity=2)
