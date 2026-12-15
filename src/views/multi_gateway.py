# -*- coding: utf-8 -*-
"""صفحهٔ «چند گیت‌وی» — تنظیم دوره، نقشهٔ مچ‌بندها، هشدارها و نتیجهٔ آخرین دور.

منطق کامل در src/multi_gateway.py است و تفسیر پاسخ پل در src/multi_gateway_ui.py.
این صفحه هیچ قاعدهٔ تخصیص یا میانگینی را تکرار نمی‌کند؛ فقط نمایش می‌دهد و
تنظیمات را از طریق لایهٔ داده (data.py) ذخیره می‌کند.
"""

import asyncio

import flet as ft

from theme import (
    BORDER, DANGER, FONT, FONT_B, INK, OFFLINE, OK, TEXT_MUTED, WARN, txt,
)
from data import (
    MAP_IMAGE, MAP_IMAGE_H, MAP_IMAGE_W,
    can_manage_gateways, live_gateways, live_status, multi_gateway_state,
    save_multi_gateway_settings,
)
from components.common import card, section_header
from multi_gateway_ui import (
    build_alerts, map_points, parse_settings, read_state, round_header, round_rows,
    settings_payload,
)

MAP_W = 640
MAP_H = round(MAP_W * MAP_IMAGE_H / MAP_IMAGE_W)
DOT = 12
QUALITY_COLOR = {"ok": OK, "low": WARN, "stale": TEXT_MUTED, "none": OFFLINE}


def _notice(text, color=TEXT_MUTED):
    return card(txt(text, size=13, font=FONT, color=color))


def _settings_card(app, state, can_edit):
    values = state["settings"]
    build_cap = state["build_cap"]
    period = ft.TextField(label="دوره گزارش RSSI (ثانیه)", value=str(values["rssi_period_s"]),
                          keyboard_type=ft.KeyboardType.NUMBER, disabled=not can_edit,
                          expand=True)
    conn = ft.TextField(label="سقف اتصال هم‌زمان هر گیت‌وی", value=str(values["max_conn"]),
                        keyboard_type=ft.KeyboardType.NUMBER, disabled=not can_edit,
                        expand=True)
    move = ft.TextField(label="آستانهٔ جابه‌جایی (بار)", value=str(values["move_alert_count"]),
                        keyboard_type=ft.KeyboardType.NUMBER, disabled=not can_edit,
                        expand=True)
    effective = state["effective_max_conn"]
    effective_text = (f"سقف مؤثر روی گیت‌وی: {effective} (سقف این بیلد: {build_cap})"
                      if effective is not None
                      else "سقف مؤثر هنوز از پل گزارش نشده است")

    async def _save(e=None):
        parsed, notes, error = parse_settings(
            period.value, conn.value, move.value, build_cap=build_cap)
        if error:
            app.snack(error)
            return
        payload = settings_payload(parsed, values["move_hysteresis_db"])
        actor = app.state.get("admin_email") or ""
        ok, message = await asyncio.to_thread(
            save_multi_gateway_settings, payload, actor=actor)
        app.snack(" ".join([message or "ذخیره شد"] + notes) if ok else message)
        if ok:
            app.render()

    save_btn = ft.Button(
        "ذخیره تنظیمات", height=36, disabled=not can_edit,
        on_click=_save if can_edit else None,
    )
    return card(ft.Column([
        txt("تنظیمات چند گیت‌وی", size=16, font=FONT_B, color=INK),
        ft.Row([period, conn], spacing=10),
        ft.Row([move], spacing=10),
        txt(effective_text, size=12, font=FONT, color=TEXT_MUTED),
        ft.Row([save_btn], alignment=ft.MainAxisAlignment.END),
    ], spacing=10))


def _map_card(state):
    points = map_points(state)
    children = [ft.Image(src=MAP_IMAGE, width=MAP_W, height=MAP_H, fit=ft.BoxFit.FILL)]
    for gw in state["gateways"]:
        children.append(ft.Container(
            left=gw["x"] * MAP_W - DOT / 2, top=gw["y"] * MAP_H - DOT / 2,
            width=DOT, height=DOT, bgcolor=INK, border_radius=2,
            tooltip=f"گیت‌وی {gw['label']}"))
    legend_rows = []
    for p in points:
        if p["status"] == "unassigned":
            status_text = "تخصیص‌نشده"
        elif p["gw"]:
            status_text = f"گیت‌وی {p['gw']}"
        else:
            status_text = "تخصیص‌نشده"
        color = OFFLINE if p["pos"] is None or p["status"] == "unassigned" \
            else QUALITY_COLOR.get(p["quality"], OFFLINE)
        if p["pos"] is not None:
            x, y = p["pos"]
            children.append(ft.Container(
                left=x * MAP_W - DOT / 2, top=y * MAP_H - DOT / 2, width=DOT, height=DOT,
                bgcolor=color, border_radius=DOT / 2,
                tooltip=f"{p['mac']} — {p['label']}"))
        legend_rows.append(ft.Row([
            ft.Container(width=DOT, height=DOT, bgcolor=color, border_radius=DOT / 2),
            txt(f"{p['mac']} — {status_text} — {p['label']}", size=12, font=FONT, color=INK),
        ], spacing=8))
    if not points:
        legend_rows.append(txt("هنوز مچ‌بندی در این طرح دیده نشده است",
                               size=12, font=FONT, color=TEXT_MUTED))
    return card(ft.Column([
        txt("نقشهٔ مچ‌بندها", size=16, font=FONT_B, color=INK),
        txt("موقعیت از میانگین وزنی RSSI گیت‌وی‌ها. دقت کم یعنی فقط یک گیت‌وی دیده است. "
            "مچ‌بند تخصیص‌نشده در این دور اندازه‌گیری نمی‌شود.",
            size=12, font=FONT, color=TEXT_MUTED),
        ft.Stack(children, width=MAP_W, height=MAP_H),
        ft.Column(legend_rows, spacing=4),
    ], spacing=10))


def _alerts_card(state):
    alerts = build_alerts(state)
    if not alerts:
        body = [txt("هشداری نیست", size=13, font=FONT, color=OK)]
    else:
        body = [txt(a["text"], size=13, font=FONT_B,
                    color=DANGER if a["kind"] == "gas" else WARN) for a in alerts]
    return card(ft.Column([
        txt(f"هشدارها ({len(alerts)})", size=16, font=FONT_B, color=INK),
        *body,
    ], spacing=8))


def _round_card(state):
    rows = round_rows(state)
    body = [txt(round_header(state), size=13, font=FONT, color=TEXT_MUTED)]
    for row in rows:
        detail = f"گیت‌وی {row['gw']}" if row["gw"] else ""
        if row["status"] == "unassigned":
            color = WARN
        else:
            color = OK if row["ok"] else DANGER
        body.append(ft.Row([
            txt(row["mac"], size=12, font=FONT, color=INK),
            txt(detail, size=12, font=FONT, color=TEXT_MUTED),
            txt(row["label"], size=12, font=FONT_B, color=color),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN))
    if not rows and state["last"] is not None:
        body.append(txt("نتیجه‌ای برای نمایش نیست", size=12, font=FONT, color=TEXT_MUTED))
    return card(ft.Column([
        txt("نتیجهٔ آخرین دور", size=16, font=FONT_B, color=INK),
        ft.Divider(height=1, color=BORDER),
        *body,
    ], spacing=8))


def multi_gateway_view(app):
    """صفحهٔ «چند گیت‌وی». اگر پل در دسترس نباشد، فقط پیام صادقانه نشان می‌دهد."""
    my_role = app.state.get("role", "viewer")
    can_edit = bool(app.state.get("logged_in") and can_manage_gateways(my_role))
    status = live_status() or {}
    state = read_state(multi_gateway_state(),
                       gateways=live_gateways() or [],
                       alerts=status.get("alerts_active") or [])

    back = ft.Button("گیت‌وی‌ها", height=36, on_click=lambda e: app.go("gateways"))
    header = section_header(
        "چند گیت‌وی", "دوره، نقشه، هشدارها و نتیجهٔ آخرین دور", trailing=back)

    if state is None:
        body = [_notice("پل در دسترس نیست یا هنوز طرح چند گیت‌وی را نمی‌دهد. "
                        "وقتی پل آماده شود، تنظیمات و نقشه اینجا نشان داده می‌شود.")]
    else:
        body = [
            _settings_card(app, state, can_edit),
            _map_card(state),
            _alerts_card(state),
            _round_card(state),
        ]
    return ft.Column([header, *body], spacing=14, scroll=ft.ScrollMode.AUTO, expand=True)
