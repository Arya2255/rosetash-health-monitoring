#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست‌های کلاینت رلهٔ ابری (سمت میزبان).

همه با ترانسپورت جعلی اجرا می‌شوند؛ هیچ درخواست واقعی به رله نمی‌رود.
"""
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import applog  # noqa: E402
import relay_client  # noqa: E402

REAL_REQUEST = relay_client._request  # تابع اصلی (برای تست گیت نبودِ توکن)


class FakeTransport:
    """به‌جای urllib: پاسخ‌های از پیش تعیین‌شده برمی‌گرداند."""

    def __init__(self):
        self.calls = []          # (method, path, body)
        self.responses = {}      # path -> (ok, doc, err)

    def install(self):
        def fake_request(method, path, body=None, tok=None):
            self.calls.append((method, path, body))
            ok, doc, err = self.responses.get(path, (True, {"ok": True}, ""))
            if not ok:
                return False, doc, err
            return True, doc, ""

        self._patch = patch.object(relay_client, "_request", fake_request)
        self._patch.start()

    def remove(self):
        self._patch.stop()

    def find(self, path, method=None):
        return [c for c in self.calls if c[1] == path and (method is None or c[0] == method)]


class RelayClientTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="roztash-relay-")
        self.enterContext(patch.dict(os.environ, {
            "ROZTASH_CONFIG_HOME": self._tmp.name,
            "ROZTASH_RELAY": "1",
            "ROZTASH_RELAY_URL": "https://relay.test",
            "ROZTASH_RELAY_TOKEN": "x" * 48,
        }, clear=True))
        applog.setup()
        self.net = FakeTransport()
        self.net.install()
        self.addCleanup(self.net.remove)
        self.addCleanup(self._tmp.cleanup)
        relay_client.stop_worker()

    # ── تنظیمات و توکن ───────────────────────────────────────────────
    def test_config_reads_env_and_token_is_stored(self):
        cfg = relay_client.config()
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["url"], "https://relay.test")
        self.assertTrue(cfg["token_set"])

        ok, msg = relay_client.save_token("y" * 40)
        self.assertTrue(ok, msg)
        self.assertTrue(Path(self._tmp.name, "rosetash-relay-token").exists())

        with patch.dict(os.environ, {"ROZTASH_RELAY_TOKEN": ""}):
            self.assertTrue(relay_client.token().startswith("y"))

    def test_short_token_is_rejected(self):
        ok, msg = relay_client.save_token("abc")
        self.assertFalse(ok)
        self.assertIn("کوتاه", msg)

    def test_status_reports_state(self):
        st = relay_client.status()
        self.assertTrue(st["enabled"])
        self.assertTrue(st["token_set"])
        before = st["pushed"]
        self.assertTrue(relay_client.push_state(snapshot={"employees": []})[0])
        after = relay_client.status()["pushed"]
        self.assertEqual(after, before + 1)

    # ── ارسال‌ها ─────────────────────────────────────────────────────
    def test_push_state_sends_all_sections(self):
        ok, msg = relay_client.push_state(snapshot={"employees": []},
                                          map_={"image": "factory-map.png"},
                                          gateways=[{"id": "gw1"}])
        self.assertTrue(ok, msg)
        calls = self.net.find("/api/host/state", "POST")
        self.assertEqual(len(calls), 1)
        body = calls[0][2]
        self.assertIn("snapshot", body)
        self.assertIn("map", body)
        self.assertEqual(body["gateways"], [{"id": "gw1"}])

    def test_push_state_without_payload_is_rejected(self):
        ok, msg = relay_client.push_state()
        self.assertFalse(ok)
        self.assertEqual(self.net.calls, [])

    def test_push_alerts_truncates_and_requires_items(self):
        alerts = [{"uid": str(i), "level": "warn"} for i in range(60)]
        ok, _ = relay_client.push_alerts(alerts)
        self.assertTrue(ok)
        body = self.net.find("/api/host/alerts", "POST")[0][2]
        self.assertEqual(len(body["alerts"]), 50)

        self.assertFalse(relay_client.push_alerts([])[0])

    def test_sync_users_filters_invalid_rows(self):
        ok, _ = relay_client.sync_users([
            {"email": "a@b.com", "role": "owner"},
            {"email": ""},
            {"email": "c@d.com"},
        ])
        self.assertTrue(ok)
        users = self.net.find("/api/host/users", "POST")[0][2]["users"]
        self.assertEqual([u["email"] for u in users], ["a@b.com", "c@d.com"])
        self.assertEqual(users[1]["role"], "viewer")

    def test_missing_token_blocks_the_call_before_network(self):
        def explode(*args, **kwargs):  # noqa: ANN002
            raise AssertionError("با نبود توکن نباید به شبکه رفت")

        with patch.dict(os.environ, {"ROZTASH_RELAY_TOKEN": ""}), \
             patch.object(relay_client, "_request", REAL_REQUEST), \
             patch.object(relay_client.urllib.request, "urlopen", explode):
            ok, _doc, err = relay_client._request("POST", "/api/host/state", {"snapshot": {}})
        self.assertFalse(ok)
        self.assertIn("توکن", err)

    def test_network_error_is_captured_and_logged_once(self):
        self.net.responses["/api/host/state"] = (False, {}, "اتصال ممکن نشد")
        ok, msg = relay_client.push_state(snapshot={})
        self.assertFalse(ok)
        self.assertIn("اتصال", msg)
        self.assertIn("اتصال", relay_client.status()["last_error"])

    def test_take_commands_normalises_bad_payload(self):
        self.net.responses["/api/host/commands"] = (True, {"commands": "bad"}, "")
        self.assertEqual(relay_client.take_commands(), [])

    def test_complete_command_posts_result(self):
        ok, _ = relay_client.complete_command(7, True, result="done")
        self.assertTrue(ok)
        body = self.net.find("/api/host/commands/done", "POST")[0][2]
        self.assertEqual(body["id"], 7)
        self.assertTrue(body["ok"])
        self.assertEqual(body["result"], "done")

    # ── اجرای دستور روی میزبان ───────────────────────────────────────
    def test_handle_send_otp_uses_email_module(self):
        sent = []
        fake = types.ModuleType("email_otp")
        fake.send_otp_email = lambda email, code: (sent.append((email, code)) or (True, ""))
        with patch.dict(sys.modules, {"email_otp": fake}):
            ok, msg = relay_client.handle_command({
                "kind": "send_otp",
                "payload": '{"email":"Admin@Example.com","code":"123456"}',
            })
        self.assertTrue(ok, msg)
        self.assertEqual(sent, [("admin@example.com", "123456")])

    def test_handle_uses_alarm_and_ack_helpers(self):
        alarm_calls, ack_calls = [], []
        fake_live = types.ModuleType("live")
        fake_live.set_gateway_alarm = lambda gw, state, **kw: (
            alarm_calls.append((gw, state)) or (True, "published"))
        fake_live.acknowledge_alert = lambda uid, **kw: (
            ack_calls.append(uid) or (True, "acked"))
        with patch.dict(sys.modules, {"live": fake_live}):
            self.assertTrue(relay_client.handle_command(
                {"kind": "alarm_on", "payload": '{"gateway":"gw1"}'})[0])
            self.assertTrue(relay_client.handle_command(
                {"kind": "ack_alert", "payload": '{"uid":"a1"}'})[0])
        self.assertEqual(alarm_calls, [("gw1", "alarm_on")])
        self.assertEqual(ack_calls, ["a1"])

    def test_unknown_command_kind_is_rejected(self):
        ok, msg = relay_client.handle_command({"kind": "rm-rf", "payload": "{}"})
        self.assertFalse(ok)
        self.assertIn("پشتیبانی", msg)

    def test_broken_payload_does_not_crash(self):
        ok, msg = relay_client.handle_command({"kind": "alarm_on", "payload": "{not json"})
        self.assertFalse(ok)
        self.assertIn("گیت‌وی", msg)

    def test_request_sends_a_custom_user_agent(self):
        """کلادفلر (خطای ۱۰۱۰) کلاینت Python-urllib را می‌بندد؛ هویت ما باید برود."""
        seen = {}

        def fake_urlopen(request, timeout=0):  # noqa: ANN001, ARG001
            seen["ua"] = request.get_header("User-agent")
            seen["auth"] = request.get_header("Authorization")

            class _Resp:
                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

                def read(self):
                    return b'{"ok": true}'

            return _Resp()

        with patch.object(relay_client, "_request", REAL_REQUEST), \
             patch.object(relay_client.urllib.request, "urlopen", fake_urlopen):
            ok, _doc, err = REAL_REQUEST("GET", "/api/health")
        self.assertTrue(ok, err)
        self.assertIn("RosetashHost/", seen.get("ua") or "")
        self.assertNotIn("Python-urllib", seen.get("ua") or "")
        self.assertTrue((seen.get("auth") or "").startswith("Bearer "))

    # ── نخ پس‌زمینه ──────────────────────────────────────────────────
    def test_worker_pushes_and_executes_commands(self):
        self.net.responses["/api/host/commands"] = (
            True, {"commands": [{"id": 3, "kind": "alarm_off", "payload": '{"gateway":"gw1"}'}]}, "")
        alarm_calls = []
        fake_live = types.ModuleType("live")
        fake_live.set_gateway_alarm = lambda gw, state, **kw: (
            alarm_calls.append((gw, state)) or (True, "ok"))
        pushed = {"n": 0}

        def provider():
            pushed["n"] += 1
            return {"snapshot": {"employees": [], "n": pushed["n"]}}

        with patch.dict(sys.modules, {"live": fake_live}), \
             patch.dict(os.environ, {"ROZTASH_RELAY_PUSH_S": "0", "ROZTASH_RELAY_POLL_S": "0"}):
            self.assertTrue(relay_client.start_worker(provider))
            deadline = time.time() + 3
            while time.time() < deadline and not alarm_calls:
                time.sleep(0.05)
            relay_client.stop_worker()

        self.assertGreaterEqual(pushed["n"], 1)
        self.assertEqual(alarm_calls, [("gw1", "alarm_off")])
        self.assertGreaterEqual(relay_client.status()["commands"], 1)

    def test_worker_does_not_start_when_disabled(self):
        with patch.dict(os.environ, {"ROZTASH_RELAY": "0"}):
            self.assertFalse(relay_client.start_worker(lambda: {}))

    def test_worker_does_not_start_without_token(self):
        with patch.dict(os.environ, {"ROZTASH_RELAY_TOKEN": ""}):
            self.assertFalse(relay_client.start_worker(lambda: {}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
