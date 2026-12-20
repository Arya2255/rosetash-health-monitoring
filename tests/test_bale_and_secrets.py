# -*- coding: utf-8 -*-
"""توکن بله فقط در کلید امن/محیط می‌ماند؛ ارسال بله بدون شبکهٔ واقعی تست می‌شود.

اجرا: python tests/test_bale_and_secrets.py
"""
import io
import json
import os
import sys
import tempfile
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
HOME = tempfile.mkdtemp(prefix="rt-bale-")
os.environ["ROZTASH_CONFIG_HOME"] = HOME
os.environ.pop("BALE_BOT_TOKEN", None)

import admin_roles  # noqa: E402
import bale  # noqa: E402
import bale_alerts  # noqa: E402
import secret_store  # noqa: E402

TOKEN = "123456:SECRET-TEST-TOKEN-xyz"
WIFI_PW = "RozPass123"


def main() -> None:
    # ۱) بدون توکن: تنظیم نشده، بدون ارسال
    assert secret_store.bale_token_status() == "تنظیم نشده"

    # ۲) ذخیرهٔ امن: فایل رمزشده است و متن توکن را ندارد
    ok, _ = secret_store.save_bale_token(TOKEN)
    if sys.platform == "win32":
        assert ok
        raw = (Path(HOME) / "secrets" / "bale_bot_token.bin").read_bytes()
        assert TOKEN.encode() not in raw, "توکن به صورت متن در فایل است"
        assert secret_store.get_bale_token() == TOKEN
        assert secret_store.bale_token_status() == "تنظیم شده"
    assert secret_store.save_bale_token("bad token with space")[0] is False

    # ۳) متغیر محیطی هم کار می‌کند
    os.environ["BALE_BOT_TOKEN"] = "env-token-000"
    assert secret_store.get_bale_token() == "env-token-000"
    del os.environ["BALE_BOT_TOKEN"]

    # ۴) خطای شبکه: توکن در پیام خطا نیست
    secret_store.save_bale_token(TOKEN)
    with mock.patch("bale.urllib.request.urlopen",
                    side_effect=urllib.error.URLError(f"bot{TOKEN} refused")):
        ok, msg = bale.send_message(12345, "تست")
    assert ok is False and TOKEN not in msg, msg

    # ۵) پاسخ موفق بله
    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    with mock.patch("bale.urllib.request.urlopen",
                    return_value=_Resp(b'{"ok": true, "result": {}}')) as up:
        ok, _ = bale.send_message(12345, "تست")
    assert ok is True
    assert TOKEN in up.call_args[0][0].full_url  # توکن فقط در آدرس درخواست است، نه در لاگ

    # ۶) شناسهٔ نامعتبر: بدون ارسال
    assert bale.send_message(0, "x")[0] is False

    # ۷) ثبت لاگ: بدون توکن
    bale.send_and_log(12345, "تست", kind="gas")
    log_text = Path(bale.LOG_FILE).read_text(encoding="utf-8")
    assert TOKEN not in log_text and "gas" in log_text

    # ۸) شماره و آیدی ادمین فرعی
    assert admin_roles.set_admin_bale("sub@example.com", "+989121234567", "987654")[0] is True
    assert admin_roles.set_admin_bale("sub@example.com", "abc", "987654")[0] is False
    assert admin_roles.set_admin_bale("sub@example.com", "09121234567", "x1")[0] is False
    assert admin_roles.bale_targets() == []  # ادمین هنوز نقش ندارد؛ پیام نمی‌رود
    admin_roles.set_role("sub@example.com", "viewer")
    assert admin_roles.bale_targets() == [{"email": "sub@example.com", "id": 987654}]

    # ۹) هشدار: بار اول فقط علامت‌گذاری، بعد یک‌بار برای هر هشدار
    episodes = {"k": {"id": "ep1", "issue": "temp_high", "dept": "تولید",
                      "line": "خط ۲", "opened_at": 1_700_000_000, "source_mac": "aa:bb:cc:dd:ee:ff"}}
    sent = []
    with mock.patch("bale.send_message", side_effect=lambda cid, t: (sent.append((cid, t)) or (True, "ok"))):
        assert bale_alerts.notify_new_episodes(episodes, {}) == 0  # بار اول
        assert sent == []
        episodes["k2"] = {**episodes["k"], "id": "ep2", "issue": "gas_detected"}
        assert bale_alerts.notify_new_episodes(episodes, {"aa:bb:cc:dd:ee:ff": "علی"}) == 1
        assert bale_alerts.notify_new_episodes(episodes, {}) == 0  # تکراری نیست
    assert sent and sent[-1][0] == 987654 and "gas_detected" in sent[-1][1]
    assert "علی" in sent[-1][1]
    # ۱۰) رمز حالت آپدیت وای‌فای: ذخیره/خواندن، بدون لو رفتن در لاگ
    assert secret_store.get_wifi_ap_password() == ""
    assert secret_store.save_wifi_ap_password("short")[0] is False
    assert secret_store.save_wifi_ap_password("has space1")[0] is False
    ok, _ = secret_store.save_wifi_ap_password(WIFI_PW)
    if sys.platform == "win32":
        assert ok
        raw = (Path(HOME) / "secrets" / "wifi_update_password.bin").read_bytes()
        assert WIFI_PW.encode() not in raw, "رمز به صورت متن در فایل است"
        assert secret_store.get_wifi_ap_password() == WIFI_PW
    elif ok:
        assert secret_store.get_wifi_ap_password() == WIFI_PW
    assert secret_store.wifi_ap_password_status() == "تنظیم شده"
    os.environ[secret_store.WIFI_AP_ENV] = "EnvPass999"
    assert secret_store.get_wifi_ap_password() == "EnvPass999"
    del os.environ[secret_store.WIFI_AP_ENV]
    secret_store.clear_wifi_ap_password()
    assert secret_store.wifi_ap_password_status() == "تنظیم نشده"

    print("OK - bale and secret store checks passed")


if __name__ == "__main__":
    main()
