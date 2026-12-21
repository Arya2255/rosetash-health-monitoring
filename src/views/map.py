# -*- coding: utf-8 -*-
"""نقشهٔ کارخانه — موقعیت گیت‌وی‌ها و کارکنان روی پلان واقعی.

تصویر پایه، پلان برچسب‌دار کارخانه است (src/assets/factory-map.png).
گیت‌وی‌ها از دفتر پل می‌آیند (بخش «گیتوی‌ها» — ردیف‌های snapshot با
موقعیت نسبی x/y)؛ در حالت نمایشی صریح، نقاط MAP_GATEWAYS با برچسب
«غیرقابل ویرایش» نشان داده می‌شود.

حالت «چیدن روی نقشه»: پین‌ها با کشیدن ماوس جابه‌جا می‌شوند و موقعیت در
دفتر پل ذخیره می‌شود؛ پین چیده‌نشده فقط در همین حالت دیده می‌شود.

گیت‌وی نصب‌شده به وضعیت زندهٔ پل وصل است: هر مچ‌بند در دیدش زیر همان
گیت‌وی نقطه می‌گیرد و برچسب «≈ فاصلهٔ تخمینی» زیر نقطه می‌آید — برای
تست میدانی برد. صفحه هر ۲ ثانیه خودش تازه می‌شود تا هنگام راه‌رفتن هم
به‌روز بماند.
"""

import asyncio
import os
import time
from datetime import datetime

import flet as ft

import applog
from theme import (
    BORDER, BRAND_RED, FONT, FONT_B, FONT_MED, INK, OK, TEXT_MAIN, TEXT_MUTED,
    WARN, WHITE, fa_clock, fa_num, txt,
)
from data import (
    MAP_ENTRANCE, MAP_GATEWAYS, MAP_IMAGE, MAP_IMAGE_H, MAP_IMAGE_W,
    live_status, save_gateway, can_edit_map, monitoring_settings,
)
from layout import is_phone, page_w
from components.common import card, section_header
from components.gateway_form import open_gateway_form

_RATIO = MAP_IMAGE_W / MAP_IMAGE_H
_COLOR = {"installed": OK}
_DISCOVERED = "#9AA0A6"   # گیت‌وی کشف‌شده از شبکه که هنوز تعریف نشده
_ENTRY_COLOR = "#5B6B7B"
_RELAY_COLOR = "#FFB300"  # حلقهٔ نارنجی پین: گیت‌وی رلهٔ آژیر دارد
_GAS_COLOR = "#D92D20"    # پین گیت‌وی که الان نشت گاز دارد: قرمز
_BAND_COLOR = "#1A5FB4"
_PIN = 24          # قطر پین نشانگر
_CHIP_W = 82       # عرض برچسب زیر پین
_M_CHIP_W = 46     # عرض برچسب «≈ فاصله» زیر نقطهٔ مچ‌بند

# تخمین فاصله از قدرت سیگنال — مدل تضعیف مسیر:
#     فاصله ≈ ۱۰ به‌توان ((A − RSSI) / ۱۰×n)
# A سیگنال مرجع روی ۱ متر و n ضریب محیط است. عدد فقط تخمین است؛ دیوار،
# بدن و شلوغی رادیویی آن را کم و زیاد می‌کند — برای تست میدانی برد.
_PATH_A = -82.0  # Calibrated: RSSI at 1 meter
_PATH_N = 2.5     # Indoor path loss exponent
_STALE_AGE = 30.0  # از این سن، دیدن کهنه است و نقطه کم‌رنگ می‌شود (TTL پل: ۶۰ ثانیه)


# اندازهٔ مبنای نقشه (دسکتاپ عادی) — پین‌ها و نقطه‌ها نسبت به آن بزرگ می‌شوند
_BASE_H = 520
_BASE_W = int(round(_BASE_H * _RATIO))


def _pin_scale(W) -> float:
    """ضریب اندازهٔ پین و نقطهٔ مچ‌بند نسبت به عرض نقشه (تمام‌صفحه بزرگ‌تر)."""
    try:
        return max(1.0, min(2.2, float(W) / _BASE_W))
    except (TypeError, ValueError, ZeroDivisionError):
        return 1.0


def _display_size(app, fullscreen=False):
    """اندازهٔ نمایش نقشه — دسکتاپ: از ارتفاع پنجره؛ موبایل: از عرض صفحه.

    حالت تمام‌صفحه: بیشترین اندازه‌ای که در صفحه جا می‌شود با نسبت تصویر ثابت.
    """
    if fullscreen and not is_phone(app):
        try:
            ph = int(getattr(app.page, "height", None) or 0)
            pw = int(getattr(app.page, "width", None) or 0)
        except Exception:
            ph = pw = 0
        h = max(430, ph - 90) if ph else 760
        w = h * _RATIO
        if pw and w > pw - 40:
            w = max(430 * _RATIO, pw - 40)
            h = w / _RATIO
        return int(round(w)), int(round(h))
    if is_phone(app):
        w = max(250, min(460, page_w(app) - 36))
        return int(round(w)), int(round(w / _RATIO))
    h = 520
    try:
        wh = int(getattr(app.page, "height", None) or 0)
        if wh >= 560:
            h = max(430, min(800, wh - 200))
    except Exception:
        pass
    return int(round(h * _RATIO)), h


def _label_chip(text, width, size=11, color=INK, font=None):
    return ft.Container(
        width=width,
        content=txt(text, size=size, font=font or FONT_MED, color=color,
                    text_align=ft.TextAlign.CENTER),
        bgcolor=WHITE, border_radius=7,
        border=ft.Border.all(1, BORDER),
        padding=ft.Padding.symmetric(horizontal=4, vertical=3),
    )


def _rssi_color(rssi):
    """رنگ نشانگر بر پایهٔ قدرت سیگنال — هم‌خوان با نماهای دیگر."""
    if rssi is None:
        return "#9AA0A6"
    return OK if rssi >= -75 else WARN


_LAST_ONLINE = {}  # gw -> آخرین وضعیت آنلاین دیده‌شده روی نقشه (برای لاگ تغییر)


def _log_online_change(item):
    """وقتی گیت‌وی تعریف‌شده آنلاین/آفلاین می‌شود، یک خط در لاگ برنامه."""
    gw = item.get("gw")
    if not gw or item.get("registered") is not True:
        return
    on = bool(item.get("online"))
    prev = _LAST_ONLINE.get(gw)
    _LAST_ONLINE[gw] = on
    if prev is not None and prev != on:
        try:
            applog.info("نقشه: گیت‌وی %s %s", gw,
                        "آنلاین شد — پین سبز" if on else "آفلاین شد — پین طوسی")
        except Exception:
            pass


def _gw_color(item):
    """رنگ پین و ردیف گیت‌وی: نشت گاز قرمز، کشف‌شده یا آفلاین طوسی، آنلاین سبز."""
    if item.get("gas_detected") is True:
        return _GAS_COLOR
    if item.get("registered") is False:
        return _DISCOVERED
    if item.get("kind") == "installed" and not item.get("online"):
        return _DISCOVERED
    return _COLOR.get(item.get("kind"), WARN)


def _approx_m(rssi):
    """فاصلهٔ تخمینی به متر از قدرت سیگنال — تقریبی، فقط برای تست برد."""
    try:
        r = float(rssi)
    except (TypeError, ValueError):
        return None
    return 10 ** ((_PATH_A - r) / (10 * _PATH_N))


def _m_text(rssi):
    m = _approx_m(rssi)
    if m is None:
        return "در دید"
    return f"≈ {fa_num(max(1, round(m)))} متر"


def _rel(seconds):
    if seconds is None:
        return "—"
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{fa_num(seconds)} ثانیه پیش"
    if seconds < 3600:
        return f"{fa_num(seconds // 60)} دقیقه پیش"
    return f"{fa_num(seconds // 3600)} ساعت پیش"


def _gw_name(gw, gw_rows=None):
    """نام خوانا برای شناسهٔ گیت‌وی — اول دفتر گیت‌وی‌های پل، بعد فهرست نقشه."""
    for g in (gw_rows or []):
        if g.get("gw") == gw:
            return g.get("label") or str(gw)
    for g in MAP_GATEWAYS:
        if g.get("gw") == gw:
            return g.get("label") or str(gw)
    return str(gw or "—")


def _short_label(item):
    """برچسب کوتاه زیر پین — بلندها با «…» کوتاه می‌شوند تا پین‌ها نپوشانند."""
    label = str(item.get("short") or item.get("label") or item.get("gw") or "—")
    return label if len(label) <= 16 else label[:15].rstrip() + "…"


def _pos(item, fullscreen=False):
    """موقعیت نسبی گیت‌وی در حالت نمایش فعلی — (x, y) یا None اگر چیده نشده.

    نقشهٔ کوچک از x/y، نقشهٔ تمام‌صفحه از fx/fy. اگر تمام‌صفحه هنوز چیده نشده،
    همان x/y نشان داده می‌شود؛ با چیدن در تمام‌صفحه فقط fx/fy عوض می‌شود.
    """
    if fullscreen and item.get("fx") is not None and item.get("fy") is not None:
        return float(item["fx"]), float(item["fy"])
    if item.get("x") is not None and item.get("y") is not None:
        return float(item["x"]), float(item["y"])
    return None


def _gw_marker(n, item, W, H, spot=None, fullscreen=False):
    """نشانگر شماره‌دار گیت‌وی — پین رنگی با برچسب زیر آن.

    موقعیت از x/y ردیف است؛ ردیف چیده‌نشده (x/y ندار) در نقطهٔ spot
    نمایش داده می‌شود — فقط در حالت چیدن.
    """
    pos = _pos(item, fullscreen)
    placed = pos is not None
    px, py = pos if placed else (spot or (0.5, 0.5))
    cx, cy = px * W, py * H
    s = _pin_scale(W)
    pin_px = int(round(_PIN * s))
    color = _gw_color(item)
    # گیت‌وی با سنسور گاز: پین مربعی گوشه‌گرد (گیت‌وی بدون گاز دایره است)
    has_gas = bool(item.get("has_gas"))
    # گیت‌وی با رله: حلقهٔ نارنجی ضخیم‌تر دور پین (می‌تواند همراه مربعی باشد)
    has_relay = bool(item.get("relay_enabled"))
    pin = ft.Container(
        width=pin_px, height=pin_px,
        border_radius=(4 if has_gas else pin_px // 2), bgcolor=color,
        border=(ft.Border.all(3, _RELAY_COLOR) if has_relay
                else ft.Border.all(2, WHITE)),
        shadow=ft.BoxShadow(blur_radius=5, color="#40000000"),
        alignment=ft.alignment.Alignment(0, 0),
        content=txt(fa_num(n), size=round(11 * min(s, 1.6), 1), font=FONT_B, color=WHITE),
    )
    # برچسب زیر پین — نام کوتاه + دما و رطوبت اگر سنسور DHT11 داشته باشد
    short = _short_label(item)
    temp = item.get("temperature")
    humidity = item.get("humidity")
    if temp is not None and humidity is not None:
        hum_txt = (fa_num(f"{float(humidity):.0f}") if float(humidity).is_integer()
                   else fa_num(f"{float(humidity):.1f}"))
        label_text = f"{short} — {fa_num(round(temp, 1))}℃ / {hum_txt}٪"
    else:
        label_text = short
    col = ft.Column(
        [pin, _label_chip(label_text, max(_CHIP_W, 120), size=9)],
        spacing=2, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )
    # پین دقیقاً روی نقطهٔ ذخیره‌شده می‌ماند؛ اگر برچسب لبهٔ نقشه باشد، کمی بیرون می‌زند
    left = cx - 120 / 2
    holder = ft.Container(content=col, left=left, top=cy - pin_px / 2)
    tip = str(item.get("label") or item.get("gw") or "گیت‌وی")
    if item.get("registered") is False:
        tip += " — کشف‌شده از شبکه، هنوز تعریف نشده"
    if not placed:
        tip += " — هنوز روی نقشه چیده نشده"
    if temp is not None and humidity is not None:
        tip += f"\nدما: {temp}℃ — رطوبت: {humidity}٪"
        raw_t, raw_h = item.get("temperature_raw"), item.get("humidity_raw")
        if raw_t is not None and raw_h is not None:
            tip += (f"\nخام: {raw_t}℃ / {raw_h}٪ — افست: "
                    f"{float(item.get('temp_offset') or 0.0):+.1f}℃ / "
                    f"{float(item.get('humidity_offset') or 0.0):+.1f}٪")
    if item.get("has_dht"):
        tip += " — سنسور دما و رطوبت فعال"
    holder.tooltip = tip
    return holder


def _entry_marker(W, H):
    """نشانگر ورودی کارخانه — کوچک و کم‌رنگ، فقط برای جهت‌یابی."""
    if MAP_ENTRANCE is None:
        return None
    cx, cy = MAP_ENTRANCE["x"] * W, MAP_ENTRANCE["y"] * H
    dot = ft.Container(
        width=9, height=9, border_radius=5, bgcolor=_ENTRY_COLOR,
        border=ft.Border.all(2, WHITE),
        shadow=ft.BoxShadow(blur_radius=4, color="#40000000"),
    )
    col = ft.Column(
        [dot, _label_chip(MAP_ENTRANCE["label"], 100, size=9.5,
                          color=TEXT_MUTED, font=FONT)],
        spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
    )
    left = min(max(cx - 50, 3), W - 103)
    return ft.Container(content=col, left=left, top=cy - 5)


def _band_names(doc):
    """نگاشت «مک ← نام کارکن» از فهرست کارکنان برای برچسب‌زدن مچ‌بندهای نقشه."""
    names = {}
    for emp in (doc or {}).get("employees") or []:
        mac = str(emp.get("mac") or "").strip().lower()
        name = str(emp.get("name") or "").strip()
        if mac and name:
            names[mac] = name
    return names


def _band_title(doc, mac, names=None):
    """نام کارکنِ صاحب مچ‌بند؛ اگر ثبت‌نشده باشد «مچ‌بند ثبت‌نشده»."""
    key = str(mac or "").strip().lower()
    table = names if names is not None else _band_names(doc)
    name = table.get(key)
    if name:
        return name
    return f"مچ‌بند ثبت‌نشده ({mac})" if mac else "مچ‌بند ثبت‌نشده"


def _worker_dots(W, H, doc=None, rows=None, fullscreen=False):
    """مچ‌بندهای در دید — زیر گیت‌وی جایگیری‌شده‌ای که دیده‌شان.

    به‌ازای هر مچ‌بند یک نقطه و برچسب «≈ فاصلهٔ تخمینی» می‌آید. فاصله از
    قدرت سیگنال حساب می‌شود و فقط برای تست میدانی برد است — نه موقعیت
    واقعی روی پلان. دیدن کهنه‌تر از _STALE_AGE کم‌رنگ نشان داده می‌شود.
    rows ردیف‌های دفتر گیت‌وی‌های پل است؛ نبودش یعنی همان MAP_GATEWAYS.
    """
    dots = []
    try:
        reg = rows if rows is not None else MAP_GATEWAYS
        pos = {g.get("gw"): g for g in reg
               if g.get("gw") and g.get("kind") == "installed"
               and _pos(g, fullscreen) is not None}
        if not pos:
            return dots
        d = doc if doc is not None else (live_status() or {})
        names = _band_names(d)
        for i, b in enumerate(d.get("bands") or []):
            g = pos.get(b.get("gw"))
            if not g:
                continue
            rssi = b.get("rssi")
            age = b.get("age_s")
            stale = age is not None and age > _STALE_AGE
            s = _pin_scale(W)
            dot_px = int(round(10 * s))
            gx, gy = _pos(g, fullscreen)
            cx = gx * W + (i % 4 - 1.5) * 18 * s
            cy = gy * H + _PIN * s / 2 + 46 * s + (i // 4) * 18 * s
            dot = ft.Container(
                width=dot_px, height=dot_px, border_radius=dot_px // 2,
                bgcolor="#9AA0A6" if stale else _rssi_color(rssi),
                border=ft.Border.all(2, WHITE),
                shadow=ft.BoxShadow(blur_radius=4, color="#40000000"),
            )
            chip = ft.Container(
                width=_M_CHIP_W,
                content=txt(_m_text(rssi), size=9, font=FONT_MED,
                            color=TEXT_MUTED if stale else INK,
                            text_align=ft.TextAlign.CENTER),
                bgcolor=WHITE, border_radius=7,
                border=ft.Border.all(1, BORDER),
                padding=ft.Padding.symmetric(horizontal=3, vertical=1),
            )
            col = ft.Column([dot, chip], spacing=2,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER)
            left = min(max(cx - _M_CHIP_W / 2, 2), W - _M_CHIP_W - 2)
            rssi_dbm = f"{fa_num(round(rssi))} dBm" if rssi is not None else "—"
            who = _band_title(d, b.get("mac"), names)
            dots.append(ft.Container(
                content=col, left=left, top=cy,
                tooltip=f"{who} — {g.get('label')} — "
                        f"آنتن {rssi_dbm} — {_rel(age)}",
            ))
    except Exception:
        return []
    return dots


def _gw_row(n, item):
    """ردیف فهرست گیت‌وی — هم‌شماره با نشانگر روی نقشه.

    ردیف دفتر پل: وضعیت زنده و چیده‌شدن روی نقشه.
    """
    kind = item.get("kind")
    registered = item.get("registered")
    color = _gw_color(item)
    if registered is False:
        sub = f"کشف‌شده از شبکه — {item.get('gw') or '—'} — هنوز تعریف نشده"
    elif kind == "installed":
        sub = f"نصب‌شده — {item.get('gw') or '—'}"
        if item.get("testing"):
            sub += " — در حال تست فاصله"
    if item.get("gw") and registered is not False:
        if item.get("online"):
            sub += " — آنلاین"
            if item.get("fw"):
                sub += f" — نسخهٔ {item['fw']}"
        elif item.get("live"):
            sub += " — آفلاین"
    # دما و رطوبت اگر سنسور DHT11 فعال باشد
    temp = item.get("temperature")
    humidity = item.get("humidity")
    if temp is not None and humidity is not None:
        sub += f" — {fa_num(round(temp, 1))}℃ / {fa_num(round(humidity))}٪"
    if registered is True and item.get("x") is None and item.get("y") is None:
        sub += " — روی نقشه چیده نشده"
    return ft.Row([
        ft.Container(
            width=22, height=22, border_radius=11, bgcolor=color,
            alignment=ft.alignment.Alignment(0, 0),
            content=txt(fa_num(n), size=11, font=FONT_B, color=WHITE),
        ),
        ft.Column([
            txt(item.get("label") or item.get("gw") or "گیت‌وی",
                size=13, font=FONT_MED, color=INK),
            txt(sub, size=11, font=FONT, color=TEXT_MUTED),
        ], spacing=1, expand=True),
    ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def _legend_card():
    def item(color, label, size=10, square=False, relay=False):
        return ft.Row([
            ft.Container(
                width=size, height=size,
                border_radius=3 if square else size // 2, bgcolor=color,
                border=(ft.Border.all(2.5, _RELAY_COLOR) if relay
                        else ft.Border.all(1.5, WHITE)),
                shadow=ft.BoxShadow(blur_radius=3, color="#33000000"),
            ),
            txt(label, size=12, font=FONT, color=TEXT_MAIN),
        ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)

    return card(ft.Column([
        txt("راهنمای نقشه", size=14, font=FONT_B, color=INK),
        item(OK, "گیت‌وی نصب‌شده — دادهٔ زنده"),
        item(OK, "گیت‌وی با سنسور گاز — پین مربعی", square=True),
        item(OK, "گیت‌وی با رلهٔ آژیر — حلقهٔ نارنجی", relay=True),
        item(OK, "گاز و رله — مربع با حلقهٔ نارنجی", square=True, relay=True),
        item(_DISCOVERED, "گیت‌وی کشف‌شده — هنوز تعریف نشده"),
        item(_BAND_COLOR, "مچ‌بند در دید — برچسب ≈ فاصلهٔ تخمینی"),
        item(_ENTRY_COLOR, "ورودی کارخانه"),
    ], spacing=8), pad=14)


def _device_row(dot_color, title, sub):
    """یک ردیف دستگاه — نقطهٔ وضعیت، عنوان و شرح."""
    return ft.Row([
        ft.Container(width=8, height=8, border_radius=4, bgcolor=dot_color),
        ft.Column([
            txt(title, size=12, font=FONT_MED, color=INK),
            txt(sub, size=10.5, font=FONT, color=TEXT_MUTED),
        ], spacing=1, expand=True),
    ], spacing=7, vertical_alignment=ft.CrossAxisAlignment.CENTER)


def _live_rows(d, watch, gw_rows=None):
    """ردیف‌های وضعیت زنده — گیت‌وی‌ها، مچ‌بندهای در دید و آمار تست فاصله."""
    rows = []
    d = d or {}
    if not d.get("ok"):
        rows.append(txt("پل زنده در دسترس نیست — فقط نقاط نقشه نمایش داده می‌شود.",
                        size=11, font=FONT, color=TEXT_MUTED))
        return rows
    # فقط گیت‌وی‌های تعریف‌شده در دفتر؛ گیت‌وی کشف‌شدهٔ بی‌تعریف (پیشنهادی) نمایش داده نمی‌شود
    known = {str(r.get("gw")) for r in (gw_rows or []) if r.get("registered") is not False}
    gws = [g for g in (d.get("gateways") or []) if str(g.get("gw")) in known]
    bands = d.get("bands") or []
    if not gws:
        rows.append(txt("هنوز گیت‌وی تعریف‌شده‌ای در پل نیست…", size=11, font=FONT,
                        color=TEXT_MUTED))
    for g in gws:
        on = bool(g.get("online"))
        gw_id = str(g.get("gw") or "—")
        sub = f"{gw_id} — {'آنلاین' if on else 'آفلاین'}"
        if g.get("fw"):
            sub += f" — نسخهٔ {g.get('fw')}"
        rows.append(_device_row(OK if on else "#9AA0A6",
                                _gw_name(gw_id, gw_rows), sub))
    if not bands:
        rows.append(txt("مچ‌بندی در دید نیست — از گیت‌وی دور شده یا مچ‌بند همراه نیست.",
                        size=11, font=FONT, color=TEXT_MUTED))
    names = _band_names(d)
    for b in bands:
        rssi = b.get("rssi")
        rssi_txt = f"{fa_num(round(rssi))}" if rssi is not None else "—"
        sub = (f"آنتن {rssi_txt} dBm — {_m_text(rssi)}"
               f" — {_rel(b.get('age_s'))}")
        rows.append(_device_row(_rssi_color(rssi),
                                _band_title(d, b.get("mac"), names), sub))
    if watch.get("weakest") is not None:
        mw = _approx_m(watch["weakest"])
        mw_txt = f"≈ {fa_num(max(1, round(mw)))} متر" if mw is not None else "—"
        stamp = (fa_clock(datetime.fromtimestamp(watch["weakest_at"]))
                 if watch.get("weakest_at") else "—")
        rows.append(txt(f"دورترین تخمین این نشست — ضعیف‌ترین "
                        f"{fa_num(round(watch['weakest']))} dBm — {mw_txt}"
                        f" — ساعت {stamp}", size=10.5, font=FONT,
                        color=TEXT_MUTED))
        rows.append(txt(f"{fa_num(watch.get('samples') or 0)} مشاهدهٔ مچ‌بند در این نشست",
                        size=10.5, font=FONT, color=TEXT_MUTED))
    rows.append(txt("فاصله تخمینی است — از قدرت سیگنال حساب می‌شود؛ دیوار و بدن "
                    "آن را کم و زیاد می‌کند.", size=10.5, font=FONT,
                    color=TEXT_MUTED))
    return rows


def _delta_xy(e):
    """جابه‌جایی کل ماوس/انگشت از شروع کشیدن — (dx, dy) پیکسلی؛ صفر اگر نبود.

    Flet مجموع جابه‌جایی از شروع کشیدن را می‌دهد (نه تفاوت با رویداد قبل).
    global_delta ترجیح دارد، چون local با حرکت خود پین عوض می‌شود.
    """
    d = getattr(e, "global_delta", None) or getattr(e, "local_delta", None)
    if d is None:
        return 0.0, 0.0
    try:
        return float(getattr(d, "x", 0.0) or 0.0), float(getattr(d, "y", 0.0) or 0.0)
    except Exception:
        return 0.0, 0.0


def _moved(x, y, W, H, dx, dy, margin=0.02):
    """موقعیت نسبی تازه پس از جابه‌جایی — با نگه‌داشتن در حاشیهٔ ۲٪."""
    nx = min(1 - margin, max(margin, x + dx / max(W, 1)))
    ny = min(1 - margin, max(margin, y + dy / max(H, 1)))
    return nx, ny


def map_view(app):
    """صفحهٔ «نقشهٔ کارخانه» — گیت‌وی‌ها و مچ‌بندهای زنده روی پلان واقعی.

    گیت‌وی‌ها از دفتر پل می‌آیند (بخش «گیت‌وی‌ها»)؛ دادهٔ نمایشی فقط در
    حالت صریح ROZTASH_DEMO_MODE نشان داده می‌شود. با دکمهٔ
    «چیدن روی نقشه»، پین‌ها با کشیدن جابه‌جا و موقعیت خودکار در دفتر پل
    ذخیره می‌شود (x/y نسبی ۰..۱).
    """
    state = app.state
    fullscreen = bool(state.get("map_fullscreen"))
    W, H = _display_size(app, fullscreen)
    gen = state.get("map_gen", 0) + 1
    state["map_gen"] = gen
    watch = state.setdefault("map_watch", {"weakest": None, "weakest_at": None,
                                           "samples": 0, "last_seen": None})
    edit = bool(state.get("map_edit"))
    if not edit and os.environ.get("ROSETASH_MAP_EDIT") == "1":
        # قلاب تست بصری — شروع در حالت چیدن (تور اسکرین‌شات)
        state["map_edit"] = True
        edit = True
    src = state.setdefault("map_src", {"rows": None})  # دفتر گیت‌وی‌های پل؛ None = پل نیست

    stack = ft.Stack(width=W, height=H)
    dragging = {"on": False, "x": 0.0, "y": 0.0}

    def _default_spot(n):
        """نقطهٔ پیش‌فرض پین چیده‌نشده — پله‌های کوچک تا روی هم نیفتند."""
        return (0.40 + ((n - 1) % 5) * 0.05, 0.48 + ((n - 1) // 5) * 0.07)

    # ── کشیدن پین در حالت چیدن — موقعیت نسبی، ذخیره در رهاکردن ──
    def _pan_start(item, n):
        def handler(e):
            sx, sy = _default_spot(n)
            cur = _pos(item, fullscreen)
            x0, y0 = cur if cur is not None else (sx, sy)
            dragging.update(on=True, x=x0, y=y0, x0=x0, y0=y0)
        return handler

    def _pan_update(holder):
        def handler(e):
            dx, dy = _delta_xy(e)  # جابه‌جایی کل از شروع کشیدن، نه از رویداد قبلی
            dragging["x"], dragging["y"] = _moved(dragging["x0"], dragging["y0"],
                                                  W, H, dx, dy)
            # همان جای نشانگر در _gw_marker: برچسب ۱۲۰ و پین وسط‌چین
            cx = dragging["x"] * W
            holder.left = cx - 120 / 2
            holder.top = dragging["y"] * H - int(round(_PIN * _pin_scale(W))) / 2
            try:
                holder.update()
            except Exception:
                pass
        return handler

    def _pan_end(item):
        def handler(e):
            dragging["on"] = False
            gw = item.get("gw")
            x, y = round(dragging["x"], 4), round(dragging["y"], 4)
            kx, ky = ("fx", "fy") if fullscreen else ("x", "y")
            ok, msg = save_gateway({"gw": gw, kx: x, ky: y})
            if ok:
                item[kx], item[ky] = x, y  # به‌روزرسانی خوش‌بینانهٔ ردیف محلی
                app.snack(f"موقعیت «{item.get('label') or gw}» ذخیره شد")
            else:
                app.snack(f"ذخیرهٔ موقعیت نشد — {msg}")
            _apply(live_status(force=True))
            try:
                app.page.update()
            except Exception:
                pass
        return handler

    def _wrap_drag(marker, item, n):
        """پین را در حالت چیدن قابل کشیدن می‌کند."""
        gd = ft.GestureDetector(content=marker.content, drag_interval=16)
        marker.content = gd
        gd.on_pan_start = _pan_start(item, n)
        gd.on_pan_update = _pan_update(marker)
        gd.on_pan_end = _pan_end(item)
        return marker

    def _draw_plan(doc=None):
        gw_rows = src["rows"]
        listing = (gw_rows if gw_rows else
                   [dict(g, registered=None, online=False) for g in MAP_GATEWAYS])
        editable = bool(edit and gw_rows)
        markers = []
        for i, item in enumerate(listing, start=1):
            placed = _pos(item, fullscreen) is not None
            if not placed and not editable:
                continue  # چیده‌نشده فقط در حالت چیدن دیده می‌شود
            _log_online_change(item)
            marker = _gw_marker(i, item, W, H, spot=_default_spot(i), fullscreen=fullscreen)
            if editable and item.get("gw"):
                marker = _wrap_drag(marker, item, i)
            markers.append(marker)
        if MAP_ENTRANCE is not None:
            markers.append(_entry_marker(W, H))
        if not edit:
            # در حالت چیدن فقط پین‌ها — نقطه‌های مچ‌بند شلوغی می‌کنند
            markers.extend(_worker_dots(W, H, doc=doc, rows=gw_rows or None,
                                        fullscreen=fullscreen))
        stack.controls = [
            ft.Image(src=MAP_IMAGE, width=W, height=H, fit=ft.BoxFit.FILL),
            *markers,
        ]

    live_col = ft.Column([], spacing=7)
    list_col = ft.Column([], spacing=10)

    def _gateway_rows():
        gw_rows = src["rows"]
        out = []
        if gw_rows is None:
            out.append(txt("پل در دسترس نیست — دادهٔ واقعی نقشه در دسترس نیست.",
                           size=11, font=FONT, color=TEXT_MUTED))
            listing = MAP_GATEWAYS
        elif not gw_rows:
            out.append(txt("هنوز گیت‌ویی تعریف نشده — از بخش «گیت‌وی‌ها» "
                           "یا «گیت‌وی جدید» شروع کن.",
                           size=11, font=FONT, color=TEXT_MUTED))
            listing = MAP_GATEWAYS
        else:
            listing = gw_rows
        out += [_gw_row(i, item) for i, item in enumerate(listing, start=1)]
        return out

    def _hint_text():
        if src["rows"] is None:
            return "برای تعریف و چیدمان، پل باید بالا باشد."
        if not src["rows"]:
            return "گیت‌وی تازه تعریف کن؛ بعد در حالت چیدن روی نقشه بگذارش."
        if edit:
            return "پین را بکش و رها کن — موقعیت خودکار ذخیره می‌شود."
        return "برای جابه‌جایی پین‌ها، «چیدن روی نقشه» را بزن."

    hint = txt(_hint_text(), size=11, font=FONT, color=TEXT_MUTED)

    def _apply(d):
        # آمار تست فاصله — ضعیف‌ترین سیگنال دیده‌شده در این نشست
        for b in (d or {}).get("bands") or []:
            rssi = b.get("rssi")
            if rssi is None:
                continue
            seen = b.get("seen_at")
            if seen and seen != watch.get("last_seen"):
                watch["last_seen"] = seen
                watch["samples"] = (watch.get("samples") or 0) + 1
                if watch["weakest"] is None or rssi < watch["weakest"]:
                    watch["weakest"] = rssi
                    watch["weakest_at"] = time.time()
        d = d or {}
        if d.get("ok") and d.get("map_gateways") is not None:
            src["rows"] = d.get("map_gateways") or []
        _draw_plan(d)
        live_col.controls = _live_rows(d, watch, src["rows"])
        list_col.controls = _gateway_rows()

    doc = live_status()
    _apply(doc)

    def _refresh_seconds() -> float:
        """فاصلهٔ نمایش به‌روزرسانی نقشه از تنظیمات (۱ تا ۳۰۰ ثانیه؛ پیش‌فرض ۲)."""
        try:
            value = (monitoring_settings() or {}).get("map_refresh_s")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = float(value)
                if 1 <= value <= 300:
                    return value
        except Exception:
            pass
        return 2.0

    async def _loop():
        next_due = 0.0
        while state.get("view") == "map" and state.get("map_gen") == gen:
            now = time.monotonic()
            # در حالت چیدن رفرش خودکار خاموش است تا زیر دست کاربر عوض نشود
            if not edit and not dragging["on"] and now >= next_due:
                try:
                    _apply(live_status())
                    app.page.update()
                except Exception:
                    return
                # فاصله هر بار از تنظیمات خوانده می‌شود تا تغییرش در صفحهٔ
                # تنظیمات بدون بستن نقشه اثر کند.
                next_due = now + _refresh_seconds()
            await asyncio.sleep(1)

    if hasattr(app.page, "run_task"):
        app.page.run_task(_loop)

    def _toggle_edit(e):
        state["map_edit"] = not bool(state.get("map_edit"))
        app.render()

    def _toggle_fullscreen(e):
        state["map_fullscreen"] = not bool(state.get("map_fullscreen"))
        app.render()

    # نقش کاربر
    my_role = app.state.get("role", "viewer")
    can_edit_map_role = can_edit_map(my_role)

    can_edit = bool(src["rows"]) and can_edit_map_role
    edit_btn = ft.Button(
        "پایان چیدن" if edit else "چیدن روی نقشه",
        icon=ft.Icons.DRAG_INDICATOR,
        disabled=not can_edit,
        tooltip=None if can_edit else ("فقط ادمین اصلی می‌تواند چیدن کند" if not can_edit_map_role else "از بخش «گیت‌وی‌ها» گیت‌وی تعریف کن"),
        style=ft.ButtonStyle(
            bgcolor=BRAND_RED if edit else INK, color=WHITE,
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
        ),
        on_click=_toggle_edit if can_edit else None,
    )
    full_btn = ft.Button(
        "بستن" if fullscreen else "تمام‌صفحه",
        icon=ft.Icons.FULLSCREEN,
        tooltip="نمایش نقشه در حالت تمام‌صفحه",
        style=ft.ButtonStyle(
            bgcolor=BRAND_RED if fullscreen else INK, color=WHITE,
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.Padding.symmetric(horizontal=10, vertical=6),
        ),
        on_click=_toggle_fullscreen,
    )

    def _new_gateway(e):
        open_gateway_form(app, on_saved=lambda: app.render())

    def _open_gateways(e):
        app.go("gateways")

    plan_card = card(stack, pad=10)

    panel_controls = [
        # کارت تست زنده اول — هنگام راه‌رفتن بدون اسکرول دیده شود
        card(ft.Column([
            txt("وضعیت زنده و تست فاصله", size=14, font=FONT_B, color=INK),
            live_col,
        ], spacing=7), pad=14),
        card(ft.Column([
            ft.Row([
                txt("گیت‌وی‌ها و چیدمان", size=14, font=FONT_B, color=INK),
                full_btn,
                edit_btn,
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=True, spacing=8,
               run_spacing=6),
            hint,
            list_col,
            ft.Row([
                ft.TextButton("گیت‌وی جدید", icon=ft.Icons.ADD_LOCATION_ALT,
                              on_click=_new_gateway),
                ft.TextButton("بخش گیت‌وی‌ها", icon=ft.Icons.ROUTER,
                              on_click=_open_gateways),
            ], spacing=2),
        ], spacing=8), pad=14),
        _legend_card(),
    ]

    header = section_header(
        "نقشهٔ کارخانه",
        "پلان کارخانه رزتاش — گیت‌وی‌ها از دفتر پل می‌آیند و مچ‌بندهای در دید "
        "هر ۲ ثانیه زیر گیت‌وی مربوطه نقطه می‌گیرند؛ با «چیدن روی نقشه» "
        "پین‌ها را جابه‌جا کن.",
    )

    if is_phone(app):
        # موبایل: نقشهٔ تمام‌عرض بالا، کارت‌ها زیر آن — یک ستون اسکرول‌دار
        return ft.Column([
            header,
            ft.Container(content=plan_card, alignment=ft.alignment.Alignment(0, 0)),
            *panel_controls,
        ], spacing=14, expand=True, scroll=ft.ScrollMode.AUTO)

    panel = ft.Column(panel_controls, width=296, spacing=12,
                      scroll=ft.ScrollMode.AUTO)
    if fullscreen:
        # حالت تمام‌صفحه: همان استک با اندازهٔ W×H تمام‌صفحه؛ پین‌ها با همان
        # مختصات نسبی جاگذاری شده‌اند، پس روی تصویر درست می‌نشینند
        return ft.Column([
            ft.Row([
                ft.Container(expand=True),
                full_btn,
            ], vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Container(
                content=stack,
                alignment=ft.alignment.Alignment(0, 0),
                expand=True,
            ),
        ], spacing=0, expand=True)
    return ft.Column([
        header,
        ft.Row([
            ft.Container(content=plan_card, expand=True,
                         alignment=ft.alignment.Alignment(0, 0)),
            panel,
        ], spacing=14, expand=True, vertical_alignment=ft.CrossAxisAlignment.START),
    ], spacing=14, expand=True)
