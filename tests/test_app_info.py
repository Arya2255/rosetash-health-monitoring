# -*- coding: utf-8 -*-
"""نسخهٔ برنامه و لیست تغییرات باید همیشه با هم بخوانند.

اجرا: python tests/test_app_info.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import app_info  # noqa: E402
import applog  # noqa: E402


def main() -> None:
    entries = app_info.CHANGELOG
    assert entries, "لیست تغییرات خالی است"
    versions = [e["version"] for e in entries]
    assert len(set(versions)) == len(versions), versions
    assert versions[0] == app_info.APP_VERSION, (versions[0], app_info.APP_VERSION)
    for e in entries:
        assert re.fullmatch(r"\d+\.\d+\.\d+", e["version"]), e["version"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"]), e["date"]
        assert e["changes"] and all(isinstance(c, str) and c.strip() for c in e["changes"])
    assert applog.VERSION_FALLBACK == app_info.APP_VERSION
    assert app_info.latest_changes(1)[0]["version"] == app_info.APP_VERSION
    print("OK - app version and changelog checks passed")


if __name__ == "__main__":
    main()
