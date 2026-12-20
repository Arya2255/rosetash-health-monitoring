#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""گراف ویژگی‌های اپلیکیشن روزتاش — نسخهٔ ۰.۸.۴۵ (شاخهٔ release/demo-0.8.44).

خروجی یک فایل HTML مستقل است که D3 را درون خود دارد (بدون نیاز به اینترنت)
و ویژگی‌های برنامه و رابطهٔ هر ویژگی با دیگران را نشان می‌دهد.

    /usr/bin/python3 tools/gen_feature_graph.py \
        --d3 path/to/d3.v7.min.js \
        --out docs/features-graph-0.8.45.html
"""
import argparse
import json
from pathlib import Path

CATEGORIES = [
    {"id": "core", "fa": "داده و سخت‌افزار", "color": "#22d3ee"},
    {"id": "monitor", "fa": "پایش و پروفایل", "color": "#34d399"},
    {"id": "registry", "fa": "دفتر و تعاریف", "color": "#a78bfa"},
    {"id": "alerts", "fa": "هشدار و اطلاع‌رسانی", "color": "#f87171"},
    {"id": "setup", "fa": "نصب و راه‌اندازی", "color": "#fbbf24"},
    {"id": "access", "fa": "دسترسی و امنیت", "color": "#60a5fa"},
    {"id": "ops", "fa": "عیب‌یابی و نگهداشت", "color": "#f472b6"},
]

NODES = [
    # ── داده و سخت‌افزار ───────────────────────────────────────────────
    {"id": "fw", "cat": "core", "fa": "فریمور ESP32-S3 / W5500",
     "desc": "کد روی گیت‌وی: مچ‌بند BLE را می‌خواند، دادهٔ حیاتی و دما را با MQTT می‌فرستد و فرمان‌ها (آژیر، اسکن، اندازه‌گیری) را اجرا می‌کند.",
     "files": ["firmware/gateway/gateway.ino", "firmware/gateway/mqtt_link.cpp", "firmware/gateway/ble_central.cpp"]},
    {"id": "ble", "cat": "core", "fa": "مچ‌بند BLE (PDMB1062)",
     "desc": "دستگاه پوشیدنی کارکن؛ ضربان، اکسیژن خون، تغییرپذیری ضربان، قدم و باتری را پخش می‌کند. گیت‌وی به‌عنوان BLE central به آن وصل می‌شود.",
     "files": ["docs/band-protocol.md"]},
    {"id": "broker", "cat": "core", "fa": "بروکر MQTT محلی",
     "desc": "Mosquitto روی همان رایانه (پورت ۱۸۸۴). گیت‌وی‌ها منتشر می‌کنند و پل مصرف می‌کند؛ هیچ داده‌ای به ابر نمی‌رود.",
     "files": ["src/portable_runtime.py", "docs/SETUP_MQTT_WINDOWS.md"]},
    {"id": "bridge", "cat": "core", "fa": "پل داده (Bridge)",
     "desc": "سرویسی محلی روی ۱۲۷.۰.۰.۱:۸۷۲۶ — پیام‌های MQTT را می‌خواند، در SQLite می‌نویسد و API برای رابط کاربری و پنل وب می‌دهد.",
     "files": ["backend/bridge.py", "backend/operational_alerts.py", "backend/scan_logic.py"]},
    {"id": "db", "cat": "core", "fa": "دیتابیس SQLite (live.db)",
     "desc": "یک فایل در پوشهٔ حالت برنامه؛ دفتر کارکنان، مچ‌بندها، هشدارها و موقعیت‌ها. منبع یگانهٔ حقیقت.",
     "files": ["backend/bridge.py", "src/state_paths.py"]},
    {"id": "datalayer", "cat": "core", "fa": "لایهٔ داده (data)",
     "desc": "تنها مسیری که صفحه‌ها از آن داده می‌گیرند؛ در نبود پل، صفحه‌ها خالی می‌مانند مگر با حالت نمایشی صریح.",
     "files": ["src/data.py", "src/mock_data.py", "src/live.py"]},
    {"id": "runtime", "cat": "core", "fa": "اجرای همراه (پورتبل)",
     "desc": "بروکر، پل، تونل و کارگر وب را با یک پوشهٔ حالت بالا می‌آورد؛ در حالت وب، کارگر وب با همان دیتابیس میزبان کار می‌کند.",
     "files": ["src/portable_runtime.py", "src/main.py"]},

    # ── پایش و پروفایل ────────────────────────────────────────────────
    {"id": "dashboard", "cat": "monitor", "fa": "داشبورد لحظه‌ای",
     "desc": "کارکنان فعال و هشدارهای باز، فقط از دادهٔ واقعی پل؛ به‌طور منظم تازه می‌شود.",
     "files": ["src/views/dashboard.py"]},
    {"id": "live", "cat": "monitor", "fa": "پایش زندهٔ گیت‌وی",
     "desc": "نمای لحظه‌ای هر گیت‌وی: مچ‌بندهای در دید، سیگنال، دما و وضعیت اتصال؛ تاریخچهٔ سیگنال همین‌جا ساخته می‌شود.",
     "files": ["src/views/live.py"]},
    {"id": "profile", "cat": "monitor", "fa": "پروفایل کارکن",
     "desc": "وضعیت، حیاتی‌ها، حضور و نمودار آخرین پنجرهٔ سلامت هر کارکن؛ بخش‌های بدون داده، کارت توضیح صادقانه می‌گیرند.",
     "files": ["src/views/employee_detail.py", "src/personnel.py"]},
    {"id": "attendance", "cat": "monitor", "fa": "حضور و غیاب",
     "desc": "ساعت ورود و خروج، ساعات کار و آخرین مکان هر کارکن از دادهٔ حضور.",
     "files": ["src/views/attendance.py", "src/employee_schedule.py"]},
    {"id": "scanboard", "cat": "monitor", "fa": "جدول اسکن چند گیت‌وی",
     "desc": "کدام مچ‌بند به کدام گیت‌وی وصل است و وضعیت اسکن هر گیت‌وی؛ فقط خواندنی، از /api/scan-board.",
     "files": ["src/views/scan_board.py", "backend/scan_logic.py"]},
    {"id": "map", "cat": "monitor", "fa": "نقشهٔ کارخانه",
     "desc": "موقعیت گیت‌وی‌ها و کارکنان روی پلان واقعی؛ حالت «چیدن روی نقشه» پین‌ها را جابه‌جا و ذخیره می‌کند.",
     "files": ["src/views/map.py", "src/map_data.py", "src/assets/factory-map.png"]},

    # ── دفتر و تعاریف ─────────────────────────────────────────────────
    {"id": "employees", "cat": "registry", "fa": "دفتر کارکنان",
     "desc": "ثبت و ویرایش کارکنان با مک مچ‌بند؛ مچ‌بندهای در دیدِ بی‌صاحب هم همین‌جا ثبت می‌شوند.",
     "files": ["src/views/employees.py", "src/personnel.py"]},
    {"id": "bands", "cat": "registry", "fa": "دفتر مچ‌بندها",
     "desc": "مچ‌بندهای شناخته‌شده با برچسب؛ ثبت تازه، ویرایش برچسب، حذف و تخصیص به کارکن.",
     "files": ["src/views/bands.py"]},
    {"id": "definitions", "cat": "registry", "fa": "تعاریف پایه",
     "desc": "شرکت، زیرشرکت، واحد، خط و سمت — ساختار تشکیلاتی که بقیهٔ دفتر بر آن نشسته است.",
     "files": ["src/views/definitions.py"]},
    {"id": "gateways", "cat": "registry", "fa": "دفتر گیت‌وی‌ها",
     "desc": "تعریف گیت‌وی، منطقه و نشانی، و موقعیت روی نقشه؛ گیت‌وی‌های کشف‌شده از اینجا ثبت می‌شوند.",
     "files": ["src/views/gateways.py"]},

    # ── هشدار و اطلاع‌رسانی ───────────────────────────────────────────
    {"id": "alerts", "cat": "alerts", "fa": "هشدارها",
     "desc": "رویدادهای ماندگار دریافت‌شده از پل (سلامت، گاز، دما، بی‌خبری) با امکان تأیید.",
     "files": ["src/views/alerts.py", "backend/operational_alerts.py"]},
    {"id": "thresholds", "cat": "alerts", "fa": "آستانه‌های هشدار",
     "desc": "حد ضربان، اکسیژن، دما و باتری؛ تغییر آن‌ها مستقیماً روی تعداد و نوع هشدارها اثر می‌گذارد.",
     "files": ["src/views/settings.py", "backend/operational_alerts.py"]},
    {"id": "bale", "cat": "alerts", "fa": "ارسال هشدار به بله",
     "desc": "هشدارهای فوری به مخاطبان تعیین‌شده در پیام‌رسان بله ارسال می‌شود؛ توکن رمزنگاری‌شده ذخیره می‌شود.",
     "files": ["src/bale.py", "src/bale_alerts.py"]},
    {"id": "contacts", "cat": "alerts", "fa": "مخاطبان هشدار",
     "desc": "فهرست کسانی که باید هشدار فوری بگیرند؛ مبنای ارسال به بله.",
     "files": ["src/alert_contacts.py"]},

    # ── نصب و راه‌اندازی ──────────────────────────────────────────────
    {"id": "provision", "cat": "setup", "fa": "آماده‌سازی گیت‌وی",
     "desc": "فلش فریمور و پیکربندی اولیهٔ گیت‌وی از داخل برنامه؛ بستهٔ همراه شامل esptool و mklittlefs است.",
     "files": ["src/views/provisioning.py", "src/provisioner.py", "tools/build_provisioner_bundle.py"]},
    {"id": "usb", "cat": "setup", "fa": "شناسایی و فلش USB",
     "desc": "پیدا کردن ESP32 روی USB ویندوز و نوشتن فریمور؛ برای نصب نخست و وقتی گیت‌وی شبکه ندارد.",
     "files": ["src/esp32_usb.py"]},
    {"id": "netfix", "cat": "setup", "fa": "تشخیص شبکهٔ سوئیچ",
     "desc": "بررسی فقط‌خواندنی کارت Ethernet، پورت‌های ۱۸۸۴ و ۸۷۲۶، کشف گیت‌وی و تولید فایل لاگ برای ارسال از راه دور.",
     "files": ["src/views/network_fix.py", "src/netcheck.py"]},

    # ── دسترسی و امنیت ─────────────────────────────────────────────────
    {"id": "login", "cat": "access", "fa": "ورود با کد OTP",
     "desc": "ورود با ایمیل و کد یک‌بارمصرف؛ نقش کاربر سمت سرور تعیین می‌شود.",
     "files": ["src/views/login.py", "src/email_otp.py"]},
    {"id": "roles", "cat": "access", "fa": "نقش‌ها و مجوزها",
     "desc": "ادمین و کاربر عادی؛ تعیین می‌کند چه کسی دفتر را ویرایش کند یا دسترسی از راه دور را عوض کند.",
     "files": ["src/admin_roles.py"]},
    {"id": "lock", "cat": "access", "fa": "قفل ورود از راه دور",
     "desc": "کلید قفل روی سرور که پیش از صفحهٔ ورود بررسی می‌شود؛ برای بستن دسترسی از بیرون.",
     "files": ["src/remote_lock.py"]},
    {"id": "tunnel", "cat": "access", "fa": "تونل کلادفلر",
     "desc": "پنل را روی آدرس عمومی قابل دسترس می‌کند؛ توکن API برای ثبت رکورد DNS لازم است.",
     "files": ["src/remote.py"]},
    {"id": "webmode", "cat": "access", "fa": "حالت وب (پورت ۸۵۵۰)",
     "desc": "همان برنامه در مرورگر؛ کد پایتون روی همان رایانه اجرا می‌شود و گوشی فقط رابط را می‌گیرد — داده و اتصال به گیت‌وی مشترک است.",
     "files": ["src/portable_runtime.py", "src/main.py"]},
    {"id": "bridgeauth", "cat": "access", "fa": "امضای درخواست‌های پل",
     "desc": "درخواست‌های نوشتنی پل با کلید محلی امضا می‌شوند تا فقط اپ خودی بنویسد.",
     "files": ["src/bridge_auth.py"]},
    {"id": "secrets", "cat": "access", "fa": "ذخیرهٔ امن رمزها",
     "desc": "رمزها و توکن‌ها با DPAPI ویندوز ذخیره می‌شوند و در رابط فقط «تنظیم شده / تنظیم نشده» دیده می‌شوند.",
     "files": ["src/secret_store.py"]},
    {"id": "privateprofile", "cat": "access", "fa": "پیکربندی خصوصی بیلد",
     "desc": "تنظیمات مالک (ایمیل، تونل، نقش‌ها) در بیلد جاسازی می‌شود تا نصب اولیه دستی نباشد.",
     "files": ["src/private_profile.py", "scripts/personalize_windows_exe.py"]},

    # ── عیب‌یابی و نگهداشت ────────────────────────────────────────────
    {"id": "logs", "cat": "ops", "fa": "لاگ برنامه",
     "desc": "خطوط لاگ با فیلتر سطح و جستجو، خروجی zip برای ارسال؛ وضعیت سرویس‌ها هم همین‌جا نمایش داده می‌شود.",
     "files": ["src/views/logs.py", "src/applog.py"]},
    {"id": "telemetry", "cat": "ops", "fa": "جعبهٔ سیاه (تلمتری)",
     "desc": "رویداد صفحه‌ها و کلیک‌ها، خطاها و درخواست‌های کلادفلر در صف محلی ذخیره و خودکار به PostHog/Sentry می‌رود؛ مقدار فرم‌ها هرگز ارسال نمی‌شود.",
     "files": ["src/telemetry.py"]},
    {"id": "webdiag", "cat": "ops", "fa": "تشخیص وب و کلادفلر",
     "desc": "بررسی پورت ۸۵۵۰، آدرس عمومی، DNS، اتصال ۴۴۳ و ۷۸۴۴ و پردازهٔ cloudflared.",
     "files": ["src/web_diag.py", "src/diagnostics.py"]},
    {"id": "backup", "cat": "ops", "fa": "پشتیبان‌گیری",
     "desc": "گرفتن و بازگردانی نسخهٔ پشتیبان از تنظیمات و دیتابیس.",
     "files": ["src/views/settings.py"]},
    {"id": "about", "cat": "ops", "fa": "نسخه و تاریخچه",
     "desc": "شمارهٔ نسخه و فهرست تغییرات؛ در لاگ و صفحهٔ درباره نشان داده می‌شود.",
     "files": ["src/app_info.py", "src/applog.py"]},
]

# (from, to, kind, note) — kind: dep | data | affect
EDGES = [
    ("ble", "fw", "data", "حیاتی‌ها و باتری به گیت‌وی می‌رسد"),
    ("fw", "broker", "data", "انتشار MQTT با شناسهٔ گیت‌وی"),
    ("broker", "bridge", "data", "پل پیام‌ها را مصرف می‌کند"),
    ("bridge", "db", "data", "نوشتن در SQLite"),
    ("db", "datalayer", "data", "خواندن دفتر برای رابط کاربری"),
    ("datalayer", "dashboard", "data", "داشبورد فقط از لایهٔ داده"),
    ("datalayer", "profile", "data", "حیاتی‌ها و حضور"),
    ("datalayer", "attendance", "data", "ورود/خروج و ساعات کار"),
    ("datalayer", "employees", "data", "فهرست کارکنان"),
    ("datalayer", "bands", "data", "دفتر مچ‌بندها"),
    ("bridge", "live", "data", "پایش زندهٔ گیت‌وی"),
    ("bridge", "scanboard", "data", "وضعیت اسکن هر گیت‌وی"),
    ("bridge", "alerts", "data", "رویدادهای ماندگار هشدار"),
    ("bridge", "map", "data", "گیت‌وی‌ها با موقعیت نسبی"),
    ("fw", "scanboard", "affect", "«در حال اسکن» فقط با رویداد شروع اسکن فریمور جدید دیده می‌شود"),

    ("bands", "employees", "affect", "تخصیص مچ‌بند به کارکن"),
    ("employees", "profile", "data", "پروفایل از شناسهٔ کارکن ساخته می‌شود"),
    ("definitions", "employees", "affect", "واحد/خط/سمت روی فرم کارکن"),
    ("definitions", "gateways", "affect", "منطقهٔ گیت‌وی از تعریف‌ها"),
    ("gateways", "map", "affect", "چیدمان پین‌ها روی نقشه ذخیره می‌شود"),
    ("map", "gateways", "affect", "«چیدن روی نقشه» موقعیت را برمی‌گرداند"),
    ("gateways", "live", "data", "فهرست گیت‌وی‌های پایش"),
    ("employees", "alerts", "affect", "هشدار به شناسهٔ کارکن گره می‌خورد"),

    ("thresholds", "alerts", "affect", "تغییر آستانه، تعداد و نوع هشدارها را عوض می‌کند"),
    ("alerts", "bale", "data", "هشدار فوری به بله می‌رود"),
    ("contacts", "bale", "dep", "فهرست مخاطبان"),
    ("bale", "secrets", "dep", "توکن بله در ذخیرهٔ امن"),
    ("thresholds", "dashboard", "affect", "وضعیت قرمز داشبورد"),

    ("provision", "usb", "dep", "فلش از طریق USB"),
    ("provision", "fw", "data", "نوشتن فریمور روی گیت‌وی"),
    ("usb", "fw", "data", "ESP32 روی USB ویندوز"),
    ("provision", "broker", "affect", "نشانی بروکر در گیت‌وی ذخیره می‌شود"),
    ("netfix", "broker", "dep", "بررسی پورت ۱۸۸۴"),
    ("netfix", "bridge", "dep", "بررسی پورت ۸۷۲۶"),
    ("gateways", "provision", "affect", "گیت‌وی تازه باید در دفتر ثبت شود"),
    ("ble", "bands", "data", "مچ‌بندهای در دیدِ گیت‌وی"),

    ("login", "roles", "dep", "نقش کاربر بعد از ورود"),
    ("lock", "login", "affect", "قفل، جلوی صفحهٔ ورود را می‌گیرد"),
    ("roles", "gateways", "affect", "فقط ادمین گیت‌وی را ویرایش می‌کند"),
    ("roles", "employees", "affect", "مجوز ثبت و ویرایش کارکن"),
    ("tunnel", "webmode", "dep", "تونل، آدرس عمومی پنل وب را می‌سازد"),
    ("runtime", "webmode", "dep", "کارگر وب را اجرا می‌کند"),
    ("runtime", "bridge", "dep", "پل را بالا می‌آورد"),
    ("runtime", "broker", "dep", "بروکر را بالا می‌آورد"),
    ("runtime", "tunnel", "dep", "تونل را در حالت وب اجرا می‌کند"),
    ("webmode", "bridge", "dep", "همان پل و همان دیتابیس میزبان"),
    ("bridgeauth", "bridge", "dep", "امضای درخواست‌های نوشتنی"),
    ("secrets", "tunnel", "dep", "توکن کلادفلر"),
    ("privateprofile", "tunnel", "data", "توکن و تنظیمات تونل از بیلد"),
    ("privateprofile", "login", "data", "ایمیل مالک برای OTP"),
    ("privateprofile", "roles", "data", "نقش‌های اولیه"),

    ("logs", "telemetry", "affect", "وضعیت صف ارسال در صفحهٔ لاگ"),
    ("telemetry", "tunnel", "affect", "درخواست‌های کلادفلر ثبت می‌شود"),
    ("telemetry", "bridge", "affect", "خطاهای پل در جعبهٔ سیاه"),
    ("telemetry", "webmode", "affect", "رویداد صفحه‌ها و کلیک‌های کاربران وب"),
    ("webdiag", "tunnel", "affect", "تشخیص بالا نیامدن تونل"),
    ("webdiag", "webmode", "dep", "بررسی پورت ۸۵۵۰"),
    ("about", "logs", "dep", "شمارهٔ نسخه در لاگ"),
    ("backup", "db", "dep", "پشتیبان از دیتابیس"),
    ("backup", "secrets", "affect", "رمزهای ذخیره‌شده جابه‌جا نمی‌شوند"),
]

KIND_LABEL = {
    "dep": "وابستگی (نیاز دارد)",
    "data": "جریان داده",
    "affect": "اثرگذاری",
}


def build_data():
    ids = {n["id"] for n in NODES}
    edges = [(a, b, k, note) for a, b, k, note in EDGES if a in ids and b in ids and note]
    return {"categories": CATEGORIES, "nodes": NODES,
            "edges": [{"source": a, "target": b, "kind": k, "note": note}
                      for a, b, k, note in edges],
            "kind_label": KIND_LABEL}


TEMPLATE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>گراف ویژگی‌های روزتاش — نسخهٔ __VERSION__</title>
<style>
  :root{--bg:#020617;--card:#0f172a;--line:#1e293b;--ink:#e2e8f0;--muted:#94a3b8}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);
    font-family:'Vazirmatn',Tahoma,sans-serif;overflow:hidden}
  header{padding:12px 16px 8px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  header h1{margin:0;font-size:16px;font-weight:800}
  header .sub{color:var(--muted);font-size:11.5px}
  .toolbar{display:flex;gap:8px;align-items:center;margin-inline-start:auto;flex-wrap:wrap}
  input[type=search]{background:var(--card);border:1px solid var(--line);color:var(--ink);
    border-radius:9px;padding:7px 11px;font-size:12.5px;min-width:180px;font-family:inherit}
  button{background:var(--card);border:1px solid var(--line);color:var(--muted);border-radius:9px;
    padding:6px 10px;font-size:11.5px;cursor:pointer;font-family:inherit}
  button:hover{color:#fff;border-color:#22d3ee}
  #wrap{display:flex;height:calc(100% - 56px)}
  #stage{flex:1;position:relative}
  svg{display:block;width:100%;height:100%;cursor:grab}
  #side{width:340px;border-inline-start:1px solid var(--line);background:var(--card);
    padding:14px 16px;overflow:auto}
  #side h2{margin:0 0 6px;font-size:15px}
  #side .tag{display:inline-block;font-size:10.5px;border-radius:999px;padding:2px 9px;
    border:1px solid var(--line);margin-bottom:8px}
  #side p{color:#cbd5e1;font-size:12.5px;line-height:1.95;margin:6px 0}
  #side h3{margin:14px 0 6px;font-size:12px;color:var(--muted);font-weight:700}
  #side ul{margin:0;padding-inline-start:16px}
  #side li{font-size:11.5px;color:#cbd5e1;margin:5px 0;cursor:pointer}
  #side li:hover{color:#67e8f9}
  #side code{font-family:'JetBrains Mono',monospace;font-size:11px;color:#7dd3fc;
    direction:ltr;unicode-bidi:embed}
  .legend{position:absolute;bottom:12px;right:12px;background:rgba(15,23,42,.92);
    border:1px solid var(--line);border-radius:12px;padding:10px 12px;display:grid;gap:5px}
  .legend .row{display:flex;align-items:center;gap:7px;font-size:11.5px;color:var(--muted)}
  .legend i{width:10px;height:10px;border-radius:3px;display:inline-block}
  .legend svg{width:34px;height:10px}
  .hint{position:absolute;top:10px;right:12px;color:var(--muted);font-size:11px}
  .node-label{font-size:11px;fill:#e2e8f0;pointer-events:none}
  .edge-note{font-size:9.5px;fill:#64748b;pointer-events:none}
</style>
</head>
<body>
<header>
  <h1>گراف ویژگی‌های اپلیکیشن روزتاش</h1>
  <span class="sub">نسخهٔ __VERSION__ · __NODE_COUNT__ ویژگی · __EDGE_COUNT__ رابطه</span>
  <div class="toolbar">
    <input id="q" type="search" placeholder="جستجوی ویژگی…">
    <button id="reset">چیدمان از نو</button>
    <button id="clear">پاک کردن انتخاب</button>
  </div>
</header>
<div id="wrap">
  <div id="stage">
    <svg id="svg"></svg>
    <div class="hint">کلیک روی گره = جزئیات و روابط · کشیدن = جابه‌جایی · غلتک = بزرگ‌نمایی</div>
    <div class="legend" id="legend"></div>
  </div>
  <div id="side">
    <h2>روابط ویژگی‌ها</h2>
    <p>روی هر گره کلیک کنید تا توضیح، فایل‌های مرتبط و فهرست روابطش را ببینید.
    رنگ گره‌ها دستهٔ ویژگی است و نوع یال‌ها در پایین صفحه توضیح داده شده.</p>
    <h3>دسته‌ها</h3>
    <ul id="catlist"></ul>
  </div>
</div>
<script>__D3__</script>
<script>
const DATA = __DATA__;
const catById = Object.fromEntries(DATA.categories.map(c => [c.id, c]));
const kindStyle = {
  dep:    {stroke: "#475569", dash: null,    width: 1.4},
  data:   {stroke: "#22d3ee", dash: "1,4",   width: 1.6},
  affect: {stroke: "#f59e0b", dash: "6,4",   width: 1.6},
};
const svg = d3.select("#svg");
const stage = document.getElementById("stage");
const width = stage.clientWidth, height = stage.clientHeight;
const root = svg.append("g");
const zoom = d3.zoom().scaleExtent([0.35, 3]).on("zoom", ev => root.attr("transform", ev.transform));
svg.call(zoom);

const defs = svg.append("defs");
Object.entries(kindStyle).forEach(([k, st]) => {
  defs.append("marker").attr("id", "arrow-" + k)
    .attr("viewBox", "0 -5 10 10").attr("refX", 22).attr("refY", 0)
    .attr("markerWidth", 6).attr("markerHeight", 6).attr("orient", "auto")
    .append("path").attr("d", "M0,-5L10,0L0,5").attr("fill", st.stroke);
});

const nodes = DATA.nodes.map(n => Object.assign({}, n));
const byId = Object.fromEntries(nodes.map(n => [n.id, n]));
const links = DATA.edges.map(e => Object.assign({}, e));
const degree = {};
links.forEach(l => { degree[l.source] = (degree[l.source] || 0) + 1;
                     degree[l.target] = (degree[l.target] || 0) + 1; });
nodes.forEach(n => { n.r = 15 + Math.min(12, (degree[n.id] || 0) * 1.6); });

const sim = d3.forceSimulation(nodes)
  .force("link", d3.forceLink(links).id(d => d.id).distance(150).strength(0.3))
  .force("charge", d3.forceManyBody().strength(-900).distanceMax(700))
  .force("x", d3.forceX().strength(0.05))
  .force("y", d3.forceY().strength(0.07))
  .force("center", d3.forceCenter(width / 2, height / 2))
  .force("collide", d3.forceCollide().radius(d => d.r + 28));

function fitGraph(animate) {
  if (!nodes.length) return;
  const xs = nodes.map(n => n.x || 0), ys = nodes.map(n => n.y || 0);
  const pad = 60;
  const minX = Math.min(...xs) - pad, maxX = Math.max(...xs) + pad;
  const minY = Math.min(...ys) - pad, maxY = Math.max(...ys) + pad;
  const k = Math.max(0.35, Math.min(width / (maxX - minX || 1),
                                    height / (maxY - minY || 1), 1.1));
  const tx = width / 2 - ((minX + maxX) / 2) * k;
  const ty = height / 2 - ((minY + maxY) / 2) * k;
  const t = d3.zoomIdentity.translate(tx, ty).scale(k);
  (animate ? svg.transition().duration(500) : svg).call(zoom.transform, t);
}
// چیدمان اولیه به‌صورت همگام محاسبه می‌شود تا گراف قبل از نمایش جابه‌جا نشود
function settle(ticks) {
  sim.stop();
  for (let i = 0; i < ticks; i++) sim.tick();
  sim.on("tick")();
  fitGraph(false);
}

const link = root.append("g").selectAll("path")
  .data(links).join("path")
  .attr("fill", "none")
  .attr("stroke", d => kindStyle[d.kind].stroke)
  .attr("stroke-width", d => kindStyle[d.kind].width)
  .attr("stroke-dasharray", d => kindStyle[d.kind].dash)
  .attr("stroke-opacity", 0.55)
  .attr("marker-end", d => "url(#arrow-" + d.kind + ")");

const node = root.append("g").selectAll("g").data(nodes).join("g")
  .attr("cursor", "pointer")
  .call(d3.drag().on("start", dragStart).on("drag", dragged).on("end", dragEnd));

node.append("circle")
  .attr("r", d => d.r)
  .attr("fill", d => catById[d.cat].color + "22")
  .attr("stroke", d => catById[d.cat].color)
  .attr("stroke-width", 1.6);

node.append("text").attr("class", "node-label")
  .attr("text-anchor", "middle").attr("dy", d => d.r + 14)
  .each(function(d) {
    const words = d.fa.split(" ");
    const lines = [];
    let cur = "";
    words.forEach(w => {
      if ((cur + " " + w).trim().length > 18 && cur) { lines.push(cur); cur = w; }
      else cur = (cur + " " + w).trim();
    });
    if (cur) lines.push(cur);
    const t = d3.select(this);
    lines.slice(0, 3).forEach((ln, i) => t.append("tspan")
      .attr("x", 0).attr("dy", i === 0 ? 0 : 12).text(ln));
  });

const edgeNote = root.append("g").selectAll("text").data(links).join("text")
  .attr("class", "edge-note").attr("text-anchor", "middle")
  .text(d => d.note.length > 34 ? d.note.slice(0, 32) + "…" : d.note)
  .attr("opacity", 0);

let selected = null;
const hiddenCats = new Set();
const hiddenKinds = new Set();
let query = "";

function sid(l) { return typeof l.source === "object" ? l.source.id : l.source; }
function tid(l) { return typeof l.target === "object" ? l.target.id : l.target; }

function neighbors(id) {
  const set = new Set([id]);
  links.forEach(l => {
    if (sid(l) === id) set.add(tid(l));
    if (tid(l) === id) set.add(sid(l));
  });
  return set;
}

function matches(n) {
  if (hiddenCats.has(n.cat)) return false;
  if (!query) return true;
  const hay = (n.fa + " " + n.desc + " " + n.files.join(" ")).toLowerCase();
  return hay.includes(query.toLowerCase());
}

function refresh() {
  const near = selected ? neighbors(selected) : null;
  node.attr("opacity", d => {
    if (!matches(d)) return 0.06;
    if (near && !near.has(d.id)) return 0.16;
    return 1;
  });
  link.attr("opacity", l => {
    if (hiddenKinds.has(l.kind)) return 0;
    if (near && sid(l) !== selected && tid(l) !== selected) return 0.07;
    return 1;
  });
  edgeNote.attr("opacity", l => {
    if (hiddenKinds.has(l.kind)) return 0;
    return (near && (sid(l) === selected || tid(l) === selected)) ? 1 : 0;
  });
}

function renderSide(id) {
  const n = byId[id];
  if (!n) return;
  const cat = catById[n.cat];
  const outs = links.filter(l => sid(l) === id);
  const ins = links.filter(l => tid(l) === id);
  const side = document.getElementById("side");
  const li = (other, kind, note) =>
    `<li data-go="${other.id}"><span style="color:${kindStyle[kind].stroke}">●</span>
     ${note} — <b>${other.fa}</b></li>`;
  side.innerHTML =
    `<h2>${n.fa}</h2>
     <span class="tag" style="border-color:${cat.color};color:${cat.color}">${cat.fa}</span>
     <p>${n.desc}</p>
     <h3>فایل‌ها</h3>
     <ul>${n.files.map(f => `<li><code>${f}</code></li>`).join("") || "<li>—</li>"}</ul>
     <h3>این ویژگی به (${outs.length})</h3>
     <ul>${outs.map(l => li(byId[tid(l)], l.kind, l.note)).join("") || "<li>—</li>"}</ul>
     <h3>به این ویژگی می‌رسد (${ins.length})</h3>
     <ul>${ins.map(l => li(byId[sid(l)], l.kind, l.note)).join("") || "<li>—</li>"}</ul>`;
  side.querySelectorAll("[data-go]").forEach(el =>
    el.addEventListener("click", () => select(el.dataset.go)));
}

function select(id) { selected = id; refresh(); renderSide(id); }

node.on("click", (ev, d) => { ev.stopPropagation(); select(d.id); });
svg.on("click", () => { selected = null; refresh(); });

sim.on("tick", () => {
  link.attr("d", d => {
    const sx = d.source.x, sy = d.source.y, tx = d.target.x, ty = d.target.y;
    const mx = (sx + tx) / 2, my = (sy + ty) / 2;
    const dx = tx - sx, dy = ty - sy, curve = 22;
    return `M${sx},${sy} Q${mx - dy / 300 * curve},${my + dx / 300 * curve} ${tx},${ty}`;
  });
  edgeNote.attr("x", d => (d.source.x + d.target.x) / 2)
          .attr("y", d => (d.source.y + d.target.y) / 2 - 5);
  node.attr("transform", d => `translate(${d.x},${d.y})`);
});

settle(320);

function dragStart(ev, d) { if (!ev.active) sim.alphaTarget(0.25).restart(); d.fx = d.x; d.fy = d.y; }
function dragged(ev, d) { d.fx = ev.x; d.fy = ev.y; }
function dragEnd(ev, d) { if (!ev.active) sim.alphaTarget(0); d.fx = null; d.fy = null; }

document.getElementById("q").addEventListener("input", ev => {
  query = ev.target.value.trim(); refresh();
});
document.getElementById("reset").addEventListener("click", () => {
  nodes.forEach(n => { n.x += (Math.random() - 0.5) * 120; n.y += (Math.random() - 0.5) * 120; });
  sim.alpha(0.9).restart();
  setTimeout(() => settle(280), 2400);
});
document.getElementById("clear").addEventListener("click", () => {
  selected = null; query = ""; document.getElementById("q").value = ""; refresh();
});

const legend = document.getElementById("legend");
legend.innerHTML = DATA.categories.map(c =>
  `<div class="row" data-cat="${c.id}" style="cursor:pointer"><i style="background:${c.color}"></i>${c.fa}</div>`
).join("") + Object.entries(kindStyle).map(([k, st]) =>
  `<div class="row" data-kind="${k}" style="cursor:pointer">
     <svg viewBox="0 0 34 10"><line x1="0" y1="5" x2="34" y2="5" stroke="${st.stroke}"
       stroke-width="${st.width}" ${st.dash ? `stroke-dasharray="${st.dash}"` : ""}/></svg>
     ${DATA.kind_label[k]}</div>`).join("");
legend.querySelectorAll("[data-cat]").forEach(el => el.addEventListener("click", () => {
  const c = el.dataset.cat;
  hiddenCats.has(c) ? hiddenCats.delete(c) : hiddenCats.add(c);
  el.style.opacity = hiddenCats.has(c) ? 0.35 : 1;
  refresh();
}));
legend.querySelectorAll("[data-kind]").forEach(el => el.addEventListener("click", () => {
  const k = el.dataset.kind;
  hiddenKinds.has(k) ? hiddenKinds.delete(k) : hiddenKinds.add(k);
  el.style.opacity = hiddenKinds.has(k) ? 0.35 : 1;
  refresh();
}));

document.getElementById("catlist").innerHTML = DATA.categories.map(c => {
  const items = DATA.nodes.filter(n => n.cat === c.id);
  return `<li style="cursor:default;color:${c.color};font-weight:700">${c.fa}
    <span style="color:#64748b">(${items.length})</span></li>` +
    items.map(n => `<li data-go="${n.id}" style="padding-inline-start:10px">${n.fa}</li>`).join("");
}).join("");
document.querySelectorAll("#catlist [data-go]").forEach(el =>
  el.addEventListener("click", () => select(el.dataset.go)));

refresh();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--d3", required=True, help="مسیر d3.v7.min.js")
    ap.add_argument("--out", required=True)
    ap.add_argument("--version", default="0.8.45")
    args = ap.parse_args()

    d3 = Path(args.d3).read_text(encoding="utf-8")
    data = build_data()
    html = (TEMPLATE
            .replace("__D3__", d3)
            .replace("__DATA__", json.dumps(data, ensure_ascii=False))
            .replace("__VERSION__", args.version)
            .replace("__NODE_COUNT__", str(len(data["nodes"])))
            .replace("__EDGE_COUNT__", str(len(data["edges"]))))
    Path(args.out).write_text(html, encoding="utf-8")
    print("wrote %s (%d bytes, %d nodes / %d edges)"
          % (args.out, len(html), len(data["nodes"]), len(data["edges"])))


if __name__ == "__main__":
    main()
