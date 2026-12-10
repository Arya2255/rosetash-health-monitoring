# -*- coding: utf-8 -*-
"""دکمهٔ آژیر دستی باید همان درخواست امضاشده‌ای را بفرستد که پل می‌پذیرد.

پل دو چیز را می‌سنجد: امضای HMAC و اینکه actor داخل بدنه با actor امضاشده یکی باشد.
این تست همان بررسی پل را روی بدنهٔ واقعی‌ای که برنامه می‌فرستد اجرا می‌کند.

    python3 tests/test_manual_alarm_auth.py
"""
import json
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_BRIDGE_AUTH_FILE"] = os.path.join(tempfile.mkdtemp(prefix="auth-"), "k.key")
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="applog-")

import live  # noqa: E402
from bridge_auth import verify_request  # noqa: E402

ADMIN = "Admin@Example.test"


def _capture_request(gw, state, actor):
    seen = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(req, timeout=0):
        seen["body"] = req.data
        seen["headers"] = dict(req.header_items())
        return _Resp()

    old_mode, old_open = live.MODE, live.urllib.request.urlopen
    try:
        live.MODE = "1"
        live.urllib.request.urlopen = fake_urlopen
        ok, msg = live.set_gateway_alarm(gw, state, actor=actor)
    finally:
        live.MODE, live.urllib.request.urlopen = old_mode, old_open
    return ok, msg, seen


def _bridge_accepts(seen):
    """همان منطق پل: امضا معتبر و actor داخل بدنه = actor امضاشده."""
    doc = json.loads(seen["body"].decode("utf-8"))
    actor = verify_request("POST", "/api/gateways/alarm", seen["body"], seen["headers"])
    return bool(actor) and doc.get("actor") == actor


def test_manual_alarm_body_passes_bridge_check():
    ok, msg, seen = _capture_request("gw-21", "on", ADMIN)
    assert ok and msg == "", (ok, msg)
    assert _bridge_accepts(seen), seen["body"]


def test_manual_alarm_off_also_passes():
    ok, msg, seen = _capture_request("gw-21", "off", ADMIN)
    assert ok and _bridge_accepts(seen), (ok, msg)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
