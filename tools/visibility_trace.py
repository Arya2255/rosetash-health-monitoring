#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trace laptop BLE, ESP32 serial, and application snapshot visibility together.

All sources use UTC timestamps and a shared JSONL/CSV output:
  python tools/visibility_trace.py --serial-port COM5 --duration 300

The ESP32 must be connected to the laptop with a data USB cable.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

MAC_RE = re.compile(r"\A(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\Z")
DETAIL_REDACTIONS = (
    (re.compile(r"(?i)\b(token|secret|password|passwd|api[_-]?key|authorization|cookie)"
                r"(\s*[:=]\s*)([\"']?)[^\s,;\"']+"),
     r"\1\2[REDACTED]"),
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
     "[EMAIL]"),
    (re.compile(r"\b((?:\d{1,3}\.){3})\d{1,3}\b"), r"\1x"),
)


@dataclass
class TraceTask:
    stop: threading.Event
    thread: threading.Thread


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def normal_mac(value) -> str:
    text = str(value or "").strip().lower()
    return text if MAC_RE.fullmatch(text) else ""


def safe_detail(value) -> str:
    text = str(value or "")[:1000]
    for pattern, replacement in DETAIL_REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def now_monotonic() -> float:
    return time.monotonic()


def list_serial_ports() -> tuple[list[tuple[str, str]], str | None]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return [], "pyserial_missing"
    try:
        ports = [
            (str(item.device), str(item.description or ""))
            for item in list_ports.comports()
        ]
    except Exception as exc:
        return [], f"port_scan_failed:{type(exc).__name__}"
    return ports, None if ports else "no_ports"


class TraceWriter:
    def __init__(self, directory: str, prefix: str = "visibility",
                 on_row: Callable[[dict], None] | None = None) -> None:
        path = Path(directory).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        self.jsonl_path = path / f"{prefix}-{stamp}.jsonl"
        self.csv_path = path / f"{prefix}-{stamp}.csv"
        self._lock = threading.Lock()
        self._on_row = on_row
        self._csv = self.csv_path.open("w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._csv)
        self._writer.writerow([
            "utc", "source", "event", "mac", "rssi", "gateway", "detail",
        ])
        self._csv.flush()

    def write(self, source: str, event: str, *, mac: str = "",
              rssi: int | None = None, gateway: str = "",
              detail: str = "") -> dict:
        row = {
            "utc": utc_now(),
            "source": source,
            "event": event,
            "mac": normal_mac(mac),
            "rssi": rssi,
            "gateway": gateway[:32] if gateway else "",
            "detail": safe_detail(detail),
        }
        with self._lock:
            with self.jsonl_path.open("a", encoding="utf-8") as target:
                target.write(json.dumps(row, ensure_ascii=False) + "\n")
            self._writer.writerow([
                row["utc"], row["source"], row["event"], row["mac"],
                "" if rssi is None else rssi, row["gateway"], row["detail"],
            ])
            self._csv.flush()
        print(
            f"{row['utc']} {source} {event}"
            f"{' mac='+row['mac'] if row['mac'] else ''}"
            f"{' rssi='+str(rssi) if rssi is not None else ''}",
            flush=True,
        )
        if self._on_row:
            self._on_row(row)
        return row

    def close(self) -> None:
        with self._lock:
            self._csv.close()


def fetch_bridge_snapshot(url: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            doc = json.loads(response.read().decode("utf-8"))
        return doc if isinstance(doc, dict) else None
    except Exception as exc:
        return {"ok": False, "_trace_error": type(exc).__name__}


def snapshot_band_rows(doc: dict | None) -> list[dict]:
    if not isinstance(doc, dict):
        return []
    rows = []
    for item in doc.get("bands", []) or doc.get("bands_known", []) or []:
        if not isinstance(item, dict):
            continue
        mac = normal_mac(item.get("mac"))
        if not mac:
            continue
        rssi = item.get("rssi")
        if type(rssi) is not int or not -127 <= rssi < 0:
            continue
        rows.append({
            "mac": mac,
            "rssi": rssi,
            "gateway": str(item.get("gw") or "")[:32],
        })
    return rows


def snapshot_measurement_rows(doc: dict | None) -> list[dict]:
    """Extract measurement diagnostics without recording heart-rate or SpO2 values."""
    if not isinstance(doc, dict):
        return []
    rows = []
    for item in doc.get("health", []) or []:
        if not isinstance(item, dict):
            continue
        mac = normal_mac(item.get("mac"))
        if not mac:
            continue
        bpm = item.get("bpm")
        rows.append({
            "kind": "health",
            "mac": mac,
            "gateway": str(item.get("gw") or "")[:32],
            "source_ts": str(item.get("ts") or "")[:40],
            "state": str(item.get("state") or "")[:16],
            "fail": str(item.get("fail") or "")[:32],
            "wearing": item.get("wearing") if isinstance(item.get("wearing"), bool) else None,
            "ended": item.get("ended") if isinstance(item.get("ended"), bool) else None,
            "sample_count": item.get("n") if type(item.get("n")) is int else (
                len(bpm) if isinstance(bpm, list) else 0),
        })

    for item in doc.get("vitals", []) or []:
        if not isinstance(item, dict):
            continue
        mac = normal_mac(item.get("mac"))
        if not mac:
            continue
        raw_frames = item.get("spo2_raw")
        if not isinstance(raw_frames, list):
            raw_frames = []
        valid_frame = False
        for raw in raw_frames:
            try:
                prefix, payload = str(raw).split(":", 1)
                first_byte = int(payload[:2], 16)
            except (ValueError, IndexError):
                continue
            if prefix.upper().replace(",", "") == "0AB2" and 70 <= first_byte <= 100:
                valid_frame = True
                break
        battery = item.get("battery")
        if type(battery) is not int or not 0 <= battery <= 100:
            battery = None
        rows.append({
            "kind": "vitals",
            "mac": mac,
            "gateway": str(item.get("gw") or "")[:32],
            "source_ts": str(item.get("ts") or "")[:40],
            "battery": battery,
            "spo2_ack": bool(item.get("spo2_ack")),
            "spo2_frame_count": len(raw_frames),
            "spo2_valid_frame": valid_frame,
        })
    return rows


def run_laptop_ble(writer: TraceWriter, gone_after: float,
                   target_macs: set[str] | None = None) -> TraceTask | None:
    try:
        import asyncio
        from bleak import BleakScanner
    except ImportError as exc:
        writer.write("laptop_ble", "unavailable", detail=type(exc).__name__)
        return None

    last_seen: dict[str, tuple[float, int | None, float]] = {}
    stop = threading.Event()
    loop_ready = threading.Event()

    async def scan_loop() -> None:
        def detected(device, advertisement) -> None:
            mac = normal_mac(getattr(device, "address", "") or "")
            if not mac or (target_macs and mac not in target_macs):
                return
            rssi = getattr(advertisement, "rssi", None)
            if not isinstance(rssi, int):
                rssi = None
            previous = last_seen.get(mac)
            now = now_monotonic()
            last_seen[mac] = (now, rssi, previous[2] if previous else now)
            if previous is None:
                writer.write("laptop_ble", "seen", mac=mac, rssi=rssi)
                last_seen[mac] = (now, rssi, now)
            elif (rssi is not None and rssi != previous[1]
                  and now - previous[2] >= 1.0):
                writer.write("laptop_ble", "rssi", mac=mac, rssi=rssi)
                last_seen[mac] = (now, rssi, now)

        scanner = BleakScanner(detection_callback=detected)
        scanner_started = False
        try:
            await scanner.start()
            scanner_started = True
            loop_ready.set()
            writer.write("laptop_ble", "scanning")
            while not stop.is_set():
                await asyncio.sleep(0.5)
                now = now_monotonic()
                for mac, (seen_at, rssi, _reported_at) in list(last_seen.items()):
                    if now - seen_at > gone_after:
                        writer.write("laptop_ble", "gone", mac=mac, rssi=rssi)
                        del last_seen[mac]
        finally:
            if scanner_started:
                await scanner.stop()

    def run_loop() -> None:
        try:
            asyncio.run(scan_loop())
        except Exception as exc:
            writer.write("laptop_ble", "scan_failed", detail=type(exc).__name__)
            loop_ready.set()

    thread = threading.Thread(
        target=run_loop,
        name="laptop-ble-trace",
        daemon=True,
    )
    thread.start()
    loop_ready.wait(timeout=2)
    return TraceTask(stop=stop, thread=thread)


def run_esp32_serial(writer: TraceWriter, port: str, baud: int) -> TraceTask | None:
    if not port:
        writer.write("esp32_serial", "disabled")
        return None
    try:
        import serial
    except ImportError as exc:
        writer.write("esp32_serial", "unavailable", detail=type(exc).__name__)
        return None

    stop = threading.Event()

    def serial_loop() -> None:
        try:
            connection = serial.Serial(port, baud=baud, timeout=0.5)
            writer.write("esp32_serial", "connected", detail=f"baud={baud}")
            try:
                while not stop.is_set():
                    raw = connection.readline()
                    if not raw:
                        continue
                    line = raw.decode("utf-8", errors="replace").strip().replace("\r", "")
                    if line:
                        writer.write("esp32_serial", "line", detail=line[:1000])
            finally:
                connection.close()
        except Exception as exc:
            writer.write("esp32_serial", "open_failed", detail=type(exc).__name__)

    thread = threading.Thread(
        target=serial_loop,
        name="esp32-serial-trace",
        daemon=True,
    )
    thread.start()
    return TraceTask(stop=stop, thread=thread)


def run_bridge_trace(writer: TraceWriter, bridge_url: str,
                     interval: float, stop: threading.Event) -> None:
    previous: dict[str, dict] = {}
    previous_measurements: dict[tuple[str, str], tuple] = {}
    bridge_available: bool | None = None
    writer.write("application", "poll_start", detail=bridge_url)
    while not stop.is_set():
        doc = fetch_bridge_snapshot(bridge_url)
        if not doc:
            if bridge_available is not False:
                writer.write("application", "bridge_unavailable")
            bridge_available = False
        elif doc.get("ok") is False:
            if bridge_available is not False:
                writer.write(
                    "application",
                    "bridge_unavailable",
                    detail=doc.get("_trace_error", "not_ok"),
                )
            bridge_available = False
        else:
            if bridge_available is False:
                writer.write("application", "bridge_recovered")
            bridge_available = True
            current: dict[str, dict] = {}
            for row in snapshot_band_rows(doc):
                mac = row["mac"]
                current[mac] = row
                old = previous.get(mac)
                if old is None:
                    writer.write(
                        "application", "seen", mac=mac, rssi=row["rssi"],
                        gateway=row["gateway"],
                    )
                elif old.get("rssi") != row["rssi"] or old.get("gateway") != row["gateway"]:
                    writer.write(
                        "application", "change", mac=mac, rssi=row["rssi"],
                        gateway=row["gateway"],
                    )
            for mac in previous:
                if mac not in current:
                    writer.write("application", "gone", mac=mac)
            previous = current
            current_measurements = {}
            for row in snapshot_measurement_rows(doc):
                kind = row.pop("kind")
                mac = row["mac"]
                gateway = row["gateway"]
                detail = json.dumps(
                    {key: value for key, value in row.items()
                     if key not in ("mac", "gateway")},
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                signature = tuple(sorted(row.items()))
                key = (kind, mac)
                current_measurements[key] = signature
                if previous_measurements.get(key) != signature:
                    writer.write(
                        "application", kind, mac=mac, gateway=gateway,
                        detail=detail,
                    )
            previous_measurements = current_measurements
        stop.wait(interval)


def main() -> int:
    parser = argparse.ArgumentParser(description="Time-correlated visibility trace")
    parser.add_argument("--out", default="visibility-trace")
    parser.add_argument("--serial-port", default="")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--bridge-url", default="http://127.0.0.1:8726/api/snapshot")
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--gone-after", type=float, default=5.0)
    parser.add_argument("--duration", type=float, default=300.0)
    parser.add_argument("--mac", default="", help="comma-separated wristband MAC filter")
    args = parser.parse_args()

    writer = TraceWriter(args.out)
    target_macs = {
        normal_mac(part) for part in args.mac.split(",") if normal_mac(part)
    }
    ble_task = run_laptop_ble(writer, args.gone_after, target_macs)
    serial_task = run_esp32_serial(writer, args.serial_port, args.baud)
    stop = threading.Event()
    bridge_thread = threading.Thread(
        target=run_bridge_trace,
        args=(writer, args.bridge_url, max(0.1, args.interval), stop),
        name="application-trace",
        daemon=True,
    )
    bridge_thread.start()
    writer.write(
        "trace",
        "started",
        detail=f"duration_s={args.duration} serial_port={args.serial_port or 'none'}",
    )

    try:
        stop.wait(timeout=max(1.0, args.duration))
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        for task in (ble_task, serial_task):
            if task is not None:
                task.stop.set()
                task.thread.join(timeout=3)
        bridge_thread.join(timeout=2)
        writer.write("trace", "stopped")
        writer.close()

    print("JSONL:", writer.jsonl_path)
    print("CSV:", writer.csv_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
