# -*- coding: utf-8 -*-
"""کارت کارکن — بلوک اصلی داشبورد لحظه‌ای.

کارت یک بار ساخته می‌شود و در تازه‌سازی‌های بعدی «درجا» به‌روز می‌شود:
عکس پروفایل هیچ‌وقت دوباره ساخته نمی‌شود و فقط متن‌ها و چیپ وضعیت عوض می‌شوند؛
برای همین لحظه‌ای سفید شدن عکس در تازه‌سازی رخ نمی‌دهد.
"""

import flet as ft

from theme import (
    BORDER, DANGER, DANGER_BG, FONT, FONT_B, FONT_MED, FONT_SB, INFO, INK,
    R_CARD, TEXT_MAIN, TEXT_MUTED, WARN, WHITE, fa_num, txt,
)
from components.common import (ISSUE_LABELS, SHADOW, avatar_circle, clock_text, person_avatar,
                               rel_age, status_chip)
from components.monitoring import monitoring_reason_text
from data import photo_src

STATUS_ORDER = {"danger": 0, "warn": 1, "ok": 2, "off": 3}


def seen_text_for(emp):
    """متن «آخرین دیده‌شدن» کارت؛ جدا از کارت تا تازه‌سازی فقط همین متن را عوض کند."""
    last = emp.get("last_presence") or {}
    if not emp.get("present") and last:
        return "آخرین حضور " + clock_text(last.get("seen_at"))
    return rel_age(emp.get("last_seen_age_s"))


def _hr_value(emp):
    """ضربان نمایشی کارت — اندازه‌گیری موفق آخر یا آخرین موفق قبلی با رنگ کهنه."""
    health = emp.get("health") or {}
    hr = health.get("avg") if health.get("state") == "done" and health.get("n") else None
    hr_old = False
    if hr is None:
        # اندازه‌گیری آخر ناموفق بوده: آخرین ضربان موفق با همان سن نشان داده می‌شود
        ok_hr = emp.get("last_ok_health") or {}
        if ok_hr.get("avg") is not None:
            hr = ok_hr.get("avg")
            hr_old = True
    return hr, hr_old


def _vital(icon, color, value, label):
    """ستون آمارهٔ حیاتی — کنترل‌ها برگردانده می‌شوند تا به‌روزرسانی درجا ممکن باشد."""
    ico = ft.Icon(icon, size=14, color=color)
    val = txt(value, size=15, font=FONT_B, color=INK)
    col = ft.Column([
        ft.Row([ico, val], spacing=5, tight=True),
        txt(label, size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=2)
    return col, ico, val


def employee_card(emp, on_click):
    """کارت کارکن را می‌سازد و تابع به‌روزرسانی درجا را روی خودش نگه می‌دارد.

    بعد از ساخت، داشبورد با «card_ctl._apply(emp_new)» فقط متن‌های تغییر کرده
    را عوض می‌کند؛ عکس پروفایل و اسکلت کارت دست نمی‌خورد.
    """
    status = emp.get("status") or "off"
    danger = status == "danger"
    off = status == "off"

    # ── عکس پروفایل: یک بار ساخته می‌شود؛ فقط با تغییر واقعی عکس جابه‌جا می‌شود
    photo_state = {"url": photo_src(emp)}
    avatar_slot = ft.Container(
        content=person_avatar(emp, r=19,
                              fallback_bg="#F9D2D4" if danger else "#E9EBEE",
                              fg=DANGER if danger else TEXT_MAIN),
    )

    name_txt = txt(emp.get("name") or emp.get("mac") or "مچ‌بند ثبت‌نشده",
                   size=15, font=FONT_SB, color=INK)
    dept_txt = txt(emp.get("dept") or "—", size=11, font=FONT,
                   color=TEXT_MUTED, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)

    # ── چیپ وضعیت: محتوایش فقط وقتی وضعیت عوض شد جابه‌جا می‌شود
    chip_slot = ft.Container()

    hr, hr_old = _hr_value(emp)
    hr_col, hr_ico, hr_val = _vital(
        ft.Icons.MONITOR_HEART, DANGER if (hr or 0) >= 110 and not hr_old else TEXT_MAIN,
        fa_num(round(hr)) if hr is not None else "—", "ضربان")
    # نمایش اکسیژن: مقدار زیر ۹۲ روی کارت نشان داده نمی‌شود و همان مقدار
    # قابل‌نمایش قبلی می‌ماند (spo2_display از پل)؛ هشدارها دست‌نخورده‌اند.
    spo2 = (emp.get("spo2_display") if "spo2_display" in emp
            else (emp.get("vitals") or {}).get("spo2"))
    spo2_col, spo2_ico, spo2_val = _vital(
        ft.Icons.AIR, INFO if not off else TEXT_MUTED,
        fa_num(spo2) + "٪" if spo2 is not None else "—", "اکسیژن")
    battery = (emp.get("vitals") or {}).get("battery")
    bat_col, bat_ico, bat_val = _vital(
        ft.Icons.BATTERY_FULL, TEXT_MUTED,
        fa_num(battery) + "٪" if battery is not None else "—", "باتری")

    loc_txt = txt("—", size=12, font=FONT, color=TEXT_MUTED,
                  max_lines=1, overflow=ft.TextOverflow.ELLIPSIS, expand=True)
    seen_txt = txt(seen_text_for(emp), size=11, font=FONT, color="#9B9FA3", data="emp:seen")

    # ── نوار پیام (اضطراری/هشدار) — محتوایش درجا عوض می‌شود
    note_slot = ft.Container()

    kids = [
        ft.Row([
            avatar_slot,
            ft.Column([name_txt, dept_txt], spacing=1, expand=True),
            chip_slot,
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Container(height=2),
        ft.Row([hr_col, spo2_col, bat_col],
               alignment=ft.MainAxisAlignment.SPACE_BETWEEN, spacing=0),
        ft.Row([
            ft.Icon(ft.Icons.LOCATION_ON, size=14, color=TEXT_MUTED),
            loc_txt,
            seen_txt,
        ], spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        note_slot,
    ]

    card_ctl = ft.Container(
        content=ft.Column(kids, spacing=8),
        padding=14,
        bgcolor=DANGER_BG if danger else WHITE,
        border=ft.Border.all(1.5 if danger else 1, DANGER if danger else BORDER),
        border_radius=R_CARD,
        shadow=SHADOW,
        data="dashboard:employee",
        on_click=lambda e: on_click(emp["mac"]),
    )

    def apply(new_emp):
        """کارت را درجا با دادهٔ تازه هم‌گام می‌کند — بدون ساختن دوبارهٔ عکس."""
        st = new_emp.get("status") or "off"
        dg = st == "danger"
        of = st == "off"
        name = new_emp.get("name") or new_emp.get("mac") or "مچ‌بند ثبت‌نشده"

        # اسکلت و پس‌زمینهٔ کارت
        card_ctl.bgcolor = DANGER_BG if dg else WHITE
        card_ctl.border = ft.Border.all(1.5 if dg else 1, DANGER if dg else BORDER)

        # عکس پروفایل — فقط وقتی عکس واقعاً عوض شده باشد
        url = photo_src(new_emp)
        if url != photo_state["url"]:
            photo_state["url"] = url
            avatar_slot.content = person_avatar(
                new_emp, r=19,
                fallback_bg="#F9D2D4" if dg else "#E9EBEE",
                fg=DANGER if dg else TEXT_MAIN)

        name_txt.value = name
        dept_txt.value = new_emp.get("dept") or "—"

        # چیپ وضعیت یا متن پایش
        if new_emp.get("scan_allowed") is False or new_emp.get("scan_paused"):
            chip_slot.content = txt(monitoring_reason_text(new_emp), size=11,
                                    font=FONT, color=TEXT_MUTED, max_lines=2)
        elif chip_state.get("v") != st:
            chip_slot.content = status_chip(st)
        chip_state["v"] = st

        # آماره‌های حیاتی
        hr_v, hr_o = _hr_value(new_emp)
        hr_ico.color = DANGER if (hr_v or 0) >= 110 and not hr_o else TEXT_MAIN
        hr_val.value = fa_num(round(hr_v)) if hr_v is not None else "—"
        sp = (new_emp.get("spo2_display") if "spo2_display" in new_emp
              else (new_emp.get("vitals") or {}).get("spo2"))
        spo2_ico.color = INFO if not of else TEXT_MUTED
        spo2_val.value = fa_num(sp) + "٪" if sp is not None else "—"
        bat = (new_emp.get("vitals") or {}).get("battery")
        bat_val.value = fa_num(bat) + "٪" if bat is not None else "—"

        # محل و «آخرین دیده‌شدن»
        location = new_emp.get("location")
        if isinstance(location, dict):
            location = location.get("zone") or location.get("gw")
        location = location or new_emp.get("zone") or "—"
        last = new_emp.get("last_presence") or {}
        if not new_emp.get("present") and last:
            location = last.get("zone") or last.get("gw") or "—"
        loc_txt.value = location
        seen_txt.value = seen_text_for(new_emp)

        # نوار پیام — فقط وقتی متن یا وضعیت عوض شد محتوای تازه می‌گیرد
        note = " — ".join(str(ISSUE_LABELS.get(i) or i) for i in (new_emp.get("issues") or []))
        key = (st, note)
        if note_state.get("v") != key:
            note_state["v"] = key
            if dg:
                note_slot.visible = True
                note_slot.bgcolor = DANGER
                note_slot.border_radius = 8
                note_slot.padding = ft.Padding.symmetric(horizontal=10, vertical=6)
                note_slot.content = ft.Row([
                    ft.Icon(ft.Icons.SOS, size=16, color=WHITE),
                    txt(note or "نیازمند بررسی", size=12, font=FONT_MED, color=WHITE,
                        expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6)
            elif st == "warn":
                note_slot.visible = True
                note_slot.bgcolor = None
                note_slot.border_radius = None
                note_slot.padding = None
                note_slot.content = ft.Row([
                    ft.Icon(ft.Icons.ERROR_OUTLINE, size=15, color=WARN),
                    txt(note or "نیازمند بررسی", size=12, font=FONT, color=WARN,
                        expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ], spacing=6)
            else:
                note_slot.visible = False
                note_slot.content = None

    chip_state = {"v": None}
    note_state = {"v": None}
    card_ctl._apply = apply
    apply(emp)
    return card_ctl
