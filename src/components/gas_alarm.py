# -*- coding: utf-8 -*-
"""کارت «آژیر دستی» — روشن/خاموش کردن رلهٔ آژیر گیت‌وی بدون نیاز به هشدار.

فقط ادمین اصلی می‌تواند فرمان بدهد (پل هم همین را کنترل می‌کند). پاسخ واقعی
رله از رویداد گیت‌وی (alarm_on / alarm_off) می‌آید، نه از همین دکمه.
"""

import flet as ft

from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INK, OK, R_BTN, TEXT_MUTED, WHITE, txt,
)
from components.common import card
from live import set_gateway_alarm
import applog


def _relay_button(app, gw, label, state, enabled):
    def _on_click(e):
        actor = app.state.get("admin_email", "")
        notify = bool(app.state.get("manual_alarm_notify", False))

        def _run():
            ok, msg = set_gateway_alarm(gw, state, actor=actor, notify=notify)
            applog.event("آژیر دستی", "روشن" if state == "on" else "خاموش", ok=ok, gw=gw, notify=notify)
            app.snack(("آژیر " + ("روشن" if state == "on" else "خاموش")
                       + " شد — فرمان به گیت‌وی رسید")
                      if ok else f"فرمان آژیر نرسید: {msg}")

        app.page.run_thread(_run)  # پیام به پل روی رشتهٔ جدا؛ صفحه باز می‌ماند

    return ft.Button(
        label, height=34, disabled=not enabled, on_click=_on_click,
        data=f"alarm:{state}:{gw}",
        style=ft.ButtonStyle(
            bgcolor=INK if state == "on" else WHITE,
            color=WHITE if state == "on" else INK,
            shape=ft.RoundedRectangleBorder(radius=R_BTN),
            side=ft.BorderSide(1, INK),
        ),
    )


def manual_alarm_card(app, gateways, can_control: bool):
    """فهرست گیت‌وی‌های نصب‌شدهٔ آنلاین با دکمه‌های روشن و خاموش."""
    head = txt("آژیر دستی (رله)", size=15, font=FONT_B, color=INK)
    if gateways is None:
        body = [txt("پل در دسترس نیست — آژیر فعلاً قابل کنترل نیست.",
                    size=12, font=FONT, color=TEXT_MUTED)]
    else:
        rows = [g for g in gateways if g.get("registered") and g.get("gw") and g.get("relay_enabled")]
        if not rows:
            body = [txt("هیچ گیت‌وی‌ای برای رله انتخاب نشده. در فرم گیت‌وی گزینهٔ رله را روشن کنید.",
                        size=12, font=FONT, color=TEXT_MUTED)]
        else:
            body = []
            for g in rows:
                online = bool(g.get("online"))
                name = g.get("label") or g.get("gw")
                sub = "آنلاین" if online else "آفلاین — فرمان نمی‌رسد"
                body.append(ft.Row([
                    ft.Column([
                        txt(name, size=13, font=FONT_MED, color=INK),
                        txt(sub, size=11, font=FONT,
                            color=OK if online else TEXT_MUTED),
                    ], spacing=1, expand=True),
                    _relay_button(app, g["gw"], "فعال‌سازی رله", "on",
                                  can_control and online),
                    _relay_button(app, g["gw"], "غیرفعال‌سازی رله", "off",
                                  can_control and online),
                ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
                body.append(ft.Divider(height=1, color=BORDER))
    if can_control:
        def _on_notify(e):
            app.state["manual_alarm_notify"] = bool(e.control.value)

        body.append(ft.Checkbox(
            label="همراه با آژیر، پیام بله هم برای ادمین‌ها برود",
            value=bool(app.state.get("manual_alarm_notify", False)),
            on_change=_on_notify, label_style=ft.TextStyle(font_family=FONT, size=12)))
    if not can_control:
        body.append(txt("فقط ادمین اصلی می‌تواند آژیر را روشن یا خاموش کند.",
                        size=11, font=FONT, color=TEXT_MUTED))
    return card(ft.Column([head, *body], spacing=8), pad=18)
