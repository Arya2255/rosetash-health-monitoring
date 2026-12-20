# -*- coding: utf-8 -*-
"""تنظیمات — پشتیبان‌گیری، آستانه‌های هشدار، کاربران و دربارهٔ سامانه."""

import os
import flet as ft
import applog

from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INK, R_BTN, TEXT_MUTED, WHITE, txt,
)
from components.common import card, kv_row
from components.monitoring import alert_thresholds_card
from views.logs import export_logs  # noqa: E402
from layout import flow
from data import (
    remote_add_email, remote_down, remote_remove_email,
    remote_set_autostart, remote_setup, remote_status,
    can_backup, can_edit_map, can_manage_admins, can_manage_gateways,
    can_manage_remote, can_view_logs, can_view_settings, get_role, list_admins,
    remove_admin, set_role, set_allowed_emails,
    get_admin_name, set_admin_name,
    wifi_ap_password_status, save_wifi_ap_password,
    clear_wifi_ap_password,
)
from remote import _home as cf_home
from admin_roles import DEFAULT_OWNER, set_admin_bale, set_admin_login
from app_info import APP_VERSION, latest_changes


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

    sections = []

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
        sections.append(admins_card)

        # ── پیام‌رسان بله: توکن ربات و گزارش ارسال — فقط ادمین اصلی ──
        from secret_store import bale_token_status, clear_bale_token, save_bale_token
        import bale as bale_api
        token_field = ft.TextField(
            label="توکن ربات بله", hint_text="در این فیلد می‌ماند و نمایش داده نمی‌شود",
            text_size=13, password=True, can_reveal_password=False,
            autocorrect=False, enable_suggestions=False, expand=True,
        )

        def _save_token(e):
            ok, msg = save_bale_token(token_field.value or "")
            token_field.value = ""
            app.snack(msg)
            app.render()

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
            ]),
            ft.Divider(height=1, color=BORDER),
            txt("هشدارهای ارسال‌شده به بله (آخرین ۲۰ مورد)", size=13, font=FONT_B, color=INK),
            *(log_rows or [txt("هنوز هشداری ارسال نشده است", size=11, font=FONT, color=TEXT_MUTED)]),
        ], spacing=8), pad=18)
        sections.append(bale_card)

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
        sections.append(backup_card)

    # ── حالت آپدیت وای‌فای گیتوی‌ها — رمز ثابت AP ──
    if can_manage_gateways(my_role):
        wifi_pass_field = ft.TextField(
            label="رمز حالت آپدیت وای‌فای گیتوی‌ها",
            hint_text="۸ تا ۶۳ نویسه، بدون فاصله — رمز هات‌اسپات و ورود به پنل OTA",
            text_size=13,
            password=True,
            can_reveal_password=True,
            expand=True,
            autocorrect=False,
            enable_suggestions=False,
        )

        def _save_wifi_pass(e=None):
            ok, msg = save_wifi_ap_password(wifi_pass_field.value or "")
            if ok:
                wifi_pass_field.value = ""
            app.snack(msg)
            app.render()

        def _clear_wifi_pass(e=None):
            ok, msg = clear_wifi_ap_password()
            app.snack(msg)
            app.render()

        wifi_card = card(ft.Column([
            txt("حالت آپدیت وای‌فای گیتوی‌ها (OTA)", size=15, font=FONT_B, color=INK),
            txt("همین رمز ثابت، رمز هات‌اسپات گیتوی و رمز ورود به پنل OTA در آدرس "
                "192.168.4.1 است. رمز فقط در این سیستم ذخیره می‌شود، در لاگ و مخزن "
                "نمی‌رود و هنگام روشن‌کردن حالت آپدیت به گیتوی فرستاده می‌شود.",
                size=12, font=FONT, color=TEXT_MUTED),
            txt(f"وضعیت رمز فعلی: {wifi_ap_password_status()}", size=12, font=FONT_MED, color=INK),
            wifi_pass_field,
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
        sections.append(wifi_card)

    sections.append(alert_thresholds_card(app))

    # ═══════════ دسترسی از اینترنت — فقط ادمین اصلی ═══════════
    if can_manage_remote(my_role):
        rs = remote_status() or {}
        if rs.get("running") and rs.get("locked"):
            net_color = "#1E8E4E"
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

        def _net_copy(e=None):
            url = rs.get("url") or ""
            try:
                svc = getattr(app.page, "services", None)
                if svc is not None and url:
                    clip = ft.Clipboard()
                    svc.append(clip)
                    clip.set(url)
                    app.snack("آدرس کپی شد")
                else:
                    app.snack("کپی خودکار ممکن نشد — آدرس را دستی انتخاب کن")
            except Exception:
                app.snack("کپی خودکار ممکن نشد — آدرس را دستی انتخاب کن")

        # ── توکن API کلادفلر ──
        cf_token_field = ft.TextField(
            label="توکن API کلادفلر",
            hint_text="توکن API با دسترسی Zone:Read, Tunnel:Edit",
            text_size=13,
            password=True,
            can_reveal_password=True,
            expand=True,
            autocorrect=False,
            enable_suggestions=False,
        )

        def _load_cf_token(e=None):
            """بارگذاری توکن ذخیره‌شده (فقط نشان می‌دهد که توکنی وجود دارد)."""
            token_path = os.path.join(cf_home(), "rosetash-cf-api-token")
            if os.path.exists(token_path):
                cf_token_field.value = "••••••••••••••••"
                app.snack("توکن از قبل ذخیره شده است")
            else:
                app.snack("توکنی ذخیره نشده است")
            app.page.update()

        def _save_cf_token(e=None):
            """ذخیرهٔ توکن API کلادفلر در فایل کنار برنامه."""
            token = (cf_token_field.value or "").strip()
            if not token:
                app.snack("توکن خالی است")
                return
            token_path = os.path.join(cf_home(), "rosetash-cf-api-token")
            try:
                with open(token_path, "w", encoding="utf-8") as f:
                    f.write(token)
                os.chmod(token_path, 0o600)
                cf_token_field.value = ""
                app.snack("توکن API کلادفلر ذخیره شد")
                app.render()
            except Exception as ex:
                app.snack(f"ذخیرهٔ توکن ناموفق: {ex}")

        def _clear_cf_token(e=None):
            """حذف توکن ذخیره‌شده."""
            token_path = os.path.join(cf_home(), "rosetash-cf-api-token")
            try:
                if os.path.exists(token_path):
                    os.remove(token_path)
                app.snack("توکن API کلادفلر حذف شد")
                app.render()
            except Exception as ex:
                app.snack(f"حذف توکن ناموفق: {ex}")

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
            ft.Divider(height=1, color=BORDER),
            txt("توکن API کلادفلر", size=13, font=FONT_B, color=INK),
            txt("توکن با دسترسی Zone:Read و Tunnel:Edit را از داشبورد کلادفلر بگیرید و اینجا ذخیره کنید.",
                size=11, font=FONT, color=TEXT_MUTED),
            ft.Row([
                cf_token_field,
            ], spacing=8),
            ft.Row([
                ft.Button("ذخیرهٔ توکن", icon=ft.Icons.SAVE, height=38,
                          style=ft.ButtonStyle(
                              bgcolor=INK, color=WHITE,
                              shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                          on_click=_save_cf_token),
                ft.OutlinedButton("حذف توکن", icon=ft.Icons.DELETE_OUTLINE, height=38,
                                  style=ft.ButtonStyle(
                                      color=INK,
                                      shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                                  on_click=_clear_cf_token),
            ], spacing=10, wrap=True, run_spacing=8),
            ft.Divider(height=1, color=BORDER),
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
        sections.append(net_card)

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
        sections.append(logs_card)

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
    sections.append(about_card)

    # ═══════════ چیدمان دوستونه ═══════════
    left_col = [profile_card] if profile_card is not None else []
    right_col = []
    
    if is_owner:
        # مدیریت ادمین اول
        left_col.append(sections.pop(0) if sections else None)
    
    if can_backup(my_role):
        # پشتیبان‌گیری
        right_col.append(sections.pop(0) if sections else None)
    
    if can_manage_remote(my_role):
        # دسترسی از اینترنت
        left_col.append(sections.pop(0) if sections else None)
    
    # آستانه‌ها همیشه هست
    right_col.append(sections.pop(0) if sections else None)
    
    if can_view_logs(my_role):
        # لاگ
        left_col.append(sections.pop(0) if sections else None)
    
    # درباره
    right_col.append(sections.pop(0) if sections else None)
    
    # حذف Noneها
    left_col = [s for s in left_col if s]
    right_col = [s for s in right_col if s]

    return ft.Column([
        flow(app, [
            ft.Container(expand=True, content=ft.Column(left_col, spacing=14)),
            ft.Container(expand=True, content=ft.Column(right_col, spacing=14)),
        ], spacing=14, row_kw={"vertical_alignment": ft.CrossAxisAlignment.START}),
    ], scroll=ft.ScrollMode.AUTO, expand=True)
