# -*- coding: utf-8 -*-
"""رگرسیون‌های ۰.۸.۸: پورت، گیت‌وی‌های پیشنهادی، پین نقشه، تنظیمات.

اجرا: python tests/test_field_fixes_088.py
"""
import os
import sys
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

import esp32_usb as eu  # noqa: E402
import provisioner as pv  # noqa: E402
import views.map as m  # noqa: E402


def _texts(node, out):
    for attr in ("value", "content", "controls"):
        v = getattr(node, attr, None)
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, (list, tuple)):
            for y in v:
                _texts(y, out)
        elif v is not None and not isinstance(v, (int, float, bool)):
            _texts(v, out)
    return out


def test_proposed_gateway_hidden_from_live_rows():
    d = {"ok": True, "bands": [], "gateways": [
        {"gw": "gw-real", "online": True, "fw": "0.5.7"},
        {"gw": "gw-proposed-x", "online": True, "fw": "0.5.7"},
    ]}
    rows = m._live_rows(d, {}, [{"gw": "gw-real", "registered": True, "label": "سالن"}])
    text = " ".join(_texts(ft_column(rows), []))
    assert "gw-proposed-x" not in text, text
    assert "gw-real" in text, text
    assert "کشف‌شده" not in text


def ft_column(rows):
    import flet as ft
    return ft.Column(rows)


def test_pin_stays_on_saved_point_near_edge():
    item = {"gw": "gw-1", "label": "سالن", "x": 0.01, "y": 0.5, "registered": True}
    holder = m._gw_marker(1, item, 900, 500)
    cx = 0.01 * 900
    assert abs(holder.left - (cx - 60)) < 0.001, holder.left  # بدون قیدِ لبه


def test_access_hint_is_platform_specific():
    real = os.name
    try:
        os.name = "nt"
        win = pv._serial_error_hint("could not open port: Access is denied")
        assert "CP210x" in win and "برنامهٔ دیگری" in win and "dialout" not in win, win
        os.name = "posix"
        lin = pv._serial_error_hint("Permission denied: /dev/ttyUSB0")
        assert "dialout" in lin and "CP210x" not in lin, lin
    finally:
        os.name = real


class _FakeSerial:
    opened = 0
    gate = None
    last = None

    def __init__(self):
        self.closed = False
        self.opened_flag = False

    def open(self):
        _FakeSerial.opened += 1
        _FakeSerial.last = self
        if _FakeSerial.gate is not None:
            _FakeSerial.gate.wait(2.0)  # باز شدن پورت طول می‌کشد
        self.opened_flag = True

    def read(self, n):
        time.sleep(0.02)
        return b""

    def close(self):
        self.closed = True


class _FakeMod:
    Serial = _FakeSerial


def test_monitor_does_not_open_port_while_exclusive_holds_it():
    _FakeSerial.opened = 0
    eu._holds = 1
    try:
        eu._read_session(_FakeMod, "COM9", "CP210x")
    finally:
        eu._holds = 0
    assert _FakeSerial.opened == 0


def test_exclusive_waits_for_port_that_is_still_opening():
    _FakeSerial.opened = 0
    _FakeSerial.gate = threading.Event()
    reader = threading.Thread(target=eu._read_session,
                              args=(_FakeMod, "COM9", "CP210x"), daemon=True)
    reader.start()
    time.sleep(0.1)
    assert eu._port_open is True, "پورت هنوز باز نشده، اما باید ثبت شده باشد"
    seen = {}

    def worker():
        with eu.exclusive("تست"):
            seen["closed_at_entry"] = _FakeSerial.last.closed

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(0.1)
    _FakeSerial.gate.set()  # حالا پورت باز می‌شود، خواندن شروع و بعد بسته
    t.join(10)
    reader.join(10)
    _FakeSerial.gate = None
    assert seen.get("closed_at_entry") is True, seen
    assert eu._port_open is False


def test_settings_cards_are_placed_by_name():
    src = open(os.path.join(_HERE, "..", "src", "views", "settings.py"),
               encoding="utf-8").read()
    assert "sections.pop" not in src
    assert "about_card" in src.split("right_col = [")[1].split("]")[0]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK  —", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
