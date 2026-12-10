# -*- coding: utf-8 -*-
"""گیت‌وی تعریف‌نشده، حتی اگر پیام وضعیت بفرستد، در فهرست و نقشه نمی‌آید.

اجرا: python tests/test_gateway_hidden_unregistered.py
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))

from test_location_policy import IsolatedBridge, bridge, NOW  # noqa: E402


class HiddenUnregisteredGatewayTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        ok, err = bridge.upsert_gateway({"gw": "gw-ok", "label": "سالن", "zone": "فیلتر",
                                         "kind": "installed", "x": 0.3, "y": 0.4})
        self.assertEqual((ok, err), (True, ""))
        for gw in ("gw-ok", "gw-ghost"):
            bridge.ingest(f"roztash/{gw}/status",
                          json.dumps({"online": True, "fw": "0.5.7-manual-parallel"}), NOW)

    def test_view_lists_only_registered_gateways(self):
        rows = bridge._gateways_view(bridge.db(), NOW)
        self.assertEqual([r["gw"] for r in rows], ["gw-ok"])
        self.assertTrue(all(r["registered"] for r in rows))

    def test_snapshot_map_has_no_unregistered_gateway(self):
        snap = bridge.snapshot(NOW)
        gws = [g["gw"] for g in snap["map_gateways"]]
        self.assertIn("gw-ok", gws)
        self.assertNotIn("gw-ghost", gws)

    def test_status_after_hide_does_not_recreate_row(self):
        bridge.ingest("roztash/gw-ghost/status", json.dumps({"online": True}), NOW + 5)
        rows = bridge._gateways_view(bridge.db(), NOW + 5)
        self.assertNotIn("gw-ghost", [r["gw"] for r in rows])


if __name__ == "__main__":
    unittest.main()
