#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست ساخت وضعیت ارسالی به رله از دادهٔ پل."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import relay_state  # noqa: E402


def fake_live(doc):
    module = types.ModuleType("live")
    module.live_status = lambda force=False: doc
    return module


class RelayStateTests(unittest.TestCase):
    def test_snapshot_from_live_bridge(self):
        doc = {
            "ok": True,
            "employees": [
                {"mac": "aa:bb", "name": "کارمند یک", "status": "on_duty",
                 "vitals": {"hr": 72, "spo2": 97}, "battery": 81, "last_seen": 1700000000},
                {"mac": "cc:dd", "name": "کارمند دو", "hr": 88},
                "bad row",
            ],
            "gateways": [{"id": "gw1", "online": True}, {"id": "gw2", "online": False}],
            "bands": [{"mac": "aa:bb"}],
        }
        with patch.dict(sys.modules, {"live": fake_live(doc)}):
            snap = relay_state.build_snapshot()
        self.assertTrue(snap["available"])
        self.assertEqual(snap["employees_count"], 2)
        self.assertEqual(snap["gateways_count"], 2)
        self.assertEqual(snap["gateways_online"], 1)
        self.assertEqual(snap["bands_count"], 1)
        first = snap["employees"][0]
        self.assertEqual(first["hr"], 72)
        self.assertEqual(first["spo2"], 97)
        self.assertEqual(first["battery"], 81)
        self.assertEqual(first["last_seen"], 1700000000)
        # حیاتی‌ها باید در حالت «نداشتن داده» هم کلیدشان موجود باشد
        self.assertIn("hr", snap["employees"][1])

    def test_snapshot_when_bridge_down(self):
        with patch.dict(sys.modules, {"live": fake_live(None)}):
            snap = relay_state.build_snapshot()
        self.assertFalse(snap["available"])
        self.assertEqual(snap["employees"], [])

    def test_snapshot_survives_live_module_errors(self):
        def boom(force=False):
            raise RuntimeError("bridge is down")
        module = types.ModuleType("live")
        module.live_status = boom
        with patch.dict(sys.modules, {"live": module}):
            snap = relay_state.build_snapshot()
        self.assertFalse(snap["available"])
        self.assertIn("error", snap)

    def test_snapshot_limits_employees(self):
        doc = {"ok": True, "employees": [{"mac": f"m{i}", "name": f"e{i}"} for i in range(200)]}
        with patch.dict(sys.modules, {"live": fake_live(doc)}):
            snap = relay_state.build_snapshot(max_employees=5)
        self.assertEqual(snap["employees_count"], 5)

    def test_admin_users_filters_and_normalises(self):
        module = types.ModuleType("admin_roles")
        module.list_admins = lambda: [
            {"email": "Admin@Example.com", "role": "owner", "label": "ادمین اصلی"},
            {"email": "", "role": "owner"},
            {"email": "b@c.com", "role": "viewer"},
        ]
        with patch.dict(sys.modules, {"admin_roles": module}):
            users = relay_state.admin_users()
        self.assertEqual([u["email"] for u in users], ["admin@example.com", "b@c.com"])
        self.assertEqual(users[0]["name"], "ادمین اصلی")
        self.assertEqual(users[1]["role"], "viewer")

    def test_admin_users_when_roles_unavailable(self):
        def boom():
            raise RuntimeError("no roles")
        module = types.ModuleType("admin_roles")
        module.list_admins = boom
        with patch.dict(sys.modules, {"admin_roles": module}):
            self.assertEqual(relay_state.admin_users(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
