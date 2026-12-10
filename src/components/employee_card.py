# -*- coding: utf-8 -*-
"""کارت کارکن — بلوک اصلی داشبورد لحظه‌ای."""

import flet as ft

from theme import (
    BORDER, DANGER, DANGER_BG, FONT, FONT_B, FONT_MED, FONT_SB, INFO, INK,
    R_CARD, TEXT_MAIN, TEXT_MUTED, WARN, WHITE, fa_num, txt,
)
from components.common import (ISSUE_LABELS, SHADOW, avatar_circle, clock_text, person_avatar,
                               rel_age, status_chip)
from components.monitoring import monitoring_reason_text

STATUS_ORDER = {"danger": 0, "warn": 1, "ok": 2, "off": 3}


def _vital(icon, color, value, label):
    return ft.Column([
        ft.Row([ft.Icon(icon, size=14, color=color),
                txt(value, size=15, font=FONT_B, color=INK)], spacing=5, tight=True),
        txt(label, size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=2)


def employee_card(emp, on_click):
    status = emp.get("status") or "off"
    name = emp.get("name") or emp.get("mac") or "مچ‌بند ثبت‌نشده"
    danger = status == "danger"
    off = status == "off"
    health = emp.get("health") or {}
    vitals = emp.get("vitals") or {}
    hr = health.get("avg") if health.get("state") == "done" and health.get("n") else None
    hr_old = False
    if hr is None:
        # اندازه‌گیری آخر ناموفق بوده: آخرین ضربان موفق با همان سن نشان داده می‌شود
        ok_hr = emp.get("last_ok_health") or {}
        if ok_hr.get("avg") is not None:
            hr = ok_hr.get("avg")
            hr_old = True
    hr_txt = fa_num(round(hr)) if hr is not None else "—"
    spo2 = vitals.get("spo2")
    spo2_txt = fa_num(spo2) + "٪" if spo2 is not None else "—"
    battery = vitals.get("battery")
    # داده‌های قدیمی‌تر از ۱۵ دقیقه با برچسب «آخرین» نشان داده می‌شوند
    vit_old = (vitals.get("age_s") or 0) > 900
    bat_old = (vitals.get("battery_age_s", vitals.get("age_s")) or 0) > 900
    location = emp.get("location")
    if isinstance(location, dict):
        location = location.get("zone") or location.get("gw")
    location = location or emp.get("zone") or "—"
    seen_text = rel_age(emp.get("last_seen_age_s"))
    last = emp.get("last_presence") or {}
    if not emp.get("present") and last:
        # خارج از دید: آخرین منطقه و ساعت دقیق آخرین حضور نشان داده می‌شود
        location = last.get("zone") or last.get("gw") or "—"
        seen_text = "آخرین حضور " + clock_text(last.get("seen_at"))
    note = " — ".join(str(ISSUE_LABELS.get(i) or i) for i in (emp.get("issues") or []))
    monitor_text = monitoring_reason_text(emp)

    kids = [
        ft.Row([
            person_avatar(emp, r=19,
                          fallback_bg="#F9D2D4" if danger else "#E9EBEE",
                          fg=DANGER if danger else TEXT_MAIN),
            ft.Column([
                txt(name, size=15, font=FONT_SB, color=INK),
                txt(emp.get("dept") or "—", size=11, font=FONT,
                    color=TEXT_MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ], spacing=1, expand=True),
            (txt(monitor_text, size=11, font=FONT, color=TEXT_MUTED, max_lines=2)
             if emp.get("scan_allowed") is False or emp.get("scan_paused")
             else status_chip(status)),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Container(height=2),
        ft.Row([
            _vital(ft.Icons.MONITOR_HEART, DANGER if (hr or 0) >= 110 and not hr_old else TEXT_MAIN,
                   hr_txt, "ضربان (آخرین موفق)" if hr_old else "ضربان"),
            _vital(ft.Icons.AIR, INFO if not off else TEXT_MUTED, spo2_txt,
                   "اکسیژن (آخرین)" if vit_old else "اکسیژن"),
            _vital(ft.Icons.BATTERY_FULL, TEXT_MUTED,
                   fa_num(battery) + "٪" if battery is not None else "—",
                   "باتری (آخرین)" if bat_old else "باتری"),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=0),
        ft.Row([
            ft.Icon(ft.Icons.LOCATION_ON, size=14, color=TEXT_MUTED),
            txt(location, size=12, font=FONT, color=TEXT_MUTED,
                max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True),
            txt(seen_text, size=11, font=FONT, color="#9B9FA3"),
        ], spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER),
    ]

    if danger:
        kids.append(ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.SOS, size=16, color=WHITE),
                txt(note or "نیازمند بررسی", size=12, font=FONT_MED, color=WHITE,
                    expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
            ], spacing=6),
            bgcolor=DANGER, border_radius=8,
            padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        ))
    elif status == "warn":
        kids.append(ft.Row([
            ft.Icon(ft.Icons.ERROR_OUTLINE, size=15, color=WARN),
            txt(note or "نیازمند بررسی", size=12, font=FONT, color=WARN,
                expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
        ], spacing=6))

    return ft.Container(
        content=ft.Column(kids, spacing=8),
        padding=14,
        bgcolor=DANGER_BG if danger else WHITE,
        border=ft.Border.all(1.5 if danger else 1, DANGER if danger else BORDER),
        border_radius=R_CARD,
        shadow=SHADOW,
        data="dashboard:employee",
        on_click=lambda e: on_click(emp["mac"]),
    )
