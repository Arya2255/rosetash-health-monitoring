# -*- coding: utf-8 -*-
"""سنسور گاز گیت‌وی: دارد/فعال، هشدار نشت، فرمان دستی آژیر.

اجرا: python tests/test_gas_sensor.py
"""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))

from test_location_policy import IsolatedBridge, bridge, NOW  # noqa: E402


def _gas_alerts(snap):
    """هشدارهای نشت گاز فعال (نه تاریخچه)."""
    return [a for a in snap.get("alerts_active", [])
            if isinstance(a, dict) and a.get("type") == "gas_detected"]


class GasSensorTests(IsolatedBridge):
    def gateway(self, gw, has_gas, gas_enabled=True):
        ok, err = bridge.upsert_gateway({"gw": gw, "label": "سالن فیلتر", "zone": "فیلتر",
                                         "kind": "installed", "x": 0.3, "y": 0.4,
                                         "has_gas": has_gas, "gas_enabled": gas_enabled})
        self.assertEqual((ok, err), (True, ""))

    def status(self, gw, gas, at=NOW):
        bridge.ingest(f"roztash/{gw}/status",
                      json.dumps({"online": True, "gas_detected": gas, "fw": "0.6.0"}), at)

    def row(self, gw, at=NOW):
        return [r for r in bridge._gateways_view(bridge.db(), at) if r["gw"] == gw][0]

    def test_flags_default_and_save(self):
        self.gateway("gw-gas", True)
        r = self.row("gw-gas")
        self.assertTrue(r["has_gas"]); self.assertTrue(r["gas_enabled"])
        self.assertEqual(bridge.upsert_gateway({"gw": "gw-gas", "gas_enabled": False}), (True, ""))
        r = self.row("gw-gas")
        self.assertTrue(r["has_gas"]); self.assertFalse(r["gas_enabled"])
        self.assertEqual(bridge.upsert_gateway({"gw": "gw-gas", "has_gas": "yes"}),
                         (False, "invalid has_gas"))

    def test_leak_alert_only_with_module_and_enabled(self):
        self.gateway("gw-gas", True)
        self.gateway("gw-plain", False)
        self.status("gw-gas", True)
        self.status("gw-plain", True)  # بدون ماژول گاز: هشدار ساخته نمی‌شود
        snap = bridge.snapshot(NOW)
        alerts = _gas_alerts(snap)
        self.assertEqual([a.get("gw") for a in alerts], ["gw-gas"], alerts)

        # سنسور خاموش: حتی با خوانش نشت، هشدار نیست
        bridge.upsert_gateway({"gw": "gw-gas", "gas_enabled": False})
        self.assertEqual(_gas_alerts(bridge.snapshot(NOW + 1)), [])
        history = bridge.snapshot(NOW + 1)["alerts_history"]
        self.assertTrue(any(a.get("type") == "gas_detected" for a in history))

    def test_gas_clears_when_gateway_reports_clean(self):
        self.gateway("gw-gas", True)
        self.status("gw-gas", True)
        self.assertTrue(self.row("gw-gas")["gas_detected"])
        self.status("gw-gas", False, NOW + 5)
        self.assertFalse(self.row("gw-gas", NOW + 5)["gas_detected"])
        self.assertEqual(_gas_alerts(bridge.snapshot(NOW + 5)), [])

    def test_manual_alarm_rejects_bad_state_and_unknown_gateway(self):
        ok, err, _ = bridge.gateway_alarm({"gw": "gw-gas", "state": "maybe"})
        self.assertFalse(ok)
        ok, err, _ = bridge.gateway_alarm({"gw": "bad gw!", "state": "on"})
        self.assertFalse(ok)


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=1)
