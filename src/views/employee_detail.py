# -*- coding: utf-8 -*-
"""پروفایل کارکن — دو مسیر داده:

مسیر زنده (فاز ۲): کارکن واقعی دفتر پل — شناسه، مک مچ‌بند است؛ فقط دادهٔ
واقعی (وضعیت، حیاتی‌ها، حضور، نمودار آخرین پنجرهٔ سلامت) نمایش داده
می‌شود و بخش‌های هنوز بدون داده، کارت توضیح صادقانه می‌گیرند.

مسیر نمایشی با شناسهٔ عددی فقط در ROZTASH_DEMO_MODE=1 فعال است.
"""

import asyncio
import time

import flet as ft

from theme import (
    BORDER, DANGER, DANGER_BG, FONT, FONT_B, FONT_MED, FONT_SB, INK, OFFLINE,
    OK, R_BTN, R_CARD, TEXT_MAIN, TEXT_MUTED, WARN, WHITE, fa_hours, fa_num, txt,
)
from data import EMPLOYEES, WEEK_HOURS, ZONE_COLORS, live_employees, live_status, send_vibrate, send_measure
from layout import flow, is_phone, table_scroll
from components.common import (
    ISSUE_LABELS, att_chip, avatar_circle, back_button, card, kv_row,
    mini_caption, person_avatar, rel_age, rssi_quality, status_chip,
)
from components.employee_form import open_delete_confirm, open_employee_form
from components.monitoring import monitoring_reason_text
from components.sidebar import ensure_profile_origin

BAR_BLUE = "#8FB4DE"
BAR_EMPTY = "#E3E5E8"

_MEASUREMENT_PENDING = {
    "pending": "فرمان فرستاده شد؛ در انتظار پاسخ گیت‌وی…",
    "queued": "درخواست در صف گیت‌وی است…",
    "started": "مچ‌بند در حال اندازه‌گیری ضربان است…",
    "started_spo2": "مچ‌بند در حال اندازه‌گیری اکسیژن خون است…",
}
_MEASUREMENT_ERRORS = {
    "off_duty_unseen_or_policy": "گیت‌وی مچ‌بند را نمی‌بیند یا هنوز مجوز اندازه‌گیری را دریافت نکرده است",
    "policy_revoked": "مجوز پایش هنگام درخواست پایان یافت",
    "manual_measure_queue_busy": "گیت‌وی درگیر درخواست دیگری است؛ کمی بعد دوباره تلاش کنید",
    "command_expired": "مهلت اجرای درخواست روی گیت‌وی پایان یافت",
    "no_hr_samples": "ضربان معتبری دریافت نشد؛ مچ‌بند را روی دست و نزدیک گیت‌وی نگه دارید",
    "no_spo2_samples": "اکسیژن خون معتبری دریافت نشد؛ مچ‌بند را روی دست و نزدیک گیت‌وی نگه دارید",
    "health_job_failed": "اندازه‌گیری مچ‌بند ناموفق بود؛ اتصال ساعت به برنامهٔ گوشی را بررسی کنید",
    "job_could_not_start": "گیت‌وی نتوانست اندازه‌گیری را شروع کند",
    "publish failed": "فرمان به پیام‌رسان محلی نرسید",
}

# وارد دستی اکسیژن خون — مقدار تایپ‌شده توسط مدیر (یا وقتی مچ‌بند در دسترس نباشد)
_manual_spo2: dict[str, int | None] = {}


def _find(emp_id):
    return next((e for e in EMPLOYEES if e["id"] == emp_id), None)


def _hr_chart(series):
    if all(v is None for v in series):
        return ft.Container(
            height=140, alignment=ft.alignment.Alignment(0, 0),
            content=txt("دستگاهی متصل نیست — داده‌ای برای نمایش وجود ندارد",
                        size=13, font=FONT, color=TEXT_MUTED),
        )
    bars = []
    for v in series:
        if v is None:
            bars.append(ft.Container(width=9, height=6, bgcolor=BAR_EMPTY, border_radius=2))
            continue
        h = int(8 + (min(v, 150) / 150) * 125)
        color = DANGER if v >= 110 else BAR_BLUE
        bars.append(ft.Container(
            width=9, height=h, bgcolor=color,
            border_radius=ft.BorderRadius.only(top_left=3, top_right=3),
        ))
    return ft.Container(
        height=140, alignment=ft.Alignment.BOTTOM_LEFT,
        content=ft.Row(bars, spacing=4, vertical_alignment=ft.CrossAxisAlignment.END),
    )


def _vital_card(label, value, unit, sub, icon, color, icon_bg):
    return card(ft.Column([
        ft.Row([
            ft.Container(content=ft.Icon(icon, size=18, color=color),
                         bgcolor=icon_bg, border_radius=10,
                         padding=ft.Padding.all(8)),
            ft.Container(expand=True),
            txt(label, size=13, font=FONT_MED, color=TEXT_MUTED),
        ]),
        ft.Row([
            txt(value, size=28, font=FONT, color=INK),
            txt(unit, size=13, font=FONT, color=TEXT_MUTED),
        ], spacing=4, vertical_alignment=ft.CrossAxisAlignment.END),
        txt(sub, size=12, font=FONT, color=TEXT_MUTED),
    ], spacing=8), pad=16)


# ═══════════ مسیر زنده — کارکن واقعی دفتر پل (فاز ۲) ═══════════


def _live_detail(app, mac):
    """پروفایل کارکن متصل به پل — فقط دادهٔ واقعی.

    شناسه، مک مچ‌بند است. بخش‌هایی که هنوز دادهٔ واقعی ندارند (تاریخچهٔ
    حضور و ساعات کار) با کارت توضیح نشان داده می‌شوند، نه دادهٔ نمایشی.
    """
    state = app.state
    mac = str(mac).strip().lower()
    gen = state.get("empd_gen", 0) + 1
    state["empd_gen"] = gen

    def _find_emp(doc):
        for e in doc or []:
            if e.get("mac") == mac:
                return e
        return None

    doc = live_employees()
    emp0 = _find_emp(doc)
    current_emp = {"value": emp0}

    # ── حالت‌های خاص: پل قطع است یا کارکن در دفتر نیست ──
    if emp0 is None:
        msg = ("پل محلی در دسترس نیست — اتصال را بررسی کن"
               if doc is None else "این کارکن در دفتر بخش «کارکنان» نیست")
        return ft.Column([
            card(ft.Row([
                back_button(lambda e: app.go(state.get("back_to", "employees"))),
                txt(msg, size=14, font=FONT_MED, color=TEXT_MUTED, expand=True),
                ft.TextButton("تلاش دوباره", on_click=lambda e: app.render()),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)),
        ], spacing=14, expand=True)

    # ── کنترل‌های مرجع — هر ۲ ثانیه از دادهٔ تازه به‌روز می‌شوند ──
    name_v = txt(emp0.get("name") or "مچ‌بند ثبت‌نشده", size=20,
                 font=FONT_B, color=INK)
    sub_v = txt("", size=12, font=FONT, color=TEXT_MUTED)
    avatar_holder = ft.Container(content=avatar_circle(emp0.get("name") or "؟", r=27))
    status_holder = ft.Container(content=status_chip(emp0.get("status") or "off"))
    band_cap_txt = txt(f"مچ‌بند {mac}", size=12, font=FONT, color=TEXT_MUTED)
    band_cap = ft.Row([ft.Icon(ft.Icons.WATCH, size=15, color=TEXT_MUTED),
                       band_cap_txt], spacing=5, tight=True,
                      vertical_alignment=ft.CrossAxisAlignment.CENTER)

    bat_txt = txt("باتری —", size=12, font=FONT, color=TEXT_MUTED)
    sig_txt = txt("سیگنال —", size=12, font=FONT, color=TEXT_MUTED)

    def _cap(icon, ctrl):
        return ft.Row([ft.Icon(icon, size=15, color=TEXT_MUTED), ctrl],
                      spacing=5, tight=True,
                      vertical_alignment=ft.CrossAxisAlignment.CENTER)

    header = card(ft.Row([
        back_button(lambda e: app.go(state.get("back_to", "employees"))),
        avatar_holder,
        ft.Column([
            name_v,
            sub_v,
            ft.Row([band_cap,
                    _cap(ft.Icons.BATTERY_FULL, bat_txt),
                    _cap(ft.Icons.WIFI, sig_txt)], spacing=14,
                   wrap=True, run_spacing=6),
        ], spacing=3, expand=True),
        status_holder,
    ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER), pad=18)

    # ── اقدام‌ها + چیپ اتصال ──
    conn_dot = ft.Container(width=8, height=8, border_radius=4, bgcolor=OK)
    conn_txt = txt("دریافت زنده از پل", size=12, font=FONT_MED, color=OK)
    conn_chip = ft.Container(
        content=ft.Row([conn_dot, conn_txt], spacing=6, tight=True),
        bgcolor="#E6F4EB", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=12, vertical=5),
    )

    def _on_vibrate(e):
        ok, msg = send_vibrate(mac)
        if ok:
            d = live_status() or {}
            gws = d.get("gateways") or []
            if gws and not any(g.get("online") for g in gws):
                msg = "فرمان رفت، ولی گیت‌وی آفلاین است — به مچ‌بند نمی‌رسد"
        app.snack(msg if ok else f"لرزاندن نرسید — {msg}")

    measure_feedback = txt("", size=12, font=FONT, color=TEXT_MUTED,
                           data="employee:measure-feedback")
    measurement_busy = False
    awaiting_until = 0.0
    last_report = None

    def _measurement_active():
        return (state.get("view") == "employee" and state.get("emp") == mac
                and state.get("empd_gen") == gen)

    def _measurement_allowed(employee):
        return bool(employee and employee.get("registered") and employee.get("scan_allowed")
                    and not employee.get("scan_paused") and state.get("logged_in")
                    and state.get("admin_email"))

    def _apply_measurement(employee):
        nonlocal awaiting_until, last_report
        allowed = _measurement_allowed(employee)
        report = (employee.get("manual_measurement") or {}) if allowed else {}
        status = report.get("status")
        signature = (report.get("request_id"), status, report.get("updated_at"))
        if not allowed and employee is not None:
            awaiting_until = 0.0
            last_report = None
            measure_feedback.value = (monitoring_reason_text(employee)
                                      if employee.get("registered") else "")
            measure_feedback.color = TEXT_MUTED
        elif not measurement_busy and status and signature != last_report:
            last_report = signature
            awaiting_until = 0.0
            bpm = report.get("bpm")
            spo2 = report.get("spo2")
            vt = report.get("vitals_type", "hr")
            if status in _MEASUREMENT_PENDING:
                measure_feedback.value = _MEASUREMENT_PENDING.get(status,
                    _MEASUREMENT_PENDING.get("started_spo2" if vt == "spo2" else "started"))
                measure_feedback.color = TEXT_MUTED
            elif status == "done":
                if vt == "spo2" and type(spo2) in (int, float) and 70 <= spo2 <= 100:
                    measure_feedback.value = f"نتیجهٔ اندازه‌گیری دستی: اکسیژن خون {fa_num(spo2)}٪"
                    measure_feedback.color = OK
                elif type(bpm) in (int, float) and 30 <= bpm <= 240:
                    measure_feedback.value = f"نتیجهٔ اندازه‌گیری دستی: {fa_num(round(bpm))} ضربه در دقیقه"
                    measure_feedback.color = OK
                else:
                    measure_feedback.value = (
                        "در مهلت تعیین‌شده نتیجه‌ای از گیت‌وی نرسید" if status == "timeout"
                        else _MEASUREMENT_ERRORS.get(report.get("detail"), "اندازه‌گیری دستی ناموفق بود"))
                    measure_feedback.color = DANGER
            else:
                measure_feedback.value = (
                    "در مهلت تعیین‌شده نتیجه‌ای از گیت‌وی نرسید" if status == "timeout"
                    else _MEASUREMENT_ERRORS.get(report.get("detail"), "اندازه‌گیری دستی ناموفق بود"))
                measure_feedback.color = DANGER
        elif awaiting_until and time.monotonic() >= awaiting_until:
            awaiting_until = 0.0
            measure_feedback.value = "در مهلت تعیین‌شده نتیجه‌ای از گیت‌وی نرسید"
            measure_feedback.color = DANGER
        pending_statuses = set(_MEASUREMENT_PENDING.keys()) | {"started_spo2"}
        btn_measure.disabled = not allowed or measurement_busy or bool(awaiting_until) or status in pending_statuses
        btn_measure_spo2.disabled = not allowed or measurement_busy or bool(awaiting_until) or status in pending_statuses

    async def _send_measurement(actor, vitals_type="hr", next_vitals_type=None):
        nonlocal measurement_busy, awaiting_until
        if not _measurement_active() or state.get("admin_email") != actor:
            return
        from data import send_measure

        type_label = "اکسیژن خون" if vitals_type == "spo2" else "ضربان قلب"
        try:
            ok, message = await asyncio.to_thread(send_measure, mac, actor=actor, vitals_type=vitals_type)
        except Exception:
            ok, message = False, "پل به درخواست اندازه‌گیری پاسخ نداد"
        if not _measurement_active() or state.get("admin_email") != actor:
            return
        measure_feedback.value = message or (
            f"درخواست اندازه‌گیری {type_label} پذیرفته شد؛ منتظر دریافت داده هستیم"
            if ok else f"درخواست اندازه‌گیری {type_label} رد شد")
        measure_feedback.color = TEXT_MUTED if ok else DANGER
        try:
            app.page.update()
        except RuntimeError:
            return

        if next_vitals_type:
            # با هر بار پایش ضربان قلب، اکسیژن خون هم پایش شود
            if not ok:
                measurement_busy = False
                btn_measure.disabled = False
                btn_measure_spo2.disabled = False
                _apply_measurement(current_emp["value"])
                try:
                    app.page.update()
                except RuntimeError:
                    return
            await _send_measurement(actor, next_vitals_type)
            return

        awaiting_until = time.monotonic() + 125 if ok else 0.0
        measurement_busy = False
        btn_measure.disabled = False
        btn_measure_spo2.disabled = False
        _apply_measurement(current_emp["value"])
        try:
            app.page.update()
        except RuntimeError:
            return

    def _on_measure(e):
        nonlocal measurement_busy
        if not _measurement_active() or measurement_busy or awaiting_until:
            return
        employee = current_emp["value"] or {}
        if not employee.get("registered"):
            measure_feedback.value = "این مچ‌بند به کارکن ثبت‌شده‌ای تخصیص ندارد"
            measure_feedback.color = DANGER
            app.page.update()
            return
        if not employee.get("scan_allowed") or employee.get("scan_paused"):
            measure_feedback.value = monitoring_reason_text(employee) or "پایش در حال حاضر مجاز نیست"
            measure_feedback.color = TEXT_MUTED
            app.page.update()
            return
        if not _measurement_allowed(employee) or (employee.get("manual_measurement") or {}).get("status") in _MEASUREMENT_PENDING:
            return
        measurement_busy = True
        btn_measure.disabled = True
        btn_measure_spo2.disabled = True
        measure_feedback.value = "درخواست اندازه‌گیری ضربان قلب و اکسیژن خون در حال ارسال…"
        measure_feedback.color = TEXT_MUTED
        app.page.update()
        if hasattr(app.page, "run_task"):
            app.page.run_task(_send_measurement, state["admin_email"], "hr", "spo2")
        else:
            measurement_busy = False
            btn_measure.disabled = False
            measure_feedback.value = "ارسال غیرهم‌زمان در این نما در دسترس نیست"
            app.page.update()

    def _on_measure_spo2(e):
        nonlocal measurement_busy
        if not _measurement_active() or measurement_busy or awaiting_until:
            return
        employee = current_emp["value"] or {}
        if not employee.get("registered"):
            measure_feedback.value = "این مچ‌بند به کارکن ثبت‌شده‌ای تخصیص ندارد"
            measure_feedback.color = DANGER
            app.page.update()
            return
        if not employee.get("scan_allowed") or employee.get("scan_paused"):
            measure_feedback.value = monitoring_reason_text(employee) or "پایش در حال حاضر مجاز نیست"
            measure_feedback.color = TEXT_MUTED
            app.page.update()
            return
        if not _measurement_allowed(employee) or (employee.get("manual_measurement") or {}).get("status") in _MEASUREMENT_PENDING:
            return
        measurement_busy = True
        btn_measure_spo2.disabled = True
        measure_feedback.value = "درخواست اندازه‌گیری اکسیژن خون در حال ارسال…"
        measure_feedback.color = TEXT_MUTED
        app.page.update()
        if hasattr(app.page, "run_task"):
            app.page.run_task(_send_measurement, state["admin_email"], "spo2")
        else:
            measurement_busy = False
            btn_measure_spo2.disabled = False
            measure_feedback.value = "ارسال غیرهم‌زمان در این نما در دسترس نیست"
            app.page.update()

    def _open_edit(e):
        cur = _find_emp(live_employees()) or emp0
        open_employee_form(app, emp=cur, on_saved=_refresh_now)

    def _open_delete(e):
        cur = _find_emp(live_employees()) or emp0
        open_delete_confirm(app, cur, on_done=lambda: app.go("employees"))

    edit_btn = ft.OutlinedButton("ویرایش", icon=ft.Icons.EDIT, height=40,
                                 on_click=_open_edit,
                                 style=ft.ButtonStyle(color=INK,
                                                      shape=ft.RoundedRectangleBorder(radius=R_BTN)))
    del_btn = ft.OutlinedButton("حذف کارکن", icon=ft.Icons.PERSON_REMOVE, height=40,
                                on_click=_open_delete,
                                visible=bool(emp0.get("registered")),
                                style=ft.ButtonStyle(color=DANGER,
                                                     shape=ft.RoundedRectangleBorder(radius=R_BTN)))

    btn_vib = ft.Button("لرزاندن مچ‌بند", icon=ft.Icons.VIBRATION, height=40,
                        on_click=_on_vibrate,
                        style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                             shape=ft.RoundedRectangleBorder(radius=R_BTN)))
    btn_measure = ft.Button(
        "اندازه‌گیری دستی ضربان", icon=ft.Icons.MONITOR_HEART, height=40,
        disabled=not bool(emp0.get("registered") and emp0.get("scan_allowed")
                          and not emp0.get("scan_paused")),
        on_click=_on_measure, data="employee:measure_hr",
        style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                             shape=ft.RoundedRectangleBorder(radius=R_BTN)),
    )
    btn_measure_spo2 = ft.Button(
        "اندازه‌گیری دستی اکسیژن خون", icon=ft.Icons.WATER_DROP, height=40,
        disabled=not bool(emp0.get("registered") and emp0.get("scan_allowed")
                          and not emp0.get("scan_paused")),
        on_click=_on_measure_spo2, data="employee:measure_spo2",
        style=ft.ButtonStyle(bgcolor="#1A5FB4", color=WHITE,
                             shape=ft.RoundedRectangleBorder(radius=R_BTN)),
    )
    # ── ورود دستی اکسیژن خون — مقدارỉ تایپ‌شده توسط مدیر ──
    spo2_manual_input = ft.TextField(
        label="اكسيژن خون (٪)",
        hint_text="مقدار ۷۰ تا ۱۰۰",
        width=140,
        input_filter=ft.InputFilter(
            allow=True,
            regex_string=r"[0-9]*",
            replacement_string=""
        ),
        on_submit=lambda e: _on_manual_spo2(),
    )

    def _on_manual_spo2():
        """ذخیرهٔ مقدار دستی اکسیژن خون و نمایش فوری."""
        raw = (spo2_manual_input.value or "").strip()
        if not raw:
            return
        try:
            val = int(raw)
        except ValueError:
            measure_feedback.value = "مقدار معتبر نیست (عدد ۷۰–۱۰۰)"
            measure_feedback.color = DANGER
            app.page.update()
            return
        if val < 70 or val > 100:
            measure_feedback.value = "مقدار خارج از بازهٔ ۷۰–۱۰۰٪ است"
            measure_feedback.color = DANGER
            app.page.update()
            return
        _manual_spo2[mac] = val
        spo2_manual_input.value = ""
        measure_feedback.value = f"اکسیژن خون دستی ثبت شد: {fa_num(val)}٪"
        measure_feedback.color = OK
        try:
            app.page.update()
        except RuntimeError:
            pass

    btn_manual_spo2 = ft.Button(
        "ثبت دستی", icon=ft.Icons.SAVE, height=40,
        on_click=lambda e: _on_manual_spo2(),
        style=ft.ButtonStyle(bgcolor="#2E7D32", color=WHITE,
                             shape=ft.RoundedRectangleBorder(radius=R_BTN)),
    )

    if is_phone(app):
        # موبایل: دکمه‌ها زیر هم — چیپ اتصال در ردیف خودش
        actions = card(ft.Column([
            ft.Row([conn_chip], alignment=ft.MainAxisAlignment.END),
            ft.Row([btn_vib, btn_measure, btn_measure_spo2, edit_btn, del_btn], spacing=10,
                   wrap=True, run_spacing=8),
            ft.Row([spo2_manual_input, btn_manual_spo2], spacing=10,
                   wrap=True, run_spacing=8),
            measure_feedback,
        ], spacing=10), pad=12)
    else:
        actions = card(ft.Column([
            ft.Row([
                btn_vib,
                btn_measure,
                btn_measure_spo2,
                spo2_manual_input,
                btn_manual_spo2,
                edit_btn,
                del_btn,
                ft.Container(expand=True),
                conn_chip,
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            measure_feedback,
        ], spacing=8), pad=12)

    # ── بنر مشکلات (وضعیت هشدار/اضطرار) ──
    issues_icon = ft.Icon(ft.Icons.ERROR_OUTLINE, size=18, color=WARN)
    issues_text = txt("", size=13, font=FONT_MED, color=WARN, expand=True)
    issues_banner = ft.Container(
        visible=False,
        content=ft.Row([issues_icon, issues_text], spacing=8,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
        bgcolor="#FCF0DC", border_radius=R_CARD,
        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
    )

    # ── کارت‌های حیاتی ──
    def _live_vital(label, icon, icon_bg, unit="", value_size=28):
        value = txt("—", size=value_size, font=FONT, color=INK)
        sub = txt("در انتظار داده…", size=12, font=FONT, color=TEXT_MUTED)
        kids = [ft.Row([
            ft.Container(content=ft.Icon(icon, size=18, color=INK),
                         bgcolor=icon_bg, border_radius=10,
                         padding=ft.Padding.all(8)),
            ft.Container(expand=True),
            txt(label, size=13, font=FONT_MED, color=TEXT_MUTED),
        ])]
        row_kids = [value] + ([txt(unit, size=13, font=FONT, color=TEXT_MUTED)]
                              if unit else [])
        kids.append(ft.Row(row_kids, spacing=4,
                           vertical_alignment=ft.CrossAxisAlignment.END))
        kids.append(sub)
        return card(ft.Column(kids, spacing=8), pad=16), value, sub

    hr_card, hr_value, hr_sub = _live_vital(
        "ضربان آخرین پنجره", ft.Icons.MONITOR_HEART, "#E9EBEE", "ضربه/دقیقه")
    spo2_card, spo2_value, spo2_sub = _live_vital(
        "اکسیژن خون", ft.Icons.WATER_DROP, "#E8F0FB", "٪")
    bat_card, bat_value, bat_sub = _live_vital(
        "باتری مچ‌بند", ft.Icons.BATTERY_FULL, "#E9EBEE", "٪")
    seen_card, seen_value, seen_sub = _live_vital(
        "آخرین ارتباط", ft.Icons.SCHEDULE, "#E9EBEE", value_size=22)

    vitals_row = flow(app, [
        ft.Container(expand=True, content=hr_card),
        ft.Container(expand=True, content=spo2_card),
        ft.Container(expand=True, content=bat_card),
        ft.Container(expand=True, content=seen_card),
    ], spacing=14)

    # ── نمودار ضربان آخرین پنجره ──
    chart_holder = ft.Container(height=140, alignment=ft.Alignment.BOTTOM_LEFT)
    chart_card = card(ft.Column([
        (ft.Column([
            txt("ضربان قلب — آخرین پنجرهٔ اندازه‌گیری", size=15,
                font=FONT_B, color=INK),
            txt("نمونه‌های همان پنجره — نه تاریخچهٔ روز", size=11,
                font=FONT, color=TEXT_MUTED),
        ], spacing=2)
         if is_phone(app) else ft.Row([
            txt("ضربان قلب — آخرین پنجرهٔ اندازه‌گیری", size=15,
                font=FONT_B, color=INK),
            ft.Container(expand=True),
            txt("نمونه‌های همان پنجره — نه تاریخچهٔ روز", size=11,
                font=FONT, color=TEXT_MUTED),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER)),
        chart_holder,
    ], spacing=12), pad=18)

    def _draw_chart(health):
        bpm = (health or {}).get("bpm") or []
        if not bpm:
            chart_holder.content = ft.Container(
                height=140, alignment=ft.alignment.Alignment(0, 0),
                content=txt("هنوز اندازه‌گیری موفقی ثبت نشده — در انتظار پنجرهٔ سلامت…",
                            size=13, font=FONT, color=TEXT_MUTED))
            return
        bars = []
        for v in bpm[-30:]:
            hpx = int(8 + (min(v, 150) / 150) * 125)
            color = DANGER if v >= 110 else BAR_BLUE
            bars.append(ft.Container(
                width=10, height=hpx, bgcolor=color,
                border_radius=ft.BorderRadius.only(top_left=3, top_right=3),
                tooltip=f"{fa_num(v)} ضربه"))
        chart_holder.content = ft.Container(
            height=140, alignment=ft.Alignment.BOTTOM_LEFT,
            content=ft.Row(bars, spacing=4,
                           vertical_alignment=ft.CrossAxisAlignment.END))

    # ── حضور ──
    presence_value = txt("—", size=15, font=FONT_MED, color=TEXT_MAIN)
    presence_sub = txt("", size=12, font=FONT, color=TEXT_MUTED)
    presence_card = card(ft.Column([
        txt("وضعیت حضور", size=15, font=FONT_B, color=INK),
        presence_value,
        presence_sub,
    ], spacing=8), pad=18)

    # ── پروندهٔ پزشکی (اختیاری) ──
    med_cond_val = txt("ثبت نشده", size=13, font=FONT_MED, color=TEXT_MUTED)
    med_meds_val = txt("ثبت نشده", size=13, font=FONT_MED, color=TEXT_MUTED)
    med_hint = txt("اختیاری — از دکمهٔ ویرایش تکمیل کن", size=11, font=FONT,
                   color=TEXT_MUTED)
    med_card = card(ft.Column([
        ft.Row([ft.Icon(ft.Icons.MEDICAL_INFORMATION, size=16, color=INK),
                txt("پروندهٔ پزشکی", size=15, font=FONT_B, color=INK),
                ft.Container(expand=True), med_hint]),
        ft.Row([txt("بیماری‌های زمینه‌ای", size=13, font=FONT, color=TEXT_MUTED),
                ft.Container(expand=True), med_cond_val],
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Row([txt("داروهای خاص در حال مصرف", size=13, font=FONT,
                    color=TEXT_MUTED),
                ft.Container(expand=True), med_meds_val],
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
    ], spacing=10), pad=18)

    # ── کارت صادقانه برای بخش‌های بدون دادهٔ واقعی ──
    later_card = card(ft.Column([
        txt("تاریخچهٔ حضور، ساعات کار و مکان‌ها", size=15, font=FONT_B, color=INK),
        txt("این بخش با ثبت پیوستهٔ رویدادهای گیت‌وی‌ها و راه‌اندازی گیت‌وی "
            "مناطق تکمیل می‌شود؛ تا آن زمان فقط دادهٔ واقعی همین لحظه "
            "نمایش داده می‌شود.", size=12, font=FONT, color=TEXT_MUTED),
    ], spacing=6), pad=18)

    # ── به‌روزرسانی ──
    def _apply(doc):
        if doc is None:
            conn_dot.bgcolor = OFFLINE
            conn_txt.value = "پل قطع است — دادهٔ کهنه"
            conn_txt.color = OFFLINE
            conn_chip.bgcolor = "#ECECEC"
        else:
            conn_dot.bgcolor = OK
            conn_txt.value = "دریافت زنده از پل"
            conn_txt.color = OK
            conn_chip.bgcolor = "#E6F4EB"
        e = _find_emp(doc)
        if e is None:
            current_emp["value"] = None
            _apply_measurement(None)
            return
        current_emp["value"] = e
        name = e.get("name") or "مچ‌بند ثبت‌نشده"
        name_v.value = name
        avatar_holder.content = person_avatar(e, r=27)
        label = e.get("band_label")
        band_cap_txt.value = (f'مچ‌بند «{label}» — {mac}' if label
                              else f'مچ‌بند {mac}')
        parts = [p for p in (e.get("company"), e.get("dept"), e.get("line"),
                             e.get("role")) if p]
        if e.get("shift"):
            parts.append(f'شیفت {e["shift"]}')
        if e.get("age"):
            parts.append(f'{fa_num(e["age"])} ساله')
        sub_v.value = (" • ".join(parts) if parts
                       else "مشخصات ثبت نشده — از دکمهٔ ویرایش تکمیل کن")
        cond_v = (e.get("conditions") or "").strip()
        meds_v = (e.get("medications") or "").strip()
        med_cond_val.value = cond_v or "ثبت نشده"
        med_cond_val.color = TEXT_MAIN if cond_v else TEXT_MUTED
        med_meds_val.value = meds_v or "ثبت نشده"
        med_meds_val.color = TEXT_MAIN if meds_v else TEXT_MUTED
        med_hint.visible = not (cond_v or meds_v)
        monitor_text = monitoring_reason_text(e)
        status_holder.content = (txt(monitor_text, size=12, font=FONT, color=TEXT_MUTED)
                                 if e.get("scan_allowed") is False or e.get("scan_paused")
                                 else status_chip(e.get("status") or "off"))
        edit_btn.content = "ویرایش" if e.get("registered") else "ثبت کارکن"
        del_btn.visible = bool(e.get("registered"))
        _apply_measurement(e)

        h = e.get("health") or {}
        v = e.get("vitals") or {}

        bat = v.get("battery")
        bat_txt.value = f"باتری {fa_num(bat)}٪" if bat is not None else "باتری —"
        if e.get("present"):
            lbl, col = rssi_quality(e.get("rssi"))
            sig_txt.value = f"سیگنال {lbl}"
            sig_txt.color = col
        else:
            sig_txt.value = "سیگنال —"
            sig_txt.color = TEXT_MUTED

        issues = [ISSUE_LABELS.get(i, i) for i in (e.get("issues") or [])]
        if issues and (e.get("present") or
                       (e.get("scan_allowed") and "measure_unavailable" in (e.get("issues") or []))):
            danger = e.get("status") == "danger"
            issues_banner.visible = True
            issues_text.value = " — ".join(issues)
            issues_text.color = DANGER if danger else WARN
            issues_icon.color = DANGER if danger else WARN
            issues_banner.bgcolor = DANGER_BG if danger else "#FCF0DC"
        else:
            issues_banner.visible = False

        if h.get("state") == "done" and h.get("n"):
            hr_value.value = fa_num(round(h.get("avg") or 0))
            hr_value.color = DANGER if e.get("status") == "danger" else INK
            last = (h.get("bpm") or [0])[-1]
            hr_sub.value = (f'{fa_num(h.get("n", 0))} نمونه — آخرین '
                            f'{fa_num(last)} — {rel_age(h.get("age_s"))}')
        elif h:
            hr_value.value = "—"
            hr_value.color = OFFLINE
            hr_sub.value = f'اندازه‌گیری ناموفق — {rel_age(h.get("age_s"))}'
        else:
            hr_value.value = "—"
            hr_value.color = INK
            hr_sub.value = "در انتظار پنجرهٔ سلامت…"

        sp = v.get("spo2")
        manual_sp = _manual_spo2.get(mac)
        if manual_sp is not None:
            spo2_value.value = fa_num(manual_sp)
            spo2_value.color = OK if manual_sp >= 95 else WARN
            spo2_sub.value = f"ورود دستی — {fa_num(manual_sp)}٪"
        elif sp is not None:
            spo2_value.value = fa_num(sp)
            spo2_value.color = OK if sp >= 95 else WARN
            spo2_sub.value = f'خوانده‌شده {rel_age(v.get("readings_age_s"))}'
        elif v.get("spo2_ack"):
            spo2_value.value = "—"
            spo2_value.color = WARN
            spo2_sub.value = "اندازه‌گیری انجام شد ولی قرائت معتبری نیامد"
        else:
            spo2_value.value = "—"
            spo2_value.color = INK
            spo2_sub.value = "هر چند پنجره یک‌بار اندازه‌گیری می‌شود"

        if bat is not None:
            bat_value.value = fa_num(bat)
            bat_value.color = OK if bat >= 30 else (WARN if bat >= 15 else OFFLINE)
            bat_sub.value = (f'دستگاه {v.get("dev_fw") or "—"} — '
                             f'خوانده‌شده {rel_age(v.get("age_s"))}')
        else:
            bat_value.value = "—"
            bat_value.color = OFFLINE
            bat_sub.value = "در انتظار نخستین خواندن…"

        if e.get("present"):
            seen_value.value = "اکنون"
            seen_value.color = OK
            seen_sub.value = (f'در دید {e.get("gw") or "—"}'
                              + (f' — منطقهٔ {e.get("zone")}' if e.get("zone") else ""))
        elif e.get("last_seen_age_s") is not None:
            seen_value.value = rel_age(e.get("last_seen_age_s"))
            seen_value.color = OFFLINE
            seen_sub.value = "آخرین باری که گیت‌وی دید"
        else:
            seen_value.value = "—"
            seen_value.color = INK
            seen_sub.value = "هنوز هیچ گیت‌ویی این مچ‌بند را ندیده"

        if e.get("present"):
            presence_value.value = "اکنون در دید گیت‌وی است"
            presence_value.color = OK
            rssi_txt = (fa_num(round(e.get("rssi")))
                        if e.get("rssi") is not None else "—")
            presence_sub.value = (f'گیت‌وی {e.get("gw") or "—"}'
                                  + (f' — منطقهٔ {e.get("zone")}' if e.get("zone") else "")
                                  + f' — آنتن {rssi_txt} dBm')
        else:
            presence_value.value = "خارج از دید گیت‌وی‌ها"
            presence_value.color = TEXT_MUTED
            presence_sub.value = ("آخرین ارتباط: " + rel_age(e.get("last_seen_age_s"))
                                  if e.get("last_seen_age_s") is not None
                                  else "این مچ‌بند هنوز در دید هیچ گیت‌ویی نبوده است")

        _draw_chart(h)

    def _refresh_now():
        _apply(live_employees(force=True))
        try:
            app.page.update()
        except Exception:
            pass

    async def _loop():
        while (state.get("view") == "employee" and state.get("emp") == mac
               and state.get("empd_gen") == gen):
            try:
                fresh = await asyncio.to_thread(live_employees)
                if not _measurement_active():
                    return
                _apply(fresh)
                app.page.update()
            except Exception:
                return
            await asyncio.sleep(2)

    if hasattr(app.page, "run_task"):
        app.page.run_task(_loop)

    _apply(doc)
    return ft.Column([
        header, actions, issues_banner, vitals_row, chart_card,
        presence_card, med_card, later_card,
    ], spacing=14, scroll=ft.ScrollMode.AUTO, expand=True)


def employee_detail_view(app):
    ensure_profile_origin(app.state)
    emp_id = app.state.get("emp")
    if isinstance(emp_id, str):
        return _live_detail(app, emp_id)
    emp = _find(emp_id)
    if emp is None:
        return ft.Column([
            back_button(lambda e: app.go(app.state.get("back_to", "dashboard"))),
            txt("پروفایل کارکن در داده‌های فعلی پیدا نشد.",
                size=13, font=FONT, color=TEXT_MUTED),
        ], spacing=12, expand=True)
    danger = emp["status"] == "danger"
    hr = emp["hr"] or 0
    series = emp["hr_series"]

    # ── سربرگ ──
    header = card(ft.Row([
        back_button(lambda e: app.go(app.state.get("back_to", "dashboard"))),
        avatar_circle(emp["name"], r=27,
                      bg="#F9D2D4" if danger else "#E9EBEE",
                      fg=DANGER if danger else TEXT_MAIN),
        ft.Column([
            txt(emp["name"], size=20, font=FONT_B, color=INK),
            txt(f'{emp["dept"]} • {emp["line"]} • شیفت {emp["shift"]}',
                size=12, font=FONT, color=TEXT_MUTED),
            ft.Row([
                mini_caption(ft.Icons.WATCH, emp["band"]),
                mini_caption(ft.Icons.BATTERY_FULL,
                             f'{fa_num(emp["battery"])}٪ باتری' if emp.get("battery") is not None else "باتری —"),
                mini_caption(ft.Icons.WIFI, f'سیگنال {emp["signal"]}'),
            ], spacing=14, wrap=True, run_spacing=6),
        ], spacing=3, expand=True),
        status_chip(emp["status"]),
    ], spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER), pad=18)

    # ── کارت حادثه ──
    incident = None
    if emp["incident_time"]:
        incident = card(ft.Column([
            ft.Row([
                ft.Icon(ft.Icons.SOS, size=20, color=DANGER),
                txt("حادثهٔ امروز — سقوط", size=15, font=FONT_B, color=DANGER),
                ft.Container(expand=True),
                status_chip("danger"),
            ]),
            kv_row("زمان", fa_num(emp["incident_time"])),
            kv_row("مکان", emp["location"]),
            kv_row("وضعیت", "باز — در انتظار اقدام", value_color=DANGER),
            ft.Row([
                ft.Button(
                    "اعزام تیم امداد", icon=ft.Icons.MEDICAL_SERVICES, height=38,
                    style=ft.ButtonStyle(bgcolor=DANGER, color=WHITE,
                                         shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                    on_click=lambda e: app.snack("تیم امداد به محل حادثه اعزام شد"),
                ),
                ft.OutlinedButton(
                    "ثبت اقدام و بستن رویداد", height=38,
                    style=ft.ButtonStyle(color=INK,
                                         shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                    on_click=lambda e: app.snack("اقدام ثبت و رویداد بسته شد"),
                ),
            ], spacing=10, wrap=True, run_spacing=8),
        ], spacing=10), bg=DANGER_BG, border_color=DANGER)

    # ── علائم حیاتی ──
    vitals = flow(app, [
        ft.Container(expand=True, content=_vital_card(
            "ضربان قلب", fa_num(emp["hr"]) if emp["hr"] else "—", "ضربه/دقیقه",
            "حد مجاز: ۵۰ تا ۱۲۰", ft.Icons.MONITOR_HEART,
            DANGER if hr >= 110 else INK, "#FCE7E8" if hr >= 110 else "#E9EBEE")),
        ft.Container(expand=True, content=_vital_card(
            "اکسیژن خون", (fa_num(emp["spo2"]) + "٪") if emp["spo2"] else "—", "",
            "حداقل مجاز: ۹۲٪", ft.Icons.AIR, "#1A5FB4", "#E8F0FB")),
        ft.Container(expand=True, content=_vital_card(
            "دمای بدن", fa_num(emp["temp"]) if emp["temp"] else "—", "درجه",
            "محدودهٔ نرمال: ۳۶٫۲ تا ۳۷٫۲", ft.Icons.THERMOSTAT, INK, "#E9EBEE")),
        ft.Container(expand=True, content=_vital_card(
            "مچ‌بند", (fa_num(emp["battery"]) + "٪") if emp.get("battery") is not None else "—", "باتری",
            f'آخرین ارتباط: {fa_num(emp["last_seen"])} ثانیه پیش', ft.Icons.WATCH,
            INK, "#E9EBEE")),
    ], spacing=14)

    # ── نمودار ضربان ──
    avg = None
    vals = [v for v in series if v is not None]
    if vals:
        avg = round(sum(vals) / len(vals))
    chart_card = card(ft.Column([
        (ft.Column([
            txt("ضربان قلب — امروز", size=15, font=FONT_B, color=INK),
            ft.Row([
                mini_caption(ft.Icons.CIRCLE, "بالاتر از حد", color=DANGER, size=11),
                mini_caption(ft.Icons.CIRCLE, "محدودهٔ نرمال", color=BAR_BLUE, size=11),
                txt(f'میانگین: {fa_num(avg)}' if avg else "", size=11,
                    font=FONT, color=TEXT_MUTED),
            ], spacing=14, wrap=True, run_spacing=6),
        ], spacing=4, horizontal_alignment=ft.CrossAxisAlignment.START)
         if is_phone(app) else ft.Row([
            txt("ضربان قلب — امروز", size=15, font=FONT_B, color=INK),
            ft.Container(expand=True),
            ft.Row([
                mini_caption(ft.Icons.CIRCLE, "بالاتر از حد", color=DANGER, size=11),
                mini_caption(ft.Icons.CIRCLE, "محدودهٔ نرمال", color=BAR_BLUE, size=11),
                txt(f'میانگین: {fa_num(avg)}' if avg else "", size=11,
                    font=FONT, color=TEXT_MUTED),
            ], spacing=14),
        ])),
        _hr_chart(series),
    ], spacing=12), pad=18)

    # ── ساعات کار و تردد ──
    week_sum = sum(h for _, h in WEEK_HOURS)
    max_h = max(h for _, h in WEEK_HOURS) or 1
    mini_bars = []
    for day, h in WEEK_HOURS:
        mini_bars.append(ft.Container(
            width=22, height=int(4 + (h / max_h) * 34),
            bgcolor=INK if h else "#E3E5E8", border_radius=4,
            tooltip=f"{day}: {fa_num(h)} ساعت",
        ))
    work_card = card(ft.Column([
        txt("ساعات کار", size=15, font=FONT_B, color=INK),
        kv_row("امروز", fa_hours(emp["work_min"]), icon=ft.Icons.SCHEDULE),
        kv_row("این هفته", f'{fa_num(week_sum)} ساعت', icon=ft.Icons.DATE_RANGE),
        kv_row("این ماه", "۱۴۳ ساعت", icon=ft.Icons.CALENDAR_MONTH),
        ft.Container(height=4),
        ft.Row(mini_bars, spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
        txt("ساعات کار روزهای هفته", size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=18)

    # ── حضور و غیاب امروز ──
    att = emp["attendance"]
    if att["exited"]:
        exit_val, exit_color = fa_num(att["exited"]), TEXT_MAIN
    elif att["status"] == "present":
        exit_val, exit_color = "اکنون در کارخانه", "#1E8E4E"
    else:
        exit_val, exit_color = "—", TEXT_MUTED
    attendance_card = card(ft.Column([
        ft.Row([
            txt("حضور و غیاب امروز", size=15, font=FONT_B, color=INK),
            ft.Container(expand=True),
            att_chip(att["status"], att["coverage"]),
        ]),
        kv_row("ساعت ورود", fa_num(att["entered"]) if att["entered"] else "—",
               icon=ft.Icons.LOGIN),
        kv_row("ساعت خروج", exit_val, value_color=exit_color, icon=ft.Icons.LOGOUT),
        kv_row("مجموع ساعات کار", fa_hours(att["work_min"]) if att["entered"] else "—",
               icon=ft.Icons.TIMER),
        kv_row("تأخیر ورود",
               f'{fa_num(att["late_min"])} دقیقه' if att["late_min"] else "ندارد",
               value_color=WARN if att["late_min"] else TEXT_MAIN,
               icon=ft.Icons.SCHEDULE),
    ], spacing=10), pad=18)

    # ── مکان‌های حضور امروز ──
    log = att["zone_log"]
    loc_head = ft.Row([
        txt("مکان‌های حضور امروز", size=15, font=FONT_B, color=INK),
        ft.Container(expand=True),
        mini_caption(ft.Icons.LOCATION_ON,
                     f'{fa_num(len(log))} جابه‌جایی' if log else "بدون داده"),
    ])
    if log:
        bar = ft.Row([
            ft.Container(
                expand=seg["minutes"], height=22, border_radius=4,
                bgcolor=ZONE_COLORS.get(seg["zone"], "#CDD2D7"),
                tooltip=f'{seg["zone"]} — {fa_num(seg["start"])} تا {fa_num(seg["end"])}',
            )
            for seg in log
        ], spacing=2)
        legend = ft.Row([
            ft.Row([
                ft.Container(width=9, height=9, border_radius=2,
                             bgcolor=ZONE_COLORS.get(zone, "#CDD2D7")),
                txt(f"{zone} — {fa_hours(mins)}", size=11, font=FONT, color=TEXT_MUTED),
            ], spacing=5, tight=True)
            for zone, mins in att["zone_totals"][:6]
        ], wrap=True, spacing=14, run_spacing=6)
        seg_rows = []
        for seg in log:
            seg_rows.append(ft.Row([
                ft.Container(width=10, height=10, border_radius=3,
                             bgcolor=ZONE_COLORS.get(seg["zone"], "#CDD2D7")),
                ft.Container(width=170, content=txt(seg["zone"], size=13, font=FONT_MED,
                                                    color=INK, max_lines=1,
                                                    overflow=ft.TextOverflow.ELLIPSIS)),
                ft.Container(width=150, content=txt(
                    f'{fa_num(seg["start"])} تا {fa_num(seg["end"])}'
                    + (" • اکنون" if seg.get("ongoing") else ""),
                    size=12, font=FONT,
                    color="#1E8E4E" if seg.get("ongoing") else TEXT_MUTED)),
                ft.Container(width=90, content=txt(fa_hours(seg["minutes"]), size=12,
                                                   font=FONT, color=TEXT_MAIN)),
                txt(seg["gw"], size=11, font=FONT, color="#9B9FA3"),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        seg_rows = [table_scroll(app, r) for r in seg_rows]
        location_card = card(ft.Column([
            loc_head,
            bar,
            legend,
            ft.Divider(height=1, thickness=1, color=BORDER),
            *seg_rows,
        ], spacing=12), pad=18)
    else:
        msg = ("مچ‌بند خارج از پوشش گیت‌وی است — داده‌ای ثبت نشده"
               if att["status"] == "present"
               else "امروز حضور ثبتی برای این کارکن وجود ندارد")
        location_card = card(ft.Column([
            loc_head,
            ft.Container(height=46, alignment=ft.alignment.Alignment(0, 0),
                         content=txt(msg, size=13, font=FONT, color=TEXT_MUTED)),
        ], spacing=10), pad=18)

    controls = [header]
    if incident:
        controls.append(incident)
    controls += [
        vitals,
        chart_card,
        flow(app, [
            ft.Container(expand=True, content=work_card),
            ft.Container(expand=True, content=attendance_card),
        ], spacing=14),
        location_card,
    ]
    return ft.Column(controls, spacing=14, scroll=ft.ScrollMode.AUTO, expand=True)
