# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۲۹: عکس کارت با ft.Image و بایت خام؛ علت دقیق شکست اندازه‌گیری دستی.

    python tests/test_manual_reason_photo_0829.py
"""
import base64
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
ROOT = os.path.join(_HERE, "..")

import flet as ft  # noqa: E402
from components import common  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfixture"


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


def test_person_avatar_renders_photo_as_image_with_initial_fallback():
    original = common.photo_src
    common.photo_src = lambda emp: "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
    try:
        avatar = common.person_avatar({"name": "علی", "photo": "/api/photo/x"}, r=19)
    finally:
        common.photo_src = original
    assert isinstance(avatar, ft.Container), type(avatar)
    image = avatar.content
    assert isinstance(image, ft.Image) and image.src == PNG
    assert image.error_content is not None  # اگر عکس بارگذاری نشد، حرف اول می‌ماند


def test_person_avatar_without_photo_is_initial():
    original = common.photo_src
    common.photo_src = lambda emp: None
    try:
        avatar = common.person_avatar({"name": "علی"}, r=19)
    finally:
        common.photo_src = original
    assert isinstance(avatar, ft.CircleAvatar)


def test_manual_failure_reasons_have_persian_text_for_every_stage():
    src = _read("src", "views", "employee_detail.py")
    for key in ("manual_connect_failed", "manual_subscribe_failed",
                "manual_write_failed", "manual_timeout", "health_job_failed"):
        assert f'"{key}"' in src, key


def test_firmware_reports_the_stage_that_failed():
    ino = _read("firmware", "gateway", "gateway.ino")
    assert "manualFailDetail(ble_manual)" in ino
    for reason in ("manual_connect_failed", "manual_subscribe_failed",
                   "manual_write_failed", "manual_timeout"):
        assert reason in ino, reason
    assert 'kFwVersion = "0.5.9-measure-attempts"' in ino


def test_bridge_logs_manual_result_events():
    bridge_src = _read("backend", "bridge.py")
    assert 'doc.get("reason") == "manual_measure"' in bridge_src
    assert 'f"manual {doc.get(' in bridge_src


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
