# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۳۹: تلاش ۱ ناموفق هشدار نمی‌فرستد؛ سال تولد ذخیره و خوانده می‌شود.

    python3 tests/test_attempt_birth_0839.py
"""
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0839-")
import bridge  # noqa: E402

OWNER = "owner@example.test"
MAC = "aa:bb:cc:dd:ee:39"
FAILED = {"state": "failed", "fail": "no_samples", "wearing": False, "ended": False,
          "bpm": [], "n": 0, "avg": None, "ts": None, "age_s": 1.0}
fails = []


def check(cond, msg):
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        fails.append(msg)


def _fresh_db():
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="ab-test-"), "live.db")
    bridge._db = None
    bridge.get_role = lambda email: "owner" if email == OWNER else ""
    return bridge.db()


# ۱) تلاش ۱ ناموفق: فقط اطلاع، بدون measure_fail و بدون هشدار
st, issues = bridge._employee_status(True, FAILED, None, None, attempt={"attempt": 1, "result": "fail"})
check("measure_fail" not in issues, "تلاش ۱ ناموفق: measure_fail نباید باشد")
check("measure_retry" in issues, "تلاش ۱ ناموفق: فقط measure_retry (اطلاعی)")
check(st == "ok", f"تلاش ۱ ناموفق: وضعیت ok باشد (گرفته: {st})")

# ۲) تلاش ۲ ناموفق: شکست نهایی، هشدار
st, issues = bridge._employee_status(True, FAILED, None, None, attempt={"attempt": 2, "result": "fail"})
check("measure_fail" in issues, "تلاش ۲ ناموفق: measure_fail باید باشد")
check(st == "warn", f"تلاش ۲ ناموفق: وضعیت warn باشد (گرفته: {st})")

# ۲-ب) سقف تلاش قابل تنظیم از تنظیمات: تا پیش از رسیدن به سقف، فقط اطلاع
st, issues = bridge._employee_status(True, FAILED, None, None,
                                     attempt={"attempt": 2, "result": "fail"}, max_attempts=3)
check("measure_retry" in issues and "measure_fail" not in issues,
      "تلاش ۲ از ۳: فقط measure_retry (اطلاعی)")
st, issues = bridge._employee_status(True, FAILED, None, None,
                                     attempt={"attempt": 3, "result": "fail"}, max_attempts=3)
check("measure_fail" in issues and "measure_retry" not in issues,
      "تلاش ۳ از ۳: measure_fail (شکست نهایی)")
st, issues = bridge._employee_status(True, FAILED, None, None,
                                     attempt={"attempt": 1, "result": "fail"}, max_attempts=1)
check("measure_fail" in issues and "measure_retry" not in issues,
      "سقف ۱: شکست تلاش اول نهایی است")

# ۳) بدون اطلاع تلاش (مسیر دستی قدیمی): همان رفتار قبلی، measure_fail
st, issues = bridge._employee_status(True, FAILED, None, None, attempt=None)
check("measure_fail" in issues, "بدون تلاش: measure_fail باید باشد (رفتار قبلی)")

# ۴) سال تولد: ذخیره و پاک‌کردن
c = _fresh_db()
ok, msg = bridge.upsert_employee({"mac": MAC, "name": "تست", "age": "35", "birth_year": "1370"})
check(ok, f"ثبت کارکن با سال تولد: {msg}")
row = c.execute("SELECT birth_year, age FROM employees WHERE mac=?", (MAC,)).fetchone()
check(row is not None and row["birth_year"] == 1370, "سال تولد ۱۳۷۰ ذخیره شود")
ok, msg = bridge.upsert_employee({"mac": MAC, "name": "تست", "birth_year": "نامعتبر"})
row = c.execute("SELECT birth_year FROM employees WHERE mac=?", (MAC,)).fetchone()
check(ok and row["birth_year"] is None, "سال نامعتبر پاک شود (NULL)")
ok, msg = bridge.upsert_employee({"mac": MAC, "name": "تست", "birth_year": "1375"})
ok, msg = bridge.upsert_employee({"mac": MAC, "name": "تست", "age": "30"})
row = c.execute("SELECT birth_year FROM employees WHERE mac=?", (MAC,)).fetchone()
check(row["birth_year"] == 1375, "غایب‌بودن سال تولد در ذخیره، مقدار قبلی را نگه دارد")

print("\nFAILED:" if fails else "\nALL PASSED", fails if fails else "")
sys.exit(1 if fails else 0)
