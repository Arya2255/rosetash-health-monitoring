# -*- coding: utf-8 -*-
"""تست چند-دستگاهی نمای زنده — دو گیت‌وی و دو مچ‌بند ساختگی.

بررسی می‌کند که برنامه به‌ازای هر تعداد دستگاه که در snapshot پل باشد،
همه را در کارت «گیت‌وی‌ها و مچ‌بندهای در دید» فهرست کند، کارت‌های شاخص
شمارشی شوند، نوار زندهٔ داشبورد چیپ شمارشی بگیرد، و نمایش تک-دستگاهی
قبلی دست‌نخورده بماند.

اجرا از ریشهٔ مخزن:
    uv run python tests/test_multidev_ui.py
"""
import os
import sys
import time
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))


def iso(ts):
    return datetime.fromtimestamp(ts).isoformat()


now = time.time()


def make_doc():
    return {
        "ok": True, "fetched_at": iso(now), "now": now,
        "gateways": [
            {"gw": "gw-test-1", "zone": "test", "fw": "0.1.5", "ip": "192.168.43.100",
             "transport": "ethernet", "uptime_s": 7200, "adv_seen": 1200, "online": True,
             "last_seen": iso(now), "age_s": 2.0},
            {"gw": "gw-zone-2", "zone": "سالن تولید ۲", "fw": "0.1.5", "ip": "192.168.43.101",
             "transport": "ethernet", "uptime_s": 3600, "adv_seen": 800, "online": True,
             "last_seen": iso(now - 5), "age_s": 5.0},
        ],
        "bands": [
            {"mac": "f3:b6:d6:b7:47:d7", "gw": "gw-test-1", "rssi": -61,
             "seen_at": iso(now), "age_s": 3.0},
            {"mac": "aa:bb:cc:dd:ee:01", "gw": "gw-zone-2", "rssi": -78,
             "seen_at": iso(now - 10), "age_s": 10.0},
        ],
        "health": [
            {"gw": "gw-test-1", "mac": "f3:b6:d6:b7:47:d7", "state": "done", "fail": "none",
             "wearing": True, "ended": True, "bpm": [79, 78, 77], "n": 3, "avg": 78,
             "ts": iso(now - 30), "age_s": 30.0},
        ],
        "vitals": [
            {"gw": "gw-test-1", "mac": "f3:b6:d6:b7:47:d7", "battery": 90, "dev_fw": "2.0.2.3",
             "dev_hw": "1.0.0.0", "dev_maker": "OnMicro", "spo2_ack": False, "hrv_ack": False,
             "steps": 1234, "spo2_raw": [], "hrv_raw": [], "ts": iso(now - 30), "age_s": 30.0},
        ],
        "events": [],
        "employees": [
            {"mac": "f3:b6:d6:b7:47:d7", "registered": True, "name": "Worker 1",
             "dept": "تولید", "present": True, "status": "ok",
             "health": {"state": "done", "n": 3, "avg": 96},
             "vitals": {"battery": 90}},
        ],
    }


class FakePage:
    def update(self):
        pass


class FakeApp:
    def __init__(self):
        self.state = {"view": "live", "live_gen": 0}
        self.page = FakePage()

    def snack(self, msg):
        pass


def texts(ctrl, out=None):
    if out is None:
        out = []
    v = getattr(ctrl, "value", None)
    if isinstance(v, str):
        out.append(v)
    controls = getattr(ctrl, "controls", None)
    if isinstance(controls, list):
        for c in controls:
            texts(c, out)
    content = getattr(ctrl, "content", None)
    if content is not None:
        texts(content, out)
    return out


import views.live as v_live  # noqa: E402
import views.dashboard as v_dash  # noqa: E402

fails = []


def norm(s):
    """یکسان‌سازی مقایسه — حذف نیم‌فاصله."""
    return s.replace("\u200c", "")


def check(name, cond):
    print(("OK   — " if cond else "FAIL — ") + name)
    if not cond:
        fails.append(name)


# ── ۱) نمای زنده با دو گیت‌وی و دو مچ‌بند ──
doc = make_doc()
v_live.live_status = lambda force=False: doc
view = v_live.live_view(FakeApp())
vals = " || ".join(texts(view))

check("گیت‌وی اول در فهرست", "gw-test-1" in vals)
check("گیت‌وی دوم در فهرست", "gw-zone-2" in vals)
check("مچ‌بند اول در فهرست", "f3:b6:d6:b7:47:d7" in vals)
check("مچ‌بند دوم در فهرست", "aa:bb:cc:dd:ee:01" in vals)
check("شمارندهٔ دستگاه‌ها", norm("۲ گیت‌وی — ۲ مچ‌بند") in norm(vals))
check("توضیح دفعات اکسیژن",
      norm("اندازه‌گیری با هر نوبت سلامت درخواست می‌شود") in norm(vals))
check("توضیح دفعات HRV", norm("هر پنجرهٔ پنجم") in norm(vals))
check("منبع و تازگی باتری", norm("خوانده‌شده از مچ‌بند با BLE") in norm(vals))
check("کارت گیت‌وی شمارشی", "۲ از ۲" in vals)
check("زیرنویس چند-مچ‌بندی", norm("۲ مچ‌بند در دید") in norm(vals))
check("منطقهٔ گیت‌وی دوم", "سالن تولید ۲" in vals)
check("اترنت و IP گیت‌وی اول", "ethernet 192.168.43.100" in vals)
check("اترنت و IP گیت‌وی دوم", "ethernet 192.168.43.101" in vals)
check("گیت‌وی‌های اترنت: بدون وای‌فای", norm("وای‌فای") not in norm(vals))
check("سیگنال BLE مچ‌بند اول", "آنتن -۶۱" in vals)
check("سیگنال BLE مچ‌بند دوم", "آنتن -۷۸" in vals)

# ── ۲) حالت تک-دستگاهی قبلی حفظ شود ──
single = make_doc()
single["gateways"] = single["gateways"][:1]
single["bands"] = single["bands"][:1]
v_live.live_status = lambda force=False: single
view2 = v_live.live_view(FakeApp())
single_texts = texts(view2)
vals2 = " || ".join(single_texts)
check("تک-گیت‌وی: نسخهٔ fw نمایش", "0.1.5" in vals2)
check("تک-گیت‌وی: اترنت و IP در کارت شاخص",
      any("بستهٔ دریافتی" in t and "ethernet 192.168.43.100" in t
          for t in single_texts))
check("تک-گیت‌وی: اترنت و IP در فهرست",
      any("fw 0.1.5" in t and "ethernet 192.168.43.100" in t
          for t in single_texts))
check("تک-گیت‌وی اترنت: بدون وای‌فای", norm("وای‌فای") not in norm(vals2))
check("تک-مچ‌بند: زیرنویس ساده",
      norm("دیده می‌شود") in norm(vals2) and norm("۲ مچ‌بند در دید") not in norm(vals2))
check("تک-گیت‌وی: چیپ شمارشی نیست", "۲ از ۲" not in vals2)

# ── ۳) داشبورد واقعی، بدون نوار نمونهٔ قدیمی ──
dash_app = FakeApp()
v_dash.live_status = lambda force=False: dict(doc, alerts_active=[])
live_dashboard = v_dash.dashboard_view(dash_app)
svals = norm(" || ".join(texts(live_dashboard)))
check("داشبورد دادهٔ کارکن و ضربان واقعی",
      norm("Worker 1") in svals and norm("۹۶") in svals)
check("داشبورد بدون افراد یا هشدار نمونه", norm("SAMPLE") not in svals and norm("ALERT") not in svals)

print()
print("نتیجه:", "همهٔ بررسی‌ها پاس شد" if not fails else f"{len(fails)} خطا: {fails}")
sys.exit(1 if fails else 0)
