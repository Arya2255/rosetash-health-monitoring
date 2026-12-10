# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۲۲: آخرین ضربان موفق، اکسیژن و باتری تا اندازه‌گیری جدید روی کارت می‌مانند.

    python3 tests/test_vitals_retention_0822.py
"""
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0822-")
import bridge  # noqa: E402

MAC = "aa:bb:cc:dd:ee:22"


class VitalsRetentionTests(unittest.TestCase):
    def setUp(self):
        bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="ret-test-"), "live.db")
        bridge._db = None
        self.c = bridge.db()
        ok, _ = bridge.upsert_employee({"mac": MAC, "name": "علی", "staff_group": "employee"})
        assert ok
        self.enterContext(patch.object(bridge, "_mac_data_visible", return_value=True))
        self.enterContext(patch.object(bridge, "_monitoring_state_for_mac", return_value={"scan_allowed": True, "weekly_schedule": None, "scheduled_now": True, "monitoring_reason": "", "data_floor": None}))

    def _health(self, ts, state, avg, n):
        self.c.execute("INSERT INTO health(ts,gw,mac,state,fail,wearing,ended,bpm,n,avg,payload) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (ts, "gw-1", MAC, state, "none" if state == "done" else "no_signal",
                        1, 1, "[80]", n, avg, "{}"))

    def _vitals(self, ts, battery):
        self.c.execute("INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,"
                       "spo2_ack,hrv_ack,steps,spo2_raw,hrv_raw,payload) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (ts, "gw-1", MAC, battery, None, None, None, 0, 0, 0, "[]", "[]", "{}"))

    def _employee(self, now):
        rows = bridge._employees_view(self.c, now)
        return next(r for r in rows if r["mac"] == MAC)

    def test_last_good_heart_rate_survives_hours_after_last_success(self):
        now = time.time()
        self._health(now - 6 * 3600, "done", 82.0, 5)
        self._health(now - 10, "failed", None, 0)
        emp = self._employee(now)
        self.assertIsNotNone(emp["last_ok_health"])
        self.assertEqual(emp["last_ok_health"]["avg"], 82.0)
        self.assertGreater(emp["last_ok_health"]["age_s"], 6 * 3600 - 5)

    def test_last_battery_and_vitals_survive_days_without_measurement(self):
        now = time.time()
        self._vitals(now - 3 * 86400, 61)
        emp = self._employee(now)
        self.assertIsNotNone(emp["vitals"])
        self.assertEqual(emp["vitals"]["battery"], 61)
        self.assertGreater(emp["vitals"]["age_s"], 3 * 86400 - 5)

    def test_newer_measurement_replaces_retained_values(self):
        now = time.time()
        self._health(now - 6 * 3600, "done", 82.0, 5)
        self._health(now - 60, "done", 90.0, 5)
        self._vitals(now - 3 * 86400, 61)
        self._vitals(now - 30, 40)
        emp = self._employee(now)
        self.assertEqual(emp["last_ok_health"]["avg"], 90.0)
        self.assertEqual(emp["vitals"]["battery"], 40)


if __name__ == "__main__":
    unittest.main()
