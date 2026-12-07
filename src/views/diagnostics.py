# -*- coding: utf-8 -*-
"""صفحهٔ ثبت عیب‌یابی، اندازه‌گیری دستی و خواندن باتری."""

import asyncio
import os
from datetime import datetime

import flet as ft

import applog
import data as diagnostic_data
from components.common import back_button, card, section_header
from components.gateway_diagnostics import gateway_diagnostics_card
from diagnostics import run_network_check
from layout import page_scroll
from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INFO, INK, OFFLINE, R_BTN, TEXT_MUTED,
    WHITE, txt,
)


def diagnostics_view(app):
    state = app.state
    actor = str(state.get("admin_email") or "").strip().lower()
    role = state.get("role", "")
    if not (state.get("logged_in") and actor
            and diagnostic_data.can_view_logs(role)):
        return ft.Container()

    generation = state.get("diagnostics_gen", 0) + 1
    state["diagnostics_gen"] = generation

    def current():
        return bool(
            state.get("view") == "diagnostics"
            and state.get("diagnostics_gen") == generation
            and state.get("logged_in")
            and state.get("role") == role
            and str(state.get("admin_email") or "").strip().lower() == actor
            and diagnostic_data.can_view_logs(state.get("role", ""))
        )

    employees = diagnostic_data.live_employees() or []
    employees = [
        row for row in employees
        if isinstance(row, dict) and row.get("registered")
        and isinstance(row.get("mac"), str) and row["mac"].strip()
    ]
    employees.sort(key=lambda row: str(row.get("name") or row["mac"]).casefold())
    selector = ft.Dropdown(
        label="مچ‌بند کارکن",
        data="diagnostics:employee",
        value=employees[0]["mac"] if employees else None,
        options=[
            ft.dropdown.Option(
                key=row["mac"],
                text=f"{row.get('name') or 'کارمند'} — {row['mac'][-5:]}",
            )
            for row in employees
        ],
        disabled=not employees,
        expand=True,
    )
    measure_status = txt(
        "درخواست ضربان پس از تأیید پل در صف گیت‌وی قرار می‌گیرد؛ این پیام به‌تنهایی دریافت نتیجه را تأیید نمی‌کند.",
        size=11, font=FONT, color=TEXT_MUTED,
        data="diagnostics:measure-status",
    )
    measure_button = ft.Button(
        "درخواست ضربان دستی", icon=ft.Icons.FAVORITE_BORDER,
        data="diagnostics:manual-heart-rate",
        disabled=(not employees
                  or not diagnostic_data.can_manage_employee_scanning(role)),
        style=ft.ButtonStyle(
            bgcolor=INK, color=WHITE,
            shape=ft.RoundedRectangleBorder(radius=R_BTN),
        ),
    )
    measurement_busy = False

    async def request_heart_rate(_event):
        nonlocal measurement_busy
        if (measurement_busy or not current()
                or not diagnostic_data.can_manage_employee_scanning(
                    state.get("role", ""))
                or not selector.value):
            return
        measurement_busy = True
        measure_button.disabled = True
        measure_status.value = "در حال ارسال درخواست ضربان به پل…"
        measure_status.color = TEXT_MUTED
        app.page.update()
        try:
            ok, message = await asyncio.to_thread(
                diagnostic_data.send_measure, selector.value,
                actor=actor, vitals_type="hr",
            )
        except Exception:
            applog.exception("درخواست ضربان از صفحهٔ عیب‌یابی ناموفق بود")
            ok, message = False, "ارسال درخواست ناموفق بود؛ جزئیات در لاگ برنامه ثبت شد"
        if not current():
            return
        measure_status.value = message or (
            "درخواست پذیرفته شد؛ نتیجه هنوز باید از گیت‌وی برسد"
            if ok else "درخواست پذیرفته نشد"
        )
        measure_status.color = TEXT_MUTED if ok else OFFLINE
        measurement_busy = False
        measure_button.disabled = not selector.value
        app.page.update()

    measure_button.on_click = request_heart_rate
    selector.on_change = lambda _event: (
        setattr(measure_button, "disabled", not selector.value),
        app.page.update(),
    )

    output_status = txt(
        "گزارش شامل لاگ برنامه، وضعیت سرویس‌های محلی و لاگ گیت‌وی‌های آنلاین است. "
        "برای ذخیره، نام فایل و محل آن را انتخاب کنید.",
        size=12, font=FONT, color=TEXT_MUTED,
        data="diagnostics:export-status",
    )
    export_button = ft.Button(
        "جمع‌آوری و ذخیرهٔ گزارش…", icon=ft.Icons.FOLDER_OPEN,
        data="diagnostics:export",
        style=ft.ButtonStyle(
            bgcolor=INFO, color=WHITE,
            shape=ft.RoundedRectangleBorder(radius=R_BTN),
        ),
    )
    export_busy = False

    async def collect_and_export(_event):
        nonlocal export_busy
        if export_busy or not current():
            return
        picker = getattr(app, "_diagnostics_file_picker", None)
        if picker is None:
            picker = ft.FilePicker()
            app._diagnostics_file_picker = picker
            app.page.services.append(picker)
        try:
            default_name = "roztash-diagnostics-" + datetime.now().strftime(
                "%Y%m%d-%H%M%S"
            ) + ".zip"
            destination = await picker.save_file(
                dialog_title="محل ذخیرهٔ گزارش عیب‌یابی",
                file_name=default_name,
                initial_directory=applog.log_dir(),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["zip"],
            )
        except (ValueError, RuntimeError, NotImplementedError) as exc:
            applog.warning("انتخاب مسیر گزارش عیب‌یابی پشتیبانی نشد — %s",
                           type(exc).__name__)
            if current():
                output_status.value = (
                    "انتخاب مسیر فایل در این حالت اجرا پشتیبانی نمی‌شود؛ "
                    "نسخهٔ دسکتاپ برنامه را باز کنید."
                )
                output_status.color = OFFLINE
                app.page.update()
            return
        except Exception:
            applog.exception("انتخاب مسیر گزارش عیب‌یابی ناموفق بود")
            if current():
                output_status.value = "انتخاب مسیر ذخیره ناموفق بود"
                output_status.color = OFFLINE
                app.page.update()
            return
        if not destination or not current():
            return
        if not destination.lower().endswith(".zip"):
            destination += ".zip"

        export_busy = True
        export_button.disabled = True
        output_status.value = (
            "در حال بررسی شبکه و دریافت لاگ گیت‌وی‌های آنلاین؛ "
            "پس از پایان، فایل ZIP در مسیر انتخاب‌شده ذخیره می‌شود…"
        )
        output_status.color = TEXT_MUTED
        app.page.update()
        try:
            result = await asyncio.to_thread(run_network_check, actor)
            if not current():
                return
            path, count, size = await asyncio.to_thread(
                applog.export_zip, dest=destination, view="diagnostics"
            )
            if not path:
                output_status.value = (
                    "گزارش ذخیره نشد؛ مسیر انتخاب‌شده و دسترسی نوشتن را بررسی کنید."
                )
                output_status.color = OFFLINE
            else:
                capture = result.get("firmware_log_capture") or {}
                output_status.value = (
                    f"گزارش ذخیره شد: {path} — {count} فایل لاگ؛ "
                    f"لاگ گیت‌وی: {capture.get('captured_gateways', 0)} از "
                    f"{capture.get('requested_gateways', 0)} — "
                    f"{round(size / 1024)} کیلوبایت"
                )
                output_status.color = TEXT_MUTED
                applog.info("بستهٔ عیب‌یابی ذخیره شد — %s", os.path.basename(path))
        except Exception:
            applog.exception("جمع‌آوری یا ذخیرهٔ گزارش عیب‌یابی ناموفق بود")
            if current():
                output_status.value = (
                    "جمع‌آوری کامل نشد؛ جزئیات خطا در لاگ برنامه ثبت شد."
                )
                output_status.color = OFFLINE
        finally:
            if current():
                export_busy = False
                export_button.disabled = False
                app.page.update()

    export_button.on_click = collect_and_export

    measure_card = card(ft.Column([
        txt("ضربان دستی", size=15, font=FONT_B, color=INK),
        txt("مچ‌بند ثبت‌شده را انتخاب و درخواست را بفرستید. نتیجه فقط پس از پاسخ واقعی گیت‌وی تأیید می‌شود.",
            size=12, font=FONT, color=TEXT_MUTED),
        ft.Row([selector, measure_button], spacing=10, wrap=True),
        measure_status,
    ], spacing=10), pad=16)

    gateway_rows = diagnostic_data.live_gateways() or []
    battery_section = ft.Column([
        txt("خواندن باتری", size=15, font=FONT_B, color=INK),
        txt("جستجوی بلوتوث روی گیت‌وی و انتخاب «دریافت باتری»، فقط مشخصهٔ باتری را می‌خواند؛ برنامهٔ پایش کارکن را تغییر نمی‌دهد.",
            size=12, font=FONT, color=TEXT_MUTED),
        gateway_diagnostics_card(
            app, gateway_rows, current, probe_label="دریافت باتری",
        ),
    ], spacing=10)
    battery_card = card(battery_section, pad=16)

    export_card = card(ft.Column([
        txt("ثبت و خروجی گزارش", size=15, font=FONT_B, color=INK),
        output_status,
        export_button,
        txt("گزارش فنی می‌تواند درصد باتری و شناسه‌های پوشیده‌شدهٔ دستگاه را داشته باشد؛ "
            "مقادیر ضربان و اکسیژن خون به فایل خروجی افزوده نمی‌شوند.",
            size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=16)

    header = ft.Row([
        back_button(lambda _event: app.go("settings")),
        ft.Container(content=section_header(
            "ثبت و عیب‌یابی",
            "درخواست ضربان، خواندن باتری و ساخت گزارش قابل ارسال",
        ), expand=True),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    return page_scroll(app, [header, measure_card, battery_card, export_card])
