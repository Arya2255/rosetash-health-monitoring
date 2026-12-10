# -*- coding: utf-8 -*-
"""تست مانیتور USB ESP32 و رویدادهای ساخت‌یافتهٔ لاگ — بدون برد و بدون پورت.

بررسی می‌کند که:
  - خط‌های فرمور (همان متن‌های gateway.ino و mqtt_link.cpp) درست تجزیه می‌شوند؛
  - خط ناقص تا رسیدن بقیه نگه داشته می‌شود و خط خیلی بلند دور ریخته می‌شود؛
  - پورت ESP32 بر اساس VID انتخاب می‌شود و پورت‌های دیگر نه؛
  - وضعیت برد با خط‌های فرمور به‌روز می‌شود و تغییرهای مهم در لاگ اصلی می‌آیند؛
  - exclusive() پورت را آزاد می‌گذارد و بدون مانیتور در حال اجرا هم برنمی‌گردد؛
  - applog.event کلیدهای حساس (رمز، مقدار سلامت) و مک کامل را نمی‌نویسد؛
  - خروجی zip فایل esp32-usb.log و esp32-usb-status.json دارد.

اجرا از ریشهٔ مخزن:
    python tests/test_esp32_usb.py
"""
import json
import os
import sys
import tempfile
import zipfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

TMP = tempfile.mkdtemp(prefix="roztash-usb-test-")
os.environ["ROZTASH_LOG_DIR"] = TMP

import applog  # noqa: E402
import esp32_usb  # noqa: E402


def check_lines():
    lines, rest = esp32_usb.feed_lines(b"[gw] ready\r\n[eth] DHC", b"")
    assert lines == ["[gw] ready"], lines
    assert rest == b"[eth] DHC", rest
    lines, rest = esp32_usb.feed_lines(b"P IP: 10.0.0.5\n", rest)
    assert lines == ["[eth] DHCP IP: 10.0.0.5"], lines
    assert rest == b""
    long_line = b"x" * (esp32_usb.MAX_LINE + 10)
    lines, rest = esp32_usb.feed_lines(long_line, b"")
    assert lines == [] and rest == b"", (len(lines), len(rest))


def check_parse():
    cases = {
        "[gw] boot — fw 0.5.7-manual-parallel": ("boot", {"fw": "0.5.7-manual-parallel"}),
        "[gw] ready": ("ready", {}),
        "[gw] valid configuration required; use the app to provision this gateway": ("no_config", {}),
        "[gw] broker: 192.168.50.10:1883 (discovered)": (
            "broker", {"host": "192.168.50.10", "port": "1883", "how": "discovered"}),
        "[eth] cable link up; DHCP address pending": ("eth_up", {}),
        "[eth] cable disconnected": ("eth_down", {}),
        "[eth] DHCP IP: 192.168.50.77  mask: 255.255.255.0": ("ip", {"ip": "192.168.50.77"}),
        "[eth] DHCP address lost": ("ip_lost", {}),
        "[dht] temp=24.0 hum=41.0": ("dht", {"temp": 24.0, "hum": 41.0}),
        "[dht] read failed": ("dht_fail", {}),
        "[manual] job started: 88:57:21:B8:AC:29 request=r1 vitals=1": (
            "manual", {"text": "job started: 88:57:21:B8:AC:29 request=r1 vitals=1"}),
        "hello from elsewhere": ("", {}),
    }
    for line, want in cases.items():
        got = esp32_usb.parse_line(line)
        assert got == want, (line, got, want)


def check_pick_port():
    ports = [
        {"device": "COM3", "vid": 0x0403, "description": "FTDI"},
        {"device": "COM7", "vid": 0x303A, "description": "USB JTAG/serial"},
    ]
    assert esp32_usb.pick_port(ports)["device"] == "COM7"
    assert esp32_usb.pick_port([{"device": "COM1", "vid": 0x1234}]) is None


def check_status_flow():
    applog.setup(directory=TMP, force=True)
    esp32_usb._set(state="reading", port="COM7", vendor="Espressif")
    for line in ["[gw] boot — fw 0.5.7-manual-parallel", "[gw] ready",
                 "[eth] cable link up; DHCP address pending",
                 "[eth] DHCP IP: 192.168.50.77  mask: 255.255.255.0",
                 "[gw] broker: 192.168.50.10:1883 (discovered)",
                 "[dht] temp=24.5 hum=40.0"]:
        esp32_usb.apply_line(line)
    st = esp32_usb.status()
    assert st["fw_version"] == "0.5.7-manual-parallel", st
    assert st["ready"] is True and st["eth_link"] == "up", st
    assert st["ip"] == "192.168.50.77" and st["broker"] == "192.168.50.10:1883", st
    assert st["temp"] == 24.5 and st["hum"] == 40.0, st
    esp32_usb.apply_line("[eth] cable disconnected")
    st = esp32_usb.status()
    assert st["eth_link"] == "down" and st["ip"] == "", st
    raw = open(os.path.join(TMP, esp32_usb.LOG_NAME), encoding="utf-8").read()
    assert "[dht] temp=24.5 hum=40.0" in raw and "[gw] boot" in raw, raw[:200]


def check_exclusive_without_monitor():
    # بدون مانیتور در حال اجرا، قفل فوراً برمی‌گردد و وضعیت بعدش برمی‌گردد
    with esp32_usb.exclusive("تست"):
        assert esp32_usb.status()["state"] == "paused"
    assert esp32_usb.status()["state"] == "no_port"


def check_event_redaction():
    captured = []
    original = applog.info
    applog.info = lambda msg, *args: captured.append(msg % args if args else msg)
    try:
        applog.event("گیت‌وی", "ثبت", ok=True, gw="gw-18", mac="88:57:21:B8:AC:29",
                     password="secret123", hr=72, spo2=98)
    finally:
        applog.info = original
    line = captured[-1]
    assert "gw=gw-18" in line, line
    assert "secret123" not in line and "password" not in line, line
    assert "hr=" not in line and "spo2=" not in line, line
    assert "88:57:21:B8:AC:29" not in line and "88:57:**:**:AC:29" in line, line
    assert "— ok" in line, line


def check_export_contains_usb_files():
    applog.info("نمونه برای خروجی")
    esp32_usb._raw("[gw] ready")
    zip_path, count, size = applog.export_zip(directory=TMP, dest=os.path.join(TMP, "t.zip"))
    assert zip_path and os.path.isfile(zip_path), zip_path
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert "esp32-usb.log" in names and "esp32-usb-status.json" in names, names
        doc = json.loads(zf.read("esp32-usb-status.json").decode("utf-8"))
        assert "state" in doc, doc


def check_disabled_by_env():
    os.environ["ROZTASH_USB_MONITOR"] = "0"
    try:
        assert esp32_usb.start() is False
        assert esp32_usb.status()["state"] == "disabled"
    finally:
        os.environ.pop("ROZTASH_USB_MONITOR", None)


class _FakeSerial:
    """پورت جعلی: داده‌ها را یکی‌یکی می‌دهد و بعد مانیتور را متوقف می‌کند."""
    chunks = []
    opened_with = {}
    seen = {}

    def __init__(self):
        self.port = self.dtr = self.rts = None
        self.baudrate = self.timeout = None

    def open(self):
        _FakeSerial.opened_with = {"port": self.port, "dtr": self.dtr, "rts": self.rts}

    def read(self, n):
        if _FakeSerial.chunks:
            return _FakeSerial.chunks.pop(0)
        _FakeSerial.seen = esp32_usb.status()  # وضعیت وسط خواندن، پیش از بستن پورت
        esp32_usb._stop.set()
        return b""

    def close(self):
        pass


class _FakeBusySerial(_FakeSerial):
    def open(self):
        raise OSError("could not open port COM7: PermissionError(13, 'Access is denied.')")


class _FakeModule:
    Serial = _FakeSerial


def check_reader_loop():
    applog.setup(directory=TMP, force=True)
    esp32_usb._stop.clear()
    _FakeSerial.chunks = [b"[gw] boot \xe2\x80\x94 fw 0.5.7-manual-parallel\n[gw] re", b"ady\n"]
    esp32_usb._read_session(_FakeModule, "COM7", "Espressif")
    assert _FakeSerial.opened_with == {"port": "COM7", "dtr": False, "rts": False}, _FakeSerial.opened_with
    st = _FakeSerial.seen
    assert st["state"] == "reading" and st["ready"] is True, st
    assert st["fw_version"] == "0.5.7-manual-parallel", st
    assert esp32_usb.status()["state"] == "no_port" and esp32_usb._port_open is False
    esp32_usb._stop.clear()
    _FakeBusySerial.chunks = []
    _FakeModule.Serial = _FakeBusySerial
    esp32_usb._read_session(_FakeModule, "COM7", "Espressif")
    st = esp32_usb.status()
    assert st["state"] == "busy" and "مشغول" in st["error"], st
    _FakeModule.Serial = _FakeSerial
    esp32_usb._stop.clear()


def main():
    check_reader_loop()
    check_lines()
    check_parse()
    check_pick_port()
    check_status_flow()
    check_exclusive_without_monitor()
    check_event_redaction()
    check_export_contains_usb_files()
    check_disabled_by_env()
    print("OK - مانیتور USB و رویدادهای لاگ پاس شدند")


if __name__ == "__main__":
    main()
