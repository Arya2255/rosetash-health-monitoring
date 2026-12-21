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
from layout import is_phone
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


MANUAL_STATUS = {"pending": "در انتظار ارسال به گیت‌وی", "queued": "در صف گیت‌وی",
                 "started": "در حال اندازه‌گیری"}
STAGE_COLOR = {"scanning": "#2563EB", "manual": "#B4690E", "resume_first": "#B4690E",
               "paused": "#B4690E", "queued": TEXT_MUTED, "elsewhere": TEXT_MUTED}
RULES = [
    "هر دستبند یک گیت‌وی مالک دارد. مالک، گیت‌وی با قوی‌ترین سیگنال و ظرفیت آزاد است (حداکثر ۳ دستبند).",
    "جابه‌جایی مالک فقط وقتی انجام می‌شود که گیت‌وی دیگر ۸ دسی‌بل بهتر باشد و ۱۰ ثانیه پیاپی بماند.",
    "اگر مالک ۳۰ ثانیه دستبند را نبیند، مالکیت به گیت‌وی دیگری می‌رسد.",
    "گیت‌وی اگر ۶۰ ثانیه آگهی تازهٔ دستبند را نداشته باشد، نوبت آن را «بدون دید تازه» ثبت و رد می‌کند.",
    "ضربان یا اکسیژن دستی: پل گیت‌وی مقصد را از قوی‌ترین سیگنال انتخاب می‌کند.",
    "فقط اسکن زمان‌بندی‌شدهٔ همان گیت‌وی معلق می‌شود؛ بقیهٔ گیت‌وی‌ها بی‌وقفه ادامه می‌دهند.",
    "اگر همان دستبند الان روی همان گیت‌وی زمان‌بندی‌شده باشد، دستی رد می‌شود.",
    "دستبندی که در حال اسکن بود، اول صف می‌ماند و بعد از پایان دستی از همان نقطه اسکن می‌شود.",
    "هشدار هم‌زمانی: اگر گیت‌وی دستی با مالک زمان‌بندی‌شده فرق داشته باشد، هنوز جلوی هر دو اتصال گرفته نشده است.",
    "مدت نگهداری مالکیت از ساعت واگذاری (owner_since) حساب می‌شود و در جدول اسکن "
    "با هر مچ‌بند نشان داده می‌شود؛ مقادیر dB و ثانیه از تنظیمات خوانده می‌شوند.",
]


def _stage_chip(stage_label: str, color: str):
    return ft.Container(
        content=txt(stage_label, size=11, font=FONT_MED, color=color),
        bgcolor="#F1F2F4", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=10, vertical=3))


def _logic_gateway_card(g: dict):
    head_chips = [_stage_chip("آنلاین" if g.get("online") else "آفلاین",
                              OK if g.get("online") else TEXT_MUTED)]
    if g.get("paused"):
        head_chips.append(_stage_chip("معلق: دستی در جریان", "#B4690E"))
    head = ft.Row([txt(g.get("label") or g.get("gw") or "—", size=14, font=FONT_B, color=INK,
                       expand=True)] + head_chips,
                  spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    lines = []
    scanning = g.get("scanning") or []
    lines.append(_pair("در حال اسکن (زمان‌بندی)",
                       "، ".join(x["name"] for x in scanning) or "—"))
    manual = g.get("manual") or []
    lines.append(_pair("اندازه‌گیری دستی",
                       "، ".join(f"{x['name']} ({MANUAL_STATUS.get(x['status'], x['status'])})"
                                 for x in manual) or "—",
                       "#B4690E" if manual else TEXT_MAIN))
    if g.get("paused"):
        lines.append(_pair("اسکن معلق از", f"{g.get('pause_name') or '—'}"
                           + (f" — {_clock(g.get('pause_since'))}" if g.get("pause_since") else "")))
        lines.append(_pair("ادامه از", g.get("resume_text") or "—", "#B4690E"))
    rows = []
    for q in g.get("queue") or []:
        rows.append(ft.Container(content=ft.Column([
            ft.Row([txt(q["name"], size=13, font=FONT_MED, color=INK, expand=True),
                    _stage_chip(q["stage_label"], STAGE_COLOR.get(q["stage"], TEXT_MUTED))],
                   spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            txt(q.get("detail") or "", size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=3, tight=True),
            padding=ft.Padding.symmetric(vertical=6),
            border=ft.Border.only(bottom=ft.BorderSide(1, BORDER))))
    queue_block = ft.Column(rows or [txt("برنامه‌ای برای این گیت‌وی نیست.", size=12, font=FONT,
                                         color=TEXT_MUTED)], spacing=0)
    return card(ft.Column([head, ft.Row(lines, spacing=18, wrap=True),
                           txt("صف این گیت‌وی (به ترتیب)", size=12, font=FONT_MED,
                               color=TEXT_MUTED),
                           queue_block], spacing=10), pad=14)


def _logic_band_row(b: dict):
    notes = []
    if b.get("owner_gw"):
        notes.append(f"مالک فعلی: {b['owner_gw']}")
    if b.get("handover_in_s") is not None:
        notes.append(f"در دید مالک نیست؛ اگر {fa_num(b['handover_in_s'])} ثانیهٔ دیگر دیده نشود، واگذار می‌شود")
    if b.get("seen_by"):
        notes.append("دیده‌شده توسط: " + "، ".join(b["seen_by"]))
    else:
        notes.append("در دید هیچ گیت‌وی نیست")
    if b.get("manual_gw"):
        notes.append(f"اگر دستی زده شود: {b['manual_gw']}")
    if b.get("double_risk"):
        notes.append("هشدار: گیت‌وی دستی با مالک زمان‌بندی‌شده فرق دارد؛ هم‌زمانی احتمالی")
    return ft.Container(content=ft.Column([
        txt(b.get("name") or "—", size=13, font=FONT_MED, color=INK),
        txt(" — ".join(notes), size=11, font=FONT,
            color="#B42318" if b.get("double_risk") else TEXT_MUTED),
    ], spacing=2, tight=True),
        padding=ft.Padding.symmetric(vertical=6),
        border=ft.Border.only(bottom=ft.BorderSide(1, BORDER)))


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
        _pair("نگه‌داری (زمان مالکیت)",
              (f"{fa_num(b.get('owner_held_s') or 0)} ثانیه" if b.get("owner_gw") else "—")),
        _pair("تا واگذاری",
              (f"{fa_num(b.get('handover_in_s'))} ثانیه"
               if b.get("handover_in_s") is not None else "—")),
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


def _ownership_rows(bands: list, gateways: list) -> list:
    """ردیفهای خالی جدول مالکیت: (مچبند، مالک، از ساعت، نگهداری، تا واگذاری)."""
    labels = {g.get("gw"): g.get("label") or g.get("gw") for g in gateways or []}
    rows = []
    for b in sorted(bands, key=lambda x: (x.get("owner_gw") or "۹",
                                        -(x.get("owner_held_s") or 0), x.get("mac") or "")):
        held = b.get("owner_held_s")
        handover = b.get("handover_in_s")
        rows.append((
            f"{b.get('name') or 'بدون کارکن'} · {(b.get('mac') or '')[-6:]}",
            labels.get(b.get("owner_gw"), b.get("owner_gw")) or "—",
            _clock(b.get("owner_since")),
            fa_num(held) if held is not None else "—",
            fa_num(handover) if handover is not None else "—",
        ))
    return rows


def _ownership_table(bands: list, gateways: list, lease: dict):
    """هر مچ‌بند: مالک، از چه ساعتی و چند ثانیه نگه داشته می‌شود."""
    headers = ("مچ‌بند", "مالک گیت‌وی", "از ساعت", "نگه‌داری (ثانیه)", "تا واگذاری (ثانیه)")
    rows = [ft.DataRow(cells=[ft.DataCell(txt(value, size=12, font=FONT_MED if i == 0 else FONT,
                                                   color=INK if i == 0 else
                                                   (TEXT_MAIN if i in (1, 3) else TEXT_MUTED)))
                            for i, value in enumerate(row)])
            for row in _ownership_rows(bands, gateways)]
    if not rows:
        rows = [ft.DataRow(cells=[ft.DataCell(txt("—", size=12, font=FONT, color=TEXT_MUTED))]
                             * len(headers))]
    table = ft.DataTable(
        columns=[ft.DataColumn(txt(h, size=12, font=FONT_B, color=INK)) for h in headers],
        rows=rows,
        column_spacing=18, data_row_min_height=34, horizontal_lines=ft.BorderSide(1, BORDER),
        border=ft.Border.all(1, BORDER), border_radius=8)
    note = txt("قواعد فعلی: %s dB اختلاف سیگنال، %s ثانیه پیاپی، %s ثانیه مهلت واگذاری"
               % (fa_num(lease.get("hysteresis_db", 8)), fa_num(lease.get("hold_s", 10)),
                  fa_num(lease.get("ttl_s", 30))), size=11, font=FONT, color=TEXT_MUTED)
    return ft.Column([note, table], spacing=8)


RESULT_COLUMNS = ("زمان", "گیت‌وی", "مچ‌بند", "وضعیت", "علت خطا", "نمونه / میانگین")


def _results_table(results: list):
    """نتیجهٔ اسکن‌ها به‌صورت جدول: هر ردیف یک اسکن، ستون‌ها ثابت، و اسکرول افقی روی موبایل."""
    rows = []
    for r in results:
        state_label, color = STATE_LABEL.get(r.get("state"), (r.get("state") or "—", TEXT_MUTED))
        fail = FAIL_LABEL.get(r.get("fail") or "none", r.get("fail") or "—")
        samples = fa_num(r.get("n")) if r.get("n") is not None else "—"
        avg = fa_num(round(r["avg"])) if r.get("avg") is not None else "—"
        rows.append(ft.DataRow(cells=[
            ft.DataCell(txt(_clock(r.get("ts")), size=12, font=FONT_MED, color=TEXT_MAIN)),
            ft.DataCell(txt(r.get("gw") or "—", size=12, font=FONT, color=TEXT_MAIN)),
            ft.DataCell(txt(r.get("mac") or "—", size=12, font=FONT, color=TEXT_MUTED)),
            ft.DataCell(txt(state_label, size=12, font=FONT_MED, color=color)),
            ft.DataCell(txt(fail, size=12, font=FONT, color=TEXT_MUTED)),
            ft.DataCell(txt(f"{samples} / {avg}", size=12, font=FONT, color=TEXT_MUTED)),
        ]))
    table = ft.DataTable(
        columns=[ft.DataColumn(txt(h, size=12, font=FONT_B, color=INK)) for h in RESULT_COLUMNS],
        rows=rows,
        column_spacing=22,
        horizontal_margin=12,
        heading_row_color="#F1F2F4",
        data_row_min_height=38,
        horizontal_lines=ft.BorderSide(1, BORDER),
        border=ft.Border.all(1, BORDER),
        border_radius=8,
    )
    return ft.Row([table], scroll=ft.ScrollMode.AUTO)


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
    header = ft.Column([
        txt("جدول اسکن مچ‌بندها", size=22 if not phone else 18, font=FONT_B, color=INK),
        txt("کدام مچ‌بند به کدام گیت‌وی وصل است، هر گیت‌وی چه اسکن‌هایی دارد، و نتیجهٔ هر کدام",
            size=12, font=FONT, color=TEXT_MUTED),
        mode_chip,
    ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.START)

    note = txt(
        "«در حال اسکن» فقط با فرم‌ور جدید (رویداد شروع اسکن) دیده می‌شود. با فرم‌ور فعلی "
        "این وضعیت نشان داده نمی‌شود؛ «منتظر اسکن» یعنی رویداد شروعی نرسیده است.",
        size=12, font=FONT, color=TEXT_MUTED)

    gateways_row = ft.Column(spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    bands_col = ft.Column(spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    results_col = ft.Column(spacing=0, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    ownership_col = ft.Column(spacing=8, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    logic_col = ft.Column(spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    logic_bands_col = ft.Column(spacing=0, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    rules_col = ft.Column([txt(f"{i}. {rule}", size=12, font=FONT, color=TEXT_MAIN)
                           for i, rule in enumerate(RULES, start=1)], spacing=6, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    placeholder = txt("", size=13, font=FONT, color=TEXT_MUTED)

    def _apply(doc):
        if doc is None:
            mode_txt.value = "پل در دسترس نیست — جدول به‌روز نمی‌شود"
            mode_dot.bgcolor = OFFLINE
            gateways_row.controls = []
            logic_col.controls = []
            logic_bands_col.controls = []
            bands_col.controls = [placeholder]
            results_col.controls = []
            placeholder.value = "پل زنده در دسترس نیست؛ بعد از اتصال پل، جدول نشان داده می‌شود."
            return
        now = float(doc.get("generated_at") or 0)
        mode_txt.value = f"به‌روز — {_clock(now)}"
        mode_dot.bgcolor = OK
        gws = doc.get("gateways") or []
        gateways_row.controls = [_gateway_card(g, now) for g in gws] or [txt("گیت‌وی نصب‌شده‌ای نیست.", size=13, font=FONT, color=TEXT_MUTED)]
        bands = doc.get("bands") or []
        active = [b for b in bands if b.get("state") != "off_duty"]
        bands_col.controls = [_band_card(b, now) for b in active] or [
            txt("هیچ مچ‌بندی در برنامه یا در دید گیت‌وی‌ها نیست.", size=13, font=FONT,
                color=TEXT_MUTED)]
        logic = doc.get("logic") or {}
        logic_col.controls = [_logic_gateway_card(g) for g in logic.get("gateways") or []] or [
            txt("گیت‌وی‌ای برای نمایش منطق نیست.", size=13, font=FONT, color=TEXT_MUTED)]
        flagged = [b for b in logic.get("bands") or []
                   if b.get("double_risk") or b.get("handover_in_s") is not None
                   or not b.get("seen_by")]
        logic_bands_col.controls = [_logic_band_row(b) for b in flagged] or [
            txt("همهٔ دستبندهای برنامه در دید مالک‌شان هستند.", size=12, font=FONT,
                color=TEXT_MUTED)]
        results = doc.get("results") or []
        results_col.controls = [_results_table(results)] if results else [
            txt("هنوز نتیجه‌ای ثبت نشده است.", size=13, font=FONT, color=TEXT_MUTED)]
        ownership_col.controls = [
            _ownership_table([b for b in bands if b.get("state") != "off_duty"],
                             gws, doc.get("lease") or {})
        ]

    def _section(title: str, body):
        return card(ft.Column([txt(title, size=15, font=FONT_B, color=INK), body], spacing=10,
                             horizontal_alignment=ft.CrossAxisAlignment.STRETCH), pad=16)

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

    return ft.ListView(spacing=14, expand=True, controls=[
        header,
        note,
        _section("گیت‌وی‌ها و برنامهٔ اسکن", gateways_row),
        _section("منطق لحظه‌ای هر گیت‌وی: اسکن، صف، معلق و ادامه", logic_col),
        _section("دستبندهای خارج از دید مالک یا با خطر هم‌زمانی", logic_bands_col),
        _section("مچ‌بندها: مالک فعلی، برنامه و نتیجه", bands_col),
        _section("مالکیت مچ‌بندها: مالک و مدت نگهداری", ownership_col),
        _section("آخرین نتیجه‌های اسکن (۳۰ مورد)", results_col),
        _section("قوانین کار در لحظه", rules_col),
    ])
