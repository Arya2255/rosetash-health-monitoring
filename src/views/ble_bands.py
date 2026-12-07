# -*- coding: utf-8 -*-
"""بخش «مچ‌بندهای بلوتوث» — نمایش مچ‌بندهای اطراف، اتصال و خواندن vitalها.

جستجوی مچ‌بندهای اطراف با بلوتوث سیستم، اتصال به مچ‌بند elect شده و دریافت
ضربان قلب، فاصله، اکسیژن خون، باطری و دستور ویبره. هر Vital فقط از منبع واقعی
(پل/گیت‌وی) می‌آید.
"""

import asyncio

import flet as ft

import data as ble_data
from components.common import back_button, card, section_header
from layout import page_scroll
from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INFO, INK, OFFLINE, OK, R_BTN, TEXT_MUTED,
    WARN, WHITE, fa_num, txt,
)


def ble_bands_view(app):
    state = app.state
    actor = str(state.get("admin_email") or "").strip().lower()
    role = state.get("role", "")
    if not (state.get("logged_in") and actor and ble_data.can_view_logs(role)):
        return ft.Container()

    generation = state.get("ble_bands_gen", 0) + 1
    state["ble_bands_gen"] = generation

    def current():
        return (
            state.get("view") == "ble_bands"
            and state.get("ble_bands_gen") == generation
            and state.get("logged_in")
            and str(state.get("admin_email") or "").strip().lower() == actor
            and ble_data.can_view_logs(state.get("role", ""))
        )

    # ── جستجوی مچ‌بندهای اطراف ──
    scan_status = txt("برای جستجو، دانگل بلوتوث کامپیوتر میزبان باید متصل باشد.",
                      size=11, font=FONT, color=TEXT_MUTED, data="ble:scan-status")
    devices_column = ft.Column([], spacing=6, data="ble:devices")
    busy = {"scan": False}

    selected = {"mac": "", "name": ""}

    def set_busy(value):
        scan_btn.disabled = value
        connect_btn.disabled = value or not selected["mac"]
        vibrate_btn.disabled = value or not selected["mac"]

    def show(message, error=False):
        scan_status.value = message
        scan_status.color = OFFLINE if error else TEXT_MUTED
        if current():
            app.page.update()

    async def run_scan(_event):
        if busy["scan"] or not current():
            return
        busy["scan"] = True
        set_busy(True)
        devices_column.controls = []
        show("در حال جستجوی مچ‌بندهای اطراف…")
        app.page.update()
        try:
            ok, result = await asyncio.to_thread(
                ble_data.scan_local_ble, actor=actor)
            if not current():
                return
            if not ok:
                show(str(result), True)
                return
            devices = result or []
            if not devices:
                devices_column.controls = [
                    txt("مچ‌بندی درILED یافت نشد؛ مچ‌بند را روشن و نزدیک نگه دارید",
                        size=12, font=FONT, color=TEXT_MUTED)]
                show("هیچ مچ‌بندی درILED یافت نشد")
                return
            for d in devices:
                mac = str(d.get("mac") or "")
                name = str(d.get("name") or "بدون نام")
                rssi = d.get("rssi")

                def pick(_event, m=mac, n=name):
                    selected["mac"] = m
                    selected["name"] = n
                    set_busy(False)
                    show(f"منتخب شد: {n} — {m}")

                devices_column.controls.append(ft.Row([
                    ft.Icon(ft.Icons.WATCH, size=18, color=INK),
                    ft.Column([
                        txt(name, size=12, font=FONT_MED, color=INK),
                        txt(mac, size=11, font=FONT, color=TEXT_MUTED),
                        txt(f"سیگنال {fa_num(rssi)} dBm"
                            if rssi is not None else "سیگنال: —",
                            size=10.5, font=FONT, color=TEXT_MUTED),
                    ], spacing=2, expand=True),
                    ft.Button("انتخاب", icon=ft.Icons.RADIO_BUTTON_CHECKED,
                              data="ble:pick:" + mac, on_click=pick,
                              style=ft.ButtonStyle(
                                  bgcolor=WHITE, color=INK,
                                  shape=ft.RoundedRectangleBorder(radius=R_BTN),
                                  side=ft.BorderSide(1, BORDER))),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
            show(f"{fa_num(len(devices))} دستگاه بلوتوث پیدا شد؛ یکی را انتخاب کنید")
        except Exception:
            show("جستجوی بلوتوث انجام نشد؛ اتصال برنامه و دانگل را بررسی کنید", True)
        finally:
            if current():
                busy["scan"] = False
                set_busy(False)
                app.page.update()

    scan_btn = ft.Button("جستجوی مچ‌بندهای اطراف",
                         icon=ft.Icons.BLUETOOTH_SEARCHING, data="ble:scan",
                         on_click=run_scan,
                         style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                              shape=ft.RoundedRectangleBorder(
                                                  radius=R_BTN)))

    # ── اتصال و Vitalها ──
    connect_status = txt("یک مچ‌بند را انتخاب کنید و یا اتصال بگیرید.", size=11,
                         font=FONT, color=TEXT_MUTED, data="ble:connect-status")
    hr_val = txt("—", size=14, font=FONT_B, color=INK, data="ble:hr")
    spo2_val = txt("—", size=14, font=FONT_B, color=INK, data="ble:spo2")
    bat_val = txt("—", size=14, font=FONT_B, color=INK, data="ble:battery")
    dist_val = txt("—", size=14, font=FONT_B, color=INK, data="ble:distance")

    async def connect_and_read(_event):
        if not selected["mac"] or not current():
            return
        show(f"در حال اتصال به {selected['name']} — {selected['mac']}…")
        app.page.update()
        try:
            ok, info = await asyncio.to_thread(
                ble_data.gateway_diagnostic, actor=actor, action="probe",
                gw="", mac=selected["mac"])
            if not current():
                return
            if not ok:
                connect_status.value = str(info)
                connect_status.color = OFFLINE
                return
            if info.get("connected") is True:
                bat = info.get("battery")
                bat_val.value = str(bat) + "%" if isinstance(bat, int) else "—"
                connect_status.value = (
                    f"اتصال موفق به {selected['mac']}؛ باتری {bat_val.value}")
                connect_status.color = OK
            else:
                connect_status.value = (
                    "اتصال برقرار نشد؛ مچ‌بند را نزدیک و آزاد نگه دارید")
                connect_status.color = OFFLINE
            refresh_vitals()
        except Exception:
            connect_status.value = "اتصال انجام نشد؛ پل را بررسی کنید"
            connect_status.color = OFFLINE
        if current():
            app.page.update()

    # heartbeat / spo2 / distance از live_status (سلامت پل)
    vitals_status = txt("رصد vitalها هر چند ثانیه از پل.", size=11, font=FONT,
                        color=TEXT_MUTED, data="ble:vitals-status")

    def refresh_vitals():
        try:
            doc = ble_data.live_status(force=True) or {}
        except Exception:
            doc = {}
        health = (doc.get("health") or []) if isinstance(doc, dict) else []
        found = False
        for h in health:
            if str(h.get("mac") or "").lower() == selected["mac"]:
                hr = h.get("hr")
                spo2 = h.get("spo2")
                dist = h.get("distance")
                hr_val.value = str(hr) if isinstance(hr, (int, float)) else "—"
                spo2_val.value = (str(spo2) + "%"
                                  if isinstance(spo2, (int, float)) else "—")
                dist_val.value = (str(dist) + " cm"
                                  if isinstance(dist, (int, float)) else "—")
                found = True
                break
        if not found and selected["mac"]:
            hr_val.value = spo2_val.value = bat_val.value = dist_val.value = "—"
            vitals_status.value = (
                "دادهٔ vital برای مچ‌بندی انتخاب شده در پل ثبت نشده است")
        if current():
            app.page.update()

    # ── ویبره ──
    vibrate_status = txt("—", size=11, font=FONT, color=TEXT_MUTED,
                         data="ble:vibrate-status")

    async def send_vibrate(_event):
        if not selected["mac"] or not current():
            return
        try:
            ok, message = await asyncio.to_thread(
                ble_data.send_vibrate, selected["mac"])
            vibrate_status.value = message or (
                "دستور ویبره ارسال شد" if ok else "ارسال ناموفق")
            vibrate_status.color = OK if ok else OFFLINE
        except Exception:
            vibrate_status.value = "درخواست ویبرة انجام نشد"
            vibrate_status.color = OFFLINE
        if current():
            app.page.update()

    connect_btn = ft.Button("اتصال و خواندن باتری",
                            icon=ft.Icons.BATTERY_FULL, data="ble:connect",
                            on_click=connect_and_read, disabled=True,
                            style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                                 shape=ft.RoundedRectangleBorder(
                                                     radius=R_BTN)))
    vibrate_btn = ft.Button("ویبره", icon=ft.Icons.VIBRATION, data="ble:vibrate",
                            on_click=send_vibrate, disabled=True,
                            style=ft.ButtonStyle(bgcolor=WHITE, color=INK,
                                                 shape=ft.RoundedRectangleBorder(
                                                     radius=R_BTN),
                                                 side=ft.BorderSide(1, BORDER)))

    scan_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.BLUETOOTH_SEARCHING, size=18, color=INK),
            txt("مچ‌بندهای اطراف (بلوتوث سیستم)", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        scan_status,
        scan_btn,
        devices_column,
    ], spacing=8), pad=14)

    connect_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.BLUETOOTH_CONNECTED, size=18, color=INK),
            txt("اتصال و خواندن vitalها", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        connect_status,
        ft.Row([
            ft.Column([txt("ضربان قلب", size=11, font=FONT, color=TEXT_MUTED),
                       hr_val], spacing=2),
            ft.Column([txt("فاصله", size=11, font=FONT, color=TEXT_MUTED),
                       dist_val], spacing=2),
            ft.Column([txt("اکسیژن خون", size=11, font=FONT, color=TEXT_MUTED),
                       spo2_val], spacing=2),
            ft.Column([txt("باتری", size=11, font=FONT, color=TEXT_MUTED),
                       bat_val], spacing=2),
        ], spacing=12, wrap=True),
        vitals_status,
    ], spacing=8), pad=14)

    action_card = card(ft.Column([
        ft.Row([
            ft.Icon(ft.Icons.PHONE_ANDROID, size=18, color=INK),
            txt("اقدامات", size=14, font=FONT_B, color=INK),
        ], spacing=8),
        ft.Row([
            connect_btn,
            vibrate_btn,
        ], spacing=10, wrap=True),
        vibrate_status,
    ], spacing=8), pad=14)

    header = ft.Row([
        back_button(lambda _event: app.go("settings")),
        ft.Container(content=section_header(
            "مچ‌بندهای بلوتوث",
            "مچ‌بندهای اطراف، اتصال، ضربان قلب، فاصله، اکسیژن خون، باطری و ویبره",
        ), expand=True),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    return page_scroll(app, [header, scan_card, connect_card, action_card])
