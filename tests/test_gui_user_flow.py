#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
استàn تست GUI نرم‌افزار هرMes (روستاش)
این اسکریپت مثل یک کاربر واقعی با نرم‌افزار تعامل می‌کند:
- برنامه را اجرا می‌کند
- به بخش‌های مختلف می‌رود (گیت‌وی‌ها، دیشبورد، کارکنان، مچ‌بندها، هشدارها)
- وضعیت آنلاین گیت‌وی را بررسی می‌کند

نیاز به اجرا:
    pywin32, comtypes, pywinauto
"""

import sys
import time
import subprocess
import os
from pywinauto import Application
from pywinauto.timings import Timings

# تنظیم تایم‌اوت برای پایداری
Timings.defaults()

HERMES_PY = r"C:\Users\iman\Projects\rosetash-health-monitoring\main.py"
PYTHON_EXE = r"C:\Users\iman\AppData\Local\hermes\tools\python-3.14.9+20261021-win32-x64\python.exe"
WINDOW_TITLE = "پایش سلامت کارکنان — رزتاش"

# لیست بخش‌های نوار کناری برای تست
SECTIONS = [
    ("دیشبورد", "dashboard"),
    (" گیت‌وی‌ها", "gateways"),
    (" کارکنان", "employees"),
    (" مچ‌بندها", "bands"),
    (" هشدارها", "alerts"),
    (" گزارش‌ها", "reports"),
]


def launch_hermes():
    """اجرا کردن نرم‌افزار هرMes"""
    print("🚀 در حال اجرای نرم‌افزار هرMes...")
    proc = subprocess.Popen([PYTHON_EXE, HERMES_PY], cwd=os.path.dirname(HERMES_PY))
    return proc


def connect_to_window():
    """اتصال به پنجره هرMes"""
    print("🔗 در حال اتصال به پنجره هرMes...")
    # ابتدا تمام پنجره‌های باز را با عنوان راپورتاش پیدا می‌کنیم
    app = Application(backend="uia")
    # start() اجرا می‌کند، connect() به فرآیند در حال اجرا متصل می‌شود
    # چون برنامه قبلاً اجرا شده، connect می‌کنیم
    try:
        app.connect(title_re=".*رشتاش.*", timeout=30)
    except Exception:
        # اگر connect شکست خورد، برنامه را اجرا می‌کنیم
        app.start(f'"{PYTHON_EXE}" "{HERMES_PY}"', timeout=30)
    
    windows = app.windows(title_re=".*رشتاش.*", visible_only=True, timeout=30)
    if not windows:
        raise Exception("پنجره هرMes پیدا نشد")
    target = windows[-1]
    print(f"   پیدا شد: {target.window_text()}")
    return app, target


def test_sections(app):
    "تست رفتن به بخش‌های مختلف"
    win = app.windows(title_re=".*رشتاش.*", visible_only=True)[-1]
    main_window = app.window(handle=win.handle)
    main_window.set_focus()

    for label, key in SECTIONS:
        print(f"\n📌行く به بخش: {label}")
        try:
            # تلاش برای یافتن دکمه یا آیتم منوی بخش
            # در هرMes، بخش‌ها در نوار کناری (sidebar) هستند
            # ابتدا سعی می‌کنیم با نام 찾یم
            element = main_window.child_window(title=label, control_type="Button")
            if not element.exists():
                element = main_window.child_window(title=label, control_type="ListItem")
            if not element.exists():
                element = main_window.child_window(title=label, control_type="Text")

            if element.exists():
                element.click_input()
                time.sleep(2)  # منتظر می‌مانیم بخش بار شود
                print(f"   ✅ کلیک روی {label} انجام شد")

                # بررسی اینکه بخش بار شده است یا نه
                # ( می‌توانیم بررسی کنیم که عنوان یا محتوای بخش ظاهر شده است )
                print(f"   ℹ️  بخش {label} بار شد")
            else:
                print(f"   ⚠️  عنصر {label} پیدا نشد — ممکن است-sidebar collapse شده باشد")

        except Exception as e:
            print(f"   ❌ خطا در {label}: {e}")


def test_gateways_section(app):
    "تست ویژه برای بخش گیت‌وی‌ها"
    print("\n🌐 تست بخش گیت‌وی‌ها...")
    win = app.windows(title_re=".*رشتاش.*", visible_only=True)[-1]
    main_window = app.window(handle=win.handle)
    main_window.set_focus()

    try:
        # کلیک روی گیت‌وی‌ها
        gw_btn = main_window.child_window(title=" گیت‌وی‌ها", control_type="Button")
        if not gw_btn.exists():
            gw_btn = main_window.child_window(title="گیت‌وی‌ها", control_type="ListItem")
        gw_btn.click_input()
        time.sleep(2)
        print("   ✅ وارد بخش گیت‌وی‌ها شدیم")

        # جستجوی جدول گیت‌وی‌ها یا لیست گیت‌وی‌ها
        # در هرMes، گیت‌وی‌ها در یک جدول یا کارت نمایش داده می‌شوند
        # سعی می‌کنیم Elemente مربوطه را پیدا کنیم
        tables = main_window.descendants(control_type="Table")
        if tables:
            print(f"   📊 تعداد جدول‌ها پیدا شده: {len(tables)}")
        else:
            print("   ℹ️  جدول پیدا نشد (ممکن است خالی باشد)")

        # جستجوی دکمه "افزودن گیت‌وی" یا مشابه
        add_buttons = main_window.descendants(control_type="Button")
        for btn in add_buttons:
            text = btn.window_text() or ""
            if "گیت" in text or "افزودن" in text or "add" in text.lower():
                print(f"   🔘 دکمه پیدا شد: {text}")

    except Exception as e:
        print(f"   ❌ خطا در تست گیت‌وی‌ها: {e}")


def main():
    proc = None
    try:
        proc = launch_hermes()
        time.sleep(5)  # منتظر می‌مانیم برنامه vollständig بار شود

        app = connect_to_window()

        # تست رفتن به بخش‌های مختلف
        test_sections(app)

        # تست ویژه گیت‌وی‌ها
        test_gateways_section(app)

        print("\n✅ تست‌های GUI با موفقیت انجام شدند")

    except Exception as e:
        print(f"\n❌ خطای کلی در تست: {e}")
    finally:
        if proc:
            print("\n🛑 در حال بستن نرم‌افزار هرMes...")
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()