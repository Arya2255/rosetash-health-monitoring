# -*- coding: utf-8 -*-
"""تنظیمات — پشتیبان‌گیری، آستانه‌های هشدار، کاربران و دربارهٔ سامانه."""

import flet as ft
import applog

from theme import (
    BORDER, BRAND_RED, FONT, FONT_B, FONT_MED, INK, R_BTN, TEXT_MUTED, WHITE, txt,
)
from components.common import card, kv_row
from views.logs import export_logs  # noqa: E402
from layout import flow
from data import (
    remote_add_email, remote_down, remote_remove_email,
    remote_save_token, remote_set_autostart, remote_setup, remote_status,
    remote_token_saved,
    can_backup, can_edit_map, can_manage_admins, can_manage_gateways,
    can_manage_remote, can_view_logs, can_view_settings, get_role, list_admins,
    remove_admin, set_role, set_allowed_emails,
    get_admin_name, set_admin_name,
    wifi_ap_password_status, save_wifi_ap_password, clear_wifi_ap_password,
)
from admin_roles import DEFAULT_OWNER, set_admin_bale, set_admin_login
from app_info import APP_VERSION, latest_changes

# تبدیل ارقام فارسی/عربی به لاتین برای کادرهای عددی
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _perm_chip(label):
    return ft.Container(
        content=txt(label, size=11, font=FONT_MED, color=INK),
        bgcolor="#EFF1F3", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
    )


def _role_badge(role: str):
    """برچسب نقش — ادمین اصلی یا ادمین فرعی."""
    if role == "owner":
        return _perm_chip("ادمین اصلی")
    return _perm_chip("ادمین فرعی")


def _user_row(email, role):
    """ردیف ادمین."""
    return ft.Row([
        ft.CircleAvatar(radius=15, bgcolor="#E9EBEE",
                        content=ft.Icon(ft.Icons.PERSON, size=14, color=INK)),
        ft.Column([
            txt(email, size=13, font=FONT_MED, color=INK),
            txt("ادمین اصلی" if role == "owner" else "ادمین فرعی", size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=1, expand=True),
        _role_badge(role),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def settings_view(app):
    admin_email = (app.state.get("admin_email") or "").strip().lower()
    my_role = app.state.get("role", "")
    if not (app.state.get("logged_in") and admin_email and can_view_settings(my_role)):
        return ft.Container()
    is_owner = can_manage_admins(my_role)

    admins_card = bale_card = backup_card = net_card = logs_card = None

    # ── مشخصات حساب — فقط برای خود کاربر واردشده ──
    profile_card = None
    profile_email = (admin_email or "").strip().lower()
    if app.state.get("logged_in") and profile_email:
        name_field = ft.TextField(
            label="نام و نام خانوادگی", value=get_admin_name(profile_email),
            text_size=13, max_length=120, data="admin-profile-name",
        )

        def _save_profile(e):
            current_email = (app.state.get("admin_email") or "").strip().lower()
            if (not app.state.get("logged_in") or current_email != profile_email
                    or not can_view_settings(app.state.get("role", ""))):
                return
            ok, msg = set_admin_name(profile_email, name_field.value or "")
            if ok:
                app.state["admin_name"] = get_admin_name(profile_email)
                app.render()
            app.snack(msg)

        profile_card = card(ft.Column([
            txt("حساب کاربری", size=15, font=FONT_B, color=INK),
            name_field,
            ft.Row([
                ft.Button(
                    "ذخیرهٔ نام", height=40, data="admin-profile-save",
                    style=ft.ButtonStyle(
                        bgcolor=INK, color=WHITE,
                        shape=ft.RoundedRectangleBorder(radius=R_BTN),
                    ),
                    on_click=_save_profile,
                ),
            ]),
        ], spacing=10), pad=18)

    # ═══════════ بخش مدیریت ادمین‌ها — فقط ادمین اصلی ═══════════
    if is_owner:
        admins_list = list_admins()

        def _open_add_dialog(e):
            email_field = ft.TextField(
                hint_text="ایمیل ادمین جدید",
                text_size=13,
                expand=True,
            )

            login_user_field = ft.TextField(
                label="یوزرنیم ورود", hint_text="مثلاً ali.hse",
                text_size=13, expand=True, autocorrect=False,
                enable_suggestions=False,
            )
            login_pass_field = ft.TextField(
                label="پسورد ورود (حداقل ۸ نویسه)", text_size=13, expand=True,
                password=True, can_reveal_password=True,
            )
            bale_phone_field = ft.TextField(
                label="شماره تماس", hint_text="09121234567", text_size=13,
                expand=True, keyboard_type=ft.KeyboardType.PHONE,
            )
            bale_id_field = ft.TextField(
                label="آیدی عددی بله", hint_text="فقط عدد", text_size=13,
                expand=True, keyboard_type=ft.KeyboardType.NUMBER,
            )
            add_dlg = ft.AlertDialog(
                title=txt("افزودن ادمین فرعی", size=16, font=FONT_B, color=INK),
                content=ft.Column([
                    ft.Row([email_field]),
                    ft.Row([login_user_field]),
                    ft.Row([login_pass_field]),
                    ft.Row([bale_phone_field]),
                    ft.Row([bale_id_field]),
                    txt("ادمین فرعی: دسترسی محدود — پشتیبان‌گیری، لاگ، دسترسی اینترنت و چیدن نقشه ندارد", 
                        size=11, font=FONT, color=TEXT_MUTED),
                ], spacing=12, tight=True),
                actions=[
                    ft.TextButton(
                        "انصراف",
                        on_click=lambda e: setattr(add_dlg, 'open', False) or app.page.update(),
                    ),
                    ft.Button(
                        "افزودن",
                        style=ft.ButtonStyle(
                            bgcolor=INK, color=WHITE, shape=ft.RoundedRectangleBorder(radius=R_BTN),
                        ),
                        on_click=lambda e: _add_admin(e, email_field, login_user_field,
                                                      login_pass_field, add_dlg,
                                                      bale_phone_field, bale_id_field),
                    ),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            app.page.overlay.append(add_dlg)
            add_dlg.open = True
            app.page.update()

        def _add_admin(e, email_field, user_field, pass_field, dlg, phone_field, bale_field):
            email = (email_field.value or "").strip().lower()
            if not email or "@" not in email:
                app.snack("ایمیل معتبر نیست")
                return
            # شماره و آیدی بله اول بررسی می‌شوند تا ادمین نیمه‌کاره ساخته نشود
            ok, msg = set_admin_bale(email, phone_field.value or "", bale_field.value or "")
            if not ok:
                app.snack(msg)
                return
            # یوزرنیم و پسورد قبل از ثبت نقش بررسی و ذخیره می‌شوند
            ok, msg = set_admin_login(email, user_field.value or "", pass_field.value or "")
            if not ok:
                app.snack(msg)
                return
            ok, msg = set_role(email, "viewer")
            app.snack(msg)
            if ok:
                dlg.open = False
                app.page.update()
                # به‌روزرسانی لیست ایمیل‌های مجاز در Cloudflare
                _sync_allowed_emails()
                app.render()

        def _sync_allowed_emails():
            """همگام‌سازی ایمیل‌های مجاز ورود با لیست ادمین‌ها."""
            admins = list_admins()
            emails = [a["email"] for a in admins]
            if emails:
                ok, msg = set_allowed_emails(emails)
                if not ok:
                    applog.error("همگام‌سازی ایمیل‌های مجاز: %s", msg)

        admin_rows = []
        for a in admins_list:
            email = a["email"]
            role = a["role"]
            
            # ادمین اصلی
            if email.lower() == DEFAULT_OWNER.lower():
                admin_rows.append(
                    ft.Row([
                        ft.Icon(ft.Icons.STAR, size=16, color="#FFB900"),
                        ft.Container(content=txt(email, size=13, font=FONT_MED, color=INK), expand=True),
                        _role_badge("owner"),
                        ft.IconButton(
                            ft.Icons.LOCK,
                            icon_size=16,
                            icon_color=TEXT_MUTED,
                            tooltip="ادمین اصلی — ثابت و غیرقابل تغییر",
                            disabled=True,
                        ),
                    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
                )
            else:
                # ادمین فرعی
                admin_rows.append(
                    ft.Row([
                        ft.Icon(ft.Icons.PERSON, size=16, color=INK),
                        ft.Container(content=txt(email, size=13, font=FONT, color=INK), expand=True),
                        _role_badge(role),
                        ft.IconButton(
                            ft.Icons.DELETE_OUTLINE,
                            icon_size=16,
                            icon_color="#B3261E",
                            tooltip="حذف ادمین فرعی",
                            on_click=lambda e, em=email: _remove_admin_click(e, em),
                        ),
                    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
                )

        def _remove_admin_click(e, email):
            def _do_remove(ev):
                ok, msg = remove_admin(email)
                app.snack(msg)
                if ok:
                    confirm_dlg.open = False
                    app.page.update()
                    # همگام‌سازی ایمیل‌های مجاز
                    admins = list_admins()
                    emails = [a["email"] for a in admins]
                    if emails:
                        set_allowed_emails(emails)
                    app.render()
            
            confirm_dlg = ft.AlertDialog(
                title=txt(f"حذف ادمین", size=16, font=FONT_B, color=INK),
                content=txt(f"آیا از حذف {email} مطمئن هستید؟", size=13, font=FONT, color=TEXT_MUTED),
                actions=[
                    ft.TextButton("انصراف", on_click=lambda ev: setattr(confirm_dlg, 'open', False) or app.page.update()),
                    ft.Button(
                        "حذف",
                        style=ft.ButtonStyle(bgcolor="#B3261E", color=WHITE, shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                        on_click=_do_remove,
                    ),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            app.page.overlay.append(confirm_dlg)
            confirm_dlg.open = True
            app.page.update()

        admins_card = card(ft.Column([
            txt("مدیریت ادمین‌ها", size=15, font=FONT_B, color=INK),
            txt("فقط ادمین اصلی می‌تواند ادمین‌های دیگر را اضافه، حذف یا ویرایش کند.",
                size=12, font=FONT, color=TEXT_MUTED),
            ft.Divider(height=1, color=BORDER),
            *admin_rows,
            ft.Row([
                ft.Button(
                    "افزودن ادمین", icon=ft.Icons.PERSON_ADD, height=40,
                    style=ft.ButtonStyle(
                        bgcolor=INK, color=WHITE,
                        shape=ft.RoundedRectangleBorder(radius=R_BTN),
                    ),
                    on_click=_open_add_dialog,
                ),
            ]),
        ], spacing=8), pad=18)
    
        # ── پیام‌رسان بله: توکن ربات و گزارش ارسال — فقط ادمین اصلی ──
        from secret_store import bale_token_status, clear_bale_token, save_bale_token
        import bale as bale_api
        token_field = ft.TextField(
            label="توکن ربات بله", hint_text="در این فیلد می‌ماند و نمایش داده نمی‌شود",
            text_size=13, password=True, can_reveal_password=False,
            autocorrect=False, enable_suggestions=False, expand=True,
        )

        ids_holder = ft.Column([], spacing=4)

        def _save_token(e):
            ok, msg = save_bale_token(token_field.value or "")
            token_field.value = ""
            if ok:
                # توکن بلافاصله با getMe سنجیده می‌شود تا خطای توکن همان‌جا دیده شود
                _good, note = bale_api.check_token()
                msg = f"{msg} — {note}"
            app.snack(msg)
            app.render()

        def _find_ids(e):
            ok, res = bale_api.recent_users()
            if not ok:
                ids_holder.controls = [txt(res, size=12, font=FONT_MED, color=BRAND_RED)]
            elif not res:
                ids_holder.controls = [txt(
                    "هنوز کسی به ربات پیام نداده است. در بله ربات را باز کنید و /start بزنید، "
                    "سپس دوباره این دکمه را بزنید.", size=12, font=FONT, color=TEXT_MUTED)]
            else:
                ids_holder.controls = [txt(
                    f"{u['name'] or 'بی‌نام'} — شناسه: {u['id']}", size=12, font=FONT_MED,
                    color=INK) for u in res]
            app.page.update()

        def _clear_token(e):
            ok, msg = clear_bale_token()
            app.snack(msg)
            app.render()

        log_rows = []
        for row in bale_api.read_log(20):
            ok_row = row.get("status") == "ok"
            log_rows.append(txt(
                f"{row.get('at', '')} — {row.get('kind', '')} — "
                f"{'موفق' if ok_row else 'ناموفق'}"
                + ("" if ok_row else f" ({row.get('detail', '')})"),
                size=11, font=FONT, color=TEXT_MUTED))
        bale_card = card(ft.Column([
            txt("پیام‌رسان بله", size=15, font=FONT_B, color=INK),
            txt(f"وضعیت توکن: {bale_token_status()}", size=12, font=FONT, color=TEXT_MUTED),
            token_field,
            ft.Row([
                ft.Button("ذخیرهٔ توکن", height=40, on_click=_save_token,
                          style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                               shape=ft.RoundedRectangleBorder(radius=R_BTN))),
                ft.OutlinedButton("حذف توکن", height=40, on_click=_clear_token,
                                  style=ft.ButtonStyle(color=INK,
                                                       shape=ft.RoundedRectangleBorder(radius=R_BTN))),
                ft.OutlinedButton("پیدا کردن شناسهٔ بله", height=40, on_click=_find_ids,
                                  style=ft.ButtonStyle(color=INK,
                                                       shape=ft.RoundedRectangleBorder(radius=R_BTN))),
            ], wrap=True, spacing=8),
            ids_holder,
            ft.Divider(height=1, color=BORDER),
            txt("هشدارهای ارسال‌شده به بله (آخرین ۲۰ مورد)", size=13, font=FONT_B, color=INK),
            *(log_rows or [txt("هنوز هشداری ارسال نشده است", size=11, font=FONT, color=TEXT_MUTED)]),
        ], spacing=8), pad=18)
    
    # ── پشتیبان‌گیری — فقط owner ──
    if can_backup(my_role):
        backup_card = card(ft.Column([
            txt("پشتیبان‌گیری", size=15, font=FONT_B, color=INK),
            ft.Switch(label="پشتیبان‌گیری ابری روزانه", value=True,
                      on_change=lambda e: app.snack("تنظیم پشتیبان‌گیری ذخیره شد")),
            ft.Row([
                txt("ساعت اجرا", size=13, font=FONT, color=TEXT_MUTED),
                ft.Container(expand=True),
                ft.Dropdown(
                    width=120, text_size=13, value="23:00",
                    options=[ft.dropdown.Option(key="23:00", text="۲۳:۰۰"),
                             ft.dropdown.Option(key="14:00", text="۱۴:۰۰"),
                             ft.dropdown.Option(key="02:00", text="۰۲:۰۰")],
                ),
            ]),
            ft.Switch(label="پشتیبان‌گیری روی حافظهٔ USB", value=False,
                      on_change=lambda e: app.snack("تنظیم پشتیبان USB ذخیره شد")),
            ft.Row([
                ft.OutlinedButton(
                    "پشتیبان‌گیری فوری", icon=ft.Icons.CLOUD_UPLOAD, height=40,
                    style=ft.ButtonStyle(color=INK,
                                         shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                    on_click=lambda e: app.snack("نسخهٔ پشتیبان ساخته شد — نمونه"),
                ),
            ]),
            txt("آخرین نسخهٔ پشتیبان: امروز ۲۳:۰۰ — موفق", size=12, font=FONT, color=TEXT_MUTED),
        ], spacing=8), pad=18)
    
    # ── آستانه‌های هشدار — همه ──
    from data import can_manage_employee_scanning, monitoring_settings, save_monitoring_settings
    _now = monitoring_settings() or {}
    _current = _now.get("thresholds") or {}
    _can_edit = can_manage_employee_scanning(my_role)
    _fields = [
        ("hr_warn_high", "ضربان بالا — هشدار", "105"),
        ("hr_warn_low", "ضربان پایین — هشدار", "50"),
        ("hr_danger_high", "ضربان بالا — اضطراری", "120"),
        ("hr_danger_low", "ضربان پایین — اضطراری", "45"),
        ("spo2_warn", "اکسیژن — هشدار (٪)", "94"),
        ("spo2_danger", "اکسیژن — اضطراری (٪)", "92"),
        ("battery_warn", "باتری — هشدار (٪)", "20"),
        ("no_data_minutes", "بی‌داده — بعد از (دقیقه)", "30"),
    ]
    threshold_inputs = {}
    for key, label, fallback in _fields:
        threshold_inputs[key] = ft.TextField(
            label=label, value=("%g" % _current[key]) if _current.get(key) is not None else fallback,
            width=160, text_size=13, keyboard_type=ft.KeyboardType.NUMBER,
            disabled=not _can_edit, data="threshold:" + key)
    thresholds_msg = txt("", size=11, font=FONT, color=TEXT_MUTED)

    def _save_thresholds(e):
        payload = {"actor": app.state.get("admin_email", ""),
                   "thresholds": {k: (f.value or "").strip() for k, f in threshold_inputs.items()}}
        ok, err = save_monitoring_settings(payload)
        if ok:
            thresholds_msg.value = "آستانه‌ها ذخیره شد؛ وضعیت کارکن‌ها از همین حالا با آن سنجیده می‌شود."
            thresholds_msg.color = TEXT_MUTED
            app.snack("آستانه‌های هشدار ذخیره شد")
        else:
            thresholds_msg.value = err or "ذخیره نشد"
            thresholds_msg.color = BRAND_RED
        app.page.update()

    thresholds_card = card(ft.Column([
        txt("آستانه‌های هشدار", size=15, font=FONT_B, color=INK),
        txt("ضربان بین حد هشدار و حد اضطراری قرار دارد؛ اکسیژن و باتری هم همین‌طور.",
            size=11, font=FONT, color=TEXT_MUTED),
        ft.Row(list(threshold_inputs.values()), spacing=10, wrap=True, run_spacing=10),
        ft.Row([
            ft.Button(
                "ذخیرهٔ آستانه‌ها", height=40, disabled=not _can_edit,
                on_click=_save_thresholds,
                style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                     shape=ft.RoundedRectangleBorder(radius=R_BTN)),
            ),
        ]),
        thresholds_msg,
        txt("اعمال روی همهٔ مچ‌بندها"
            + ("" if _can_edit else " — فقط مدیرانی که پایش را مدیریت می‌کنند می‌توانند تغییر دهند"),
            size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=18)

    # ── به‌روزرسانی نقشه — فاصلهٔ نمایش را کاربر تعیین می‌کند ──
    _map_refresh_now = int(_now.get("map_refresh_s") or 2)
    map_refresh_f = ft.TextField(
        label="فاصلهٔ به‌روزرسانی نقشه (ثانیه)",
        value=str(_map_refresh_now), width=220, text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        disabled=not _can_edit, data="settings:map-refresh")
    map_refresh_msg = txt("", size=11, font=FONT, color=TEXT_MUTED)

    def _save_map_refresh(e):
        raw = str(map_refresh_f.value or "").strip().translate(_DIGITS)
        if not raw.isascii() or not raw.isdigit() or not 1 <= int(raw) <= 300:
            map_refresh_msg.value = "عدد باید بین ۱ تا ۳۰۰ ثانیه باشد"
            map_refresh_msg.color = BRAND_RED
            app.page.update()
            return
        ok, err = save_monitoring_settings({
            "actor": app.state.get("admin_email", ""),
            "map_refresh_s": int(raw),
        })
        if ok:
            map_refresh_msg.value = ("ذخیره شد؛ نقشه از همین حالا با این فاصله "
                                     "به‌روز می‌شود.")
            map_refresh_msg.color = TEXT_MUTED
            app.snack("فاصلهٔ به‌روزرسانی نقشه ذخیره شد")
        else:
            map_refresh_msg.value = err or "ذخیره نشد"
            map_refresh_msg.color = BRAND_RED
        app.page.update()

    map_refresh_card = card(ft.Column([
        txt("به‌روزرسانی نقشه", size=15, font=FONT_B, color=INK),
        txt("گیت‌وی‌ها هر ۱۰ ثانیه مچ‌بندهای اطراف را می‌فرستند و پل ذخیره می‌کند؛ "
            "این عدد فقط فاصلهٔ تازه‌سازی نمایش روی نقشه است (۱ تا ۳۰۰ ثانیه).",
            size=11, font=FONT, color=TEXT_MUTED),
        ft.Row([
            map_refresh_f,
            ft.Button(
                "ذخیرهٔ فاصلهٔ نقشه", height=40, disabled=not _can_edit,
                on_click=_save_map_refresh,
                style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                     shape=ft.RoundedRectangleBorder(radius=R_BTN)),
            ),
        ], spacing=10, wrap=True),
        map_refresh_msg,
        txt("" if _can_edit else "فقط مدیرانی که پایش را مدیریت می‌کنند می‌توانند تغییر دهند",
            size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=18)

    # ── تعداد تلاش اندازه‌گیری — تنظیم دستی ──
    _attempts_now = int(_now.get("measure_attempts") or 5)
    measure_attempts_f = ft.TextField(
        label="تعداد تلاش اندازه‌گیری در هر نوبت",
        value=str(_attempts_now), width=220, text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        disabled=not _can_edit, data="settings:measure-attempts")
    measure_attempts_msg = txt("", size=11, font=FONT, color=TEXT_MUTED)

    def _save_measure_attempts(e):
        raw = str(measure_attempts_f.value or "").strip().translate(_DIGITS)
        if not raw.isascii() or not raw.isdigit() or not 1 <= int(raw) <= 5:
            measure_attempts_msg.value = "عدد باید بین ۱ تا ۵ باشد"
            measure_attempts_msg.color = BRAND_RED
            app.page.update()
            return
        ok, err = save_monitoring_settings({
            "actor": app.state.get("admin_email", ""),
            "measure_attempts": int(raw),
        })
        if ok:
            measure_attempts_msg.value = ("ذخیره شد؛ گیت‌وی‌ها از سیاست بعدی "
                                          "این تعداد تلاش می‌کنند.")
            measure_attempts_msg.color = TEXT_MUTED
            app.snack("تعداد تلاش اندازه‌گیری ذخیره شد")
        else:
            measure_attempts_msg.value = err or "ذخیره نشد"
            measure_attempts_msg.color = BRAND_RED
        app.page.update()

    measure_attempts_card = card(ft.Column([
        txt("تلاش اندازه‌گیری سلامت", size=15, font=FONT_B, color=INK),
        txt("اگر اندازه‌گیری یک مچ‌بند در نوبت اول ناموفق بود، گیت‌وی تا این "
            "تعداد تلاش می‌کند و فقط بعد از آخرین تلاش خطای «اندازه‌گیری ناموفق» "
            "ثبت می‌شود (۱ تا ۵؛ پیش‌فرض ۵). تا قبل از آخرین تلاش، روی کارت "
            "کارکن و داشبورد چیزی نوشته نمی‌شود و کارت عادی می‌ماند.",
            size=11, font=FONT, color=TEXT_MUTED),
        ft.Row([
            measure_attempts_f,
            ft.Button(
                "ذخیرهٔ تعداد تلاش", height=40, disabled=not _can_edit,
                on_click=_save_measure_attempts,
                style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                     shape=ft.RoundedRectangleBorder(radius=R_BTN)),
            ),
        ], spacing=10, wrap=True),
        measure_attempts_msg,
        txt("" if _can_edit else "فقط مدیرانی که پایش را مدیریت می‌کنند می‌توانند تغییر دهند",
            size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=18)

    # ── قواعد مالکیت و جابه‌جایی مچ‌بند — مقادیر پل ──
    _lease_now = _now.get("lease") or {}
    _lease_hysteresis = int(_lease_now.get("hysteresis_db") or 8)
    _lease_hold = int(_lease_now.get("hold_s") or 10)
    _lease_ttl = int(_lease_now.get("ttl_s") or 30)
    lease_hysteresis_f = ft.TextField(
        label="اختلاف سیگنال لازم برای جابه‌جایی (dB)",
        value=str(_lease_hysteresis), width=200, text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        disabled=not _can_edit, data="settings:lease-hysteresis")
    lease_hold_f = ft.TextField(
        label="مدت پیاپی بهتر بودن (ثانیه)",
        value=str(_lease_hold), width=200, text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        disabled=not _can_edit, data="settings:lease-hold")
    lease_ttl_f = ft.TextField(
        label="مهلت نبودِ تازه توسط مالک (ثانیه)",
        value=str(_lease_ttl), width=200, text_size=13,
        keyboard_type=ft.KeyboardType.NUMBER,
        input_filter=ft.NumbersOnlyInputFilter(),
        disabled=not _can_edit, data="settings:lease-ttl")
    lease_msg = txt("", size=11, font=FONT, color=TEXT_MUTED)

    def _save_lease_settings(e):
        fields = (("hysteresis_db", lease_hysteresis_f, 0, 20),
                  ("hold_s", lease_hold_f, 1, 120),
                  ("ttl_s", lease_ttl_f, 5, 600))
        values = {}
        for key, field, low, high in fields:
            raw = str(field.value or "").strip().translate(_DIGITS)
            if not raw.isascii() or not raw.isdigit():
                lease_msg.value = "هر سه عدد باید ارقام عددی باشند"
                lease_msg.color = BRAND_RED
                app.page.update()
                return
            value = int(raw)
            if not low <= value <= high:
                lease_msg.value = f"«{key}» باید بین {low} و {high} باشد"
                lease_msg.color = BRAND_RED
                app.page.update()
                return
            values[key] = value
        ok, err = save_monitoring_settings({
            "actor": app.state.get("admin_email", ""),
            "lease": values,
        })
        if ok:
            lease_msg.value = ("ذخیره شد؛ قواعد مالکیت از همین حالا با این مقادیر "
                               "اعمال می‌شوند (بدون ری‌استارت).")
            lease_msg.color = TEXT_MUTED
            app.snack("قواعد مالکیت ذخیره شد")
        else:
            lease_msg.value = err or "ذخیره نشد"
            lease_msg.color = BRAND_RED
        app.page.update()

    lease_card = card(ft.Column([
        txt("قواعد مالکیت و جابه‌جایی مچ‌بند", size=15, font=FONT_B, color=INK),
        txt("این سه عدد روی پل (سرور میزبان) هستند و تغییرشان نیاز به ری‌استارت "
            "نمی‌باشد؛ فریمور گیت‌وی هم‌زمان تغییر نمی‌کند. "
            "اختلاف سیگنال: گیت‌وی دیگر فقط وقتی مالک می‌شود که حداقل این میزان dB "
            "بهتر باشد؛ مدت پیاپی: این برتری باید به‌همین مدت پیاپی تثبیت شود؛ "
            "مهلت: اگر مالک این مدت مچ‌بند را نبیند، مالکیت واگذار می‌شود.",
            size=11, font=FONT, color=TEXT_MUTED),
        ft.Row([lease_hysteresis_f, lease_hold_f, lease_ttl_f], spacing=10, wrap=True),
        ft.Button(
            "ذخیرهٔ قواعد مالکیت", height=40, disabled=not _can_edit,
            on_click=_save_lease_settings,
            style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                 shape=ft.RoundedRectangleBorder(radius=R_BTN)),
        ),
        lease_msg,
        txt("پیش‌فرض‌ها: ۸ dB، ۱۰ ثانیه، ۳۰ ثانیه"
            + ("" if _can_edit else " — فقط مدیرانی که پایش را مدیریت می‌کنند می‌توانند تغییر دهند"),
            size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=10), pad=18)

    # ── حالت آپدیت وای‌فای گیتوی‌ها — رمز ثابت AP ──
    wifi_card = None
    if can_manage_gateways(my_role):
        wifi_pass_field = ft.TextField(
            label="رمز حالت آپدیت وای‌فای گیتوی‌ها",
            hint_text="۸ تا ۶۳ نویسه، بدون فاصله — رمز هات‌اسپات و ورود به پنل OTA",
            text_size=13, password=True, can_reveal_password=True,
            expand=True, autocorrect=False, enable_suggestions=False,
            data="settings:wifi-password")
        wifi_status_txt = txt(f"وضعیت رمز فعلی: {wifi_ap_password_status()}",
                              size=12, font=FONT_MED, color=INK)

        def _save_wifi_pass(e=None):
            ok, msg = save_wifi_ap_password(wifi_pass_field.value or "")
            if ok:
                wifi_pass_field.value = ""
            wifi_status_txt.value = f"وضعیت رمز فعلی: {wifi_ap_password_status()}"
            app.snack(msg)
            app.page.update()

        def _clear_wifi_pass(e=None):
            ok, msg = clear_wifi_ap_password()
            wifi_status_txt.value = f"وضعیت رمز فعلی: {wifi_ap_password_status()}"
            app.snack(msg)
            app.page.update()

        wifi_card = card(ft.Column([
            txt("حالت آپدیت وای‌فای گیتوی‌ها (OTA)", size=15, font=FONT_B, color=INK),
            txt("همین رمز ثابت، رمز هات‌اسپات گیتوی و رمز ورود به پنل OTA در آدرس "
                "192.168.4.1 است. رمز فقط در این سیستم ذخیره می‌شود، در لاگ و مخزن "
                "نمی‌رود و هنگام روشن‌کردن حالت آپدیت به گیتوی فرستاده می‌شود.",
                size=12, font=FONT, color=TEXT_MUTED),
            wifi_status_txt,
            ft.Row([wifi_pass_field], spacing=0),
            ft.Row([
                ft.Button("ذخیرهٔ رمز", icon=ft.Icons.SAVE_OUTLINED, height=40,
                          style=ft.ButtonStyle(bgcolor=INK, color=WHITE,
                                               shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                          on_click=_save_wifi_pass),
                ft.OutlinedButton("حذف رمز", icon=ft.Icons.DELETE_OUTLINE, height=40,
                                  style=ft.ButtonStyle(color=INK,
                                                       shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                                  on_click=_clear_wifi_pass),
            ], spacing=8),
        ], spacing=8), pad=18)

    # ═══════════ دسترسی از اینترنت — فقط ادمین اصلی ═══════════
    if can_manage_remote(my_role):
        rs = remote_status() or {}
        # رنگ سبز فقط وقتی که تونل واقعاً به کلادفلر رسیده باشد؛ اگر پروسه
        # بالاست ولی وصل نیست (اینترنت/فایروال بسته) هشداری کهربایی می‌دهیم.
        if rs.get("connected") and rs.get("locked"):
            net_color = "#1E8E4E"
        elif rs.get("connected"):
            net_color = "#B26900"
        elif rs.get("running"):
            net_color = "#B26900"
        else:
            net_color = "#9AA0A6"

        def _net_setup(e=None):
            ok, msg = remote_setup()
            app.snack(msg)
            app.render()

        def _net_down(e=None):
            ok, msg = remote_down()
            app.snack(msg)
            app.render()

        def _net_auto(e):
            ok, msg = remote_set_autostart(bool(e.control.value))
            app.snack(msg)

        cf_token_field = ft.TextField(
            label="توکن API کلادفلر", text_size=13, password=True,
            can_reveal_password=True, autocorrect=False,
            enable_suggestions=False, expand=True,
            hint_text="توکن را اینجا بچسبانید",
        )

        def _net_save_token(e=None):
            ok, msg = remote_save_token(cf_token_field.value or "")
            cf_token_field.value = ""
            app.snack(msg)
            app.render()

        def _net_add(e=None):
            ok, msg = remote_add_email(net_new_email.value or "")
            app.snack(msg)
            if ok:
                net_new_email.value = ""
                app.render()

        def _net_rm(addr):
            def _do(e=None):
                ok, msg = remote_remove_email(addr)
                app.snack(msg)
                app.render()
            return _do

        async def _net_copy(e=None):
            url = rs.get("url") or ""
            try:
                svc = getattr(app.page, "services", None)
                if svc is not None and url:
                    clip = ft.Clipboard()
                    svc.append(clip)
                    await clip.set(url)
                    app.snack("آدرس کپی شد")
                else:
                    app.snack("کپی خودکار ممکن نشد — آدرس را دستی انتخاب کن")
            except Exception:
                app.snack("کپی خودکار ممکن نشد — آدرس را دستی انتخاب کن")

        net_new_email = ft.TextField(hint_text="ایمیل ادمین", text_size=13,
                                     expand=True)

        net_email_rows = [
            ft.Row([
                ft.Icon(ft.Icons.MAIL_OUTLINE, size=16, color=INK),
                ft.Container(content=txt(addr, size=13, font=FONT, color=INK),
                             expand=True),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_size=16,
                              icon_color="#B3261E", tooltip="حذف",
                              on_click=_net_rm(addr)),
            ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)
            for addr in (rs.get("emails") or [])
        ] or [txt("هنوز ایمیلی تعریف نشده — اولین ایمیل ادمین را اضافه کن.",
                  size=12, font=FONT, color=TEXT_MUTED)]

        net_card = card(ft.Column([
            txt("دسترسی از اینترنت", size=15, font=FONT_B, color=INK),
            txt("پنل از بیرون با قفل ایمیلی کلادفلر باز می‌شود — ایمیل‌های مجاز "
                "در بخش «مدیریت ادمین‌ها» تعریف می‌شوند.",
                size=12, font=FONT, color=TEXT_MUTED),
            ft.Row([
                ft.Container(width=8, height=8, border_radius=4,
                             bgcolor=net_color),
                txt("وضعیت: " + (rs.get("label") or "—"), size=13,
                    font=FONT_MED, color=INK),
                ft.Container(expand=True),
                ft.IconButton(ft.Icons.REFRESH, icon_size=18, icon_color=INK,
                              tooltip="به‌روزرسانی",
                              on_click=lambda e: app.render()),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            txt(rs.get("detail") or "", size=11, font=FONT, color=TEXT_MUTED),
            txt("توکن API: " + ("ذخیره شده" if remote_token_saved() else "ثبت نشده"),
                size=12, font=FONT_MED, color=INK),
            ft.Row([
                cf_token_field,
                ft.Button("ذخیرهٔ توکن", height=40, on_click=_net_save_token,
                          style=ft.ButtonStyle(
                              bgcolor=INK, color=WHITE,
                              shape=ft.RoundedRectangleBorder(radius=R_BTN))),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            txt("توکن را در داشبورد کلادفلر بسازید (راهنما در پیام کانال). "
                "فقط روی همین سیستم، در فایلی با دسترسی محدود ذخیره می‌شود.",
                size=11, font=FONT, color=TEXT_MUTED),
            ft.Row([
                ft.Button("راه‌اندازی و اتصال", icon=ft.Icons.LINK, height=38,
                          style=ft.ButtonStyle(
                              bgcolor=INK, color=WHITE,
                              shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                          on_click=_net_setup),
                ft.OutlinedButton("قطع اتصال", icon=ft.Icons.LINK_OFF, height=38,
                                  style=ft.ButtonStyle(
                                      color=INK,
                                      shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                                  on_click=_net_down),
            ], spacing=10, wrap=True, run_spacing=8),
            ft.Switch(label="اتصال خودکار هنگام اجرای برنامه",
                      value=bool(rs.get("auto_start")), on_change=_net_auto),
            ft.Divider(height=1, color=BORDER),
            ft.Row([
                txt("آدرس پنل:", size=12, font=FONT, color=TEXT_MUTED),
                ft.Container(content=ft.Text(rs.get("url") or "—", size=13,
                                             font_family=FONT, color=INK,
                                             selectable=True), expand=True),
                ft.IconButton(ft.Icons.COPY, icon_size=16, icon_color=INK,
                              tooltip="کپی آدرس", on_click=_net_copy),
            ], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=8), pad=18)
    
    # ═══════════ لاگ برنامه — فقط ادمین اصلی ═══════════
    if can_view_logs(my_role):
        logs_card = card(ft.Column([
            txt("لاگ برنامه", size=15, font=FONT_B, color=INK),
            txt("رخدادها و خطاهای خود برنامه برای عیب‌یابی — دادهٔ سلامت در لاگ "
                "نوشته نمی‌شود.", size=12, font=FONT, color=TEXT_MUTED),
            ft.Row([
                ft.OutlinedButton(
                    "مشاهدهٔ لاگ", icon=ft.Icons.ARTICLE_OUTLINED, height=40,
                    style=ft.ButtonStyle(color=INK,
                                         shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                    on_click=lambda e: app.go("logs"),
                ),
                ft.OutlinedButton(
                    "خروجی zip", icon=ft.Icons.DOWNLOAD, height=40,
                    style=ft.ButtonStyle(color=INK,
                                         shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                    on_click=lambda e: export_logs(app),
                ),
            ], spacing=10, wrap=True, run_spacing=8),
        ], spacing=8), pad=18)
    
    # ═══════════ دربارهٔ سامانه — همه ═══════════
    about_card = card(ft.Column([
        txt("دربارهٔ سامانه", size=15, font=FONT_B, color=INK),
        kv_row("نسخه", f"{APP_VERSION} — {latest_changes(1)[0]['date']}"),
        kv_row("برند", "موتوسل — کارخانه رزتاش"),
        kv_row("فناوری", "Flet — دسکتاپ اتاق HSE"),
        kv_row("وضعیت داده‌ها", "نمایشی — اتصال به بک‌اند در فاز ۲"),
        txt("لیست تغییرات", size=13, font=FONT_B, color=INK),
        *[ft.Column([
            txt(f"نسخهٔ {entry['version']} — {entry['date']}", size=12, font=FONT_MED, color=INK),
            *[txt(f"• {change}", size=11, font=FONT, color=TEXT_MUTED) for change in entry["changes"]],
        ], spacing=3) for entry in latest_changes(3)],
        txt("مستندات کامل طراحی در فایل DESIGN.md مخزن پروژه", size=11,
            font=FONT, color=TEXT_MUTED),
    ], spacing=8), pad=18)

    # ═══════════ چیدمان دوستونه — هر کارت با نام خودش، نه با ترتیب ═══════════
    left_col = [c for c in (profile_card, admins_card, net_card, logs_card) if c is not None]
    right_col = [c for c in (bale_card, backup_card, thresholds_card,
                             map_refresh_card, measure_attempts_card, lease_card, wifi_card,
                             about_card)
                 if c is not None]

    return ft.Column([
        flow(app, [
            ft.Container(expand=True, content=ft.Column(left_col, spacing=14)),
            ft.Container(expand=True, content=ft.Column(right_col, spacing=14)),
        ], spacing=14, row_kw={"vertical_alignment": ft.CrossAxisAlignment.START}),
    ], scroll=ft.ScrollMode.AUTO, expand=True)
