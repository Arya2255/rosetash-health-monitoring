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
    # ۲) یک‌بار در ماه: قبل از ۳۰ روز ابر پرسیده نمی‌شود
    def no_fetch():
        raise AssertionError("نباید پرسیده شود")
    assert rl.refresh(t0 + 5 * DAY, no_fetch)["locked"] is False
    # ۳) بعد از ۳۰ روز پرسیده می‌شود؛ true از ابر: قفل
    month = 30 * DAY
    s = rl.refresh(t0 + month, lambda: True)
    assert s == {"locked": True, "reason": "cloud"}, s
    # ۴) آفلاین با آخرین وضعیت قفل: قفل می‌ماند
    assert rl.refresh(t0 + month + 3600, lambda: None, force=True)["locked"] is True
    # ۵) وصل شد و false شد: باز
    t_back = t0 + month + 2 * 3600
    assert rl.refresh(t_back, lambda: False, force=True)["locked"] is False
    # ۶) آفلاین کمتر از ۳۰ روز: باز می‌ماند
    last = t_back
    assert rl.refresh(last + 29 * DAY, lambda: None, force=True)["locked"] is False
    # ۷) آفلاین ۳۰ روز کامل بدون وضعیت موفق: قفل با دلیل grace
    s = rl.refresh(last + 30 * DAY, lambda: None, force=True)
    assert s == {"locked": True, "reason": "grace"}, s
    # ۸) وصل شد و false: باز می‌شود
    assert rl.refresh(last + 31 * DAY, lambda: False, force=True)["locked"] is False
    # ۹) فاصلهٔ بررسی: آنلاین یک ماه، آفلاین ۱ ساعت (تا وصل شدن)
    assert rl.interval({"offline": False}) == rl.ONLINE_EVERY == 30 * DAY
    assert rl.interval({"offline": True}) == rl.OFFLINE_EVERY == 3600
    # ۹ب) آفلاین: یک ساعت بعد دوباره امتحان می‌شود
    _fresh()
    rl.refresh(t0, lambda: False)
    assert rl.refresh(t0 + 30 * DAY, lambda: None)["locked"] is True  # ۳۰ روز بدون وضعیت موفق
    calls = []
    rl.refresh(t0 + 30 * DAY + 3599, lambda: calls.append(1) or None)
    assert not calls
    rl.refresh(t0 + 30 * DAY + 3600, lambda: calls.append(1) or False)
    assert calls == [1]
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
    assert set(rl._load()) <= {"first_seen", "last_ok", "locked", "offline", "checked_at"}
    _fresh()
    print("OK - remote lock checks passed")


if __name__ == "__main__":
    main()
