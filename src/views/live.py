# -*- coding: utf-8 -*-
"""پایش زندهٔ گیت‌وی — نمای لحظه‌ای از دادهٔ واقعی پل محلی.

برخلاف بقیهٔ صفحه‌ها، این نما دادهٔ mock نمی‌آید؛ از پل زندهٔ بک‌اند
(backend/bridge.py → MQTT → SQLite → HTTP) تغذیه می‌شود. طبق قاعدهٔ پروژه
همهٔ داده فقط از لایهٔ data می‌آید، نه مستقیم از سخت‌افزار.

هر ثانیه به‌روزرسانی می‌شود و تاریخچهٔ سیگنال مچ‌بند را همین‌جا می‌سازد.
"""

import asyncio
import time
from datetime import datetime

import flet as ft

from theme import (
    FONT, FONT_B, FONT_MED, FONT_SB, INK, OFFLINE, OK, TEXT_MAIN,
    TEXT_MUTED, WARN, fa_clock, fa_num, txt,
)
from data import live_status, send_vibrate
from layout import flow, is_phone
from components.common import card, section_header
from components.monitoring import monitoring_interval_card
from components.battery_alerts import battery_alert_panel

CHART_LEN = 60          # ستون‌های نمودار
FEED_LEN = 6            # ردیف‌های خوراک رویداد
NOISE_KINDS = {"presence", "status", "health", "measure_fail", "offline_replay"}

_FAIL_FA = {
    "connect": "اتصال برقرار نشد",
    "timeout": "پاسخی از مچ‌بند نیامد",
    "subscribe": "اشتراک نوتیفای ناموفق",
    "write": "ارسال فرمان ناموفق",
}


def _rssi_color(rssi):
    if rssi is None:
        return OFFLINE
    if rssi >= -75:
        return OK
    return WARN


def _spo2_value(vitals):
    """اکسیژن خون از نخستین بایت فریم خام (0A,B2).

    همان قاعدهٔ پارسر SDK خود اپ: بایت اول = مقدار درصد؛ اگر بیرون بازهٔ
    سالم باشد یعنی قرائت معتبری نیامده (مثلاً مچ‌بند روی دست نیست).
    """
    for raw in (vitals or {}).get("spo2_raw") or []:
        try:
            first = int(raw.split(":", 1)[1][0:2], 16)
        except Exception:
            continue
        if 70 <= first <= 100:
            return first
    return None


def _rel(seconds):
    if seconds is None:
        return "—"
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{fa_num(seconds)} ثانیه پیش"
    if seconds < 3600:
        return f"{fa_num(seconds // 60)} دقیقه پیش"
    return f"{fa_num(seconds // 3600)} ساعت پیش"


def _dur(seconds):
    seconds = int(max(0, seconds or 0))
    if seconds < 60:
        return f"{fa_num(seconds)} ثانیه"
    if seconds < 3600:
        return f"{fa_num(seconds // 60)} دقیقه"
    return f"{fa_num(seconds // 3600)} ساعت و {fa_num((seconds % 3600) // 60)} دقیقه"


def _epoch(iso):
    try:
        return datetime.fromisoformat(iso).timestamp()
    except Exception:
        return 0.0


def _kpi(label, icon, color, icon_bg, value_ctrl, sub_ctrl):
    """کارت شاخص — هم‌خانوادهٔ کارت‌های داشبورد ولی با مقادیر زنده."""
    return card(ft.Column([
        ft.Row([
            ft.Container(content=ft.Icon(icon, size=18, color=color),
                         bgcolor=icon_bg, border_radius=10,
                         padding=ft.Padding.all(8)),
            ft.Container(expand=True),
            txt(label, size=13, font=FONT_MED, color=TEXT_MUTED),
        ]),
        value_ctrl,
        sub_ctrl,
    ], spacing=8), pad=16)


def _feed_row(at, kind, desc):
    color = {"ok": OK, "warn": WARN, "off": OFFLINE}[kind]
    stamp = fa_clock(datetime.fromtimestamp(at)) if at else "—"
    return ft.Row([
        ft.Container(width=8, height=8, border_radius=4, bgcolor=color),
        ft.Container(content=txt(desc, size=13, font=FONT, color=TEXT_MAIN),
                     expand=True),
        txt(stamp, size=11, font=FONT, color=TEXT_MUTED),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def _device_row(dot_color, title, sub):
    """یک ردیف دستگاه — نقطهٔ وضعیت، عنوان و شرح."""
    return ft.Row([
        ft.Container(width=8, height=8, border_radius=4, bgcolor=dot_color),
        ft.Column([
            txt(title, size=13, font=FONT_MED, color=INK),
            txt(sub, size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=1, expand=True),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def _gw_row(g):
    """ردیف گیتوی — هر تعداد گیتوی ثبت‌شده یک ردیف می‌گیرد."""
    online = bool(g.get("online"))
    transport = g.get("transport") or "ethernet"
    ip = g.get("ip") or "—"
    sub = (f"{'آنلاین' if online else 'آفلاین'} — {g.get('zone') or '—'}"
           f" — fw {g.get('fw') or '—'} — {transport} {ip}"
           f" — آپ‌تایم {_dur(g.get('uptime_s'))}")
    return _device_row(OK if online else OFFLINE, str(g.get("gw") or "—"), sub)


def _band_row(b):
    """ردیف مچ‌بند — هر مچ‌بند در دید یک ردیف می‌گیرد."""
    rssi = b.get("rssi")
    rssi_txt = fa_num(round(rssi)) if rssi is not None else "—"
    sub = (f"آنتن {rssi_txt} — {_rel(b.get('age_s'))}"
           f" — دیده‌شده توسط {b.get('gw') or '—'}")
    return _device_row(_rssi_color(rssi), str(b.get("mac") or "—"), sub)


def live_view(app):
    state = app.state
    gen = state.get("live_gen", 0) + 1
    state["live_gen"] = gen

    doc = live_status()
    battery_holder = ft.Container()

    # ── چیپ اتصال ──
    conn_dot = ft.Container(width=8, height=8, border_radius=4, bgcolor=OFFLINE)
    conn_txt = txt("در حال بررسی پل محلی…", size=12, font=FONT_MED,
                   color=TEXT_MUTED)
    conn_chip = ft.Container(
        content=ft.Row([conn_dot, conn_txt], spacing=6, tight=True),
        bgcolor="#F1F2F4", border_radius=999,
        padding=ft.Padding.symmetric(horizontal=12, vertical=5),
    )

    # ── کارت ۱: مچ‌بند ──
    band_value = txt("—", size=30, font=FONT, color=OFFLINE)
    band_sub = txt("در انتظار داده…", size=12, font=FONT, color=TEXT_MUTED)

    def _on_vibrate(e):
        """لرزاندن مچ‌بند از راه پل — فرمان از گیت‌وی به مچ‌بند می‌رسد."""
        d = live_status(force=True) or {}
        mac = ""
        for key in ("bands", "health", "vitals"):
            rows = d.get(key) or []
            if rows and rows[0].get("mac"):
                mac = rows[0]["mac"]
                break
        if not mac:
            app.snack("مچ‌بندی در دید نیست — بعد از دیده‌شدن دوباره امتحان کن")
            return
        ok, msg = send_vibrate(mac)
        gw = (d.get("gateways") or [None])[0]
        if ok and gw is not None and not gw.get("online"):
            msg = "فرمان رفت، ولی گیت‌وی آفلاین است — به مچ‌بند نمی‌رسد"
        app.snack(msg if ok else f"لرزاندن نرسید — {msg}")

    vib_btn = ft.IconButton(
        icon=ft.Icons.VIBRATION, icon_size=20, icon_color=INK,
        tooltip="لرزاندن مچ‌بند",
        on_click=_on_vibrate,
        style=ft.ButtonStyle(bgcolor="#E9EBEE",
                             shape=ft.RoundedRectangleBorder(radius=10)),
    )
    band_row = ft.Row(
        [band_value, txt("dBm", size=12, font=FONT, color=TEXT_MUTED),
         ft.Container(expand=True), vib_btn],
        spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    band_card = _kpi("مچ‌بند — سیگنال", ft.Icons.WATCH, INK, "#E9EBEE", band_row,
                     band_sub)

    # ── کارت ۲: ضربان ──
    hr_value = txt("—", size=30, font=FONT, color=INK)
    hr_sub = txt("در انتظار نخستین اندازه‌گیری…", size=12,
                 font=FONT, color=TEXT_MUTED)
    hr_card = _kpi(
        "آخرین ضربان", ft.Icons.MONITOR_HEART, INK, "#E9EBEE",
        ft.Row([hr_value, txt("ضربه/دقیقه", size=12, font=FONT, color=TEXT_MUTED)],
               spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
        hr_sub)

    # ── کارت ۳: گیت‌وی ──
    gw_value = txt("—", size=26, font=FONT, color=INK)
    gw_sub = txt("در انتظار وضعیت…", size=12, font=FONT, color=TEXT_MUTED)
    gw_card = _kpi("گیت‌وی", ft.Icons.ROUTER, INK, "#E9EBEE", gw_value, gw_sub)

    # ── کارت ۴: پنجرهٔ سلامت ──
    win_value = txt("—", size=26, font=FONT, color=INK)
    win_sub = txt("در انتظار نخستین اندازه‌گیری…", size=12,
                  font=FONT, color=TEXT_MUTED)
    win_card = _kpi("پنجرهٔ سلامت", ft.Icons.FACT_CHECK, INK, "#E9EBEE",
                    win_value, win_sub)

    kpi_row = flow(app, [
        ft.Container(expand=True, content=band_card),
        ft.Container(expand=True, content=hr_card),
        ft.Container(expand=True, content=gw_card),
        ft.Container(expand=True, content=win_card),
    ], spacing=14)

    # ── ردیف دوم: حیاتی‌های دستگاه (باتری، اکسیژن، HRV، قدم) ──
    bat_value = txt("—", size=30, font=FONT, color=INK)
    bat_sub = txt("در انتظار نخستین خواندن…", size=12, font=FONT, color=TEXT_MUTED)
    bat_card = _kpi(
        "باتری مچ‌بند", ft.Icons.BATTERY_FULL, INK, "#E9EBEE",
        ft.Row([bat_value, txt("٪", size=12, font=FONT, color=TEXT_MUTED)],
               spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
        bat_sub)

    spo2_value = txt("—", size=30, font=FONT, color=INK)
    spo2_sub = txt("با هر نوبت سلامت اندازه‌گیری می‌شود…", size=12,
                   font=FONT, color=TEXT_MUTED)
    spo2_card = _kpi(
        "اکسیژن خون", ft.Icons.WATER_DROP, INK, "#E9EBEE",
        ft.Row([spo2_value, txt("٪", size=12, font=FONT, color=TEXT_MUTED)],
               spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
        spo2_sub)

    hrv_value = txt("—", size=30, font=FONT, color=INK)
    hrv_sub = txt("هر پنجرهٔ پنجم؛ برای کاهش مصرف باتری", size=12,
                  font=FONT, color=TEXT_MUTED)
    hrv_card = _kpi("HRV — فشار و بازیابی", ft.Icons.INSIGHTS, INK, "#E9EBEE",
                    hrv_value, hrv_sub)

    step_value = txt("—", size=30, font=FONT, color=INK)
    step_sub = txt("شمارندهٔ قدم از گزارش لحظه‌ای می‌آید", size=12,
                   font=FONT, color=TEXT_MUTED)
    step_card = _kpi(
        "قدم‌های امروز", ft.Icons.DIRECTIONS_WALK, INK, "#E9EBEE",
        ft.Row([step_value, txt("قدم", size=12, font=FONT, color=TEXT_MUTED)],
               spacing=6, vertical_alignment=ft.CrossAxisAlignment.END),
        step_sub)

    vitals_row = flow(app, [
        ft.Container(expand=True, content=bat_card),
        ft.Container(expand=True, content=spo2_card),
        ft.Container(expand=True, content=hrv_card),
        ft.Container(expand=True, content=step_card),
    ], spacing=14)

    # ── کارت دستگاه‌ها: همهٔ گیت‌وی‌ها و مچ‌بندهای در دید ──
    gw_list_col = ft.Column([], spacing=8)
    band_list_col = ft.Column([], spacing=8)
    devices_count = txt("—", size=11, font=FONT, color=TEXT_MUTED)
    devices_card = card(ft.Column([
        ft.Row([
            txt("گیت‌وی‌ها و مچ‌بندهای در دید", size=15, font=FONT_SB, color=INK),
            ft.Container(expand=True),
            devices_count,
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
        flow(app, [
            ft.Container(expand=True, content=ft.Column([
                txt("گیت‌وی‌ها", size=12, font=FONT_MED, color=TEXT_MUTED),
                gw_list_col,
            ], spacing=6)),
            ft.Container(expand=True, content=ft.Column([
                txt("مچ‌بندها", size=12, font=FONT_MED, color=TEXT_MUTED),
                band_list_col,
            ], spacing=6)),
        ], spacing=18, row_kw={"vertical_alignment": ft.CrossAxisAlignment.START}),
    ], spacing=10))

    # ── نمودار سیگنال ──
    bars_row = ft.Row([], spacing=2, height=64,
                      vertical_alignment=ft.CrossAxisAlignment.END)
    chart_title = txt("نمودار سیگنال مچ‌بند", size=15, font=FONT_SB, color=INK)
    if is_phone(app):
        chart_head = ft.Column([
            chart_title,
            txt("هر ستون یک بستهٔ حضور", size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=2)
    else:
        chart_head = ft.Row([
            chart_title,
            ft.Container(expand=True),
            txt("از لحظهٔ باز شدن صفحه پر می‌شود — هر ستون یک بستهٔ حضور",
                size=11, font=FONT, color=TEXT_MUTED),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER)
    chart_card = card(ft.Column([
        chart_head,
        ft.Container(content=bars_row, padding=ft.Padding.only(top=6)),
    ], spacing=8))

    # ── خوراک رویدادها ──
    feed_col = ft.Column([], spacing=8)
    feed_card = card(ft.Column([
        txt("آخرین رویدادها", size=15, font=FONT_SB, color=INK),
        feed_col,
    ], spacing=10))

    def _track(d):
        """تاریخچهٔ سیگنال — هر بستهٔ تازه یک ستون."""
        hist = state.setdefault("live_hist", [])
        bands = (d or {}).get("bands") or []
        now = time.time()
        if bands:
            seen_at = bands[0].get("seen_at")
            if seen_at != state.get("live_hist_seen"):
                hist.append((now, bands[0].get("rssi")))
                state["live_hist_seen"] = seen_at
        elif hist and hist[-1][1] is not None:
            hist.append((now, None))
            state["live_hist_seen"] = None
        if len(hist) > CHART_LEN * 2:
            del hist[:len(hist) - CHART_LEN * 2]

    def _apply(d):
        battery_holder.content = battery_alert_panel((d or {}).get("battery_alerts") or [])
        # چیپ اتصال
        if d and d.get("ok"):
            conn_dot.bgcolor = OK
            conn_txt.value = "دریافت زنده از پل محلی"
            conn_txt.color = OK
            conn_chip.bgcolor = "#E6F4EB"
        else:
            conn_dot.bgcolor = OFFLINE
            conn_txt.value = "پل محلی در دسترس نیست"
            conn_txt.color = OFFLINE
            conn_chip.bgcolor = "#ECECEC"

        # مچ‌بند
        bands = (d or {}).get("bands") or []
        if bands:
            b = bands[0]
            rssi = b.get("rssi")
            band_value.value = fa_num(round(rssi)) if rssi is not None else "—"
            band_value.color = _rssi_color(rssi)
            if len(bands) > 1:
                band_sub.value = (f"{fa_num(len(bands))} مچ‌بند در دید — "
                                  f"تازه‌ترین {_rel(b.get('age_s'))}")
            else:
                band_sub.value = f"دیده می‌شود — {_rel(b.get('age_s'))}"
            band_sub.color = OK
        else:
            band_value.value = "—"
            band_value.color = OFFLINE
            band_sub.value = "خارج از دید"
            band_sub.color = OFFLINE

        # ضربان و پنجرهٔ سلامت — از آخرین اندازه‌گیری
        health = (d or {}).get("health") or []
        h = health[0] if health else None
        if h and h.get("state") == "done" and h.get("n"):
            hr_value.value = fa_num(round(h.get("avg") or 0))
            hr_value.color = INK
            last = (h.get("bpm") or [0])[-1]
            hr_sub.value = (f"{fa_num(h.get('n', 0))} نمونه — "
                            f"آخرین {fa_num(last)} — {_rel(h.get('age_s'))}")
            win_value.value = "موفق"
            win_value.color = OK
            win_sub.value = (f"میانگین {fa_num(h.get('avg', 0))} — "
                             f"{fa_num(h.get('n', 0))} نمونه")
        elif h:
            hr_value.value = "—"
            hr_value.color = OFFLINE
            hr_sub.value = f"اندازه‌گیری ناموفق — {_rel(h.get('age_s'))}"
            win_value.value = "ناموفق"
            win_value.color = WARN
            win_sub.value = _FAIL_FA.get(h.get("fail", ""), "خطا")
        else:
            hr_value.value = "—"
            hr_value.color = OFFLINE
            win_value.value = "—"
            win_value.color = INK

        # حیاتی‌های دستگاه: باتری، اکسیژن، HRV، قدم
        vitals = (d or {}).get("vitals") or []
        v = vitals[0] if vitals else None
        if v:
            bat = v.get("battery")
            if bat is not None:
                bat_value.value = fa_num(bat)
                bat_value.color = OK if bat >= 30 else (WARN if bat >= 15 else OFFLINE)
                fw = v.get("dev_fw") or "—"
                bat_sub.value = (
                    f"خوانده‌شده از مچ‌بند با BLE — نسخهٔ {fw} — "
                    f"{_rel(v.get('age_s'))}"
                )
            else:
                bat_value.value = "—"
                bat_value.color = OFFLINE
                bat_sub.value = "باتری خوانده نشد"

            spo2 = _spo2_value(v)
            spo2_age = v.get("vitals_age_s", v.get("age_s"))
            if spo2 is not None:
                spo2_value.value = fa_num(spo2)
                spo2_value.color = OK if spo2 >= 95 else WARN
                spo2_sub.value = f"خوانده‌شده {_rel(spo2_age)}"
            elif v.get("spo2_ack"):
                spo2_value.value = "—"
                spo2_value.color = WARN
                spo2_sub.value = f"اندازه‌گیری انجام شد ولی قرائت معتبری نیامد — {_rel(spo2_age)}"
            else:
                spo2_value.value = "—"
                spo2_value.color = INK
                spo2_sub.value = "اندازه‌گیری با هر نوبت سلامت درخواست می‌شود"

            hrv_frames = len(v.get("hrv_raw") or [])
            if hrv_frames:
                hrv_value.value = "—"
                hrv_value.color = INK
                hrv_sub.value = (f"{fa_num(hrv_frames)} فریم خام ثبت شد — "
                                 "رمزگشایی مقدار در حال تکمیل")
            elif v.get("hrv_ack"):
                hrv_value.value = "—"
                hrv_value.color = INK
                hrv_sub.value = "پذیرفته شد — فریمی برنگشت"
            else:
                hrv_value.value = "—"
                hrv_value.color = INK
                hrv_sub.value = "HRV هر پنجرهٔ پنجم درخواست می‌شود"

            steps = v.get("steps")
            if steps is not None:
                step_value.value = fa_num(steps)
                step_value.color = INK
                step_sub.value = "از گزارش لحظه‌ای مچ‌بند"
            else:
                step_value.value = "—"
                step_value.color = INK
                step_sub.value = "شمارندهٔ قدم هنوز نرسیده"
        else:
            bat_value.value = "—"
            bat_value.color = OFFLINE
            bat_sub.value = "در انتظار نخستین خواندن…"
            spo2_value.value = "—"
            spo2_value.color = INK
            spo2_sub.value = "در انتظار پنجرهٔ اکسیژن…"
            hrv_value.value = "—"
            hrv_value.color = INK
            hrv_sub.value = "در انتظار پنجرهٔ HRV…"
            step_value.value = "—"
            step_value.color = INK

        # گیت‌وی — با چند گیت‌وی، شمار آنلاین‌ها و فهرست کامل در کارت پایین
        gws = (d or {}).get("gateways") or []
        if len(gws) > 1:
            online_n = sum(1 for g in gws if g.get("online"))
            gw_value.value = f"{fa_num(online_n)} از {fa_num(len(gws))}"
            gw_value.color = INK if online_n else OFFLINE
            gw_sub.value = "گیت‌وی آنلاین — جزئیات هر گیت‌وی در فهرست پایین"
        elif gws:
            g = gws[0]
            gw_value.value = str(g.get("fw", "—"))
            gw_value.color = INK if g.get("online") else OFFLINE
            transport = g.get("transport") or "ethernet"
            ip = g.get("ip") or "—"
            gw_sub.value = (f"آپ‌تایم {_dur(g.get('uptime_s'))} — "
                            f"{fa_num(round(g.get('adv_seen') or 0))} بستهٔ دریافتی — "
                            f"{transport} {ip}")
        else:
            gw_value.value = "—"
            gw_value.color = OFFLINE

        # فهرست کامل دستگاه‌ها — پشتیبانی از چند گیت‌وی و چند مچ‌بند
        devices_count.value = (f"{fa_num(len(gws))} گیت‌وی — "
                               f"{fa_num(len(bands))} مچ‌بند")
        gw_list_col.controls = ([_gw_row(g) for g in gws] if gws else
                                [txt("هنوز گیت‌ویی ثبت نشده…", size=12,
                                     font=FONT, color=TEXT_MUTED)])
        band_list_col.controls = ([_band_row(b) for b in bands] if bands else
                                  [txt("مچ‌بندی در دید نیست", size=12,
                                       font=FONT, color=TEXT_MUTED)])

        # نمودار سیگنال
        bars = []
        n_bars = 40 if is_phone(app) else CHART_LEN
        for _, rssi in state.get("live_hist", [])[-n_bars:]:
            if rssi is None:
                bars.append(ft.Container(width=5, height=5, border_radius=2,
                                         bgcolor="#D8DADD"))
            else:
                hpx = int(max(6, min(60, (rssi + 100) * 1.15)))
                bars.append(ft.Container(width=5, height=hpx, border_radius=2,
                                         bgcolor=_rssi_color(rssi)))
        bars_row.controls = bars

        # خوراک رویدادها
        entries = []
        for hh in ((d or {}).get("health") or []):
            ts = _epoch(hh.get("ts"))
            if hh.get("state") == "done" and hh.get("n"):
                entries.append((ts, "ok", "اندازه‌گیری موفق — میانگین "
                                f"{fa_num(hh.get('avg', 0))} ضربه"))
            else:
                entries.append((ts, "warn", "اندازه‌گیری ناموفق — "
                                + _FAIL_FA.get(hh.get("fail", ""), "خطا")))
        for e in ((d or {}).get("events") or []):
            kind = e.get("kind")
            if kind in NOISE_KINDS:
                continue
            if kind == "measure_unavailable":
                who = e.get("employee_name") or e.get("mac") or "کارکن"
                entries.append((_epoch(e.get("ts")), "warn",
                                f"{who} — مچ‌بند هنگام نوبت اندازه‌گیری در دسترس نبود"))
                continue
            if kind in ("battery_low", "battery_recovered", "battery_vibration_sent",
                        "battery_vibration_confirmed", "battery_vibration_failed"):
                labels = {
                    "battery_low": "هشدار شارژ کم مچ‌بند",
                    "battery_recovered": "شارژ مچ‌بند بازیابی شد",
                    "battery_vibration_sent": "فرمان ویبرهٔ شارژ کم ارسال شد؛ هنوز تأیید نشده",
                    "battery_vibration_confirmed": "ویبرهٔ هشدار شارژ کم تأیید شد",
                    "battery_vibration_failed": "ویبرهٔ هشدار شارژ کم تأیید نشد",
                }
                who = e.get("employee_name") or e.get("mac") or "کارکن"
                entries.append((_epoch(e.get("ts")),
                                "ok" if kind in ("battery_recovered", "battery_vibration_confirmed") else "warn",
                                f"{who} — {labels[kind]}"))
                continue
            if kind == "vitals":
                entries.append((_epoch(e.get("ts")), "ok",
                                "باتری و اطلاعات دستگاه به‌روز شد"))
                continue
            if kind == "vibrated":
                entries.append((_epoch(e.get("ts")), "ok",
                                "مچ‌بند لرزید — فرمان از سیستم"))
                continue
            if kind == "vibrate_fail":
                entries.append((_epoch(e.get("ts")), "warn",
                                "لرزاندن مچ‌بند ناموفق بود"))
                continue
            if kind == "cmd_reject":
                entries.append((_epoch(e.get("ts")), "warn",
                                "فرمان رد شد — مچ‌بند در دید گیت‌وی نبود"))
                continue
            entries.append((_epoch(e.get("ts")), "off", str(kind)))
        entries.sort(key=lambda x: x[0], reverse=True)
        if entries:
            feed_col.controls = [_feed_row(at, kind, desc)
                                 for at, kind, desc in entries[:FEED_LEN]]
        else:
            feed_col.controls = [txt("هنوز رویدادی ثبت نشده — پل زنده در حال جمع‌آوری است…",
                                     size=12, font=FONT, color=TEXT_MUTED)]

    _track(doc)
    _apply(doc)

    async def _loop():
        while state.get("view") == "live" and state.get("live_gen") == gen:
            try:
                d = live_status()
                _track(d)
                _apply(d)
                app.page.update()
            except Exception:
                return
            await asyncio.sleep(1)

    if hasattr(app.page, "run_task"):
        app.page.run_task(_loop)

    return ft.Column([
        section_header("پایش زندهٔ گیت‌وی",
                       "دادهٔ واقعی از پل محلی — به‌روزرسانی هر ثانیه",
                       trailing=conn_chip),
        battery_holder,
        monitoring_interval_card(app),
        kpi_row,
        vitals_row,
        devices_card,
        chart_card,
        feed_card,
    ], spacing=14, expand=True, scroll=ft.ScrollMode.AUTO)
