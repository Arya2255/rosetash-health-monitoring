# -*- coding: utf-8 -*-
"""آژیر خودکار گاز: یک‌بار روشن در هر نشت، تلاش مجدد، و آزاد شدن با قطع گاز.

اجرا: python tests/test_gas_siren.py
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))

from test_location_policy import IsolatedBridge, bridge, NOW  # noqa: E402


class GasSirenTests(IsolatedBridge):
    def gateway(self, gw, has_gas=True, gas_enabled=True):
        ok, err = bridge.upsert_gateway({"gw": gw, "label": "سالن فیلتر", "zone": "فیلتر",
                                         "kind": "installed", "x": 0.3, "y": 0.4,
                                         "has_gas": has_gas, "gas_enabled": gas_enabled})
        self.assertEqual((ok, err), (True, ""))

    def status(self, gw, gas, at=NOW):
        bridge.ingest(f"roztash/{gw}/status",
                      json.dumps({"online": True, "gas_detected": gas, "fw": "0.6.0"}), at)

    def run_dispatch(self, at=NOW, publish_ok=True):
        sent = []

        def fake_publish(topic, payload, retained=False):
            sent.append((topic, json.loads(payload)))
            return (publish_ok, "sent" if publish_ok else "down")

        with patch.object(bridge, "publish", side_effect=fake_publish), \
                patch.object(bridge, "_start_gas_bale") as bale:
            actions = bridge.dispatch_gas_siren(at)
        return actions, sent, bale.call_count

    def test_one_siren_per_leak_and_rearm_after_clear(self):
        self.gateway("gw-gas")
        self.status("gw-gas", True)
        actions, sent, bale = self.run_dispatch()
        self.assertEqual(actions, {"gw-gas": "on"})
        self.assertEqual(sent, [("roztash/gw-gas/cmd", {"action": "alarm", "state": "on"})])
        self.assertEqual(bale, 1)

        # نشت ادامه دارد: آژیر دوباره فرستاده نمی‌شود
        actions, sent, bale = self.run_dispatch(NOW + 2)
        self.assertEqual((actions, sent, bale), ({}, [], 0))

        # گاز قطع می‌شود، سپس دوباره نشت: آژیر یک‌بار دیگر روشن می‌شود
        self.status("gw-gas", False, NOW + 4)
        self.run_dispatch(NOW + 4)
        self.status("gw-gas", True, NOW + 6)
        actions, sent, _ = self.run_dispatch(NOW + 6)
        self.assertEqual(actions, {"gw-gas": "on"})
        self.assertEqual(len(sent), 1)

    def test_sensor_disabled_or_no_module_never_triggers(self):
        self.gateway("gw-off", gas_enabled=False)
        self.gateway("gw-none", has_gas=False)
        self.status("gw-off", True)
        self.status("gw-none", True)
        actions, sent, _ = self.run_dispatch()
        self.assertEqual((actions, sent), ({}, []))

    def test_failed_command_is_retried_on_next_cycle(self):
        self.gateway("gw-gas")
        self.status("gw-gas", True)
        actions, sent, bale = self.run_dispatch(publish_ok=False)
        self.assertEqual(actions, {"gw-gas": "publish failed"})
        self.assertEqual(bale, 0)
        actions, sent, bale = self.run_dispatch(NOW + 1)
        self.assertEqual(actions, {"gw-gas": "on"})
        self.assertEqual(bale, 1)

    def test_offline_gateway_is_not_sent_a_command(self):
        self.gateway("gw-gas")
        self.status("gw-gas", True)
        later = NOW + bridge.GATEWAY_ONLINE_TTL + 60  # آخرین پیام قدیمی شده
        actions, sent, _ = self.run_dispatch(later)
        self.assertEqual((actions, sent), ({}, []))  # نشت معتبر نیست؛ فرمانی نمی‌رود


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=1)
