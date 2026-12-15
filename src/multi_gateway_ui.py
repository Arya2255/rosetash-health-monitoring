# -*- coding: utf-8 -*-
"""منطق نمایش طرح چند گیت‌وی — بدون flet و بدون پل.

تصمیم‌ها (کلمپ، میانهٔ RSSI، وزن، کیفیت موقعیت، جمع‌بندی دور) از
src/multi_gateway.py می‌آیند و اینجا تکرار نمی‌شوند. این ماژول فقط:
  - ورودی فرم تنظیمات را پارس و محدود می‌کند،
  - دادهٔ پل را به ورودی همان توابع تبدیل می‌کند،
  - هشدار و نتیجهٔ دور را به فهرست متنی فارسی تبدیل می‌کند.
"""

from __future__ import annotations

from multi_gateway import (
    DEFAULT_MAX_CONN, DEFAULT_RSSI_PERIOD_S, MOVE_ALERT_COUNT,
    SampleBook, clamp_max_conn, clamp_rssi_period, position_estimate,
)

RSSI_PERIOD_MAX_S = 600
# سقف آستانهٔ جابه‌جایی در فرم (انتخاب این بخش؛ پیش‌فرض از multi_gateway است).
MOVE_ALERT_MAX = 20

QUALITY_LABELS = {
    "ok": "دقت خوب",
    "low": "دقت کم",
    "stale": "قدیمی",
    "none": "بدون موقعیت",
}

REASON_LABELS = {
    "ok": "موفق",
    "connect_failed": "اتصال ناموفق",
    "measure_timeout": "مهلت اندازه‌گیری تمام شد",
    "not_worn": "روی دست نیست",
    "policy_blocked": "مسدود شده توسط سیاست",
    "unknown": "نامشخص",
    "connection_lost": "اتصال وسط کار قطع شد",
    "band_busy_scheduled": "در دور زمان‌بندی‌شده است",
    "not_seen": "دیده‌نشده",
    "no_free_gateway": "گیت‌وی آزاد نبود",
}

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _fa(value) -> str:
    return str(value).translate(_FA_DIGITS)


def window_for_period(period_s: int) -> float:
    """پنجرهٔ نمونه‌ها: حداقل ۳۰ ثانیه و حداکثر دو دورهٔ گزارش (انتخاب این بخش)."""
    return max(30.0, 2.0 * float(period_s))


def parse_settings(period_text, max_conn_text, move_text,
                   build_cap: int = DEFAULT_MAX_CONN):
    """ورودی فرم را امن می‌کند. برمی‌گرداند (values, notes, error).

    اگر error خالی نباشد، چیزی ذخیره نمی‌شود. notes پیام‌های محدودشدن است
    (مثلاً بالاتر از ۶۰۰ ثانیه) که باید به کاربر گفته شود.
    """
    notes: list[str] = []
    try:
        period = int(str(period_text).strip())
    except ValueError:
        return None, notes, "دوره RSSI باید عدد صحیح باشد"
    if period < 1:
        return None, notes, "دوره RSSI کمتر از ۱ ثانیه قبول نیست"
    if period > RSSI_PERIOD_MAX_S:
        notes.append(f"دوره RSSI به {_fa(RSSI_PERIOD_MAX_S)} ثانیه محدود شد")
        period = RSSI_PERIOD_MAX_S
    period = clamp_rssi_period(period)

    try:
        requested_conn = int(str(max_conn_text).strip())
    except ValueError:
        return None, notes, "سقف اتصال هر گیت‌وی باید عدد صحیح باشد"
    max_conn = clamp_max_conn(requested_conn, build_cap)
    if max_conn != requested_conn:
        notes.append(f"سقف اتصال به {_fa(max_conn)} محدود شد (سقف این گیت‌وی)")

    try:
        move = int(str(move_text).strip())
    except ValueError:
        return None, notes, "آستانه جابه‌جایی باید عدد صحیح باشد"
    if move < 1:
        return None, notes, "آستانه جابه‌جایی باید حداقل ۱ باشد"
    if move > MOVE_ALERT_MAX:
        notes.append(f"آستانه جابه‌جایی به {_fa(MOVE_ALERT_MAX)} محدود شد")
        move = MOVE_ALERT_MAX

    values = {
        "rssi_period_s": period,
        "max_conn": max_conn,
        "move_alert_count": move,
    }
    return values, notes, None


def read_state(doc) -> dict | None:
    """دادهٔ پل را به شکل امن درمی‌آورد. None یعنی پل این بخش را ندارد.

    کلیدهای ناقص با مقدار پیش‌فرض پر می‌شوند؛ نمونهٔ خراب کنار گذاشته می‌شود.
    """
    if not isinstance(doc, dict) or not doc.get("ok"):
        return None
    settings = doc.get("settings") or {}
    samples = []
    for item in doc.get("samples") or []:
        try:
            samples.append({
                "gw": str(item["gw"]),
                "mac": str(item["mac"]).lower(),
                "rssi": float(item["rssi"]),
                "t_s": float(item["t_s"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    rnd = doc.get("round") if isinstance(doc.get("round"), dict) else None
    now_s = doc.get("now_s")
    if now_s is None:
        now_s = max((s["t_s"] for s in samples), default=0.0)
    return {
        "settings": {
            "rssi_period_s": int(settings.get("rssi_period_s") or DEFAULT_RSSI_PERIOD_S),
            "max_conn": int(settings.get("max_conn") or DEFAULT_MAX_CONN),
            "move_alert_count": int(settings.get("move_alert_count") or MOVE_ALERT_COUNT),
            "effective_max_conn": settings.get("effective_max_conn"),
        },
        "gateways": [g for g in (doc.get("gateways") or []) if isinstance(g, dict)],
        "bands": [str(m).lower() for m in (doc.get("bands") or [])],
        "samples": samples,
        "last_known": {str(k).lower(): v for k, v in (doc.get("last_known") or {}).items()
                       if isinstance(v, dict)},
        "round": rnd,
        "unassigned": {str(k).lower(): str(v) for k, v in (doc.get("unassigned") or {}).items()},
        "move_alerts": [str(m).lower() for m in (doc.get("move_alerts") or [])],
        "gas_detected": bool(doc.get("gas_detected")),
        "now_s": float(now_s),
    }


def map_points(state: dict) -> list[dict]:
    """موقعیت هر مچ‌بند از میانگین وزنی همان توابع multi_gateway."""
    period = state["settings"]["rssi_period_s"]
    now = state["now_s"]
    coords = {}
    for g in state["gateways"]:
        try:
            coords[str(g["gw"])] = (float(g["x"]), float(g["y"]))
        except (KeyError, TypeError, ValueError):
            continue
    book = SampleBook(window_s=window_for_period(period))
    for s in state["samples"]:
        book.add(s["gw"], s["mac"], s["rssi"], s["t_s"])

    points = []
    for mac in state["bands"]:
        seen = book.gateways_seeing(mac, now)
        sightings = {gw: (rssi, coords[gw]) for gw, rssi in seen.items() if gw in coords}
        last = state["last_known"].get(mac) or {}
        last_pos = None
        if "x" in last and "y" in last:
            last_pos = (float(last["x"]), float(last["y"]))
        est = position_estimate(sightings, last_pos, last.get("at_s"))
        points.append({
            "mac": mac,
            "pos": est["pos"],
            "quality": est["quality"],
            "label": QUALITY_LABELS.get(est["quality"], est["quality"]),
        })
    return points


def build_alerts(state: dict) -> list[dict]:
    """هشدارهای جدا از لاگ؛ گاز اول می‌آید چون فوری است."""
    alerts: list[dict] = []
    if state["gas_detected"]:
        alerts.append({"kind": "gas", "mac": "", "text": "نشت گاز شناسایی شد"})
    outcomes = (state["round"] or {}).get("bands") or {}
    for mac, reason in sorted(state["unassigned"].items()):
        if reason == "not_seen":
            alerts.append({"kind": "not_seen", "mac": mac, "text": f"{mac}: دیده‌نشده"})
    for mac, reason in sorted(outcomes.items()):
        if reason == "not_worn":
            alerts.append({"kind": "not_worn", "mac": mac, "text": f"{mac}: روی دست نیست"})
        elif reason == "connect_failed":
            alerts.append({"kind": "connect_failed", "mac": mac,
                           "text": f"{mac}: اتصال ناموفق"})
    for mac in state["move_alerts"]:
        alerts.append({"kind": "moved", "mac": mac,
                       "text": f"{mac}: بیش از {_fa(state['settings']['move_alert_count'])} بار جابه‌جا شد"})
    return alerts


def round_rows(state: dict) -> list[dict]:
    """نتیجهٔ هر مچ‌بند در آخرین دور، با دلیل شکست فارسی."""
    outcomes = (state["round"] or {}).get("bands") or {}
    unassigned = state["unassigned"]
    rows = []
    for mac in sorted(set(outcomes) | set(unassigned)):
        reason = outcomes.get(mac) or unassigned.get(mac) or "unknown"
        rows.append({
            "mac": mac,
            "reason": reason,
            "label": REASON_LABELS.get(reason, reason),
            "ok": reason == "ok",
        })
    return rows


def round_header(state: dict) -> str:
    """یک خط خلاصه برای بالای جدول نتیجه."""
    rnd = state["round"]
    if not rnd:
        return "هنوز دوری ثبت نشده است"
    bands = rnd.get("bands") or {}
    ok = sum(1 for v in bands.values() if v == "ok")
    failed = len(bands) - ok
    parts = [f"دور {_fa(rnd.get('round', '؟'))}", f"{_fa(ok)} موفق",
             f"{_fa(failed)} ناموفق"]
    missing = rnd.get("missing_gateways") or []
    if missing:
        parts.append("بی‌پاسخ: " + "، ".join(missing))
    if rnd.get("timed_out"):
        parts.append("مهلت تمام شد")
    return "؛ ".join(parts)
