# -*- coding: utf-8 -*-
"""قواعد مالکیت/جابه‌جایی مچ‌بند: ذخیره، اعمال و محدودیت‌ها."""
import sys
import json
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_location_policy import ACTOR, NOW, IsolatedBridge, bridge


class LeaseSettingsTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        self._saved = (bridge._band_leases.hysteresis_db, bridge._band_leases.hold_s,
                       bridge._band_leases.ttl_s)
        self.addCleanup(self._restore)

    def _restore(self):
        bridge._band_leases.hysteresis_db, bridge._band_leases.hold_s, bridge._band_leases.ttl_s = self._saved

    def _owner(self, actor=ACTOR):
        return patch.object(bridge, "get_role",
                            side_effect=lambda a: "owner" if a == actor else "")

    def test_defaults_come_from_defaults_when_not_saved(self):
        self.assertEqual(bridge._lease_params(bridge.db()),
                         {"hysteresis_db": 8, "hold_s": 10, "ttl_s": 30})
        self.assertEqual(bridge.monitoring_settings()["lease"],
                         {"hysteresis_db": 8, "hold_s": 10, "ttl_s": 30})

    def test_save_persists_and_applies_to_live_table(self):
        params = {"hysteresis_db": 6, "hold_s": 15, "ttl_s": 20}
        with self._owner():
            ok, err = bridge.set_monitoring_settings({"actor": ACTOR, "lease": params})
        self.assertTrue(ok, err)
        self.assertEqual(bridge._lease_params(bridge.db()), params)
        self.assertEqual((bridge._band_leases.hysteresis_db, bridge._band_leases.hold_s,
                          bridge._band_leases.ttl_s),
                         (6, 15, 20))
        # پلاگین/پل همان مقادیر را می‌خواند و در صفحهٔ تنظیمات دوباره می‌بیند
        self.assertEqual(bridge.monitoring_settings()["lease"], params)

    def test_invalid_values_rejected_and_not_applied(self):
        bad_cases = (
            {"hysteresis_db": True, "hold_s": 10, "ttl_s": 30},
            {"hysteresis_db": 8.5, "hold_s": 10, "ttl_s": 30},
            {"hysteresis_db": 21, "hold_s": 10, "ttl_s": 30},
            {"hysteresis_db": 8, "hold_s": 0, "ttl_s": 30},
            {"hysteresis_db": 8, "hold_s": 10, "ttl_s": 4},
            {"hysteresis_db": 8, "hold_s": 10, "ttl_s": "30"},
            "not-a-dict",
        )
        with self._owner():
            for raw in bad_cases:
                ok, err = bridge.set_monitoring_settings({"actor": ACTOR, "lease": raw})
                self.assertFalse(ok, raw)
                self.assertTrue(err, raw)
        # چیزی ذخیره/اعمال نشده
        self.assertEqual(bridge._lease_params(bridge.db()),
                         {"hysteresis_db": 8, "hold_s": 10, "ttl_s": 30})
        self.assertEqual((bridge._band_leases.hysteresis_db, bridge._band_leases.hold_s,
                          bridge._band_leases.ttl_s), (8, 10, 30))

    def test_viewer_cannot_change_lease_settings(self):
        with patch.object(bridge, "get_role", return_value="staff"):
            ok, err = bridge.set_monitoring_settings(
                {"actor": ACTOR, "lease": {"hysteresis_db": 6, "hold_s": 15, "ttl_s": 20}})
        self.assertFalse(ok)
        self.assertEqual(err, "forbidden")

    def test_table_honors_new_hysteresis_hold_and_ttl(self):
        from band_lease import LeaseTable
        table = LeaseTable(hysteresis_db=6, hold_s=15, ttl_s=100, capacity=3)
        mac = "AA:BB:CC:DD:EE:01"
        # اول مالک gw-a است (gw-b ضعیف‌تر)
        table.assign(0, {mac: [("gw-a", -50, 0), ("gw-b", -58, 0)]})
        self.assertEqual(table.owners()[mac]["gw"], "gw-a")
        # برتری ۶ dB شروع شده ولی ۱۵ ثانیه پیاپی نرسیده
        table.assign(20, {mac: [("gw-a", -50, 20), ("gw-b", -44, 20)]})
        self.assertEqual(table.owners()[mac]["gw"], "gw-a")
        # بعد از ۱۵ ثانیه پیاپی، جابه‌جا می‌شود
        table.assign(40, {mac: [("gw-a", -50, 40), ("gw-b", -44, 40)]})
        self.assertEqual(table.owners()[mac]["gw"], "gw-b")
        # TTL: بعد از مهلت نبودِ مالک، مالکیت به گیت‌وی دیده‌شدهٔ دیگر می‌رود
        ttl_table = LeaseTable(hysteresis_db=8, hold_s=10, ttl_s=30, capacity=3)
        ttl_table.assign(0, {mac: [("gw-a", -50, 0), ("gw-b", -70, 0)]})
        self.assertEqual(ttl_table.owners()[mac]["gw"], "gw-a")
        ttl_table.assign(25, {mac: [("gw-a", -50, 25)]})
        self.assertEqual(ttl_table.owners()[mac]["gw"], "gw-a")
        # gw-a دیگر دیده نمی‌شود؛ ۴۵-۰ > ۳۰ → واگذاری به gw-b
        ttl_table.assign(45, {mac: [("gw-b", -55, 45)]})
        self.assertEqual(ttl_table.owners()[mac]["gw"], "gw-b")

    def test_ownership_rows_show_owner_and_holding(self):
        from views.scan_board import _ownership_rows
        from theme import fa_num
        bands = [
            {"mac": "aa:bb:cc:dd:ee:01", "name": "کاربر یک",
             "owner_gw": "gw-a", "owner_since": NOW - 42, "owner_held_s": 42,
             "handover_in_s": 3},
            {"mac": "aa:bb:cc:dd:ee:02", "name": "بدون مالک",
             "owner_gw": None, "owner_since": None, "owner_held_s": None,
             "handover_in_s": None},
        ]
        gateways = [{"gw": "gw-a", "label": "گیت‌وی الف"}]
        rows = _ownership_rows(bands, gateways)
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0][0].startswith("کاربر یک"))
        self.assertEqual(rows[0][1], "گیت‌وی الف")
        self.assertEqual(rows[0][3], fa_num(42))
        self.assertEqual(rows[0][4], fa_num(3))
        self.assertEqual(rows[1][1], "—")
        self.assertEqual(rows[1][3], "—")
        self.assertEqual(rows[1][4], "—")

    def test_scan_board_reflects_saved_lease(self):
        params = {"hysteresis_db": 6, "hold_s": 15, "ttl_s": 20}
        with self._owner():
            ok, err = bridge.set_monitoring_settings({"actor": ACTOR, "lease": params})
        self.assertTrue(ok, err)
        doc = bridge.scan_board(NOW)
        self.assertEqual(doc["lease"], params)

    def test_scan_due_is_last_health_plus_interval(self):
        mac = "aa:bb:cc:dd:ee:03"
        self.employee(mac=mac)
        self.gateway("gw-a", 0.2, 0.3)
        bridge.ingest("roztash/gw-a/health", json.dumps(
            {"mac": mac, "state": "done", "fail": "none", "avg": 76, "n": 2,
             "bpm": [76, 77], "wearing": True}), NOW - 600)
        due = bridge._scan_due(bridge.db(), mac, NOW + 10, 300, NOW - 3600, 30)
        self.assertEqual(due, NOW - 600 + 300)

    def test_no_data_warning_suppressed_before_due(self):
        ok, issues = bridge._employee_status(True, None, None, before_due=True, no_data=True)
        self.assertEqual(issues, [])
        ok2, issues2 = bridge._employee_status(True, None, None, before_due=False, no_data=True)
        self.assertIn("no_data", issues2)


if __name__ == "__main__":
    unittest.main(verbosity=2)