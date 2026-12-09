# -*- coding: utf-8 -*-
"""ورود ادمین فرعی با یوزرنیم و پسورد (بدون OTP).

اجرا: python tests/test_subadmin_login.py
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import admin_roles  # noqa: E402

OWNER = "owner@example.test"


def _fresh_file():
    d = tempfile.mkdtemp(prefix="roles-test-")
    return os.path.join(d, "admin_roles.json")


def main() -> None:
    with patch.object(admin_roles, "ROLES_FILE", _fresh_file()), \
         patch.object(admin_roles, "DEFAULT_OWNER", OWNER), \
         patch.object(admin_roles.applog, "info"):
        # ── تعریف ادمین فرعی با یوزرنیم و پسورد ──
        assert admin_roles.set_role("ali@example.test", "viewer")[0]
        ok, msg = admin_roles.set_admin_login("ali@example.test", "Ali.HSE", "pass-1234")
        assert ok, msg
        assert admin_roles.verify_admin_login("ali.hse", "pass-1234") == "ali@example.test"
        assert admin_roles.verify_admin_login("  ALI.hse ", "pass-1234") == "ali@example.test"

        # ── پسورد یا یوزرنیم اشتباه ──
        assert admin_roles.verify_admin_login("ali.hse", "pass-0000") == ""
        assert admin_roles.verify_admin_login("nobody", "pass-1234") == ""
        assert admin_roles.verify_admin_login("", "pass-1234") == ""
        assert admin_roles.verify_admin_login("ali.hse", "") == ""

        # ── پسورد در فایل به‌صورت متن ساده نیست ──
        raw = open(admin_roles.ROLES_FILE, encoding="utf-8").read()
        assert "pass-1234" not in raw

        # ── اعتبارسنجی ──
        assert admin_roles.set_admin_login("bob@example.test", "ab", "pass-1234")[0] is False
        assert admin_roles.set_admin_login("bob@example.test", "bob", "short")[0] is False
        assert admin_roles.set_admin_login("bob@example.test", "bad user!", "pass-1234")[0] is False
        assert admin_roles.set_admin_login(OWNER, "owner", "pass-1234")[0] is False

        # ── یوزرنیم یکتاست ──
        admin_roles.set_role("sara@example.test", "viewer")
        assert admin_roles.set_admin_login("sara@example.test", "ali.hse", "pass-5678") == \
            (False, "این یوزرنیم قبلاً استفاده شده است")

        # ── تغییر پسورد با همان یوزرنیم ──
        assert admin_roles.set_admin_login("ali@example.test", "ali.hse", "new-pass-99")[0]
        assert admin_roles.verify_admin_login("ali.hse", "pass-1234") == ""
        assert admin_roles.verify_admin_login("ali.hse", "new-pass-99") == "ali@example.test"

        # ── حذف ادمین، یوزرنیم هم حذف می‌شود ──
        assert admin_roles.remove_admin("ali@example.test")[0]
        assert admin_roles.verify_admin_login("ali.hse", "new-pass-99") == ""

        # ── ادمین اصلی با یوزرنیم وارد نمی‌شود ──
        assert admin_roles.verify_admin_login("owner", "pass-1234") == ""

    print("OK - sub-admin username/password login checks passed")


if __name__ == "__main__":
    main()
