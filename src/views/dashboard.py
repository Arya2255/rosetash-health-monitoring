# -*- coding: utf-8 -*-
"""داشبورد لحظه‌ای — فقط کارکنان و هشدارهای واقعی پل."""

import asyncio
import json

import flet as ft

from theme import (
    BORDER, DANGER, FONT, FONT_B, FONT_MED, INK, TEXT_MUTED, WARN, WHITE,
    fa_num, txt,
)
from data import live_status
from layout import filter_row, flow, is_phone, list_card, page_scroll
from components.common import card, pill, stat_card
from components.employee_card import STATUS_ORDER, employee_card, seen_text_for

# فاصلهٔ تازه‌سازی داشبورد (ثانیه)
DASHBOARD_REFRESH_S = 5

def _strip_ages(value):
    """سن‌های «چند ثانیه پیش» هر تازه‌سازی عوض می‌شوند؛ کارت به آن‌ها بستگی ندارد جز متن «آخرین دیده‌شدن»."""
    if isinstance(value, dict):
        return {k: _strip_ages(v) for k, v in value.items() if not str(k).endswith("age_s")}
    if isinstance(value, list):
        return [_strip_ages(v) for v in value]
    return value


def _card_sig(emp):
    return json.dumps(_strip_ages(emp), sort_keys=True, default=str, ensure_ascii=False)


def _find_tag(control, tag):
    if getattr(control, "data", None) == tag:
        return control
    children = list(getattr(control, "controls", None) or [])
    content = getattr(control, "content", None)
    if isinstance(content, ft.Control):
        children.append(content)
    for child in children:
        found = _find_tag(child, tag)
        if found is not None:
            return found
    return None


FILTERS = [
    ("all", "همه"), ("danger", "اضطراری"), ("warn", "هشدار"),
    ("ok", "عادی"), ("off", "قطع اتصال"),
]


def dashboard_view(app):
    state = app.state
    generation = state.get("dashboard_gen", 0) + 1
    state["dashboard_gen"] = generation
    current = {"doc": live_status()}
    connection = txt("", size=12, font=FONT_MED, color=TEXT_MUTED,
                     data="dashboard:connection")
    gateway_warning = txt("", size=13, font=FONT_MED, color=WARN,
                          visible=False, data="dashboard:gateways")
    kpi_holder = ft.Container()
    count_text = txt("", size=12, font=FONT, color=TEXT_MUTED)
    empty = txt("", size=13, font=FONT, color=TEXT_MUTED,
                visible=False, data="dashboard:empty")
    grid = ft.GridView(
        expand=True, max_extent=420 if is_phone(app) else 315,
        child_aspect_ratio=1.30, spacing=14, run_spacing=14,
        scroll=ft.ScrollMode.AUTO,
    )
    list_card(app, grid, h=640)

    def open_emp(mac):
        state["back_to"] = "dashboard"
        app.go("employee", mac)

    card_cache = {}
    kpi_sig = {"v": None}

    def refresh():
        doc = current["doc"]
        available = isinstance(doc, dict) and bool(doc.get("ok"))
        rows = [e for e in (doc or {}).get("employees", [])
                if e.get("registered")] if available else []
        connection.value = ("دریافت زنده از پل" if available
                            else "پل محلی در دسترس نیست — اتصال را بررسی کنید")
        alerts = [a for a in (doc or {}).get("alerts_active", [])
                  if a.get("source") == "live" and a.get("status") in ("open", "acknowledged")]
        offline = [a for a in alerts if a.get("type") == "gateway_offline"]
        gateway_warning.visible = available and bool(offline)
        gateway_warning.value = "گیت‌وی آفلاین: " + "، ".join(
            str(a.get("emp") or a.get("gw") or "—") for a in offline)
        averages = [(e.get("health") or {}).get("avg") for e in rows
                    if (e.get("health") or {}).get("state") == "done"
                    and (e.get("health") or {}).get("n")]
        averages = [v for v in averages if isinstance(v, (int, float)) and v > 0]
        avg = fa_num(round(sum(averages) / len(averages))) + " ضربه" if averages else "—"
        present = sum(bool(e.get("present")) for e in rows)
        specs = [
            ("حاضر در شیفت", f"{fa_num(present)} از {fa_num(len(rows))}",
             "کارکنان ثبت‌شده در دید گیت‌وی", ft.Icons.GROUPS, INK, "#E9EBEE"),
            ("هشدار فعال", fa_num(sum(a.get("severity") == "warn" for a in alerts)),
             "نیازمند پیگیری مسئول HSE", ft.Icons.ERROR_OUTLINE, WARN, "#FCF0DC"),
            ("وضعیت اضطراری", fa_num(sum(a.get("severity") == "danger" for a in alerts)),
             "هشدارهای واقعی با شدت اضطراری", ft.Icons.SOS, DANGER, "#FCE7E8"),
            ("میانگین ضربان", avg, "آخرین پنجره‌های معتبر سلامت",
             ft.Icons.MONITOR_HEART, INK, "#E9EBEE"),
        ]
        kpi_holder.visible = available
        if repr(specs) != kpi_sig["v"]:
            kpi_sig["v"] = repr(specs)
            kpi_holder.content = flow(app, [ft.Container(expand=True, content=stat_card(*s))
                                            for s in specs], spacing=14)
        selected = state.get("filter", "all")
        if selected != "all":
            rows = [e for e in rows if e.get("status", "off") == selected]
        query = state.get("search", "").strip().casefold()
        if query:
            rows = [e for e in rows if query in str(e.get("name") or "").casefold()]
        rows = sorted(rows, key=lambda e: STATUS_ORDER.get(e.get("status"), 3))
        # کارت هر کارکن یک بار ساخته می‌شود و بعد «درجا» به‌روز می‌شود؛
        # عکس پروفایل هیچ‌وقت دوباره ساخته نمی‌شود تا لحظه‌ای سفید نشود.
        cards, seen = [], set()
        for e in rows:
            key = str(e.get("mac") or e.get("name") or id(e))
            sig = _card_sig(e)
            hit = card_cache.get(key)
            if hit and hit[0] == sig:
                ctl, seen_txt = hit[1], hit[2]
                text = seen_text_for(e)
                if seen_txt.value != text:
                    seen_txt.value = text
            else:
                if hit:
                    ctl, seen_txt = hit[1], hit[2]
                    hit[3](e)  # به‌روزرسانی درجا — بدون ساختن دوبارهٔ کارت
                else:
                    ctl = employee_card(e, open_emp)
                    seen_txt = _find_tag(ctl, "emp:seen")
                card_cache[key] = (sig, ctl, seen_txt, ctl._apply)
            cards.append(ctl)
            seen.add(key)
        for key in [k for k in card_cache if k not in seen]:
            del card_cache[key]
        if [id(c) for c in cards] != [id(c) for c in grid.controls]:
            grid.controls = cards
        count_text.value = f"{fa_num(len(rows))} کارکن در این نما" if available else "—"
        empty.visible = available and not rows
        empty.value = ("کارکن ثبت‌شده‌ای وجود ندارد" if not (doc or {}).get("employees")
                       or not any(e.get("registered") for e in doc.get("employees", []))
                       else "کارکنی با این فیلتر پیدا نشد")

    pills_map = {}

    def on_filter(key):
        state["filter"] = key
        for kk, (control, label) in pills_map.items():
            active = kk == key
            control.bgcolor = INK if active else WHITE
            control.border = ft.Border.all(1, INK if active else BORDER)
            label.color = WHITE if active else INK
        refresh()
        app.page.update()

    pill_controls = []
    for key, label in FILTERS:
        c, t = pill(label, active=(state.get("filter", "all") == key),
                    on_click=lambda e, kk=key: on_filter(kk))
        pills_map[key] = (c, t)
        pill_controls.append(c)

    def on_search(event):
        state["search"] = event.control.value or ""
        refresh()
        app.page.update()

    search = ft.TextField(
        hint_text="جستجوی نام کارکن…", prefix_icon=ft.Icons.SEARCH,
        width=None if is_phone(app) else 250, height=44, text_size=13,
        on_change=on_search, data="dashboard:search",
    )
    refresh()

    async def loop():
        while state.get("view") == "dashboard" and state.get("dashboard_gen") == generation:
            await asyncio.sleep(DASHBOARD_REFRESH_S)
            doc = await asyncio.to_thread(live_status)
            if state.get("view") != "dashboard" or state.get("dashboard_gen") != generation:
                return
            current["doc"] = doc
            refresh()
            try:
                app.page.update()
            except RuntimeError:
                return

    if hasattr(app.page, "run_task"):
        app.page.run_task(loop)
    return page_scroll(app, [
        card(ft.Column([connection, gateway_warning], spacing=6), pad=12),
        kpi_holder,
        ft.Container(content=ft.Row([
            txt("وضعیت لحظه‌ای کارکنان", size=18, font=FONT_B, color=INK), count_text,
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(top=6)),
        filter_row(app, pill_controls, search), empty, grid,
    ])
