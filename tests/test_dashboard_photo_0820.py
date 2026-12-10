# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۲۰: عکس کارت داشبورد با بایت خام نمایش داده می‌شود.

    python tests/test_dashboard_photo_0820.py
"""
import base64
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))

import flet as ft  # noqa: E402
from components import common  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfixture"


def test_photo_data_uri_becomes_raw_bytes():
    url = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
    assert common._photo_bytes(url) == PNG


def test_bad_or_foreign_photo_falls_back_to_none():
    assert common._photo_bytes("data:image/png;base64,!!!notbase64") is None
    assert common._photo_bytes("https://example.invalid/x.png") is None
    assert common._photo_bytes(None) is None


def test_person_avatar_uses_photo_bytes_when_available():
    original = common.photo_src
    common.photo_src = lambda emp: "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
    try:
        avatar = common.person_avatar({"name": "علی", "photo": "/api/photo/x"}, r=19)
    finally:
        common.photo_src = original
    assert isinstance(avatar, ft.CircleAvatar)
    assert avatar.foreground_image_src == PNG


def test_person_avatar_falls_back_to_initial_without_photo():
    original = common.photo_src
    common.photo_src = lambda emp: None
    try:
        avatar = common.person_avatar({"name": "علی"}, r=19)
    finally:
        common.photo_src = original
    assert not isinstance(avatar, ft.CircleAvatar) or avatar.foreground_image_src is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
