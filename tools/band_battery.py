#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
band_battery.py - read the real battery percent of the PDMB1062 (Porodo Fit) band.

Why not GATT 0x180F/0x2A19?
---------------------------
The app never reads 0x2A19. It uses the vendor protocol of the li/pi BLE stack
(service 4cdabaa0, write 4cdabaa1, notify 4cdabaa2). On this band 0x2A19 always
returns 90, which is not the battery level (the phone app shows 47).

Traced path in the app (decompiled, out_simple/sources):
  request:  com/oplayer/orunningplus/manager/g6.java  queryPower()
              Y(ef.a.f().A((byte)4, (byte)64))   -> oi/b.java A(main, feature)
              payload = {04, 00, 40, 00, 00}     (main 0x04, feature 0x40)
            pi/a.java  a(seq, payload)           -> 8-byte header + payload
  reply:    mi/b.java  h(): r2 = payload, r2[0]==4 and r2[2]==0x41 (65)
              DATA_BATTERY       = r2[5]         (percent, unsigned byte)
              DATA_BATTERY_STATE = r2[6]
            g6.java    w(): DATA_BATTERY clamped to max 100
  frame check: mi/b.java g(): frames with a bad CRC are dropped.

Frame layout (verified against captured frames, see tests/test_band_battery.py):
  HEADER (8 bytes): BA | 20|v | len_hi len_lo | crc_hi crc_lo | seq_hi seq_lo
  PAYLOAD:          main | 00 | feature | dlen_hi dlen_lo | data...
  v = low nibble of byte[1] of the band's own notifications (app: pi.a.f32839d).
      v == 0 -> CRC-8 (pi/f.java t()), v != 0 -> CRC-16 (pi/f.java u(), init 0xFFFF).
  Captured band frames use v = 1 (BA 21 ... / BA 31 ...), so v = 1 is the default.

Usage:
    python tools/band_battery.py --address EC:A4:CF:A5:47:D7
    python tools/band_battery.py --address EC:A4:CF:A5:47:D7 --json
Requires: pip install bleak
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
except ImportError:  # pragma: no cover - the offline tests do not need bleak
    BleakClient = None
    BleakScanner = None

# Windows console defaults to cp1252; make Persian output safe.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # pragma: no cover
        pass


# --------------------------------------------------------------------------
# UUIDs (li/e.java in the app)
# --------------------------------------------------------------------------
SERVICE_UUID = "4cdabaa0-2cea-c0c1-b38d-a0481ae60a97"
WRITE_UUID = "4cdabaa1-2cea-c0c1-b38d-a0481ae60a97"
NOTIFY_UUID = "4cdabaa2-2cea-c0c1-b38d-a0481ae60a97"

# Standard GATT battery. Diagnostic only: NEVER returned as the battery level.
BATTERY_CHAR_UUID = "00002a19-0000-1000-8000-00805f9b34fb"

# Protocol values (see module docstring)
MAIN_DEVICE = 0x04           # main type 4
FEATURE_BATTERY_REQ = 0x40   # app sends 04,40
FEATURE_BATTERY_RSP = 0x41   # band replies 04,41
HANDSHAKE = (0xA7, 0x1F)     # sent by the app after connect in the probe; not traced in app code
HEADER_SIZE = 8
INNER_HEADER_SIZE = 5


# --------------------------------------------------------------------------
# Checksums (pi/f.java)
# --------------------------------------------------------------------------
def crc8(payload: bytes) -> int:
    """pi/f.java t(): init 0xFF, reflected poly 0xB8. Result fits one byte."""
    crc = 0xFF
    for byte in payload:
        crc ^= byte
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xB8) if (crc & 1) else (crc >> 1)
    return crc & 0xFF


def crc16(payload: bytes) -> int:
    """pi/f.java u(): init 0xFFFF, byte-swap + xor/shift steps."""
    i = 0xFFFF
    for b in payload:
        x = ((((i << 8) & 0xFFFF) | ((i >> 8) & 0xFF)) ^ b) & 0xFFFF
        x ^= ((x & 0xFF) >> 4) & 0xFFFF
        x ^= (x << 12) & 0xFFFF
        i = (x ^ (((x & 0xFF) << 5) & 0xFFFF)) & 0xFFFF
    return i


def checksum(use_crc16: bool, payload: bytes) -> int:
    return crc16(payload) if use_crc16 else crc8(payload)


# --------------------------------------------------------------------------
# Frame build / parse
# --------------------------------------------------------------------------
def encode_seq(counter: int) -> bytes:
    """Sequence bytes as pi/a.java a() writes them (hex string -> bytes)."""
    h = f"{counter:x}"
    if len(h) % 2:
        h = "0" + h
    raw = bytes.fromhex(h)
    if len(raw) == 1:
        return bytes([0x00, raw[0]])
    if len(raw) == 2:
        return bytes([raw[1], raw[0]])
    return raw[-2:]


def build_frame(counter: int, main: int, feature: int,
                data: bytes = b"", use_crc16: bool = True) -> bytes:
    """Build a frame exactly as oi/b.A() + pi/a.a() do."""
    inner = bytes([main & 0xFF, 0x00, feature & 0xFF,
                   (len(data) >> 8) & 0xFF, len(data) & 0xFF]) + data
    crc = checksum(use_crc16, inner)
    header = bytes([
        0xBA,
        0x21 if use_crc16 else 0x20,
        (len(inner) >> 8) & 0xFF,
        len(inner) & 0xFF,
        (crc >> 8) & 0xFF,
        crc & 0xFF,
    ])
    return header + encode_seq(counter) + inner


def battery_request(counter: int, use_crc16: bool = True) -> bytes:
    """Request 04,40 (the app's queryPower)."""
    return build_frame(counter, MAIN_DEVICE, FEATURE_BATTERY_REQ, use_crc16=use_crc16)


def hexs(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)


class FrameAssembler:
    """Collects BLE notifications into whole frames (length from header bytes 2-3)."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[bytes]:
        out: list[bytes] = []
        self._buf.extend(chunk)
        while True:
            start = self._buf.find(b"\xBA")
            if start < 0:
                self._buf.clear()
                break
            if start:
                del self._buf[:start]
            if len(self._buf) < HEADER_SIZE:
                break
            total = HEADER_SIZE + ((self._buf[2] << 8) | self._buf[3])
            if len(self._buf) < total:
                break
            out.append(bytes(self._buf[:total]))
            del self._buf[:total]
        return out


def parse_frame(frame: bytes) -> Optional[dict]:
    """Parse one whole frame. Returns None when the frame is malformed or the CRC is bad."""
    if len(frame) < HEADER_SIZE + INNER_HEADER_SIZE or frame[0] != 0xBA:
        return None
    body_len = (frame[2] << 8) | frame[3]
    if len(frame) != HEADER_SIZE + body_len:
        return None
    inner = frame[HEADER_SIZE:]
    use_crc16 = (frame[1] & 0x0F) != 0
    crc_rx = (frame[4] << 8) | frame[5]
    if checksum(use_crc16, inner) != crc_rx:
        return None  # app drops these frames (mi/b.java g())
    data_len = (inner[3] << 8) | inner[4]
    return {
        "main": inner[0],
        "feature": inner[2],
        "data": inner[INNER_HEADER_SIZE:INNER_HEADER_SIZE + data_len],
        "inner": inner,
        "use_crc16": use_crc16,
        "raw": frame,
    }


def parse_battery(frame: bytes) -> Optional[dict]:
    """Battery reply 04,41 -> percent and state (mi/b.java h(), g6.java w())."""
    info = parse_frame(frame)
    if info is None or info["main"] != MAIN_DEVICE or info["feature"] != FEATURE_BATTERY_RSP:
        return None
    inner = info["inner"]
    if len(inner) < 6:  # app reads r2[5]
        return None
    raw_percent = inner[5]           # DATA_BATTERY, unsigned here
    state = inner[6] if len(inner) > 6 else None  # DATA_BATTERY_STATE (r2[6])
    return {
        "raw_percent": raw_percent,
        "percent": min(raw_percent, 100),  # clamp as g6.w() does
        "state": state,
        "use_crc16": info["use_crc16"],
        "frame": frame.hex(" "),
    }


# --------------------------------------------------------------------------
# BLE
# --------------------------------------------------------------------------
def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


async def connect(address: str, scan_secs: float, retries: int):
    client = BleakClient(address, timeout=30.0)
    for attempt in range(1, retries + 1):
        if scan_secs > 0:
            log(f"scan {scan_secs:.0f}s for {address} (try {attempt}/{retries})")
            try:
                await BleakScanner.find_device_by_address(address, timeout=scan_secs)
            except Exception as exc:  # noqa: BLE001
                log(f"scan error: {exc}")
        log(f"connect (try {attempt}/{retries})")
        try:
            await client.connect()
            log(f"connected: {client.address}")
            return client
        except Exception as exc:  # noqa: BLE001
            log(f"connect failed: {exc}")
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(3)
    return None


async def read_gatt_2a19(client) -> Optional[int]:
    """Diagnostic only. The value is not used as the battery level."""
    try:
        raw = await client.read_gatt_char(BATTERY_CHAR_UUID)
        return raw[0] if raw else None
    except Exception:  # noqa: BLE001
        return None


async def query_battery(client, timeout: float, retries: int,
                        handshake: bool) -> dict:
    result: dict = {"battery": None, "frames": [], "error": None}
    assembler = FrameAssembler()
    state = {"use_crc16": True}  # default variant seen on captured band frames
    found: list[dict] = []

    def on_notify(_char, data: bytearray) -> None:
        raw = bytes(data)
        log(f"RX {hexs(raw)}")
        if len(raw) > 1:  # app: pi.a.f32839d = byte[1] & 15
            state["use_crc16"] = (raw[1] & 0x0F) != 0
        for frame in assembler.feed(raw):
            info = parse_battery(frame)
            if info is not None:
                found.append(info)
                log(f"  battery frame: {info['frame']}  percent={info['percent']} "
                    f"state={info['state']}")
            elif parse_frame(frame) is not None:
                result["frames"].append(frame.hex(" "))

    await client.start_notify(NOTIFY_UUID, on_notify)
    log(f"notify on {NOTIFY_UUID}")

    counter = 1
    if handshake:
        hs = build_frame(counter, *HANDSHAKE, use_crc16=state["use_crc16"])
        counter += 1
        log(f"TX {hexs(hs)}  (handshake A7,1F)")
        await client.write_gatt_char(WRITE_UUID, hs, response=False)
        await asyncio.sleep(1.0)

    for attempt in range(1, retries + 1):
        frame = battery_request(counter, use_crc16=state["use_crc16"])
        counter += 1
        log(f"TX {hexs(frame)}  (battery request 04,40) try {attempt}/{retries}")
        await client.write_gatt_char(WRITE_UUID, frame, response=False)
        deadline = asyncio.get_event_loop().time() + timeout
        while not found and asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(0.25)
        if found:
            break

    if found:
        best = found[0]
        result["battery"] = {
            "percent": best["percent"],
            "raw_percent": best["raw_percent"],
            "state": best["state"],
            "source": "li/pi protocol 04,41",
        }
    else:
        result["error"] = "no battery reply (04,41) with a valid CRC"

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
        "gatt_2a19_diagnostic": None,
        "error": None,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
    client = await connect(args.address, args.scan, args.retries)
    if client is None:
        result["error"] = "not connected: band not reachable"
        return result
    try:
        result["gatt_2a19_diagnostic"] = await read_gatt_2a19(client)
        q = await query_battery(client, args.timeout, args.query_retries,
                                handshake=not args.no_handshake)
        if q["battery"]:
            result["battery_percent"] = q["battery"]["percent"]
            result["battery_state"] = q["battery"]["state"]
            result["source"] = q["battery"]["source"]
        else:
            result["error"] = q["error"]
    finally:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            pass
    return result


def print_human(result: dict) -> None:
    print("\n=== battery result ===")
    if result.get("battery_percent") is not None:
        print(f"battery: {result['battery_percent']}% "
              f"(source: {result.get('source')}, state: {result.get('battery_state')})")
    else:
        print("battery: not read via the li/pi protocol")
    if result.get("gatt_2a19_diagnostic") is not None:
        print(f"diagnostic only, GATT 2A19: {result['gatt_2a19_diagnostic']} (not the battery level)")
    if result.get("error"):
        print(f"error: {result['error']}")


def main() -> int:
    if BleakClient is None:
        sys.exit("bleak is not installed: pip install bleak")
    ap = argparse.ArgumentParser(
        description="Read the real battery percent of the PDMB1062 band (li/pi protocol 04,40 -> 04,41)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--address", default="EC:A4:CF:A5:47:D7")
    ap.add_argument("--scan", type=float, default=15.0, help="scan seconds before each connect try")
    ap.add_argument("--retries", type=int, default=3, help="connect tries")
    ap.add_argument("--query-retries", type=int, default=3, help="battery request tries")
    ap.add_argument("--timeout", type=float, default=8.0, help="wait per request (seconds)")
    ap.add_argument("--no-handshake", action="store_true", help="skip the A7,1F handshake")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        result = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\ncancelled")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_human(result)
    return 0 if result.get("battery_percent") is not None else 1


if __name__ == "__main__":
    sys.exit(main())
