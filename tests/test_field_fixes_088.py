# -*- coding: utf-8 -*-
"""رگرسیون‌های ۰.۸.۸ و ۰.۸.۹: پورت (بین چند نسخه از برنامه)، گیت‌وی‌های پیشنهادی،
پین نقشه، تنظیمات، و خواندن MQTT با نام فارسی.

اجرا: python tests/test_field_fixes_088.py
"""
import os
import subprocess
import sys
import tempfile
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_HERE, "..", "src")
sys.path.insert(0, _SRC)
TMP = tempfile.mkdtemp(prefix="roztash-088-")
os.environ["ROZTASH_LOG_DIR"] = TMP  # قفل‌های فایل همین‌جا ساخته می‌شوند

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
    import flet as ft
    d = {"ok": True, "bands": [], "gateways": [
        {"gw": "gw-real", "online": True, "fw": "0.5.7"},
        {"gw": "gw-proposed-x", "online": True, "fw": "0.5.7"},
    ]}
    rows = m._live_rows(d, {}, [{"gw": "gw-real", "registered": True, "label": "سالن"}])
    text = " ".join(_texts(ft.Column(rows), []))
    assert "gw-proposed-x" not in text, text
    assert "gw-real" in text, text


def test_pin_stays_on_saved_point_near_edge():
    item = {"gw": "gw-1", "label": "سالن", "x": 0.01, "y": 0.5, "registered": True}
    holder = m._gw_marker(1, item, 900, 500)
    assert abs(holder.left - (0.01 * 900 - 60)) < 0.001, holder.left


def test_access_hint_is_platform_specific():
    real = os.name
    try:
        os.name = "nt"
        win = pv._serial_error_hint("could not open port: Access is denied")
        assert "برنامهٔ دیگری" in win and "CH340" in win, win
        assert "dialout" not in win, win
        os.name = "posix"
        lin = pv._serial_error_hint("Permission denied: /dev/ttyUSB0")
        assert "dialout" in lin and "CH340" not in lin, lin
    finally:
        os.name = real


class _FakeSerial:
    opened = 0
    last = None

    def __init__(self):
        self.closed = False

    def open(self):
        _FakeSerial.opened += 1
        _FakeSerial.last = self

    def read(self, n):
        time.sleep(0.02)
        return b""

    def close(self):
        self.closed = True


class _FakeMod:
    Serial = _FakeSerial


_CHILD = """
import sys, time
sys.path.insert(0, {src!r})
import esp32_usb as e
fd = e._acquire({name!r}, 0)
print("held", flush=True)
time.sleep(8)
"""


def _other_process_holds(name):
    """یک فرایند جدا قفل را می‌گیرد — مثل نسخهٔ دیگر برنامه."""
    code = _CHILD.format(src=_SRC, name=name)
    env = dict(os.environ)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                         text=True, encoding="utf-8", env=env)
    assert p.stdout.readline().strip() == "held"
    return p


def test_monitor_does_not_open_while_other_process_runs_exclusive():
    _FakeSerial.opened = 0
    child = _other_process_holds(eu.EXCL_LOCK_NAME)
    try:
        assert eu._excl_requested() is True
        eu._read_session(_FakeMod, "COM9", "CH340")
        assert _FakeSerial.opened == 0, "مانیتور نباید وقتی کار خارجی دیگری هست پورت را باز کند"
    finally:
        child.kill()
        child.wait(10)


def test_monitor_reports_port_held_by_other_process():
    _FakeSerial.opened = 0
    child = _other_process_holds(eu.PORT_LOCK_NAME)
    try:
        eu._read_session(_FakeMod, "COM9", "CH340")
        st = eu.status()
        assert _FakeSerial.opened == 0
        assert st["state"] == "busy" and st["error"] == eu.OTHER_PROCESS_MSG, st
    finally:
        child.kill()
        child.wait(10)


def test_exclusive_closes_running_monitor_and_releases():
    _FakeSerial.opened = 0
    eu._stop.clear()
    t = threading.Thread(target=eu._read_session, args=(_FakeMod, "COM9", "CH340"), daemon=True)
    t.start()
    deadline = time.monotonic() + 3
    while not eu._port_open and time.monotonic() < deadline:
        time.sleep(0.05)
    assert eu._port_open, "مانیتور باید پورت را باز کرده باشد"
    with eu.exclusive("تست"):
        assert _FakeSerial.last is not None and _FakeSerial.last.closed, "پورت باید بسته شده باشد"
    t.join(5)
    assert not t.is_alive()
    # بعد از پایان کار، قفل آزاد است و مانیتور دوباره می‌تواند باز شود
    assert eu._excl_requested() is False
    eu._stop.set()


def test_settings_cards_are_placed_by_name():
    src = open(os.path.join(_SRC, "views", "settings.py"), encoding="utf-8").read()
    assert "sections.pop" not in src
    assert "about_card" in src.split("right_col = [")[1].split("]")[0]


def test_mqtt_subscriber_reads_persian_utf8():
    src = open(os.path.join(_HERE, "..", "backend", "bridge.py"), encoding="utf-8").read()
    i = src.index("p = subprocess.Popen(cmd, stdout=subprocess.PIPE")
    window = src[i:i + 400]
    assert 'encoding="utf-8"' in window and 'errors="replace"' in window, window


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK  —", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
