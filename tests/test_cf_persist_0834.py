# -*- coding: utf-8 -*-
"""EXE همراه: توکن و تنظیمات کلادفلر در پوشهٔ داده می‌مانند، رمز ایمیل نه.

اجرا: python tests/test_cf_persist_0834.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_TMP = tempfile.mkdtemp(prefix="roztash-cf-test-")
os.environ["ROZTASH_CF_HOME"] = _TMP

import remote  # noqa: E402

PASSWORD = "synthetic-app-password-123"
EMBEDDED = {
    "remote.json": json.dumps({
        "smtp": {"host": "smtp.example.test", "port": 587,
                 "user": "owner@example.test", "password": PASSWORD},
        "emails": ["owner@example.test"],
    }),
}


def _fake_embedded(name: str) -> str:
    return EMBEDDED.get(name, "")


def _reset():
    remote._OVERLAY["config"] = None
    remote._OVERLAY["secrets"].clear()


def main() -> None:
    remote._embedded = _fake_embedded
    _reset()
    cfg_path = Path(remote._cfg_path())

    # 1) ذخیرهٔ تنظیمات کلادفلر: روی دیسک هست، ولی رمز ایمیل نیست
    cfg = remote.config()
    assert cfg["smtp"]["password"] == PASSWORD
    cfg.update({"zone": "rosetash-moe.ir", "zone_id": "zone-1", "account_id": "acc-1"})
    remote._save_config(cfg)
    on_disk = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert on_disk["zone_id"] == "zone-1" and "smtp" not in on_disk
    assert PASSWORD not in cfg_path.read_text(encoding="utf-8")

    # 2) توکن کلادفلر هم روی دیسک می‌ماند و رمز ایمیل نه
    remote._store_secret("cf-api-token", "rosetash-cf-api-token", "tok-" + "x" * 30)
    token_file = Path(_TMP) / "rosetash-cf-api-token"
    assert token_file.read_text(encoding="utf-8").startswith("tok-")
    assert not any(PASSWORD in p.read_text(encoding="utf-8", errors="ignore")
                   for p in Path(_TMP).iterdir() if p.is_file())

    # 3) شبیه‌سازی اجرای دوباره: حافظه پاک می‌شود، ولی تنظیمات و توکن از دیسک می‌آیند
    _reset()
    again = remote.config()
    assert again["zone_id"] == "zone-1" and again["smtp"]["password"] == PASSWORD
    assert remote._secret("cf-api-token", "rosetash-cf-api-token").startswith("tok-")

    # 4) دامنهٔ انتخاب‌شده با نام zone، نه اولین دامنه
    _reset()
    cfg2 = remote.config()
    cfg2.pop("zone_id", None)
    remote._save_config(cfg2)
    calls = {}

    def fake_cf(path, method="GET", body=None, token=None):
        calls["path"] = path
        return True, [{"name": "other.example", "id": "z-other", "account": {"id": "a"}},
                      {"name": "rosetash-moe.ir", "id": "z-moe", "account": {"id": "a"}}], ""

    remote._cf = fake_cf
    _reset()
    cfg3 = remote.config()
    cfg3["zone"] = "rosetash-moe.ir"
    cfg3.pop("zone_id", None)
    remote._save_config(cfg3)
    res = remote.ensure_config()
    assert res["zone"] == "rosetash-moe.ir" and res["zone_id"] == "z-moe", res

    print("OK - EXE-carried Cloudflare settings persist without the mail password")


if __name__ == "__main__":
    main()
