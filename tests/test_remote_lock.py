# -*- coding: utf-8 -*-
"""قفل از راه دور: وضعیت ابری، نگه‌داشتن آخرین وضعیت و مهلت یک‌ماهه.

اجرا: python tests/test_remote_lock.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("ROZTASH_CONFIG_HOME", tempfile.mkdtemp(prefix="rt-lock-"))

import remote_lock as rl  # noqa: E402

DAY = 24 * 3600


def _fresh():
    try:
        os.remove(rl.STATE_FILE)
    except OSError:
        pass


def main() -> None:
    _fresh()
    t0 = 1_000_000.0
    # ۱) وضعیت false از ابر: برنامه کار می‌کند
    assert rl.refresh(t0, lambda: False)["locked"] is False
    # ۲) true از ابر: قفل
    s = rl.refresh(t0 + 60, lambda: True)
    assert s == {"locked": True, "reason": "cloud"}, s
    # ۳) آفلاین با آخرین وضعیت قفل: قفل می‌ماند
    assert rl.refresh(t0 + 2 * DAY, lambda: None)["locked"] is True
    # ۴) وصل شد و false شد: باز
    assert rl.refresh(t0 + 3 * DAY, lambda: False)["locked"] is False
    # ۵) آفلاین کمتر از ۳۰ روز: باز می‌ماند
    last = t0 + 3 * DAY
    assert rl.refresh(last + 29 * DAY, lambda: None)["locked"] is False
    # ۶) آفلاین ۳۰ روز کامل: مهلت تمام، قفل با دلیل grace
    s = rl.refresh(last + 30 * DAY, lambda: None)
    assert s == {"locked": True, "reason": "grace"}, s
    # ۷) وصل شد و false: باز می‌شود
    assert rl.refresh(last + 31 * DAY, lambda: False)["locked"] is False
    # ۸) فاصلهٔ بررسی: آنلاین ۱۰ دقیقه، آفلاین ۱ ساعت
    assert rl.interval({"offline": False}) == rl.ONLINE_EVERY
    assert rl.interval({"offline": True}) == rl.OFFLINE_EVERY
    # ۹) پاسخ نامعتبر از ابر یعنی آفلاین، نه قفل
    _fresh()
    assert rl.refresh(t0, lambda: None)["locked"] is False
    # ۱۰) fetch_lock_flag با آدرس خراب: None، بدون استثنا
    assert rl.fetch_lock_flag("http://127.0.0.1:9/nope", timeout=1) is None
    # ۱۱) درخواست با user agent خودمان می‌رود (Cloudflare پیش‌فرض پایتون را 403 می‌کند)
    from unittest import mock

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            return b'{"locked": true}'

    with mock.patch("remote_lock.urllib.request.urlopen", return_value=_Resp()) as up:
        assert rl.fetch_lock_flag() is True
    sent = up.call_args[0][0]
    assert sent.get_header("User-agent") == rl.USER_AGENT and "Python" not in sent.get_header("User-agent")

    # ۱۲) فایل وضعیت هیچ رمزی ندارد
    assert set(rl._load()) <= {"first_seen", "last_ok", "locked", "offline"}
    _fresh()
    print("OK - remote lock checks passed")


if __name__ == "__main__":
    main()
