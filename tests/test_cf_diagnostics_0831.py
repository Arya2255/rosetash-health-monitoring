# -*- coding: utf-8 -*-
"""تشخیص خطاهای کلادفلر: توکن نامعتبر، توکن معتبر ولی بی‌دسترسی، مسیر پیدا نشده، شبکه.

توکن هیچ‌وقت نباید در لاگ بیاید. بدون شبکه — پاسخ‌ها ساختگی هستند.
اجرا: python tests/test_cf_diagnostics_0831.py
"""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import remote  # noqa: E402

TOKEN = "SECRET-TOKEN-" + "x" * 40


def http_error(code, errors):
    body = json.dumps({"success": False, "errors": errors}).encode("utf-8")
    return urllib.error.HTTPError(remote.API, code, "x", {}, io.BytesIO(body))


class _Resp:
    def __init__(self, doc, status=200):
        self.status = status
        self._raw = json.dumps(doc).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class CfDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.enterContext(patch.dict(os.environ, {"ROZTASH_CF_HOME": self.tmp,
                                                  "ROZTASH_CF_API_TOKEN": TOKEN}))

    def run_cf(self, side_effect, path="/zones", method="GET"):
        logs = []
        with patch.object(remote.urllib.request, "urlopen", side_effect=side_effect), \
                patch.object(remote.applog, "error", side_effect=lambda m, *a: logs.append(m % a)), \
                patch.object(remote.applog, "info", side_effect=lambda m, *a: logs.append(m % a)), \
                patch.object(remote.applog, "warn", side_effect=lambda m, *a: logs.append(m % a)):
            result = remote._cf(path, method)
        joined = "\n".join(logs)
        self.assertNotIn(TOKEN, joined, "توکن نباید در لاگ بیاید")
        return result, joined

    def test_invalid_token_is_reported_as_invalid(self):
        err = http_error(401, [{"code": 1000, "message": "Invalid API Token"}])
        (ok, _doc, msg), log = self.run_cf(err, "/user/tokens/verify")
        self.assertFalse(ok)
        self.assertIn("نامعتبر", msg)
        self.assertIn("HTTP 401", log)
        self.assertIn("Invalid API Token", log)

    def test_valid_token_without_permission_names_the_permission(self):
        err = http_error(403, [{"code": 10000, "message": "Authentication error"}])
        (ok, _doc, msg), log = self.run_cf(err, "/accounts/acc1/cfd_tunnel", "POST")
        self.assertFalse(ok)
        self.assertIn("معتبر است", msg)
        self.assertIn("Cloudflare Tunnel › Edit", msg)
        self.assertIn("HTTP 403", log)
        self.assertIn("کد خطا: 10000", log)

    def test_read_permission_is_named_for_get(self):
        err = http_error(403, [{"code": 10000, "message": "denied"}])
        (ok, _doc, msg), _log = self.run_cf(err, "/accounts/acc1/access/apps")
        self.assertFalse(ok)
        self.assertIn("Access: Apps and Policies › Read", msg)

    def test_missing_path_is_reported(self):
        err = http_error(404, [{"code": 7003, "message": "no route"}])
        (ok, _doc, msg), log = self.run_cf(err, "/accounts/acc1/cfd_tunnel/t1/token")
        self.assertFalse(ok)
        self.assertIn("پیدا نشد", msg)
        self.assertIn("HTTP 404", log)

    def test_rate_limit_and_server_errors_have_plain_reasons(self):
        (ok, _d, msg), _ = self.run_cf(http_error(429, []))
        self.assertFalse(ok)
        self.assertIn("محدود", msg)
        (ok, _d, msg), _ = self.run_cf(http_error(503, []))
        self.assertFalse(ok)
        self.assertIn("داخلی کلادفلر", msg)

    def test_timeout_and_network_failure_are_distinguished(self):
        (ok, _d, msg), log = self.run_cf(TimeoutError("timed out"))
        self.assertFalse(ok)
        self.assertIn("زمان انتظار", msg)
        self.assertIn("اتصال برقرار نشد", log)
        (ok, _d, msg), _ = self.run_cf(urllib.error.URLError("dns fail"))
        self.assertFalse(ok)
        self.assertIn("اینترنت یا دی‌ان‌اس", msg)

    def test_non_json_success_body_is_reported(self):
        class Raw(_Resp):
            def read(self):
                return b"<html>oops</html>"
        (ok, _d, msg), log = self.run_cf(lambda *a, **k: Raw({}))
        self.assertFalse(ok)
        self.assertIn("خوانده نشد", msg)

    def test_success_false_body_keeps_cloudflare_message(self):
        doc = {"success": False, "errors": [{"code": 1, "message": "zone busy"}]}
        (ok, _d, msg), log = self.run_cf(lambda *a, **k: _Resp(doc))
        self.assertFalse(ok)
        self.assertEqual(msg, "zone busy")
        self.assertIn("zone busy", log)

    def test_success_returns_result_and_logs_writes_only(self):
        doc = {"success": True, "result": [{"name": "a"}]}
        (ok, res, msg), log = self.run_cf(lambda *a, **k: _Resp(doc), "/zones")
        self.assertTrue(ok)
        self.assertEqual(res, [{"name": "a"}])
        self.assertEqual(log, "")  # خواندن موفق لاگ اضافه نمی‌سازد
        (ok, _res, _m), log = self.run_cf(lambda *a, **k: _Resp({"success": True, "result": {}}),
                                          "/accounts/a/cfd_tunnel", "POST")
        self.assertTrue(ok)
        self.assertIn("انجام شد", log)

    def test_missing_token_is_reported_without_a_request(self):
        with patch.dict(os.environ, {"ROZTASH_CF_API_TOKEN": ""}), \
                patch.object(remote, "_read", return_value=""), \
                patch.object(remote.urllib.request, "urlopen") as up:
            ok, _doc, msg = remote._cf("/zones")
        self.assertFalse(ok)
        self.assertFalse(up.called)
        self.assertIn("تنظیم نشده", msg)


class TunnelDetailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.enterContext(patch.dict(os.environ, {"ROZTASH_CF_HOME": self.tmp}))

    def test_tunnel_list_failure_returns_reason_not_silence(self):
        cfg = {"account_id": "acc1"}
        with patch.object(remote, "config", return_value=cfg), \
                patch.object(remote, "_cf", return_value=(False, {}, "توکن معتبر است ولی دسترسی «Account › Cloudflare Tunnel › Read» را ندارد")):
            tid, err = remote.tunnel_id_detail()
        self.assertEqual(tid, "")
        self.assertIn("فهرست تونل", err)
        self.assertIn("Cloudflare Tunnel › Read", err)

    def test_tunnel_token_failure_keeps_reason(self):
        with patch.object(remote, "config", return_value={"account_id": "acc1", "tunnel_id": "t1"}), \
                patch.object(remote, "_cf", return_value=(False, {}, "توکن نامعتبر، منقضی یا ناقص کپی شده است")):
            tok, err = remote.tunnel_token_detail()
        self.assertEqual(tok, "")
        self.assertIn("گرفتن توکن تونل ناموفق", err)
        self.assertIn("نامعتبر", err)


class TunnelTokenShapeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.enterContext(patch.dict(os.environ, {"ROZTASH_CF_HOME": self.tmp}))
        self.enterContext(patch.object(remote, "_secret", return_value=""))

    def test_token_returned_as_plain_string_is_accepted(self):
        # کلادفلر result را رشته می‌دهد؛ قبلاً این شکل «خالی» گزارش می‌شد
        with patch.object(remote, "config", return_value={"account_id": "acc1", "tunnel_id": "t1"}), \
                patch.object(remote, "_cf", return_value=(True, "eyJhIjoiYiJ9-token", "")):
            tok, err = remote.tunnel_token_detail()
        self.assertEqual(tok, "eyJhIjoiYiJ9-token")
        self.assertEqual(err, "")

    def test_token_in_object_shape_is_still_accepted(self):
        with patch.object(remote, "config", return_value={"account_id": "acc1", "tunnel_id": "t1"}), \
                patch.object(remote, "_cf", return_value=(True, {"token": "abc-token"}, "")):
            tok, _ = remote.tunnel_token_detail()
        self.assertEqual(tok, "abc-token")

    def test_empty_result_still_reports_a_reason(self):
        with patch.object(remote, "config", return_value={"account_id": "acc1", "tunnel_id": "t1"}), \
                patch.object(remote, "_cf", return_value=(True, "", "")):
            tok, err = remote.tunnel_token_detail()
        self.assertEqual(tok, "")
        self.assertIn("خالی", err)


if __name__ == "__main__":
    unittest.main(verbosity=1)
