# -*- coding: utf-8 -*-
"""بخش «جدول اسکن» — کدام مچ‌بند به کدام گیت‌وی وصل است، برنامهٔ هر گیت‌وی و نتیجهٔ اسکن‌ها.

فقط خواندنی؛ داده از پل زنده (/api/scan-board) می‌آید. «در حال اسکن» فقط با رویداد
شروع اسکن فرم‌ور جدید دیده می‌شود؛ «منتظر اسکن» یعنی رویداد شروعی نرسیده است.
زمان‌ها ساعت این رایانه است.
"""

import asyncio
from datetime import datetime

import flet as ft

from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INK, OFFLINE, OK, R_CARD, TEXT_MAIN,
    TEXT_MUTED, WHITE, fa_num, txt,
)
import applog
from data import live_scan_board
from layout import is_phone, page_scroll
from components.common import SHADOW, card, rel_age

STATE_LABEL = {
    "scanning": ("در حال اسکن", "#2563EB"),
    "waiting": ("منتظر اسکن", "#B4690E"),
    "done": ("تمام شد", OK),
    "failed": ("ناموفق", "#B42318"),
    "off_duty": ("خارج از شیفت", TEXT_MUTED),
}
FAIL_LABEL = {
    "none": "—", "connect": "اتصال ناموفق", "subscribe": "اشتراک ناموفق",
    "write": "ارسال فرمان ناموفق", "timeout": "زمان تمام شد",
    "policy": "سیاست اجازه نداد",
}


def _clock(ts) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(float(ts)).strftime("%H:%M:%S")


def _pair(label: str, value: str, color=TEXT_MAIN):
    return ft.Column([
        txt(label, size=11, font=FONT, color=TEXT_MUTED),
        txt(value, size=13, font=FONT_MED, color=color),
    ], spacing=2, tight=True)


def _gateway_card(g: dict, now: float):
    online = bool(g.get("online"))
    dot = ft.Container(width=8, height=8, border_radius=4, bgcolor=OK if online else OFFLINE)
    head = ft.Row([
        dot,
        txt(g.get("label") or g.get("gw") or "—", size=14, font=FONT_B, color=INK, expand=True),
        txt("آنلاین" if online else "آفلاین", size=11, font=FONT,
            color=OK if online else TEXT_MUTED),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    planned = len(g.get("planned") or [])
    owned = len(g.get("owned") or [])
    cap = g.get("capacity") or 3
    body = ft.Row([
        _pair("برنامه (اسکن می‌کند)", f"{fa_num(planned)} از {fa_num(cap)}"),
        _pair("مالک فعلی", fa_num(owned)),
        _pair("تمام‌شده ۱ ساعت", fa_num(g.get("done_1h", 0)), OK),
        _pair("ناموفق ۱ ساعت", fa_num(g.get("failed_1h", 0)),
              "#B42318" if g.get("failed_1h") else TEXT_MUTED),
    ], spacing=18, wrap=True)
    return card(ft.Column([head, body], spacing=10), pad=14)


def _band_card(b: dict, now: float):
    label, color = STATE_LABEL.get(b.get("state"), ("—", TEXT_MUTED))
    name = b.get("name") or "بدون کارکن"
    title = ft.Row([
        txt(name, size=14, font=FONT_B, color=INK, expand=True),
        txt(label, size=12, font=FONT_MED, color=color),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    owner = b.get("owner_gw") or "—"
    since = _clock(b.get("owner_since"))
    seen = b.get("seen_by") or []
    seen_txt = "، ".join(f"{s['gw']} ({fa_num(round(s['rssi']))})" for s in seen
                         if s.get("rssi") is not None) or "—"
    res = b.get("last_result")
    if res:
        res_txt = (f"{_clock(res.get('ts'))} — {STATE_LABEL.get(res.get('state'), ('—', 0))[0]}"
                   f" — {FAIL_LABEL.get(res.get('fail') or 'none', res.get('fail') or '—')}")
    else:
        res_txt = "هنوز نتیجه‌ای نیامده"
    details = ft.Row([
        _pair("گیت‌وی مالک اسکن", owner),
        _pair("از ساعت", since),
        _pair("شروع اسکن", _clock(b.get("scan_started_at"))),
        _pair("برنامه‌ریزی‌شده برای", b.get("planned_gw") or "—"),
        _pair("دیده‌شده توسط", seen_txt),
        _pair("آخرین نتیجه", res_txt),
    ], spacing=18, wrap=True)
    mac = b.get("mac") or ""
    return card(ft.Column([
        title,
        txt(mac, size=11, font=FONT, color=TEXT_MUTED),
        details,
    ], spacing=8), pad=14)


def _result_row(r: dict):
    state_label, color = STATE_LABEL.get(r.get("state"), (r.get("state") or "—", TEXT_MUTED))
    fail = FAIL_LABEL.get(r.get("fail") or "none", r.get("fail") or "—")
    samples = fa_num(r.get("n")) if r.get("n") is not None else "—"
    avg = fa_num(round(r["avg"])) if r.get("avg") is not None else "—"
    return ft.Container(
        content=ft.Row([
            txt(_clock(r.get("ts")), size=12, font=FONT_MED, color=TEXT_MAIN, width=70),
            txt(r.get("gw") or "—", size=12, font=FONT, color=TEXT_MAIN, width=110),
            txt(r.get("mac") or "—", size=12, font=FONT, color=TEXT_MUTED, width=150),
            txt(state_label, size=12, font=FONT_MED, color=color, width=90),
            txt(fail, size=12, font=FONT, color=TEXT_MUTED, expand=True),
            txt(f"نمونه {samples} / میانگین {avg}", size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=8, wrap=True),
        padding=ft.Padding.symmetric(vertical=6),
        border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)),
    )


def scan_board_view(app):
    state = app.state
    gen = state.get("scan_board_gen", 0) + 1
    state["scan_board_gen"] = gen
    phone = is_phone(app)

    mode_dot = ft.Container(width=7, height=7, border_radius=4, bgcolor=OFFLINE)
    mode_txt = txt("در حال گرفتن وضعیت از پل…", size=12, font=FONT_MED, color=TEXT_MUTED)
    mode_chip = ft.Container(
        content=ft.Row([mode_dot, mode_txt], spacing=6, tight=True),
        bgcolor="#F1F2F4", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=12, vertical=5),
    )
    header = ft.Row([
        ft.Column([
            txt("جدول اسکن مچ‌بندها", size=22 if not phone else 18, font=FONT_B, color=INK),
            txt("کدام مچ‌بند به کدام گیت‌وی وصل است، هر گیت‌وی چه اسکن‌هایی دارد، و نتیجهٔ هر کدام",
                size=12, font=FONT, color=TEXT_MUTED),
        ], spacing=2, expand=True),
        mode_chip,
    ], vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=True, spacing=12)

    note = txt(
        "«در حال اسکن» فقط با فرم‌ور جدید (رویداد شروع اسکن) دیده می‌شود. با فرم‌ور فعلی "
        "این وضعیت نشان داده نمی‌شود؛ «منتظر اسکن» یعنی رویداد شروعی نرسیده است.",
        size=12, font=FONT, color=TEXT_MUTED)

    gateways_row = ft.Row(wrap=True, spacing=12, run_spacing=12)
    bands_col = ft.Column(spacing=10)
    results_col = ft.Column(spacing=0)
    placeholder = txt("", size=13, font=FONT, color=TEXT_MUTED)

    def _apply(doc):
        if doc is None:
            mode_txt.value = "پل در دسترس نیست — جدول به‌روز نمی‌شود"
            mode_dot.bgcolor = OFFLINE
            gateways_row.controls = []
            bands_col.controls = [placeholder]
            results_col.controls = []
            placeholder.value = "پل زنده در دسترس نیست؛ بعد از اتصال پل، جدول نشان داده می‌شود."
            return
        now = float(doc.get("generated_at") or 0)
        mode_txt.value = f"به‌روز — {_clock(now)}"
        mode_dot.bgcolor = OK
        gws = doc.get("gateways") or []
        gateways_row.controls = [
            ft.Container(content=_gateway_card(g, now), width=300 if not phone else None,
                         expand=phone) for g in gws
        ] or [txt("گیت‌وی نصب‌شده‌ای نیست.", size=13, font=FONT, color=TEXT_MUTED)]
        bands = doc.get("bands") or []
        active = [b for b in bands if b.get("state") != "off_duty"]
        bands_col.controls = [_band_card(b, now) for b in active] or [
            txt("هیچ مچ‌بندی در برنامه یا در دید گیت‌وی‌ها نیست.", size=13, font=FONT,
                color=TEXT_MUTED)]
        results = doc.get("results") or []
        results_col.controls = [_result_row(r) for r in results] or [
            txt("هنوز نتیجه‌ای ثبت نشده است.", size=13, font=FONT, color=TEXT_MUTED)]

    def _section(title: str, body):
        return card(ft.Column([txt(title, size=15, font=FONT_B, color=INK), body], spacing=10),
                    pad=16)

    async def _loop():
        while state.get("view") == "scan_board" and state.get("scan_board_gen") == gen:
            try:
                doc = await asyncio.to_thread(live_scan_board)
                _apply(doc)
                app.page.update()
            except Exception as exc:  # خطا صفحه را خاموش نکند؛ ثبت و تلاش دوباره
                applog.warn("جدول اسکن: خطا در نمایش — %s", str(exc)[:160])
                mode_txt.value = "خطا در نمایش جدول — دوباره تلاش می‌شود"
                try:
                    app.page.update()
                except Exception:
                    pass
            await asyncio.sleep(3)

    if hasattr(app.page, "run_task"):
        app.page.run_task(_loop)

    return page_scroll(app, [
        header,
        note,
        _section("گیت‌وی‌ها و برنامهٔ اسکن", gateways_row),
        _section("مچ‌بندها: مالک فعلی، برنامه و نتیجه", bands_col),
        _section("آخرین نتیجه‌های اسکن (۳۰ مورد)", results_col),
    ])
