# -*- coding: utf-8 -*-
"""خروجی پشتیبانی: لاگ سرویس‌ها داخل zip، و توکن بله هرگز در خروجی نمی‌آید.

اجرا: python tests/test_log_export.py
"""
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import applog  # noqa: E402

FAKE_TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ_abc"


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        Path(d, "app-20260101-000000.log").write_text(
            "2026-01-01 00:00:00 | INFO | x | برنامه شروع شد\n", encoding="utf-8")
        Path(d, "service-bridge.log").write_text(
            "[bridge 10:00:00] gas detected gw=gw-gas: auto siren ON\n"
            f"[bridge 10:00:01] bale bot {FAKE_TOKEN} sent\n"
            "[bridge 10:00:02] ERROR relay publish failed gw=gw-gas\n", encoding="utf-8")
        dest = os.path.join(d, "out.zip")
        path, n, size = applog.export_zip(directory=d, dest=dest)
        assert path == dest and size > 0, (path, n, size)
        with zipfile.ZipFile(dest) as zf:
            names = set(zf.namelist())
            assert "service-bridge.log" in names, names
            assert "app-20260101-000000.log" in names, names
            bridge_text = zf.read("service-bridge.log").decode("utf-8")
            assert "auto siren ON" in bridge_text
            assert FAKE_TOKEN not in bridge_text, "token leaked into export"
            assert "[BOT-TOKEN]" in bridge_text
            summary = zf.read("errors-summary.txt").decode("utf-8")
            assert "service-bridge.log" in summary, summary
            assert "service-bridge.log:3: [bridge 10:00:02] ERROR" in summary, summary
            assert FAKE_TOKEN not in summary, "token leaked into summary"
            assert "خلاصهٔ خطاها" in summary
    print("OK - log export checks passed")


if __name__ == "__main__":
    main()
