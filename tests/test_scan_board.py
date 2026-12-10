# -*- coding: utf-8 -*-
"""جدول اسکن مچ‌بندها: مالک فعلی، دیده‌شدن‌ها، برنامه، نتیجه و زمان.

اجرا: python tests/test_scan_board.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))

from test_location_policy import IsolatedBridge, bridge, MAC, NOW  # noqa: E402

from band_lease import LeaseTable  # noqa: E402


class ScanBoardTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        bridge._band_leases = LeaseTable()

    def status(self, gw, at):
        bridge.ingest(f"roztash/{gw}/status", json.dumps({"online": True, "fw": "t"}), at)

    def health(self, gw, state, fail, at):
        bridge.ingest(f"roztash/{gw}/health", json.dumps(
            {"mac": MAC, "state": state, "fail": fail, "n": 30, "avg": 72}), at)

    def band(self, board, mac=MAC):
        rows = [b for b in board["bands"] if b["mac"] == mac]
        self.assertEqual(len(rows), 1, board["bands"])
        return rows[0]

    def test_board_shows_owner_plan_results_and_times(self):
        self.employee()
        self.gateway("gw-a", 0.2, 0.3)
        self.gateway("gw-b", 0.7, 0.8)
        self.status("gw-a", NOW)
        self.status("gw-b", NOW)
        self.presence("gw-a", -40, NOW)
        self.presence("gw-b", -70, NOW)
        bridge.employee_scan_policy(NOW)  # واگذاری مالک در همین لحظه

        board = bridge.scan_board(NOW)
        b = self.band(board)
        self.assertEqual(b["owner_gw"], "gw-a")
        self.assertEqual(b["owner_since"], NOW)
        self.assertEqual(b["planned_gw"], "gw-a")
        self.assertEqual([s["gw"] for s in b["seen_by"]], ["gw-a", "gw-b"])
        self.assertEqual(b["state"], "waiting")
        gw_a = [g for g in board["gateways"] if g["gw"] == "gw-a"][0]
        self.assertTrue(gw_a["online"])
        self.assertEqual(gw_a["planned"], [MAC])
        self.assertEqual(gw_a["owned"], [MAC])
        self.assertEqual(gw_a["capacity"], 3)

        # نتیجهٔ موفق پس از واگذاری
        self.health("gw-a", "done", "none", NOW + 5)
        b = self.band(bridge.scan_board(NOW + 6))
        self.assertEqual(b["state"], "done")
        self.assertEqual(b["last_result"]["gw"], "gw-a")
        self.assertEqual(b["last_result"]["ts"], NOW + 5)
        gw_a = [g for g in bridge.scan_board(NOW + 6)["gateways"] if g["gw"] == "gw-a"][0]
        self.assertEqual((gw_a["done_1h"], gw_a["failed_1h"]), (1, 0))

        # نتیجهٔ ناموفق با علت
        self.health("gw-a", "failed", "timeout", NOW + 20)
        b = self.band(bridge.scan_board(NOW + 21))
        self.assertEqual(b["state"], "failed")
        self.assertEqual(b["last_result"]["fail"], "timeout")
        self.assertEqual(b["last_result"]["ts"], NOW + 20)

    def scan_started(self, gw, at, mac=MAC):
        bridge.ingest(f"roztash/{gw}/event", json.dumps(
            {"gw": gw, "type": "scan_started", "mac": mac, "detail": ""}), at)

    def test_scan_started_marks_band_scanning_until_timeout(self):
        self.employee()
        self.gateway("gw-a", 0.2, 0.3)
        self.status("gw-a", NOW)
        self.presence("gw-a", -40, NOW)
        bridge.employee_scan_policy(NOW)

        self.scan_started("gw-a", NOW + 5)
        b = self.band(bridge.scan_board(NOW + 6))
        self.assertEqual(b["state"], "scanning")
        self.assertEqual(b["scan_started_at"], NOW + 5)

        # بعد از مهلت، بدون نتیجه؛ به «منتظر اسکن» برمی‌گردد و حدس نمی‌زند
        after = bridge.scan_board(NOW + 5 + bridge.SCAN_TIMEOUT_S + 1)
        b = self.band(after)
        self.assertEqual(b["state"], "waiting")
        self.assertIsNone(b["scan_started_at"])

    def test_replayed_scan_started_does_not_set_scanning(self):
        self.employee()
        self.gateway("gw-a", 0.2, 0.3)
        self.status("gw-a", NOW)
        self.presence("gw-a", -40, NOW)
        bridge.employee_scan_policy(NOW)

        bridge.ingest("roztash/gw-a/event", json.dumps(
            {"gw": "gw-a", "type": "scan_started", "mac": MAC, "detail": "", "replayed": True}),
            NOW + 5)
        b = self.band(bridge.scan_board(NOW + 6))
        self.assertNotEqual(b["state"], "scanning")
        self.assertIsNone(b["scan_started_at"])

    def test_result_after_scan_started_ends_scanning(self):
        self.employee()
        self.gateway("gw-a", 0.2, 0.3)
        self.status("gw-a", NOW)
        self.presence("gw-a", -40, NOW)
        bridge.employee_scan_policy(NOW)

        self.scan_started("gw-a", NOW + 5)
        self.health("gw-a", "done", "none", NOW + 10)
        b = self.band(bridge.scan_board(NOW + 11))
        self.assertEqual(b["state"], "done")

    def test_gateway_offline_is_marked_and_band_off_duty_without_owner(self):
        self.gateway("gw-a", 0.2, 0.3)
        self.status("gw-a", NOW)
        board = bridge.scan_board(NOW + bridge.GATEWAY_ONLINE_TTL + 10)
        gw_a = [g for g in board["gateways"] if g["gw"] == "gw-a"][0]
        self.assertFalse(gw_a["online"])
        self.assertEqual(board["bands"], [])


if __name__ == "__main__":
    import unittest
    unittest.main(verbosity=1)
