# -*- coding: utf-8 -*-
"""صفحهٔ «چند گیت‌وی» — نمایش زنده چرخه اسکن، تخصیص و جمع‌بندی.

معماری:
  1. Sample Collection  — پنجرهٔ RSSI (پیش‌فرض ۱۰ ثانیه، قابل تنظیم)
  2. Assignment         — Assigner: میانه RSSI + هیسترزیس ۶ دسی‌بل + سقف ۹ اتصال
  3. Connection         — اتصال سریال (یکی‌یکی)، اندازه‌گیری موازی در تا ۹ اسلات
  4. Collection         — انتظار پاسخ گیت‌وی‌ها تا مهلت دور (پیش‌فرض ۶۰۰ ثانیه)
  5. Round Close        — assignment نهایی، unassigned با دلیل، هشدار جابه‌جایی

داده از پل: GET /api/multi-gateway/settings → {now_s, samples, settings, effective, last}
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Callable

import flet as ft

from theme import (
    BORDER, FONT, FONT_B, FONT_MED, INK, OK, OFFLINE, PAGE_BG, R_CARD, TEXT_MAIN,
    TEXT_MUTED, WARN, WHITE, fa_num, txt,
)
from data import multi_gateway_settings, multi_gateway_round_plan
from components.common import SHADOW, card, section_header

# ──────────────────────────────────────────────────────────────────────
# رنگ‌ها و ثابت‌های نمایش
# ──────────────────────────────────────────────────────────────────────
_STAGE_COLORS = {
    "idle": TEXT_MUTED,
    "collecting": "#1E8E4E",      # سبز - جمع‌آوری نمونه
    "assigning": "#1A73E8",       # آبی - تخصیص
    "connecting": "#F57C00",      # نارنجی - اتصال
    "measuring": "#6A1B9A",       # بنفش - اندازه‌گیری
    "collecting_results": "#C62828",  # قرمز - جمع‌آوری نتایج
    "closed": "#37474F",          # خاکستری تیره - بسته
}
_ROUND_STATE_LABEL = {
    "open": "در حال اجرا",
    "closed": "بسته شده",
}
_UNASSIGNED_REASON_FA = {
    "not_seen": "دیده‌نشده",
    "no_free_gateway": "ظرفیت گیت‌وی پر",
    "measure_timeout": "مهلت اندازه‌گیری تمام شد",
    "connection_lost": "قطع ارتباط",
    "band_busy_scheduled": "مضطرب با دور زمان‌بندی‌شده",
    "band_busy_manual": "مضطرب با دستی",
    "unknown": "نامشخص",
}


@dataclass
class _MultiGatewayViewState:
    """حالت داخلی نما — برای جلوگیری از آپدیت‌های منسوخ."""
    view_token: object | None = None
    last_fetch_s: float = 0.0
    last_round_no: int = -1
    auto_refresh_task: asyncio.Task | None = None


async def _fetch_multi_gateway_data(force: bool = False) -> dict | None:
    """دریافت داده‌های چند گیت‌وی از پل — None اگر پل در دسترس نباشد."""
    try:
        return await asyncio.to_thread(multi_gateway_settings, force)
    except Exception:
        return None


async def _fetch_multi_gateway_plan(force: bool = False) -> dict | None:
    """دریافت برنامه‌ریزی دورها از پل — None اگر پل در دسترس نباشد."""
    try:
        return await asyncio.to_thread(multi_gateway_round_plan, force)
    except Exception:
        return None


def _fa(val: float | int | None, decimals: int = 0) -> str:
    """فرمت عدد با ارقام فارسی."""
    if val is None:
        return "—"
    return fa_num(f"{val:.{decimals}f}" if isinstance(val, float) and not val.is_integer() else f"{int(val)}")


def _stage_badge(label: str, state: str) -> ft.Control:
    """چیپ مرحله با رنگ مناسب."""
    color = _STAGE_COLORS.get(state, TEXT_MUTED)
    bg = {
        "idle": "#F1F2F4",
        "collecting": "#E6F4EB",
        "assigning": "#E8F0FE",
        "connecting": "#FFF3E0",
        "measuring": "#F3E5F5",
        "collecting_results": "#FCE4EC",
        "closed": "#ECEFF1",
    }.get(state, "#F1F2F4")
    return ft.Container(
        content=txt(label, size=11, font=FONT_MED, color=color),
        bgcolor=bg, border_radius=999,
        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
    )


def _progress_bar(percent: int, color: str = INK) -> ft.Control:
    """نوار پیشرفت کوچک."""
    return ft.Container(
        content=ft.ProgressBar(value=percent / 100.0, color=color, bgcolor="#E0E0E0", height=6),
        width=200,
    )


def _band_chip(mac: str, reason: str | None = None, assigned_gw: str | None = None) -> ft.Control:
    """چیپ مچ‌بند: تخصیص‌یافته (سبز) یا تخصیص‌نشده (خاکستری/قرمز)."""
    short = mac.split(":")[-2:]  # ۴ کاراکتر آخر
    short_str = ":".join(short)
    if assigned_gw:
        return ft.Container(
            content=ft.Row([
                ft.Container(width=8, height=8, border_radius=4, bgcolor=OK),
                txt(short_str, size=11, font=FONT_MED, color=INK),
                txt(f"→ {assigned_gw}", size=10, font=FONT, color=TEXT_MUTED),
            ], spacing=4, tight=True),
            bgcolor="#E6F4EB", border_radius=999,
            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
            tooltip=f"مچ‌بند {mac} → گیت‌وی {assigned_gw}",
        )
    reason_fa = _UNASSIGNED_REASON_FA.get(reason or "unknown", reason or "نامشخص")
    return ft.Container(
        content=ft.Row([
            ft.Container(width=8, height=8, border_radius=4, bgcolor=OFFLINE),
            txt(short_str, size=11, font=FONT_MED, color=TEXT_MUTED),
            txt(reason_fa, size=10, font=FONT, color=WARN),
        ], spacing=4, tight=True),
        bgcolor="#FCE4EC", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        tooltip=f"مچ‌بند {mac}: {reason_fa}",
    )


def _gateway_load_bar(gw: str, count: int, cap: int) -> ft.Control:
    """نوار بار گیت‌وی: چند مچ‌بند از سقف دارد."""
    pct = min(100, int(count * 100 / max(1, cap)))
    color = OK if pct < 80 else (WARN if pct < 100 else OFFLINE)
    return ft.Container(
        content=ft.Column([
            ft.Row([
                txt(gw, size=11, font=FONT_MED, color=INK, width=100),
                txt(f"{count} / {cap}", size=11, font=FONT, color=TEXT_MUTED, width=70),
            ], spacing=4),
            ft.ProgressBar(value=pct / 100.0, color=color, bgcolor="#E0E0E0", height=5),
        ], spacing=2),
        width=260,
        tooltip=f"گیت‌وی {gw}: {count} از {cap} اسلات اشغال",
    )


def _scan_flow_timeline(app, data: dict) -> ft.Control:
    """نمودار زمانی چرخه اسکن: ۵ مرحله با پیشرفت فعلی."""
    now = data.get("now_s") or time.time()
    round_state = data.get("round_state", {})
    round_no = round_state.get("round", 0)
    is_open = round_state.get("open", False)
    last = data.get("last", {})
    deadline_s = data.get("round_deadline_s", 600)
    started_s = last.get("started_s", now) if last else now

    # تعیین مرحله فعلی بر اساس زمان و وضعیت
    elapsed = now - started_s
    pct = min(100, int(elapsed * 100 / max(1, deadline_s)))

    if not is_open and last:
        # دور بسته شده — مرحله نهایی
        stages = [
            ("جمع‌آوری نمونه‌ها", "closed"),
            ("تخصیص مچ‌بندها", "closed"),
            ("اتصال و اندازه‌گیری", "closed"),
            ("جمع‌آوری نتایج", "closed"),
            ("دور بسته شد", "closed"),
        ]
        current_idx = 4
    elif is_open:
        if pct < 20:
            stages = [
                ("جمع‌آوری نمونه‌ها", "collecting"),
                ("تخصیص مچ‌بندها", "idle"),
                ("اتصال و اندازه‌گیری", "idle"),
                ("جمع‌آوری نتایج", "idle"),
                ("بازار دور", "idle"),
            ]
            current_idx = 0
        elif pct < 40:
            stages = [
                ("جمع‌آوری نمونه‌ها", "closed"),
                ("تخصیص مچ‌بندها", "assigning"),
                ("اتصال و اندازه‌گیری", "idle"),
                ("جمع‌آوری نتایج", "idle"),
                ("بازار دور", "idle"),
            ]
            current_idx = 1
        elif pct < 70:
            stages = [
                ("جمع‌آوری نمونه‌ها", "closed"),
                ("تخصیص مچ‌بندها", "closed"),
                ("اتصال و اندازه‌گیری", "connecting"),
                ("جمع‌آوری نتایج", "idle"),
                ("بازار دور", "idle"),
            ]
            current_idx = 2
        else:
            stages = [
                ("جمع‌آوری نمونه‌ها", "closed"),
                ("تخصیص مچ‌بندها", "closed"),
                ("اتصال و اندازه‌گیری", "closed"),
                ("جمع‌آوری نتایج", "collecting_results"),
                ("بازار دور", "idle"),
            ]
            current_idx = 3
    else:
        # قبل از اولین دور
        stages = [
            ("منتظر شروع دور", "idle"),
            ("تخصیص مچ‌بندها", "idle"),
            ("اتصال و اندازه‌گیری", "idle"),
            ("جمع‌آوری نتایج", "idle"),
            ("بازار دور", "idle"),
        ]
        current_idx = 0

    items = []
    for i, (label, state) in enumerate(stages):
        is_current = i == current_idx
        is_done = i < current_idx or (i == current_idx and state == "closed")
        icon = ft.Icons.CHECK_CIRCLE if is_done else (
            ft.Icons.RADIO_BUTTON_CHECKED if is_current else ft.Icons.RADIO_BUTTON_UNCHECKED
        )
        icon_color = OK if is_done else (_STAGE_COLORS.get(state, TEXT_MUTED) if is_current else TEXT_MUTED)
        line_color = OK if is_done and i < len(stages) - 1 else BORDER

        items.append(
            ft.Row([
                ft.Column([
                    ft.Icon(icon, size=18, color=icon_color),
                    ft.Container(width=2, height=40, bgcolor=line_color) if i < len(stages) - 1 else ft.Container(),
                ], spacing=0),
                ft.Column([
                    txt(label, size=12, font=FONT_MED if is_current else FONT,
                        color=INK if is_current else TEXT_MUTED),
                    _progress_bar(pct if is_current else (100 if is_done else 0),
                                  _STAGE_COLORS.get(state, INK)) if is_current or is_done else ft.Container(),
                ], spacing=4, expand=True),
            ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START)
        )

    return ft.Column(items, spacing=16)


def _rssi_samples_table(samples: list[dict], now_s: float, window_s: float) -> ft.Control:
    """جدول نمونه‌های RSSI در پنجره فعلی."""
    cutoff = now_s - window_s
    fresh = [s for s in samples if s.get("t_s", 0) >= cutoff]
    fresh.sort(key=lambda x: x.get("t_s", 0), reverse=True)

    rows = []
    for s in fresh[:50]:  # محدود به ۵۰ نمونه اخیر
        age = int(now_s - s.get("t_s", now_s))
        rssi = s.get("rssi", 0)
        rssi_color = OK if rssi > -70 else (WARN if rssi > -85 else OFFLINE)
        rows.append(ft.DataRow(cells=[
            ft.DataCell(txt(s.get("gw", "—"), size=11, font=FONT)),
            ft.DataCell(txt(s.get("mac", "—"), size=11, font=FONT)),
            ft.DataCell(txt(f"{rssi} dBm", size=11, font=FONT_MED, color=rssi_color)),
            ft.DataCell(txt(f"{age}s قبل", size=11, font=FONT, color=TEXT_MUTED)),
        ]))

    return ft.Column([
        ft.Row([
            txt(f"نمونه‌های پنجره ({len(fresh)})", size=13, font=FONT_B, color=INK),
            ft.Container(expand=True),
            txt(f"پنجره: {window_s:.0f}s", size=11, font=FONT, color=TEXT_MUTED),
        ]),
        ft.Container(
            content=ft.DataTable(
                columns=[
                    ft.DataColumn(txt("گیت‌وی", size=11, font=FONT_MED)),
                    ft.DataColumn(txt("مچ‌بند", size=11, font=FONT_MED)),
                    ft.DataColumn(txt("RSSI", size=11, font=FONT_MED)),
                    ft.DataColumn(txt("قدمت", size=11, font=FONT_MED)),
                ],
                rows=rows,
                column_spacing=16,
                horizontal_margin=8,
                heading_row_height=32,
                data_row_min_height=28,
                data_row_max_height=28,
                border=ft.Border.all(1, BORDER),
            ) if rows else txt("هنوز نمونه‌ای در پنجره فعلی نیست", size=12, font=FONT, color=TEXT_MUTED),
            height=200,
        ),
    ], spacing=8)


def _round_plan_table(plan_data: dict) -> ft.Control:
    """جدول برنامه‌ریزی دورها: پیش‌بینی تخصیص برای دورهای آینده."""
    if not plan_data or not plan_data.get("ok"):
        return txt("برنامه‌ریزی در دسترس نیست", size=12, font=FONT, color=TEXT_MUTED)

    current_round = plan_data.get("current_round", 0)
    total_rounds = plan_data.get("total_rounds_needed", 0)
    rounds_remaining = plan_data.get("rounds_remaining", 0)
    capacity = plan_data.get("capacity_per_round", 0)
    total_wristbands = plan_data.get("total_wristbands", 0)
    plan = plan_data.get("plan", [])
    note = plan_data.get("note", "")

    # Header info
    header_items = [
        ft.Row([
            txt("برنامه‌ریزی دورها", size=14, font=FONT_B, color=INK),
            ft.Container(expand=True),
            txt(f"مچ‌بندها: {total_wristbands} | ظرفیت هر دور: {capacity} | دور باقی‌مانده: {rounds_remaining}", size=11, font=FONT, color=TEXT_MUTED),
        ]),
    ]

    if note:
        header_items.append(txt(note, size=10, font=FONT, color=TEXT_MUTED))

    # Table rows
    rows = []
    for p in plan:
        round_no = p.get("round", 0)
        status = p.get("status", "planned")
        assignments = p.get("assignments", {})
        unassigned = p.get("unassigned", {})
        unassigned_count = p.get("unassigned_count", 0)

        # Status badge
        if status == "in_progress":
            status_badge = _stage_badge("در حال اجرا", "measuring")
        elif status == "done":
            status_badge = _stage_badge("انجام شده", "closed")
        else:
            status_badge = _stage_badge("برنامه‌ریزی شده", "assigning")

        # Gateway columns
        gw_cells = []
        for gw in sorted(assignments.keys()):
            count = len(assignments[gw])
            gw_cells.append(
                ft.DataCell(
                    ft.Container(
                        content=ft.Row([
                            ft.Container(width=8, height=8, border_radius=4, bgcolor=OK if count > 0 else TEXT_MUTED),
                            txt(f"{gw}: {count}", size=10, font=FONT_MED),
                        ], spacing=4),
                        padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                    )
                )
            )

        # Unassigned count
        unassigned_cell = ft.DataCell(
            ft.Container(
                content=ft.Row([
                    ft.Container(width=8, height=8, border_radius=4, bgcolor=WARN if unassigned_count > 0 else OK),
                    txt(f"{unassigned_count} تخصیص‌نشده", size=10, font=FONT_MED, color=WARN if unassigned_count > 0 else OK),
                ], spacing=4),
                padding=ft.Padding.symmetric(horizontal=6, vertical=2),
            )
        )

        rows.append(ft.DataRow(cells=[
            ft.DataCell(ft.Row([status_badge, txt(f"دور {round_no}", size=11, font=FONT_MED)], spacing=8)),
            *gw_cells,
            unassigned_cell,
        ]))

    # Determine all gateway columns from all rounds
    all_gateways = set()
    for p in plan:
        all_gateways.update(p.get("assignments", {}).keys())
    all_gateways = sorted(all_gateways)

    columns = [
        ft.DataColumn(txt("دور / وضعیت", size=11, font=FONT_MED)),
    ]
    for gw in all_gateways:
        columns.append(ft.DataColumn(txt(gw, size=11, font=FONT_MED)))
    columns.append(ft.DataColumn(txt("تخصیص‌نشده", size=11, font=FONT_MED)))

    table = ft.DataTable(
        columns=columns,
        rows=rows,
        column_spacing=12,
        horizontal_margin=8,
        heading_row_height=32,
        data_row_min_height=40,
        data_row_max_height=40,
        border=ft.Border.all(1, BORDER),
    )

    return ft.Column([
        *header_items,
        ft.Container(height=8),
        ft.Container(content=table, height=min(300, 50 + len(rows) * 40)),
    ], spacing=4)


def _last_round_summary(last: dict) -> ft.Control:
    """نمایش خلاصه آخرین دور بسته‌شده."""
    if not last:
        return txt("هنوز دوری کامل نشده است", size=12, font=FONT, color=TEXT_MUTED)

    round_no = last.get("round", 0)
    assignment = last.get("assignment", {})
    unassigned = last.get("unassigned", [])
    move_alerts = last.get("move_alerts", [])
    silent_gateways = last.get("silent_gateways", [])
    bands = last.get("bands", {})

    # مچ‌بندهای تخصیص‌یافته
    assigned_items = []
    for gw, macs in assignment.items():
        for mac in macs:
            outcome = bands.get(mac, "unknown")
            outcome_color = OK if outcome == "ok" else (WARN if outcome in ("measure_timeout", "connection_lost") else OFFLINE)
            assigned_items.append(
                ft.Container(
                    content=ft.Row([
                        ft.Container(width=8, height=8, border_radius=4, bgcolor=outcome_color),
                        txt(":".join(mac.split(":")[-2:]), size=11, font=FONT_MED, color=INK),
                        txt(f"→ {gw}", size=10, font=FONT, color=TEXT_MUTED),
                        txt(outcome, size=10, font=FONT, color=outcome_color),
                    ], spacing=6, tight=True),
                    bgcolor=WHITE, border_radius=R_CARD,
                    border=ft.Border.all(1, BORDER), padding=8,
                )
            )

    # مچ‌بندهای تخصیص‌نشده
    unassigned_items = []
    for item in unassigned:
        if isinstance(item, dict):
            mac = item.get("mac", "")
            reason = item.get("reason", "unknown")
        else:
            mac = str(item)
            reason = "unknown"
        unassigned_items.append(_band_chip(mac, reason))

    # هشدار جابه‌جایی
    move_items = []
    for mac in move_alerts:
        move_items.append(ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.SWAP_HORIZ, size=14, color=WARN),
                txt("مچ‌بند " + ":".join(mac.split(":")[-2:]) + " — جابه‌جایی بیش از حد", size=11, font=FONT, color=WARN),
            ], spacing=6),
            bgcolor="#FFF3E0", border_radius=R_CARD, padding=8,
        ))

    # گیت‌وی‌های ساکت
    silent_items = []
    for gw in silent_gateways:
        silent_items.append(ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.VOLUME_OFF, size=14, color=TEXT_MUTED),
                txt(f"گیت‌وی {gw} — پیام نفرستاد", size=11, font=FONT, color=TEXT_MUTED),
            ], spacing=6),
            bgcolor="#F1F2F4", border_radius=R_CARD, padding=8,
        ))

    return ft.Column([
        ft.Row([
            txt(f"دور {round_no}", size=14, font=FONT_B, color=INK),
            ft.Container(expand=True),
            _stage_badge("بسته شده", "closed"),
        ]),
        ft.Container(height=8),
        ft.Row([
            txt("تخصیص‌یافته‌ها:", size=12, font=FONT_MED, color=INK),
        ]),
        ft.Row(assigned_items, wrap=True, spacing=6, run_spacing=6) if assigned_items else txt("هیچ", size=11, font=FONT, color=TEXT_MUTED),
        ft.Container(height=8),
        ft.Row([
            txt("تخصیص‌نشده‌ها:", size=12, font=FONT_MED, color=WARN),
        ]),
        ft.Row(unassigned_items, wrap=True, spacing=6, run_spacing=6) if unassigned_items else txt("هیچ", size=11, font=FONT, color=TEXT_MUTED),
        ft.Container(height=8),
        ft.Row([
            txt("هشدار جابه‌جایی:", size=12, font=FONT_MED, color=WARN),
        ]),
        ft.Column(move_items, spacing=4) if move_items else txt("هیچ", size=11, font=FONT, color=TEXT_MUTED),
        ft.Container(height=8),
        ft.Row([
            txt("گیت‌وی‌های ساکت:", size=12, font=FONT_MED, color=TEXT_MUTED),
        ]),
        ft.Column(silent_items, spacing=4) if silent_items else txt("هیچ", size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=4)


def multi_gateway_view(app):
    """صفحهٔ اصلی چند گیت‌وی — چرخه اسکن زنده."""
    state = getattr(app, "_multi_gateway_state", None)
    if state is None:
        state = _MultiGatewayViewState()
        app._multi_gateway_state = state

    view_token = object()
    state.view_token = view_token

    # المان‌های UI
    timeline_col = ft.Column([], spacing=16)
    samples_card = ft.Column([], spacing=8)
    last_round_card = ft.Column([], spacing=8)
    plan_card = ft.Column([], spacing=8)
    status_row = ft.Row([], spacing=12)
    settings_card = ft.Column([], spacing=8)
    gateway_load_col = ft.Column([], spacing=6)
    refresh_btn = ft.IconButton(ft.Icons.REFRESH, tooltip="تازه‌سازی دستی", icon_color=INK)

    async def _refresh(force: bool = False):
        """دریافت و رندر داده‌ها."""
        if state.view_token is not view_token:
            return
        data = await _fetch_multi_gateway_data(force)
        if data is None or not data.get("ok"):
            # پل در دسترس نیست
            timeline_col.controls = [txt("پل محلی در دسترس نیست — داده‌های چند گیت‌وی در دسترس نیست",
                                         size=12, font=FONT, color=TEXT_MUTED)]
            samples_card.controls = []
            last_round_card.controls = []
            status_row.controls = [_stage_badge("پل قطع", "idle")]
            settings_card.controls = []
            gateway_load_col.controls = []
            try:
                app.page.update()
            except Exception:
                pass
            return

        now_s = data.get("now_s", time.time())
        round_state = data.get("round_state", {})
        round_no = round_state.get("round", 0)
        is_open = round_state.get("open", False)
        last = data.get("last", {})
        settings = data.get("settings", {})
        effective = data.get("effective", {})
        samples = data.get("samples", [])
        deadline_s = data.get("round_deadline_s", 600)
        window_s = deadline_s * 0.15  # تخمین پنجره نمونه از مهلت دور

        # ── Timeline ──
        timeline_col.controls = [_scan_flow_timeline(app, data)]

        # ── Samples Table ──
        samples_card.controls = [_rssi_samples_table(samples, now_s, window_s)]

        # ── Last Round ──
        last_round_card.controls = [_last_round_summary(last)]

        # ── Round Plan ──
        plan_data = await _fetch_multi_gateway_plan()
        plan_card.controls = [_round_plan_table(plan_data)] if plan_data else [txt("برنامه‌ریزی در دسترس نیست", size=12, font=FONT, color=TEXT_MUTED)]

        # ── Status Row ──
        status_row.controls = [
            _stage_badge(f"دور {round_no}", "closed" if not is_open else "measuring"),
            _stage_badge("باز" if is_open else "بسته", "measuring" if is_open else "closed"),
            _stage_badge(f"مهلت: {deadline_s}s", "idle"),
        ]

        # ── Settings ──
        rssi_period = settings.get("rssi_period_s", 10)
        max_conn_req = settings.get("max_conn", 9)
        max_conn_eff = effective.get("max_conn", 9)
        build_cap = effective.get("build_cap", 9)
        move_alert = settings.get("move_alert_count", 3)
        hysteresis = settings.get("move_hysteresis_db", 6.0)

        settings_card.controls = [
            ft.Row([
                txt("تنظیمات فعال", size=13, font=FONT_B, color=INK),
                ft.Container(expand=True),
                txt(f"سقف بیلد: {build_cap}", size=11, font=FONT, color=TEXT_MUTED),
            ]),
            ft.Row([
                ft.Container(content=ft.Row([
                    ft.Icon(ft.Icons.TIMER, size=16, color=TEXT_MUTED),
                    txt(f"دورهٔ RSSI: {rssi_period}s", size=11, font=FONT),
                ], spacing=6), expand=True),
                ft.Container(content=ft.Row([
                    ft.Icon(ft.Icons.DEVICE_UNKNOWN, size=16, color=TEXT_MUTED),
                    txt(f"سقف اتصال: {max_conn_eff} (درخواست {max_conn_req})", size=11, font=FONT),
                ], spacing=6), expand=True),
            ]),
            ft.Row([
                ft.Container(content=ft.Row([
                    ft.Icon(ft.Icons.SWAP_HORIZ, size=16, color=TEXT_MUTED),
                    txt(f"آستانه جابه‌جایی: {hysteresis} dB / {move_alert} بار", size=11, font=FONT),
                ], spacing=6), expand=True),
            ]),
        ]

        # ── Gateway Load ──
        assignment = last.get("assignment", {}) if last else {}
        gateways_seen = set()
        for s in samples:
            gateways_seen.add(s.get("gw"))
        for gw in assignment:
            gateways_seen.add(gw)
        gateways_seen = sorted(gateways_seen)

        gateway_load_col.controls = []
        for gw in gateways_seen:
            count = len(assignment.get(gw, []))
            gateway_load_col.controls.append(_gateway_load_bar(gw, count, max_conn_eff))

        try:
            app.page.update()
        except Exception:
            pass

    async def _auto_refresh_loop():
        """حلقه تازه‌سازی خودکار هر ۲ ثانیه در حین دور باز."""
        while state.view_token is view_token:
            try:
                data = await _fetch_multi_gateway_data()
                need_refresh = False
                if data and data.get("ok"):
                    round_state = data.get("round_state", {})
                    if round_state.get("open") or round_state.get("round", 0) != state.last_round_no:
                        need_refresh = True
                        state.last_round_no = round_state.get("round", 0)
                if need_refresh or time.time() - state.last_fetch_s > 5:
                    await _refresh()
                    state.last_fetch_s = time.time()
            except Exception:
                pass
            await asyncio.sleep(2)

    async def _on_mount(e):
        state.view_token = view_token
        await _refresh(force=True)
        state.auto_refresh_task = asyncio.create_task(_auto_refresh_loop())

    async def _on_unmount(e):
        state.view_token = None
        if state.auto_refresh_task:
            state.auto_refresh_task.cancel()
            try:
                await state.auto_refresh_task
            except asyncio.CancelledError:
                pass

    # دکمه تازه‌سازی دستی
    async def _manual_refresh(e):
        await _refresh(force=True)

    refresh_btn.on_click = _manual_refresh

    # ── Layout ──
    root = ft.Column([
        # Header
        section_header(
            "چند گیت‌وی — چرخه اسکن زنده",
            "نمایش مراحل: جمع‌آوری RSSI → تخصیص → اتصال موازی → جمع‌آوری نتایج → بسته شدن دور. "
            "سقف سخت‌افزاری: ۹ اتصال همزمان (ESP32-S3 + NimBLE).",
            trailing=refresh_btn,
        ),

        # Timeline + Status
        card(ft.Column([
            ft.Row([
                txt("خط زمان چرخه", size=14, font=FONT_B, color=INK),
                ft.Container(expand=True),
                *status_row.controls,
            ]),
            ft.Container(height=8),
            timeline_col,
        ], spacing=4), pad=12),

        # Gateway Load
        card(ft.Column([
            ft.Row([
                txt("بار گیت‌وی‌ها", size=14, font=FONT_B, color=INK),
                ft.Container(expand=True),
                txt(f"سقف مؤثر: {effective.get('max_conn', 9) if 'effective' in locals() else 9}", size=11, font=FONT, color=TEXT_MUTED),
            ]),
            ft.Container(height=8),
            gateway_load_col,
        ], spacing=4), pad=12),

        # Settings
        card(ft.Column(settings_card.controls, spacing=8), pad=12),

        # Samples
        card(ft.Column([
            ft.Row([
                txt("نمونه‌های RSSI در پنجره", size=14, font=FONT_B, color=INK),
            ]),
            ft.Container(height=8),
            samples_card,
        ], spacing=4), pad=12),

        # Last Round
        card(ft.Column([
            ft.Row([
                txt("آخرین دور بسته‌شده", size=14, font=FONT_B, color=INK),
            ]),
            ft.Container(height=8),
            last_round_card,
        ], spacing=4), pad=12),

        # Round Plan
        card(ft.Column([
            ft.Row([
                txt("برنامه‌ریزی دورها", size=14, font=FONT_B, color=INK),
            ]),
            ft.Container(height=8),
            plan_card,
        ], spacing=4), pad=12),
    ], spacing=14)

    # Mount/Unmount handlers
    class _MountWrapper(ft.Column):
        def did_mount(self):
            asyncio.create_task(_on_mount(None))

        def will_unmount(self):
            asyncio.create_task(_on_unmount(None))

    # This page is one long column on every platform, so it scrolls itself on desktop too.
    # (layout.page_scroll only scrolls on phones, which left desktop unscrollable.)
    scroller = ft.Column([root], spacing=14, expand=True, scroll=ft.ScrollMode.AUTO)
    wrapper = _MountWrapper([scroller], spacing=0, expand=True)
    return wrapper