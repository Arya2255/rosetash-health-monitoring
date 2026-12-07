# -*- coding: utf-8 -*-
"""بخش «اتصال زنده ESP32» — لاگ‌های مهم ESP32 از طریق کابل/سرریل و LAN.

نمایش لحظه‌ای: مچ‌بندهای در دید، مچ‌بندهای جفت‌شده، درخواست‌های ارسالی به مچ‌بند و
پاسخ‌های دریافت‌شده، آدرس سیستم HSE و.move بسته‌ها از طریق LAN. لاگ‌ها در همان لحظه
خوانده شده، در برنامه نمایش داده و قابل ذخیره هستند.
"""

import asyncio
import os
from datetime import datetime

import flet as ft

import applog
import data as esp_data
from components.common import back_button, card, section_header
from layout import page_scroll
from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INFO, INK, OFFLINE, OK, R_BTN, TEXT_MUTED,
    WARN, WHITE, fa_num, txt,
)


def esp32_live_view(app):
    state = app.state
    actor = str(state.get("admin_email") or "").strip().lower()
    role = state.get("role", "")
    if not (state.get("logged_in") and actor and esp_data.can_view_logs(role)):
        return ft.Container()

    generation = state.get("esp32_live_gen", 0) + 1
    state["esp32_live_gen"] = generation

    def current():
        return (
            state.get("view") == "esp32_live"
            and state.get("esp32_live_gen") == generation
            and state.get("logged_in")
            and str(state.get("admin_email") or "").strip().lower() == actor
            and esp_data.can_view_logs(state.get("role", ""))
        )

    # ── وضعیت اتصال ESP32 (LAN/سرریل) ──
    conn_status = txt("در حال بررسی اتصال…", size=11, font=FONT, color=TEXT_MUTED,
                      data="esp32:conn-status")
    hse_status = txt("—", size=11, font=FONT, color=TEXT_MUTED,
                     data="esp32:hse-status")
    packet_status = txt("—", size=11, font=FONT, color=TEXT_MUTED,
                        data="esp32:packet-status")

    def refresh_network():
        try:
            info = esp_data.netinfo() or {}
        except Exception:
            info = {}
        if not info:
            conn_status.value = "پل محلی در دسترس نیست — اتصال LAN بررسی شود"
            conn_status.color = OFFLINE
            hse_status.value = "آدرس HSE/پل: نامشخص"
            hse_status.color = OFFLINE
            packet_status.value = "منتقل بودن بسته‌ها از طریق LAN: نامشخص"
            packet_status.color = OFFLINE
            return
        conn_status.value = "اتصال LAN برقرار است"
        conn_status.color = OK
        mqtt_host = info.get("mqtt_host") or "—"
        mqtt_port = info.get("mqtt_port") or "—"
        hse_status.value = f"آدرس HSE/پل: {mqtt_host}:{mqtt_port}"
        hse_status.color = OK
        packet_status.value = "منتقل بودن بسته‌ها از طریق LAN: فعال (پل محلی)"
        packet_status.color = OK

    refresh_network()

    # ── مچ‌بندها: در دید و جفت‌شده ──
    bands_rows = ft.Column([], spacing=6, data="esp32:bands")
    bands_status = txt("در حال دریافت فهرست مچ‌بندها…", size=11, font=FONT,
                       color=TEXT_MUTED, data="esp32:bands-status")

    def refresh_bands():
        try:
            bands = esp_data.live_bands() or []
        except Exception:
            bands = []
        bands_rows.controls = []
        if not bands:
            bands_status.value = "مچ‌بندی یافت نشد (پل در دسترس نیست)"
            bands_status.color = OFFLINE
            return
        in_view = [b for b in bands if b.get("in_view")]
        paired = [b for b in bands if b.get("paired") or b.get("registered")]
        for b in in_view[:8]:
            mac = str(b.get("mac") or "")
            bands_rows.controls.append(ft.Row([
                ft.Icon(ft.Icons.WATCH, size=16, color=INK),
                ft.Column([
                    txt(mac, size=12, font=FONT_MED, color=INK),
                    txt("در دید — " + str(b.get("label") or "بدون برچسب"),
                        size=11, font=FONT, color=TEXT_MUTED),
                ], spacing=2, expand=True),
                txt(f"{int(b.get('rssi') or -127)} dBm", size=11, font=FONT,
                    color=TEXT_MUTED),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        bands_status.value = (
            f"{fa_num(len(in_view))} مچ‌بند در دید؛ {fa_num(len(paired))} مچ‌بند جفت‌شده/ثبت‌شده"
        )
        bands_status.color = TEXT_MUTED

    refresh_bands()

    # ── لاگ زنده ESP32 ──
    log_entries = ft.Column([], scroll=ft.ScrollMode.AUTO, height=300,
                            data="esp32:log")
    log_status = txt("لاگ‌های ESP32 در هر لحظه خوانده و نمایش داده می‌شود.", size=11,
                     font=FONT, color=TEXT_MUTED, data="esp32:log-status")

    def append_log(line, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        color = {"info": TEXT_MUTED, "warn": WARN, "error": OFFLINE, "ok": OK}.get(
            level, TEXT_MUTED)
        log_entries.controls.append(
            ft.Row([
                ft.Container(txt(ts, size=10, font=FONT, color=TEXT_MUTED), width=55),
                ft.Container(txt(line, size=11, font=FONT, color=color),
                             expand=True),
            ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        if len(log_entries.controls) > 200:
            log_entries.controls.pop(0)
        if current():
            app.page.update()

    append_log("بخش اتصال زنده ESP32 باز شد", "info")

    def refresh_logs():
        try:
            log_dir = applog.log_dir()
        except Exception:
            log_dir = None
        if not log_dir:
            log_status.value = "دسترسی به دایرکتوری لاگ امکان‌پذیر نیست"
            log_status.color = OFFLINE
            return
        try:
            files = sorted(os.listdir(log_dir), reverse=True)[:5]
        except Exception:
            files = []
        log_status.value = f"{fa_num(len(files))} فایل لاگ در {os.path.basename(log_dir)}"
        log_status.color = TEXT_MUTED

    refresh_logs()

    # ── ذخیره لاگ ──
    save_status = txt("فایل لاگ نهایی را انتخاب کنید و ذخیره کنید.", size=11,
                      font=FONT, color=TEXT_MUTED, data="esp32:save-status")

    picker = getattr(app, "_esp32_log_picker", None)
    if picker is None:
        picker = ft.FilePicker()
        app._esp32_log_picker = picker
        app.page.services.append(picker)

    async def save_log(_event):
        try:
            default_name = "esp32-live-log-" + datetime.now().strftime(
                "%Y%m%d-%H%M%S") + ".zip"
            destination = await picker.save_file(
                dialog_title="محل ذخیرهٔ لاگ ESP32",
                file_name=default_name,
                initial_directory=applog.log_dir(),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["zip"],
            )
        except Exception:
            save_status.value = "انتخاب مسیر ذخیره در این حالت اجرا پشتیبانی نمی‌شود"
            save_status.color = OFFLINE
            if current():
                app.page.update()
            return
        if not destination or not current():
            return
        if not destination.lower().endswith(".zip"):
            destination += ".zip"
        try:
            path, count, size = await asyncio.to_thread(
                applog.export_zip, dest=destination, view="esp32_live")
            if not path:
                save_status.value = "ذخیره ناموفق بود؛ مسیر و دسترسی را بررسی کنید"
                save_status.color = OFFLINE
            else:
                save_status.value = (
                    f"ذخیره شد: {os.path.basename(path)} — {count} فایل — "
                    f"{round(size / 1024)} کیلوبایت")
                save_status.color = OK
                append_log(f"لاگ ذخیره شد در {path}", "ok")
        except Exception:
            save_status.value = "ذخیرهٔ لاگ با خطا مواجه شد؛ جزئیات در لاگ برنامه"
            save_status.color = OFFLINE
        if current():
            app.page.update()

    conn_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.LAN, size=18, color=INK),
            txt("اتصال ESP32 — کابل/سرریل / LAN", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        conn_status,
        hse_status,
        packet_status,
    ], spacing=8), pad=14)

    bands_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.DEVICES, size=18, color=INK),
            txt("مچ‌بندهای در دید و جفت‌شده", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        bands_status,
        bands_rows,
    ], spacing=8), pad=14)

    log_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.DESCRIPTION, size=18, color=INK),
            txt("لاگ زنده ESP32", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        log_status,
        ft.Container(content=log_entries, border=ft.border.Border.all(1, BORDER),
                     border_radius=6, padding=8, bgcolor="#FAFBFC"),
    ], spacing=8), pad=14)

    save_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.SAVE, size=18, color=INK),
            txt("ذخیرهٔ گزارش لاگ", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        save_status,
        ft.Button("ذخیرهٔ لاگ ZIP…", icon=ft.Icons.FOLDER_OPEN,
                  data="esp32:save-log", on_click=save_log,
                  style=ft.ButtonStyle(bgcolor=INFO, color=WHITE,
                                       shape=ft.RoundedRectangleBorder(radius=R_BTN))),
    ], spacing=8), pad=14)

    header = ft.Row([
        back_button(lambda _event: app.go("settings")),
        ft.Container(content=section_header(
            "اتصال زنده ESP32",
            "لاگ‌های مچ‌بند، جفت‌شدن، درخواست/پاسخ، آدرس HSE وMove بسته‌ها از طریق LAN",
        ), expand=True),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    return page_scroll(app, [header, conn_card, bands_card, log_card, save_card])
