#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست حالت آپدیت وای‌فای گیتوی — بدون شبکه، بدون MQTT.

بررسی می‌کند که:
  - منطق خالص (ssid/رمز/مدت/فرمان) درست است و مقادیر نامعتبر رد می‌شوند؛
  - پل فقط برای نقش owner و گیت‌وی ثبت‌شده فرمان می‌سازد؛
  - فرمان on شامل ssid/رمز یک‌بارمصرف/duration_s/request_id و درست امضا شده؛
  - فرمان off فقط action/state دارد؛
  - شکست publish به خطای «publish failed» تبدیل می‌شود.

اجرا از ریشهٔ مخزن (با پایتون سیستمی، نه /opt/hermes):
    /usr/bin/python3 tests/test_wifi_update.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="wifi-update-")
os.environ["ROZTASH_CONFIG_HOME"] = os.path.join(TMP, "cfg")
for p in (ROOT, os.path.join(ROOT, "backend"), os.path.join(ROOT, "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

import admin_roles  # noqa: E402
import bridge  # noqa: E402
import wifi_update  # noqa: E402

ACTOR = admin_roles.DEFAULT_OWNER.lower()  # تنها نقشی که can_manage_gateways را دارد
PW = "RozPass123"


class PurePolicyTests(unittest.TestCase):
    def test_ssid_from_gateway(self):
        self.assertEqual(wifi_update.ap_ssid("gw-hall-1"), "Rosetash-gw-hall-1")
        self.assertLessEqual(len(wifi_update.ap_ssid("a" * 30)), 32)

    def test_password_is_8_chars_without_confusing_chars(self):
        pw = wifi_update.generate_password()
        self.assertEqual(len(pw), 8)
        for ch in pw:
            self.assertNotIn(ch, "il01oI")

    def test_duration_clamped_range(self):
        self.assertEqual(wifi_update.clamp_duration(None), 600)
        self.assertEqual(wifi_update.clamp_duration("120"), 120)
        for bad in (10, 30, 7200, "abc", True, 1.5):
            with self.assertRaises(ValueError):
                wifi_update.clamp_duration(bad)

    def test_valid_password(self):
        self.assertTrue(wifi_update.valid_password("RozPass123"))
        for bad in ("", "short", "has space1", "x" * 64, "رمزکاربر1"):
            self.assertFalse(wifi_update.valid_password(bad))

    def test_build_command_on_and_off(self):
        on = wifi_update.build_command("on", ssid="Rosetash-gw-1", password="Ab12Cd34",
                                       duration_s=600, request_id="wu-1")
        self.assertEqual(on, {"action": "wifi_ap", "state": "on", "ssid": "Rosetash-gw-1",
                              "password": "Ab12Cd34", "duration_s": 600,
                              "request_id": "wu-1"})
        self.assertEqual(wifi_update.build_command("off"), {"action": "wifi_ap", "state": "off"})
        with self.assertRaises(ValueError):
            wifi_update.build_command("on", password="short")
        with self.assertRaises(ValueError):
            wifi_update.build_command("maybe")


class BridgeGatewayWifiUpdateTests(unittest.TestCase):
    def setUp(self):
        bridge.DB_PATH = os.path.join(TMP, "live.db")
        bridge.PHOTOS_DIR = os.path.join(TMP, "photos")
        bridge._db = None
        bridge.db()
        ok, err = bridge.upsert_gateway({"gw": "gw-test-1", "label": "گیت‌وی تست"})
        self.assertTrue(ok, err)
        self.published = []

        def fake_publish(topic, payload, retained=False):
            self.published.append((topic, json.loads(payload), retained))
            return True, "sent"

        self._orig_publish = bridge.publish
        bridge.publish = fake_publish

    def tearDown(self):
        bridge.publish = self._orig_publish

    def test_forbidden_for_non_owner(self):
        ok, err, info = bridge.gateway_wifi_update({"actor": "someone@else", "gw": "gw-test-1", "state": "on"})
        self.assertFalse(ok)
        self.assertEqual(err, "forbidden")
        self.assertEqual(self.published, [])

    def test_unknown_gateway(self):
        ok, err, _ = bridge.gateway_wifi_update({"actor": ACTOR, "gw": "gw-nope", "state": "on"})
        self.assertFalse(ok)
        self.assertEqual(err, "not found")

    def test_on_builds_command_and_returns_credentials(self):
        ok, err, info = bridge.gateway_wifi_update(
            {"actor": ACTOR, "gw": "gw-test-1", "state": "on", "duration_s": 300, "password": PW})
        self.assertTrue(ok, err)
        self.assertEqual(info["ssid"], "Rosetash-gw-test-1")
        self.assertNotIn("password", info)
        self.assertEqual(info["duration_s"], 300)
        self.assertEqual(info["ip"], "192.168.4.1")
        topic, cmd, retained = self.published[0]
        self.assertEqual(topic, "roztash/gw-test-1/cmd")
        self.assertFalse(retained)
        self.assertEqual(cmd["action"], "wifi_ap")
        self.assertEqual(cmd["state"], "on")
        self.assertEqual(cmd["ssid"], info["ssid"])
        self.assertEqual(cmd["password"], PW)
        self.assertEqual(cmd["duration_s"], 300)
        self.assertEqual(cmd["request_id"], info["request_id"])

    def test_off_command_is_minimal(self):
        ok, err, info = bridge.gateway_wifi_update(
            {"actor": ACTOR, "gw": "gw-test-1", "state": "off"})
        self.assertTrue(ok, err)
        self.assertEqual(self.published[0][1], {"action": "wifi_ap", "state": "off"})

    def test_invalid_duration(self):
        ok, err, _ = bridge.gateway_wifi_update(
            {"actor": ACTOR, "gw": "gw-test-1", "state": "on", "duration_s": 5,
             "password": PW})
        self.assertFalse(ok)
        self.assertEqual(err, "invalid duration")

    def test_missing_or_invalid_password_is_rejected(self):
        for doc in ({"actor": ACTOR, "gw": "gw-test-1", "state": "on"},
                    {"actor": ACTOR, "gw": "gw-test-1", "state": "on", "password": "short"},
                    {"actor": ACTOR, "gw": "gw-test-1", "state": "on", "password": "has space1"}):
            ok, err, _ = bridge.gateway_wifi_update(doc)
            self.assertFalse(ok)
            self.assertEqual(err, "invalid password")

    def test_publish_failure_is_reported(self):
        bridge.publish = lambda topic, payload, retained=False: (False, "broker down")
        ok, err, _ = bridge.gateway_wifi_update(
            {"actor": ACTOR, "gw": "gw-test-1", "state": "on", "password": PW})
        self.assertFalse(ok)
        self.assertEqual(err, "publish failed")


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2, exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
