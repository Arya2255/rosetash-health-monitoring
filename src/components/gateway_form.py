# -*- coding: utf-8 -*-
"""فرم تعریف و ویرایش گیت‌وی — دیالوگ مشترک بخش «گیت‌وی‌ها» و نقشه.

ثبت در دفتر پل انجام می‌شود (backend/bridge.py — /api/gateways) و رابط
کاربری فقط از لایهٔ data استفاده می‌کند.

  - شناسهٔ گیت‌وی همان است که در config.json برد می‌آید (نمونه: gw-test-1)؛
    پس از نصب برد با همان شناسه، دادهٔ زنده خودکار به همین ردیف می‌چسبد.
  - در ثبت تازه، شناسهٔ پیشنهادی خودکار (gw-۱، gw-۲…) پیش‌فرض می‌شود و
    قابل تغییر است؛ خالی گذاشتنش هم یعنی ساخت خودکار در سرور.
  - در ویرایش، شناسه قفل است تا با config.json برد یکی بماند — تغییر شناسهٔ
    نصب‌شده فقط با حذف و تعریف مجدد منطقی است.
  - موقعیت روی نقشه این‌جا فقط نمایش داده می‌شود؛ جابه‌جایی با «چیدن روی
    نقشه» در صفحهٔ نقشه انجام می‌شود. «برداشتن از نقشه» پین را برمی‌دارد.
"""

import flet as ft

from theme import (
    BORDER, DANGER, FONT, FONT_B, FONT_MED, INK, R_BTN, TEXT_MUTED, WHITE,
    fa_num, txt,
)
from data import delete_gateway, save_gateway
import applog

# گیت‌وی‌های «پیشنهادی» حذف شدند: هر گیت‌وی تعریف‌شده، نصب‌شده است.
KIND = "installed"


def _pop(app):
    try:
        app.page.pop_dialog()
    except Exception:
        pass


def _dialog(app, title, controls, error_txt, on_confirm,
            confirm_label="ثبت", confirm_color=INK):
    """بدنهٔ مشترک دیالوگ‌ها — ساخت AlertDialog و نمایش."""
    col = ft.Column([*controls, error_txt], spacing=10, tight=True)
    body = ft.Container(width=380, content=col)
    dlg = ft.AlertDialog(
        modal=True,
        title=txt(title, size=16, font=FONT_B, color=INK),
        content=body,
        actions=[
            ft.TextButton("انصراف", on_click=lambda e: _pop(app)),
            ft.Button(
                confirm_label,
                style=ft.ButtonStyle(bgcolor=confirm_color, color=WHITE,
                                     shape=ft.RoundedRectangleBorder(radius=R_BTN)),
                on_click=on_confirm,
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    app.page.show_dialog(dlg)
    return dlg


def suggest_gw_id(rows) -> str:
    """شناسهٔ پیشنهادی gw-۱، gw-۲… — کوچک‌ترین شمارهٔ بلااستفاده."""
    used = {str(r.get("gw") or "") for r in (rows or [])}
    n = 1
    while f"gw-{n}" in used:
        n += 1
    return f"gw-{n}"


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫،−", "0123456789.,-")


def _parse_offset(text, limit: float = 100.0) -> float | None:
    """افست وارد‌شده (با ارقام فارسی هم) ⇒ عدد در ±limit؛ خالی = ۰؛ نامعتبر = None."""
    raw = str(text or "").strip().translate(_DIGITS).replace(",", ".").replace(" ", "").replace("%", "").replace("٪", "")
    if raw in ("", "+"):
        return 0.0
    try:
        val = float(raw)
    except ValueError:
        return None
    if val != val or not (-limit <= val <= limit):
        return None
    return round(val, 1)


def open_gateway_form(app, gw: str = "", row: dict | None = None,
                      rows=None, on_saved=None):
    """دیالوگ تعریف/ویرایش گیت‌وی.

    row ردیف موجود برای ویرایش است (شناسه قفل است)؛ در ثبت تازه شناسهٔ
    خودکار از rows حساب می‌شود.
    """
    row = row or {}
    editing = bool(row.get("gw"))
    err = txt("", size=12, font=FONT, color=DANGER, visible=False)

    def _err(msg):
        err.value = msg
        err.visible = True
        try:
            app.page.update()
        except Exception:
            pass

    label_f = ft.TextField(label="نام نمایشی", value=row.get("label") or "",
                           text_size=13, autofocus=True,
                           hint_text="مثلاً سالن فیلتر ۲")
    zone_f = ft.TextField(label="منطقه / سالن", value=row.get("zone") or "",
                          text_size=13, hint_text="مثلاً سالن فیلتر")
    lock_id = editing
    if editing:
        gw_f = ft.TextField(label="شناسهٔ گیت‌وی", value=row.get("gw") or "",
                            text_size=13, read_only=lock_id,
                            hint_text=(None if lock_id else
                                       "خالی = بدون تغییر"))
    else:
        gw_f = ft.TextField(label="شناسهٔ گیت‌وی",
                            value=(gw or "").strip() or suggest_gw_id(rows),
                            text_size=13,
                            hint_text="خالی = خودکار؛ نمونه: gw-filter-2")
    note_f = ft.TextField(label="یادداشت", value=row.get("note") or "",
                          text_size=13, multiline=True, min_lines=1,
                          max_lines=2)

    # ── موقعیت روی نقشه — فقط نمایش + برداشتن ──
    clear_pos = {"on": False}
    placed = row.get("x") is not None and row.get("y") is not None

    def _pos_text():
        if clear_pos["on"]:
            return "از نقشه برداشته می‌شود (با ثبت)"
        if not placed:
            return "هنوز روی نقشه چیده نشده — در حالت «چیدن» جاگذاری کن"
        return (f"روی نقشه: افقی {fa_num(round(row['x'] * 100))}٪، "
                f"عمودی {fa_num(round(row['y'] * 100))}٪")

    pos_lbl = txt(_pos_text(), size=11, font=FONT, color=TEXT_MUTED)

    pos_btn = None
    if placed:
        def _clear(e):
            clear_pos["on"] = True
            pos_lbl.value = _pos_text()
            pos_btn.visible = False
            try:
                app.page.update()
            except Exception:
                pass
        pos_btn = ft.TextButton("برداشتن از نقشه", icon=ft.Icons.LOCATION_OFF,
                                on_click=_clear)

    # ── سنسور دما و رطوبت (DHT11) ──
    dht_cb = ft.Checkbox(
        label="دارد سنسور دما و رطوبت (DHT11)",
        value=bool(row.get("has_dht")),
        data="gateway:has-dht",
    )
    # ── سنسور گاز (ماژول MQ، خروجی DO روی GPIO 4): دارد؟ و فعال است؟ ──
    gas_cb = ft.Checkbox(
        label="دارد سنسور گاز (ماژول MQ روی GPIO 4)",
        value=bool(row.get("has_gas")),
        data="gateway:has-gas",
    )
    gas_on_cb = ft.Checkbox(
        label="سنسور گاز فعال باشد (خاموش = بدون هشدار گاز)",
        value=(bool(row.get("gas_enabled")) if "gas_enabled" in row else True),
        data="gateway:gas-enabled",
    )
    # ── رلهٔ آژیر: فقط روی یک گیت‌وی؛ انتخاب این گیت‌وی بقیه را خاموش می‌کند ──
    relay_cb = ft.Checkbox(
        label="این گیت‌وی رلهٔ آژیر دارد (فقط یکی از گیت‌وی‌ها)",
        value=bool(row.get("relay_enabled")),
        data="gateway:relay-enabled",
    )

    # ── افست کالیبراسیون: خوانش اصلاح‌شده = خام + افست (دما ±۷۰، رطوبت ±۱۰) ──
    def _offset_text(value) -> str:
        return str(round(float(value or 0.0), 1))

    temp_off_f = ft.TextField(
        label="افست دما (℃)", value=_offset_text(row.get("temp_offset")), width=150,
        text_size=13, keyboard_type=ft.KeyboardType.NUMBER,
        hint_text="بین ۷۰- و ۷۰+", data="gateway:temp-offset")
    hum_off_f = ft.TextField(
        label="افست رطوبت (٪)", value=_offset_text(row.get("humidity_offset")), width=150,
        text_size=13, keyboard_type=ft.KeyboardType.NUMBER,
        hint_text="بین ۱۰۰- و ۱۰۰+", data="gateway:humidity-offset")
    offset_row = ft.Row([temp_off_f, hum_off_f], spacing=10, wrap=True)

    controls = [label_f, gw_f, zone_f,
                ft.Divider(height=1, color=BORDER), note_f, dht_cb, offset_row,
                gas_cb, gas_on_cb, relay_cb, pos_lbl]
    if pos_btn is not None:
        controls.append(pos_btn)

    def _save(e):
        label = (label_f.value or "").strip()
        if not label:
            _err("نام نمایشی لازم است")
            return
        offsets = {}
        for key, field, limit in (("temp_offset", temp_off_f, 70.0),
                                  ("humidity_offset", hum_off_f, 100.0)):
            parsed = _parse_offset(field.value, limit)
            if parsed is None:
                _err(f"افست {'دما' if key == 'temp_offset' else 'رطوبت'} باید عددی بین -{limit:g} و +{limit:g} باشد")
                return
            offsets[key] = parsed

        old = (row.get("gw") or "") if editing else ""
        if editing and lock_id:
            gw_val = old
        else:
            gw_val = ((gw_f.value or "").strip().lower() or old)
        renaming = bool(editing and gw_val and gw_val != old)
        if renaming:
            clash = any((r.get("gw") or "") == gw_val for r in (rows or []))
            if clash:
                _err("این شناسه همین حالا در دفتر هست — شناسهٔ دیگری بردار")
                return
        payload = {
            "gw": gw_val,
            "label": label,
            "zone": (zone_f.value or "").strip(),
            "kind": KIND,
            "note": (note_f.value or "").strip(),
            "has_dht": bool(dht_cb.value),
            "has_gas": bool(gas_cb.value),
            "gas_enabled": bool(gas_on_cb.value),
            "relay_enabled": bool(relay_cb.value),
            **offsets,
        }
        if clear_pos["on"]:
            payload["x"], payload["y"] = "", ""
            payload["fx"], payload["fy"] = "", ""
        elif renaming and placed:
            # موقعیت فعلی (هر دو نقشه) همراه شناسهٔ تازه منتقل می‌شود
            payload["x"], payload["y"] = row["x"], row["y"]
            payload["fx"], payload["fy"] = row.get("fx"), row.get("fy")
        if renaming:
            ok, msg = delete_gateway(old)
            if not ok:
                _err(msg)
                return
        ok, msg = save_gateway(payload)
        applog.event("گیت‌وی", "ویرایش" if editing else "ثبت", ok=ok, gw=payload.get("gw", ""))
        if not ok:
            _err(msg)
            return
        _pop(app)
        app.snack("گیت‌وی به‌روز شد" if editing else "گیت‌وی ثبت شد")
        if on_saved:
            on_saved()

    return _dialog(app, "ویرایش گیت‌وی" if editing else "تعریف گیت‌وی",
                   controls, err, _save)


def open_gateway_delete(app, row: dict, on_done=None):
    """تأیید حذف گیت‌وی از دفتر — اگر دوباره دیده شود «تعریف‌نشده» می‌ماند."""
    row = row or {}
    name = (row.get("label") or row.get("gw") or "").strip()
    gid = row.get("gw") or ""
    err = txt("", size=12, font=FONT, color=DANGER, visible=False)

    def _del(e):
        ok, msg = delete_gateway(gid)
        applog.event("گیت‌وی", "حذف", ok=ok, gw=gid)
        if not ok:
            err.value = msg
            err.visible = True
            try:
                app.page.update()
            except Exception:
                pass
            return
        _pop(app)
        app.snack("گیت‌وی از دفتر حذف شد")
        if on_done:
            on_done()

    body = txt(f"«{name}» ({gid}) از دفتر گیت‌وی‌ها حذف شود؟ اگر بردش هنوز "
               "روشن و آنلاین باشد، دوباره به‌صورت «کشف‌شده — تعریف‌نشده» "
               "در فهرست می‌آید.", size=13, font=FONT, color=TEXT_MUTED)
    return _dialog(app, "حذف گیت‌وی", [body], err, _del,
                   confirm_label="حذف", confirm_color=DANGER)