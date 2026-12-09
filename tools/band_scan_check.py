#!/usr/bin/env python3
"""تست سخت‌افزاری اسکن مچ‌بندها: هر مچ‌بند باید در هر لحظه فقط از یک گیت‌وی گزارش شود.

روش: پیام‌های سلامت و ضربان گیت‌وی‌ها (roztash/<gw>/health|vitals) را چند دقیقه
گوش می‌دهد و برای هر مچ‌بند، در هر دقیقه، گیت‌وی‌های گزارش‌دهنده را می‌شمارد.

ایرادها:
  - دو گیت‌وی مختلف یک مچ‌بند را در یک دقیقه گزارش کنند (شمارش دوگانه).
  - یک گیت‌وی بیش از ۳ مچ‌بند را در یک دقیقه گزارش کند (سقف سخت‌افزار BLE).
  - هیچ مچ‌بندی در مدت تست گزارش نشود (اتصال یا اسکن قطع است).

اجرا (روی همان کامپیوتری که بروکر روزتاش روی آن است):
  python tools/band_scan_check.py --minutes 10
  python tools/band_scan_check.py --minutes 10 --host 127.0.0.1 --port 1884 --out report.json

تست بدون سخت‌افزار (فایل نمونه: خط به خط "topic<TAB>payload"):
  python tools/band_scan_check.py --input sample.txt

کد خروجی: ۰ = بدون ایراد، ۱ = ایراد، ۲ = خطای اجرا (بروکر یا فایل).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime

MAX_BANDS_PER_GATEWAY = 3
BUCKET_SECONDS = 60
MAC_RE = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
DATA_LEAVES = ("health", "vitals")


def norm_mac(value) -> str | None:
    text = str(value or "").strip().upper()
    return text if MAC_RE.match(text) else None


def parse_line(line: str):
    """خط ورودی را به (topic, payload) تبدیل می‌کند؛ خط نامعتبر None می‌دهد."""
    line = line.rstrip("\r\n")
    if not line or "\t" not in line:
        return None
    topic, payload = line.split("\t", 1)
    return topic, payload


def collect(lines, now: float):
    """برمی‌گرداند: (سلسله سجل‌ها، تعداد پیام‌های بررسی‌شده)."""
    sightings = []  # (bucket, mac, gw)
    checked = 0
    for raw in lines:
        item = raw if isinstance(raw, tuple) else parse_line(raw)
        if item is None:
            continue
        topic, payload = item
        parts = topic.split("/")
        if len(parts) < 3 or parts[0] != "roztash" or parts[-1] not in DATA_LEAVES:
            continue
        checked += 1
        try:
            doc = json.loads(payload)
        except (TypeError, ValueError):
            continue
        mac = norm_mac(doc.get("mac")) if isinstance(doc, dict) else None
        if not mac:
            continue
        sightings.append((int(now // BUCKET_SECONDS), mac, parts[1]))
    return sightings, checked


def analyse(sightings):
    by_bucket_mac = defaultdict(set)   # (bucket, mac) -> {gw}
    by_bucket_gw = defaultdict(set)    # (bucket, gw) -> {mac}
    for bucket, mac, gw in sightings:
        by_bucket_mac[(bucket, mac)].add(gw)
        by_bucket_gw[(bucket, gw)].add(mac)
    duplicates = sorted({(mac, tuple(sorted(gws)))
                         for (bucket, mac), gws in by_bucket_mac.items() if len(gws) > 1})
    overloaded = sorted({(gw, len(macs))
                         for (bucket, gw), macs in by_bucket_gw.items()
                         if len(macs) > MAX_BANDS_PER_GATEWAY})
    bands = sorted({mac for _, mac, _ in sightings})
    gateways = sorted({gw for _, _, gw in sightings})
    return {
        "bands_seen": bands,
        "gateways_seen": gateways,
        "duplicate_reports": [{"band": m, "gateways": list(g)} for m, g in duplicates],
        "overloaded_gateways": [{"gateway": g, "bands_in_one_minute": n} for g, n in overloaded],
    }


def read_broker(host: str, port: int, seconds: float):
    exe = shutil.which("mosquitto_sub")
    if not exe:
        raise RuntimeError("mosquitto_sub پیدا نشد (ابزار mosquitto باید در PATH باشد)")
    cmd = [exe, "-h", host, "-p", str(port), "-t", "roztash/#", "-v"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    deadline = time.monotonic() + seconds
    lines = []
    try:
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line:
                break
            # mosquitto_sub -v prints "topic payload" (space separated)
            if " " in line:
                topic, payload = line.rstrip("\r\n").split(" ", 1)
                lines.append((topic, payload))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if proc.returncode not in (None, 0, -15) and not lines:
        err = (proc.stderr.read() or "").strip()
        raise RuntimeError("اتصال به بروکر ناموفق بود: " + (err or "کد " + str(proc.returncode)))
    return lines


def render(result: dict, checked: int, minutes: float) -> str:
    out = [f"تست اسکن مچ‌بند — {minutes:g} دقیقه — {datetime.now():%Y-%m-%d %H:%M:%S}",
           f"پیام‌های سلامت/ضربان بررسی‌شده: {checked}",
           f"مچ‌بندهای دیده‌شده: {len(result['bands_seen'])}  |  گیت‌وی‌های گزارش‌دهنده: {len(result['gateways_seen'])}"]
    if not result["bands_seen"]:
        out.append("ایراد: هیچ مچ‌بندی گزارش نشد. اتصال مچ‌بند، گیت‌وی و بروکر را بررسی کنید.")
    for d in result["duplicate_reports"]:
        out.append(f"ایراد: مچ‌بند {d['band']} در یک دقیقه از چند گیت‌وی گزارش شد: {', '.join(d['gateways'])}")
    for o in result["overloaded_gateways"]:
        out.append(f"ایراد: گیت‌وی {o['gateway']} در یک دقیقه {o['bands_in_one_minute']} مچ‌بند گزارش کرد (سقف {MAX_BANDS_PER_GATEWAY})")
    issues = bool(result["duplicate_reports"] or result["overloaded_gateways"] or not result["bands_seen"])
    out.append("نتیجه: " + ("ایراد دارد" if issues else "بدون ایراد — هر مچ‌بند از یک گیت‌وی گزارش شد"))
    return "\n".join(out)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=10.0, help="مدت گوش دادن (پیش‌فرض ۱۰ دقیقه)")
    ap.add_argument("--host", default=os.environ.get("ROZTASH_MQTT_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("ROZTASH_MQTT_PORT", "1884")))
    ap.add_argument("--input", help="فایل نمونه به جای بروکر (برای تست بدون سخت‌افزار)")
    ap.add_argument("--out", help="ذخیرهٔ گزارش JSON")
    args = ap.parse_args(argv)
    try:
        if args.input:
            with open(args.input, encoding="utf-8") as fh:
                lines = [parse_line(x) for x in fh]
            lines = [x for x in lines if x]
            now = time.time()
        else:
            now = time.time()
            lines = read_broker(args.host, args.port, args.minutes * 60)
    except (OSError, RuntimeError) as exc:
        print("خطای اجرا: " + str(exc), file=sys.stderr)
        return 2
    sightings, checked = collect(lines, now)
    result = analyse(sightings)
    print(render(result, checked, args.minutes))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump({"checked": checked, **result}, fh, ensure_ascii=False, indent=2)
    issues = bool(result["duplicate_reports"] or result["overloaded_gateways"] or not result["bands_seen"])
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
