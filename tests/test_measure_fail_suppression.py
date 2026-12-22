# -*- coding: utf-8 -*-
"""رگرسیون: هشدار «اندازه‌گیری ناموفق» فقط بعد از آخرین تلاش نمایش داده می‌شود.

سناریوی واقعی: مچ‌بندی بین دو گیت‌وی مدام «اتصال ناموفق» می‌خورد. داشبورد نباید
در همان تلاش اول خطا بزند؛ فقط وقتی همهٔ تلاش‌های یک دور (measure_attempts)
ناموفق شدند. سرکوب نباید به ترتیب رسیدنِ پیام‌های health و measure_attempt
(که دو موضوع MQTT جدا هستند و ممکن است جابه‌جا برسند) یا به نسخهٔ فریم‌ور
وابسته باشد.

    python3 tests/test_measure_fail_suppression.py
"""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_location_policy import MAC, NOW, IsolatedBridge, bridge

FAILED = {"mac": MAC, "state": "failed", "fail": "connect", "avg": None, "n": 0,
          "bpm": [], "wearing": False, "ended": False}
OK = {"mac": MAC, "state": "done", "fail": "none", "avg": 78, "n": 2,
      "bpm": [77, 79], "wearing": True, "ended": False}


class MeasureFailSuppressionTests(IsolatedBridge):
    def on_duty(self):
        self.employee()
        self.gateway("gw-a", 0.2, 0.3)
        bridge.ingest("roztash/gw-a/status", json.dumps({"online": True}), NOW - 5)
        self.presence("gw-a", -55, NOW - 2)

    def issues(self, at):
        with patch.object(bridge.time, "time", return_value=at):
            return bridge.snapshot(at)["employees"][0]["issues"]

    def attempt_event(self, at, n):
        bridge.ingest("roztash/gw-a/event", json.dumps(
            {"mac": MAC, "type": "measure_attempt", "round": 1, "attempt": n,
             "result": "fail", "reason": "connect"}), at)

    def test_first_failed_attempt_is_suppressed(self):
        self.on_duty()
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW)
        self.attempt_event(NOW, 1)
        self.assertNotIn("measure_fail", self.issues(NOW))

    def test_first_failed_attempt_suppressed_when_event_arrives_first(self):
        # MQTT ممکن است رویداد را قبل از پیام health برساند (تداخل ترتیب).
        self.on_duty()
        self.attempt_event(NOW, 1)
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW + 1)
        self.assertNotIn("measure_fail", self.issues(NOW + 2))

    def test_first_failed_attempt_suppressed_without_attempt_event(self):
        # فریم‌ور قدیمی هیچ رویداد measure_attempt نمی‌فرستد.
        self.on_duty()
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW)
        self.assertNotIn("measure_fail", self.issues(NOW))

    def test_final_failed_attempt_after_max_is_shown(self):
        self.on_duty()
        for i in range(5):  # پیش‌فرض measure_attempts = ۵
            bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW + i)
        self.assertIn("measure_fail", self.issues(NOW + 6))

    def test_final_failed_attempt_shown_on_old_firmware_without_events(self):
        self.on_duty()
        for i in range(5):
            bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW + i)
        self.assertIn("measure_fail", self.issues(NOW + 6))

    def test_success_resets_the_streak(self):
        self.on_duty()
        bridge.ingest("roztash/gw-a/health", json.dumps(OK), NOW)
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW + 1)
        self.assertNotIn("measure_fail", self.issues(NOW + 2))

    def test_attempt_cap_from_settings_is_respected(self):
        self.on_duty()
        with patch.object(bridge, "get_role", return_value="owner"):
            ok, err = bridge.set_monitoring_settings(
                {"actor": "owner@example.test", "measure_attempts": 2})
        self.assertTrue(ok, err)
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW)
        bridge.ingest("roztash/gw-a/health", json.dumps(FAILED), NOW + 1)
        self.assertIn("measure_fail", self.issues(NOW + 2))


if __name__ == "__main__":
    unittest.main()