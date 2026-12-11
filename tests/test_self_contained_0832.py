# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۳۲: EXE خودکفا — تنظیمات و رازها از خود EXE، فقط پایگاه داده روی دیسک.

    python tests/test_self_contained_0832.py
"""
import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "backend"))

import private_profile as pp  # noqa: E402
import remote  # noqa: E402
import bridge  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _frozen_exe(tmp, files):
    exe = Path(tmp) / "RosetashHealthMonitoring.exe"
    exe.write_bytes(b"MZ synthetic")
    pp.append_profile(exe, _zip(files))
    return exe


def _reset():
    pp._CARRIED.clear()
    remote._OVERLAY["config"] = None
    remote._OVERLAY["secrets"].clear()


def test_profile_installs_only_the_database():
    with tempfile.TemporaryDirectory() as tmp:
        exe = _frozen_exe(tmp, {"remote.json": "{}", "cf-api-token": "x" * 40,
                                "admin_roles.json": "{}", "emergency-key": "k",
                                "state/live.db": "db"})
        state = Path(tmp) / "state"
        installed = pp.install_profile(exe, state, names={"state/live.db"})
        assert installed == ["state/live.db"], installed
        assert (state / "state/live.db").is_file()
        assert not (state / "cloudflared").exists()
        assert not (state / "admin_roles.json").exists()


def test_embedded_settings_are_read_in_memory_only():
    with tempfile.TemporaryDirectory() as tmp:
        exe = _frozen_exe(tmp, {"remote.json": json.dumps({"smtp": {"user": "a@b.c", "password": "p"}}),
                                "emergency-key": "KEY-1"})
        _reset()
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", str(exe)):
            assert remote.config()["smtp"]["user"] == "a@b.c"
            assert pp.embedded_text("emergency-key") == "KEY-1"
            assert remote._carried()
        _reset()


def test_carried_mode_keeps_tokens_on_disk_but_never_the_mail_password():
    with tempfile.TemporaryDirectory() as tmp:
        exe = _frozen_exe(tmp, {"remote.json": "{}", "cf-api-token": "carried-token-value-123456"})
        _reset()
        home = Path(tmp) / "cf"
        with mock.patch.dict(os.environ, {"ROZTASH_CF_HOME": str(home)}), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", str(exe)):
            assert remote._token() == "carried-token-value-123456"
            remote._store_secret("tunnel-token", "rosetash-tunnel-token", "tun-123")
            assert remote._secret("tunnel-token", "rosetash-tunnel-token") == "tun-123"
            remote._save_config({"zone": "example.com", "tunnel_id": "t1"})
            assert remote.config()["tunnel_id"] == "t1"
        # 0.8.34: Cloudflare tokens and settings are saved in the data folder again;
        # the mail password must never be written there.
        assert (home / "rosetash-tunnel-token").read_text(encoding="utf-8") == "tun-123"
        assert "smtp" not in (home / "rosetash-remote.json").read_text(encoding="utf-8")
        _reset()


def test_photos_are_stored_in_the_database_not_in_files():
    with tempfile.TemporaryDirectory() as tmp:
        saved = (bridge.DB_PATH, bridge._db)
        bridge.DB_PATH = os.path.join(tmp, "live.db")
        bridge._db = None
        try:
            conn = bridge.db()
            conn.execute("INSERT INTO employees(mac,name,created_at,updated_at) VALUES(?,?,?,?)",
                         ("aa:bb:cc:dd:ee:01", "T", 1.0, 1.0))
            conn.commit()
            data_uri = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
            ok, fname = bridge._store_photo("aa:bb:cc:dd:ee:01", data_uri)
            assert ok, fname
            got = bridge.get_photo("aa:bb:cc:dd:ee:01")
            assert got == (PNG, "image/png"), got
            assert not os.path.isdir(os.path.join(tmp, "photos"))
            # A newer format replaces the old row instead of leaving two photos behind.
            jpg = b"\xff\xd8\xff" + b"0" * 32
            ok, _ = bridge._store_photo("aa:bb:cc:dd:ee:01",
                                        "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii"))
            assert ok
            assert bridge.get_photo("aa:bb:cc:dd:ee:01") == (jpg, "image/jpeg")
            check = sqlite3.connect(bridge.DB_PATH)
            try:
                assert check.execute("SELECT COUNT(*) FROM employee_photos").fetchone()[0] == 1
            finally:
                check.close()
            bridge._delete_photos("aa:bb:cc:dd:ee:01")
            assert bridge.get_photo("aa:bb:cc:dd:ee:01") is None
        finally:
            if bridge._db is not None:
                bridge._db.close()
            bridge.DB_PATH, bridge._db = saved


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
