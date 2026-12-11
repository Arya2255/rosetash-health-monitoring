"""نسخهٔ ۰.۸.۲۴: اندازه‌گیری دستی مچ‌بند زمان‌بندی‌شده فقط از گیت‌وی مالک انجام می‌شود.

    python3 tests/test_manual_owner_route_0824.py
"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_location_policy import IsolatedBridge, bridge, MAC, NOW, ACTOR


class ManualOwnerRouteTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        self.employee()
        self.gateway("gw-a", .2, .3)
        self.gateway("gw-b", .7, .8)

    def status(self, gw, at, ready=True):
        bridge.ingest(f"roztash/{gw}/status", json.dumps({
            "online": True, "scan_policy_ready": ready, "manual_measurement": True}), at)

    def request(self, at):
        # Pin the clock to the request time: the policy publish reads time.time().
        with patch.object(bridge, "publish", return_value=(True, "sent")), \
                patch.object(bridge.time, "time", return_value=at):
            return bridge.request_measurement({"mac": MAC, "actor": ACTOR}, at)

    def make_owner_a(self, t):
        # gw-a is the only receiver at first, so it takes the lease.
        self.status("gw-a", t)
        self.presence("gw-a", -60, t)
        bridge.employee_scan_policy(t)

    def test_scheduled_band_goes_to_lease_owner_not_strongest_receiver(self):
        t = NOW
        self.make_owner_a(t)
        # gw-b now sees the band much more strongly, but the hold time has not passed.
        self.status("gw-b", t + 1)
        self.presence("gw-b", -40, t + 1)
        self.status("gw-a", t + 1)
        self.presence("gw-a", -60, t + 1)
        self.assertIn(MAC, bridge.employee_scan_policy(t + 1)["health_by_gateway"]["gw-a"])
        ok, error, info = self.request(t + 1)
        self.assertTrue(ok, error)
        self.assertEqual(info["gw"], "gw-a")
        policy = bridge.employee_scan_policy(t + 1)
        self.assertEqual(policy["manual_by_gateway"]["gw-a"], [MAC])
        self.assertEqual(policy["manual_by_gateway"]["gw-b"], [])

    def test_owner_not_ready_refuses_instead_of_using_another_receiver(self):
        t = NOW
        self.make_owner_a(t)
        self.status("gw-b", t + 1)
        self.presence("gw-b", -40, t + 1)
        self.status("gw-a", t + 1, ready=False)
        self.presence("gw-a", -60, t + 1)
        ok, error, _ = self.request(t + 1)
        self.assertEqual((ok, error), (False, "assigned gateway unavailable"))

    def test_unscheduled_band_is_offered_to_every_ready_receiver(self):
        # Off-shift band with no lease: not restricted to one receiver.
        off = NOW + 86400
        self.status("gw-a", off)
        self.status("gw-b", off)
        ok, error, _ = self.request(off)
        self.assertTrue(ok, error)
        policy = bridge.employee_scan_policy(off)
        self.assertEqual(policy["manual_by_gateway"]["gw-a"], [MAC])
        self.assertEqual(policy["manual_by_gateway"]["gw-b"], [MAC])


if __name__ == "__main__":
    unittest.main()
