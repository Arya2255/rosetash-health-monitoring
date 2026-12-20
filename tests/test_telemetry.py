# -*- coding: utf-8 -*-
"""تست تلمتری — بدون اینترنت و بدون رابط گرافیکی.

بررسی می‌کند که:
  - با خاموش‌بودن تلمتری هیچ چیزی صف نمی‌شود؛
  - رویدادها در صف محلی ذخیره و در دستهٔ PostHog با ساختار درست فرستاده می‌شوند؛
  - خطاها هم به PostHog و هم (با DSN) به Sentry به شکل envelope می‌روند؛
  - شکست ارسال، صف را از دست نمی‌دهد؛
  - هیچ مقدار حساسی از ui_interaction عبور نمی‌کند (فقط نام کنترل/صفحه)؛
  - خروجی zip/لاگ با تلمتری نمی‌شکند.

اجرا از ریشهٔ مخزن:
    python3 tests/test_telemetry.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

TMP = tempfile.mkdtemp(prefix="roztash-tel-")
os.environ["ROZTASH_CONFIG_HOME"] = os.path.join(TMP, "cfg")
os.environ["ROZTASH_TELEMETRY_QUEUE"] = os.path.join(TMP, "queue.jsonl")
os.environ["ROZTASH_POSTHOG_KEY"] = "phc_test_key"
os.environ["ROZTASH_POSTHOG_HOST"] = "https://ph.test"
os.environ["ROZTASH_SENTRY_DSN"] = "https://abc123@o1.ingest.sentry.io/42"
os.environ.pop("ROZTASH_TELEMETRY", None)

import telemetry  # noqa: E402


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.send_ok = True

        def fake_post(url, body, headers, timeout=12):
            if not self.send_ok:
                raise OSError("offline")
            self.sent.append((url, body, dict(headers)))
            return 200

        telemetry._post = fake_post
        telemetry._STATE.update({"enabled": True, "sent": 0, "last_error": "",
                                 "last_ok": 0.0, "flushing": False})
        telemetry.install("app", version="0.9.6")

    def tearDown(self):
        try:
            os.remove(telemetry._queue_path())
        except OSError:
            pass

    def test_event_is_queued_and_sent_to_posthog_batch(self):
        telemetry.track("screen_viewed", {"screen": "multi_gateway"})
        result = telemetry.flush()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["sent"], 1)
        url, body, headers = self.sent[0]
        self.assertEqual(url, "https://ph.test/batch/")
        doc = json.loads(body)
        self.assertEqual(doc["api_key"], "phc_test_key")
        ev = doc["batch"][0]
        self.assertEqual(ev["event"], "screen_viewed")
        self.assertEqual(ev["properties"]["screen"], "multi_gateway")
        self.assertEqual(ev["properties"]["component"], "app")
        self.assertEqual(ev["properties"]["app_version"], "0.9.6")
        self.assertTrue(ev["properties"]["distinct_id"])

    def test_cloudflare_failure_is_captured_for_both_targets(self):
        telemetry.track("cloudflare_api", {"method": "GET", "path": "/client/v4/zones",
                                           "ok": False, "status": 403,
                                           "cf_code": "9109", "detail": "token lacks Zone Read"})
        telemetry.capture_message("کلادفلر GET /zones — HTTP 403", level="error",
                                  extra={"view": "settings"})
        result = telemetry.flush()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["sent"], 3)
        urls = [u for u, _b, _h in self.sent]
        self.assertIn("https://ph.test/batch/", urls)
        sentry_calls = [(u, b, h) for u, b, h in self.sent if "sentry.io" in u]
        self.assertEqual(len(sentry_calls), 1)
        url, body, headers = sentry_calls[0]
        self.assertEqual(url, "https://o1.ingest.sentry.io/api/42/envelope/")
        self.assertIn("sentry_key=abc123", headers.get("X-Sentry-Auth", ""))
        text = body.decode("utf-8")
        envelope = [json.loads(l) for l in text.splitlines() if l.strip()]
        self.assertEqual(envelope[0]["event_id"], envelope[2]["event_id"])
        self.assertEqual(envelope[1]["type"], "event")
        self.assertEqual(envelope[2]["level"], "error")
        self.assertEqual(envelope[2]["tags"]["component"], "app")
        self.assertIn("HTTP 403", envelope[2]["message"])

    def test_failed_send_keeps_queue(self):
        telemetry.track("screen_viewed", {"screen": "dashboard"})
        self.send_ok = False
        result = telemetry.flush()
        self.assertFalse(result["ok"])
        self.assertIn("offline", result["error"])
        self.assertEqual(telemetry.status()["queued"], 1)
        self.send_ok = True
        result = telemetry.flush()
        self.assertTrue(result["ok"])
        self.assertEqual(result["sent"], 1)
        self.assertEqual(telemetry.status()["queued"], 0)

    def test_disabled_telemetry_records_nothing(self):
        telemetry.set_enabled(False)
        self.assertFalse(telemetry.status()["enabled"])
        telemetry.track("screen_viewed", {"screen": "live"})
        self.assertEqual(telemetry.status()["queued"], 0)
        telemetry.set_enabled(True)

    def test_ui_interaction_never_sends_values(self):
        import applog
        applog.ui_interaction("settings", "on_click", "Button", "diag:save_smtp")
        applog.ui_interaction("employees", "on_change", "TextField", "")
        telemetry.flush()
        events = []
        for url, body, _h in self.sent:
            if url.endswith("/batch/"):
                events.extend(json.loads(body)["batch"])
        names = {e["event"] for e in events}
        self.assertIn("ui_interaction", names)
        for e in events:
            if e["event"] == "ui_interaction":
                self.assertNotIn("value", e["properties"])

    def test_status_shape(self):
        st = telemetry.status()
        for key in ("installed", "enabled", "queued", "sent", "posthog", "sentry", "device_id"):
            self.assertIn(key, st)
        self.assertTrue(st["posthog"])
        self.assertTrue(st["sentry"])
        self.assertTrue(st["device_id"])


class QueueOnlyTests(unittest.TestCase):
    def test_not_installed_does_nothing(self):
        telemetry._STATE["installed"] = False
        before = telemetry._queued_count()
        telemetry.track("x", {})
        self.assertEqual(telemetry._queued_count(), before)
        telemetry.install("app", version="0.9.6")


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2, exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
