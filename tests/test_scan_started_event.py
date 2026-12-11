# -*- coding: utf-8 -*-
"""بررسی ایستای فرم‌ور: رویداد scan_started فقط بعد از شروع موفق اسکن منتشر می‌شود.

gateway.ino فقط با arduino-cli کامپایل می‌شود و میزبانی ندارد، پس این تست متن
فایل را می‌خواند: هر دو محل شروع اسکن (زمان‌بندی‌شده و دستی) باید رویداد
scan_started را در شاخهٔ موفق داشته باشند، و شاخهٔ شکست بدون تغییر بماند.
اجرا: python tests/test_scan_started_event.py
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = (ROOT / "firmware" / "gateway" / "gateway.ino").read_text(encoding="utf-8")


def must(cond, msg):
    if not cond:
        print("FAIL -", msg)
        sys.exit(1)


# ۱) زمان‌بندی: else بعد از startHealth همان رویداد را می‌فرستد
sched = re.search(
    r"if \(!ble\.startHealth\(mac\.data\(\), vitals\)\) \{\s*"
    r"scheduledAttemptFailed\(mac, round, attempt, \"job_could_not_start\"\);\s*return;\s*\}\s*"
    r"mqtt\.publishEvent\(\"scan_started\", mac\.data\(\), \"\"\);", SRC)
must(sched, "زمان‌بندی: scan_started باید پس از شروع موفق startHealth باشد")

# ۲) دستی: پس از شروع موفق، همراه manualMeasureStarted
manual = re.search(
    r"mqtt\.manualMeasureStarted\(\);\s*"
    r"mqtt\.publishEvent\(\"scan_started\", cmac, \"\"\);\s*\}\s*\}\s*\}", SRC)
must(manual, "دستی: scan_started باید پس از manualMeasureStarted در خط دستی (ble_manual) باشد")

# ۳) تعداد دقیق: فقط دو محل منتشر می‌کنند
must(SRC.count('publishEvent("scan_started"') == 2, "scan_started باید دقیقاً دو بار باشد")

# ۴) شکست‌ها دست‌نخورده
must('mqtt.finishManualMeasure("measure_fail", "job_could_not_start");' in SRC,
     "پیام شکست دستی نباید تغییر کرده باشد")

print("OK - scan_started checks passed (static, gateway.ino)")
