# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۲۵: عکس کارت داشبورد در هر بازسازی دوباره گرفته یا رمزگشایی نمی‌شود.

    python tests/test_photo_cache_0825.py
"""
import base64
import os
import sys
from unittest.mock import patch

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import live  # noqa: E402
from components import common  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfixture"


class _Resp:
    headers = {"Content-Type": "image/png"}

    def __init__(self, data):
        self._data = data

    def read(self, n=-1):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_photo_is_fetched_once_for_repeated_card_rebuilds():
    live._PHOTO_CACHE.clear()
    emp = {"photo": "/api/photo/aa-bb-cc-dd-ee-ff?v=100"}
    with patch.object(live.urllib.request, "urlopen", return_value=_Resp(PNG)) as fetch:
        first = live.photo_src(emp)
        for _ in range(5):
            assert live.photo_src(emp) == first
    assert fetch.call_count == 1, fetch.call_count
    assert first.startswith("data:image/png;base64,")


def test_changed_photo_version_fetches_again():
    live._PHOTO_CACHE.clear()
    with patch.object(live.urllib.request, "urlopen", return_value=_Resp(PNG)) as fetch:
        live.photo_src({"photo": "/api/photo/aa?v=1"})
        live.photo_src({"photo": "/api/photo/aa?v=2"})
    assert fetch.call_count == 2


def test_failed_fetch_is_not_retried_on_every_rebuild():
    live._PHOTO_CACHE.clear()
    with patch.object(live.urllib.request, "urlopen", side_effect=OSError("down")) as fetch:
        for _ in range(4):
            assert live.photo_src({"photo": "/api/photo/aa?v=1"}) is None
    assert fetch.call_count == 1


def test_avatar_bytes_are_decoded_once_per_url():
    common._AVATAR_BYTES.clear()
    url = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
    with patch.object(common, "_photo_bytes", wraps=common._photo_bytes) as dec:
        a = common._cached_photo_bytes(url)
        b = common._cached_photo_bytes(url)
    assert a == b == PNG and dec.call_count == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
