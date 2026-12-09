#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
band_battery.py — خواندن درصد واقعی باتری مچ‌بند PDMB1062 (Porodo Fit).

چرا این اسکریپت بازنویسی شد؟
-----------------------------
خواندن کاراکتریستیک استاندارد GATT (0x2A19) روی این مچ‌بند همیشه ۹۰٪
برمی‌گرداند و عدد واقعی نیست. اپلیکیشن رسمی Porodo Fit (ورژن ۱.۲.۷) هم
از 0x2A19 استفاده نمی‌کند؛ از پروتکل اختصاصی FunDo/KCT استفاده می‌کند.

مسیر خواندن باتری در اپ (برگرفته از decompile با jadx):
    com.oplayer.orunningplus.manager.g6.queryPower()
        → oi.b.A((byte)4, (byte)64)              # درخواست: feature = 0x40
        → pi.a.a(counter, payload)                # ساخت فریم
        → pi.f.u(payload)                         # CRC16 روی payload
    پاسخ دستگاه:
        mi.b.h(byte[], d5)  →  payload[0]==0x04, payload[2]==0x41
                              DATA_BATTERY       = payload[5]  (offset 13 در فریم)
                              DATA_BATTERY_STATE = payload[6]  (offset 14 در فریم)
    سپس g6.w درصد را به ۱۰۰ clamp می‌کند.

نکتهٔ کلیدی: 0x40 «درخواست» است و 0x41 «پاسخ». اگر 0x41 را به‌عنوان
feature بفرستید، دستگاه جواب نمی‌دهد (و دقیقاً همان اشتباهی بود که
کاوشگر قبلی ما مرتکب شده بود).

قالب فریم (تأییدشده با CRC روی فریم‌های واقعی ثبت‌شده):
    OUTER:  BA | 21 | len_hi len_lo | crc_hi crc_lo | seq0 seq1 | INNER
    INNER:  cmd1 | 00 | cmd2 | dlen_hi dlen_lo | data...
    len    = طول INNER
    crc16  = pi.f.u(payload) : init 0xFFFF، الگوریتم زیر:
              x  = ((i << 8) | (i >> 8)) & 0xFFFF  ^  byte
              x ^= (x & 0xFF) >> 4
              x ^= (x << 12) & 0xFFFF
              i  = (x ^ ((x & 0xFF) << 5)) & 0xFFFF

نحوهٔ اجرا:
    python tools/band_battery.py --address EC:A4:CF:A5:47:D7
    python tools/band_battery.py --address EC:A4:CF:A5:47:D7 --json

نیازمندی:
    pip install bleak
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from typing import Optional

try:
    from bleak import BleakClient, BleakScanner
except ImportError:  # pragma: no cover
    sys.exit("bleak در این محیط نصب نیست — pip install bleak")

# کنسول ویندوز پیش‌فرض cp1252 است و متن فارسی را نمی‌پذیرد
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # pragma: no cover
        pass


# --------------------------------------------------------------------------
# UUIDها (li.e در APK اپ)
# --------------------------------------------------------------------------
SERVICE_UUID = "4cdabaa0-2cea-c0c1-b38d-a0481ae60a97"
WRITE_UUID = "4cdabaa1-2cea-c0c1-b38d-a0481ae60a97"   # write-without-response
NOTIFY_UUID = "4cdabaa2-2cea-c0c1-b38d-a0481ae60a97"  # notify

# سرویس استاندارد — فقط به‌عنوان sanity-check / fallback
BATTERY_SERVICE_UUID = "0000180f-0000-1000-8000-00805f9b34fb"
BATTERY_CHAR_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

DEVICE_INFO_SERVICE_UUID = "0000180a-0000-1000-8000-00805f9b34fb"
DEV_FW_UUID = "00002a28-0000-1000-8000-00805f9b34fb"   # نسخهٔ نرم‌افزار
DEV_HW_UUID = "00002a27-0000-1000-8000-00805f9b34fb"   # نسخهٔ سخت‌افزار
DEV_MAKER_UUID = "00002a29-0000-1000-8000-00805f9b34fb"  # سازنده

# فرمان‌های پروتکل
CMD_BATTERY = 0x40          # درخواست باتری (پاسخ دستگاه: 0x41)
CMD_HANDSHAKE = (0xA7, 0x1F)  # دست‌دادنی که اپ بعد از اتصال می‌فرستد

HEADER_SIZE = 8
INNER_HEADER_SIZE = 5


# --------------------------------------------------------------------------
# کمک‌تابع‌های پروتکل
# --------------------------------------------------------------------------
def crc16(payload: bytes) -> int:
    """همان pi.f.u در SDK اپ (CRC16 با init=0xFFFF)."""
    i = 0xFFFF
    for b in payload:
        x = ((((i << 8) & 0xFFFF) | ((i >> 8) & 0xFF)) ^ (b & 0xFF)) & 0xFFFF
        x ^= (((x & 0xFF) >> 4) & 0xFFFF)
        x ^= ((x << 12) & 0xFFFF)
        i = (x ^ (((x & 0xFF) << 5) & 0xFFFF)) & 0xFFFF
    return i


def encode_seq(counter: int) -> bytes:
    """ترتیب بایت‌های شمارندهٔ توالی، دقیقاً مثل pi.a.a در اپ.

    اپ شمارنده را به هگز تبدیل می‌کند و با f.y به بایت می‌خواند؛
    اگر یک بایت باشد [0, b] و اگر دو بایت باشد [b1, b0].
    """
    h = f"{counter:x}"
    if len(h) % 2:
        h = "0" + h
    raw = bytes.fromhex(h) if h else b""
    if len(raw) == 1:
        return bytes([0x00, raw[0]])
    if len(raw) == 2:
        return bytes([raw[1], raw[0]])
    return raw[-2:] if raw else bytes([0x00, 0x00])


def build_frame(counter: int, cmd1: int, cmd2: int, data: bytes = b"") -> bytes:
    """ساخت فریم FunDo دقیقاً مثل pi.a.a + pi.a.b در اپ.

    counter شمارندهٔ توالی است؛ همان مقداری که اپ در oi.b نگه می‌دارد.
    """
    inner = bytes([
        cmd1 & 0xFF,
        0x00,
        cmd2 & 0xFF,
        (len(data) >> 8) & 0xFF,
        len(data) & 0xFF,
    ]) + data
    crc = crc16(inner)
    return bytes([
        0xBA,
        0x21,                                   # 0x21 ⇐ f32839d == 1 (فریم‌های دستگاه)
        (len(inner) >> 8) & 0xFF,
        len(inner) & 0xFF,
        (crc >> 8) & 0xFF,
        crc & 0xFF,
    ]) + encode_seq(counter) + inner


def hexs(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)


class FrameAssembler:
    """تجمیع فریم‌های ناقص BLE (همان کاری که mi.b.g انجام می‌دهد)."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        out: list[bytes] = []
        self._buf.extend(chunk)
        while True:
            # پیدا کردن شروع فریم
            start = self._buf.find(b"\xBA")
            if start < 0:
                self._buf.clear()
                break
            if start:
                del self._buf[:start]
            if len(self._buf) < HEADER_SIZE:
                break
            body_len = (self._buf[2] << 8) | self._buf[3]
            total = HEADER_SIZE + body_len
            if len(self._buf) < total:
                break
            frame = bytes(self._buf[:total])
            del self._buf[:total]
            out.append(frame)
        return out


def parse_battery_frame(frame: bytes) -> Optional[dict]:
    """پارس فریم پاسخ باتری (0x04,0x41). اگر فریم باتری نبود None برمی‌گرداند."""
    if len(frame) < HEADER_SIZE + INNER_HEADER_SIZE or frame[0] != 0xBA:
        return None
    body_len = (frame[2] << 8) | frame[3]
    inner = frame[HEADER_SIZE:HEADER_SIZE + body_len]
    if len(inner) < INNER_HEADER_SIZE:
        return None
    crc_expected = (frame[4] << 8) | frame[5]
    crc_ok = crc16(inner) == crc_expected
    cmd1, cmd2 = inner[0], inner[2]
    data_len = (inner[3] << 8) | inner[4]
    data = inner[INNER_HEADER_SIZE:INNER_HEADER_SIZE + data_len]
    info = {
        "cmd1": cmd1,
        "cmd2": cmd2,
        "data": data.hex(" "),
        "crc_ok": crc_ok,
        "raw": frame.hex(" "),
    }
    if cmd1 == 0x04 and cmd2 == 0x41 and len(data) >= 2:
        info["battery_percent"] = data[0]
        info["battery_state"] = data[1]
    return info


# --------------------------------------------------------------------------
# ارتباط BLE
# --------------------------------------------------------------------------
def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


async def connect(address: str, scan_secs: float, retries: int) -> Optional[BleakClient]:
    """اسکن + اتصال با تلاش مجدد (مچ‌بند فقط وقتی آگهی می‌دهد که آزاد باشد)."""
    client = BleakClient(address, timeout=30.0)
    for attempt in range(1, retries + 1):
        if scan_secs > 0:
            log(f"اسکن {scan_secs:.0f} ثانیه‌ای برای {address} (تلاش {attempt}/{retries})…")
            try:
                await BleakScanner.find_device_by_address(address, timeout=scan_secs)
            except Exception as exc:  # noqa: BLE001
                log(f"خطای اسکن: {exc}")
        log(f"اتصال (تلاش {attempt}/{retries})…")
        try:
            await client.connect()
            log(f"✓ متصل: {client.address}")
            return client
        except Exception as exc:  # noqa: BLE001
            log(f"اتصال ناموفق: {exc}")
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(3)
    return None


async def read_device_info(client: BleakClient, result: dict) -> None:
    """خواندن اطلاعات اختیاری دستگاه (۰x180A)."""
    for label, uuid in [
        ("maker", DEV_MAKER_UUID),
        ("hardware", DEV_HW_UUID),
        ("firmware", DEV_FW_UUID),
    ]:
        try:
            raw = await client.read_gatt_char(uuid)
            if raw:
                text = raw.decode("utf-8", errors="replace").strip("\x00").strip()
                if text:
                    result[label] = text
        except Exception:  # noqa: BLE001
            pass


async def read_standard_battery(client: BleakClient) -> Optional[int]:
    """خواندن 0x2A19 — فقط برای مقایسه/کنترل صحت (روی این دستگاه ۹۰٪ ثابت)."""
    try:
        raw = await client.read_gatt_char(BATTERY_CHAR_UUID)
        if raw:
            return raw[0]
    except Exception:  # noqa: BLE001
        pass
    return None


async def query_battery(client: BleakClient, timeout: float, retries: int) -> dict:
    """ارسال درخواست 0x40 و انتظار برای پاسخ 0x41."""
    result: dict = {
        "battery_percent": None,
        "battery_state": None,
        "source": None,
        "frames": [],
        "error": None,
    }

    assembler = FrameAssembler()
    found: list[dict] = []

    def on_notify(_char, data: bytearray) -> None:
        raw = bytes(data)
        log(f"RX {hexs(raw)}")
        for frame in assembler.feed(raw):
            info = parse_battery_frame(frame)
            if info is None:
                continue
            result["frames"].append(info)
            tag = ""
            if "battery_percent" in info:
                found.append(info)
                tag = (f"  ★ باتری = {info['battery_percent']}٪ "
                       f"(حالت شارژ = {info['battery_state']})")
            else:
                tag = f"  cmd=({info['cmd1']:02X},{info['cmd2']:02X}) data={info['data']}"
            log(f"   {tag}  crc={'OK' if info['crc_ok'] else 'BAD'}")

    await client.start_notify(NOTIFY_UUID, on_notify)
    log(f"✓ اشتراک فعال: {NOTIFY_UUID}")

    counter = 1

    # دست‌دادن: اپ بعد از اتصال این را می‌فرستد و بدون آن دستگاه ممکن است
    # به درخواست‌های بعدی پاسخ ندهد.
    hs = build_frame(counter, *CMD_HANDSHAKE)
    counter += 1
    log(f"TX {hexs(hs)}   <= دست‌دادن (A7,1F)")
    await client.write_gatt_char(WRITE_UUID, hs, response=False)
    await asyncio.sleep(1.0)

    for attempt in range(1, retries + 1):
        frame = build_frame(counter, 0x04, CMD_BATTERY)
        counter += 1
        log(f"TX {hexs(frame)}   <= درخواست باتری (04,40)  [تلاش {attempt}/{retries}]")
        await client.write_gatt_char(WRITE_UUID, frame, response=False)

        deadline = asyncio.get_event_loop().time() + timeout
        while not found and asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(0.25)

        if found:
            break
        if attempt < retries:
            await asyncio.sleep(1.0)

    if found:
        best = found[0]
        percent = best["battery_percent"]
        if isinstance(percent, int):
            percent = max(0, min(100, percent))  # همان clamp اپ در g6.w
        result["battery_percent"] = percent
        result["battery_state"] = best["battery_state"]
        result["source"] = "fundo-0x41"
    else:
        result["error"] = "پاسخ 0x41 (باتری) دریافت نشد."

    try:
        await client.stop_notify(NOTIFY_UUID)
    except Exception:  # noqa: BLE001
        pass
    return result


async def run(args) -> dict:
    result: dict = {
        "address": args.address,
        "battery_percent": None,
        "battery_state": None,
        "source": None,
        "gatt_2a19_percent": None,
        "firmware": None,
        "hardware": None,
        "maker": None,
        "error": None,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }

    client = await connect(args.address, args.scan, args.retries)
    if client is None:
        result["error"] = "اتصال برقرار نشد — مچ‌بند در دسترس نبود."
        return result

    try:
        await read_device_info(client, result)
        result["gatt_2a19_percent"] = await read_standard_battery(client)
        if result["gatt_2a19_percent"] is not None:
            log(f"• 0x2A19 (استاندارد GATT): {result['gatt_2a19_percent']}٪ "
                f"— روی این دستگاه مقدار ثابت/غیرواقعی است")

        battery = await query_battery(client, args.timeout, args.query_retries)
        result["battery_percent"] = battery["battery_percent"]
        result["battery_state"] = battery["battery_state"]
        result["source"] = battery["source"]
        if battery["error"]:
            result["error"] = battery["error"]
        result["frames"] = battery["frames"]
    finally:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass

    return result


def print_human(result: dict) -> None:
    print("\n=== نتیجهٔ خواندن باتری ===")
    if result.get("battery_percent") is not None:
        print(f"✓ باتری: {result['battery_percent']}٪ "
              f"(روش: {result.get('source')}, حالت شارژ: {result.get('battery_state')})")
    else:
        print("✗ درصد باتری از مسیر FunDo دریافت نشد.")
    if result.get("gatt_2a19_percent") is not None:
        print(f"• 0x2A19 استاندارد: {result['gatt_2a19_percent']}٪ (برای این دستگاه معتبر نیست)")
    extra = [f"{k}: {result[k]}" for k in ("maker", "hardware", "firmware") if result.get(k)]
    if extra:
        print(" | ".join(extra))
    if result.get("error"):
        print(f"⚠ {result['error']}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="خواندن باتری واقعی مچ‌بند PDMB1062 از طریق پروتکل FunDo",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--address", default="EC:A4:CF:A5:47:D7",
                    help="آدرس BLE مچ‌بند (پیش‌فرض: EC:A4:CF:A5:47:D7)")
    ap.add_argument("--scan", type=float, default=15.0,
                    help="مدت اسکن قبل از هر تلاش اتصال (ثانیه)")
    ap.add_argument("--retries", type=int, default=3, help="تعداد تلاش اتصال")
    ap.add_argument("--query-retries", type=int, default=3,
                    help="تعداد تلاش برای درخواست باتری")
    ap.add_argument("--timeout", type=float, default=8.0,
                    help="مهلت انتظار برای پاسخ هر درخواست (ثانیه)")
    ap.add_argument("--json", action="store_true", help="خروجی JSON")
    args = ap.parse_args()

    try:
        result = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\nلغو شد.")
        return 130

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human(result)

    return 0 if result.get("battery_percent") is not None else 1


if __name__ == "__main__":
    sys.exit(main())
