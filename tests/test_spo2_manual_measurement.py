"""SpO2 with heart rate, manual mode without shifts, and manual result correlation.

Uses the same disposable SQLite bridge fixture as the other policy tests. Values
are synthetic test fixtures; production code never supplies a default SpO2 value.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_location_policy import IsolatedBridge, bridge, MAC, NOW, ACTOR

# NOW is Monday 09:00 (inside the test shift). Tuesday 09:00 is outside it.
OFF_SHIFT = NOW + 86400
SPO2_FRAME = "0AB2:5F0102"  # C1C2:PAYLOAD; first payload byte is decoded as SpO2 by the bridge


class SpO2ManualTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        self.employee()
        self.gateway("gw-a", .2, .3)
        self.presence("gw-a", -43, NOW)
        self.status(NOW)

    def status(self, at):
        bridge.ingest("roztash/gw-a/status", json.dumps({
            "online": True, "scan_policy_ready": True, "manual_measurement": True}), at)

    def request(self, at):
        with patch.object(bridge, "publish", return_value=(True, "sent")) as publish:
            ok, error, info = bridge.request_measurement({"mac": MAC, "actor": ACTOR}, at)
        return ok, error, info, publish

    def test_manual_request_works_off_shift_and_sends_one_combined_command(self):
        self.presence("gw-a", -43, OFF_SHIFT)
        self.status(OFF_SHIFT)
        ok, error, info, publish = self.request(OFF_SHIFT)
        self.assertTrue(ok, error)
        commands = [c for c in publish.call_args_list if str(c.args[0]).endswith("/cmd")]
        self.assertEqual(len(commands), 1)
        payload = json.loads(commands[0].args[1])
        self.assertIs(payload["vitals"], True)
        self.assertEqual(payload["mac"], MAC)

    def test_paused_employee_is_refused_and_gets_no_scan_grant(self):
        bridge.db().execute("UPDATE employees SET scan_paused=1 WHERE mac=?", (MAC,))
        bridge.db().commit()
        ok, error, _, publish = self.request(NOW)
        self.assertEqual((ok, error), (False, "employee monitoring is paused"))
        publish.assert_not_called()
        self.assertNotIn(MAC, bridge.employee_scan_policy(NOW)["active_macs"])

    def test_grant_puts_off_shift_band_in_manual_list_only_for_the_window(self):
        self.presence("gw-a", -43, OFF_SHIFT)
        self.status(OFF_SHIFT)
        ok, _, _, _ = self.request(OFF_SHIFT)
        self.assertTrue(ok)
        during = bridge.employee_scan_policy(OFF_SHIFT + 5)
        self.assertIn(MAC, during["active_macs"])
        self.assertEqual(during["manual_by_gateway"]["gw-a"], [MAC])
        self.assertEqual(during["health_by_gateway"]["gw-a"], [])  # no scheduled HR window
        self.assertLessEqual(during["lease_s"], bridge.MANUAL_GRANT_S)
        after = bridge.employee_scan_policy(OFF_SHIFT + bridge.MANUAL_GRANT_S + 1)
        self.assertNotIn(MAC, after["active_macs"])
        self.assertEqual(after["manual_macs"], [])

    def test_scheduled_policy_still_excludes_off_shift_band(self):
        policy = bridge.employee_scan_policy(OFF_SHIFT)
        self.assertNotIn(MAC, policy["health_macs"])
        self.assertEqual(policy["manual_macs"], [])

    def test_off_shift_spo2_and_heart_rate_are_stored_for_the_matching_request(self):
        self.presence("gw-a", -43, OFF_SHIFT)
        self.status(OFF_SHIFT)
        ok, _, info, _ = self.request(OFF_SHIFT)
        self.assertTrue(ok)
        rid = info["request_id"]
        bridge.ingest("roztash/gw-a/event", json.dumps({
            "type": "measure_started", "reason": "manual_measure", "mac": MAC, "request_id": rid}),
            OFF_SHIFT + 1)
        health = {"mac": MAC, "request_id": rid, "state": "done", "n": 2,
                  "bpm": [78, 82], "avg": 80}
        bridge.ingest("roztash/gw-a/health", json.dumps(health), OFF_SHIFT + 2)
        bridge.ingest("roztash/gw-a/vitals", json.dumps({
            "mac": MAC, "request_id": rid, "spo2_raw": [SPO2_FRAME], "spo2_ack": True}), OFF_SHIFT + 3)
        snap = bridge.snapshot(OFF_SHIFT + 4)
        result = snap["employees"][0]["manual_measurement"]
        self.assertEqual((result["status"], result["bpm"], result["spo2"]), ("done", 80, 95))

    def test_missing_spo2_stays_unknown_not_invented(self):
        self.presence("gw-a", -43, NOW)
        ok, _, info, _ = self.request(NOW)
        self.assertTrue(ok)
        rid = info["request_id"]
        bridge.ingest("roztash/gw-a/health", json.dumps({
            "mac": MAC, "request_id": rid, "state": "done", "n": 1, "bpm": [79], "avg": 79}), NOW + 1)
        bridge.ingest("roztash/gw-a/vitals", json.dumps({
            "mac": MAC, "request_id": rid, "spo2_raw": [], "spo2_ack": False}), NOW + 2)
        result = bridge.snapshot(NOW + 3)["employees"][0]["manual_measurement"]
        self.assertEqual((result["status"], result["bpm"]), ("done", 79))
        self.assertIsNone(result["spo2"])

    def test_off_shift_without_matching_request_is_still_dropped(self):
        bridge.ingest("roztash/gw-a/health", json.dumps({
            "mac": MAC, "state": "done", "n": 1, "bpm": [70], "avg": 70}), OFF_SHIFT)
        bridge.ingest("roztash/gw-a/vitals", json.dumps({
            "mac": MAC, "spo2_raw": [SPO2_FRAME]}), OFF_SHIFT + 1)
        self.assertIsNone(bridge.snapshot(OFF_SHIFT + 2)["employees"][0]["health"])


if __name__ == "__main__":
    unittest.main()
