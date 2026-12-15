# -*- coding: utf-8 -*-
"""منطق نمایش طرح چند گیت‌وی — بدون flet و بدون پل.

قرارداد پل: docs/multi-gateway-ui.md (GET /api/multi-gateway/settings).
تصمیم‌ها (کلمپ، میانهٔ RSSI، وزن، کیفیت موقعیت) از src/multi_gateway.py می‌آیند
و اینجا تکرار نمی‌شوند. این ماژول فقط:
  - ورودی فرم تنظیمات را پارس و محدود می‌کند،
  - پاسخ پل را به شکل امن درمی‌آورد،
  - نقشه، هشدار و نتیجهٔ دور را به فهرست متنی فارسی تبدیل می‌کند.
"""

from __future__ import annotations

from multi_gateway import (
    DEFAULT_MAX_CONN, DEFAULT_RSSI_PERIOD_S, HYSTERESIS_DB, MOVE_ALERT_COUNT,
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
    "connection_lost": "اتصال وسط کار قطع شد",
    "band_busy_scheduled": "در دور زمان‌بندی‌شده است",
    "not_seen": "دیده‌نشده",
    "no_free_gateway": "گیت‌وی آزاد نبود",
    "unknown": "نتیجه نرسید",
}

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _fa(value) -> str:
    return str(value).translate(_FA_DIGITS)


def sample_window_s(period_s: int) -> float:
    """پنجرهٔ نمونه‌ها دقیقاً مثل پل: حداقل ۳۰ ثانیه و سه برابر دورهٔ گزارش."""
    return max(30.0, 3.0 * float(period_s))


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


def settings_payload(values: dict, hysteresis_db: float) -> dict:
    """بدنهٔ POST: هر چهار کلیدی که پل می‌خواهد (آستانهٔ شباهت از وضعیت فعلی می‌آید)."""
    return {
        "rssi_period_s": int(values["rssi_period_s"]),
        "max_conn": int(values["max_conn"]),
        "move_alert_count": int(values["move_alert_count"]),
        "move_hysteresis_db": float(hysteresis_db),
    }


def _number(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def _samples(rows) -> list[dict]:
    out = []
    for item in rows if isinstance(rows, list) else []:
        try:
            rssi = _number(item["rssi"])
            t_s = _number(item["t_s"])
            if rssi is None or t_s is None:
                continue
            out.append({"gw": str(item["gw"]), "mac": str(item["mac"]).lower(),
                        "rssi": rssi, "t_s": t_s})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _last(doc) -> dict | None:
    """جمع‌بندی آخرین دور از پل؛ None یعنی هنوز دوری بسته نشده."""
    if not isinstance(doc, dict):
        return None
    assignment = {}
    for gw, macs in (doc.get("assignment") or {}).items():
        assignment[str(gw)] = [str(m).lower() for m in macs or []]
    return {
        "round": doc.get("round"),
        "bands": {str(k).lower(): str(v) for k, v in (doc.get("bands") or {}).items()},
        "unassigned": {str(k).lower(): str(v) for k, v in (doc.get("unassigned") or {}).items()},
        "assignment": assignment,
        "silent_gateways": [str(g) for g in doc.get("silent_gateways") or []],
        "missing_gateways": [str(g) for g in doc.get("missing_gateways") or []],
        "timed_out": bool(doc.get("timed_out")),
        "move_alerts": [str(m).lower() for m in doc.get("move_alerts") or []],
    }


def read_state(doc, gateways=None, alerts=None) -> dict | None:
    """پاسخ GET /api/multi-gateway/settings را امن می‌کند. None یعنی پل در دسترس نیست.

    gateways: فهرست گیت‌وی‌ها از پل (کلیدهای gw، label، x، y) برای جای نقطه‌ها.
    alerts: هشدارهای فعال پل (کلیدهای type، gw) برای هشدار گاز.
    """
    if not isinstance(doc, dict) or not doc.get("ok"):
        return None
    settings = doc.get("settings") or {}
    effective = doc.get("effective") or {}
    samples = _samples(doc.get("samples"))
    now_s = _number(doc.get("now_s"))
    if now_s is None:
        now_s = max((s["t_s"] for s in samples), default=0.0)

    coords = []
    for g in gateways or []:
        if not isinstance(g, dict):
            continue
        x, y = _number(g.get("x")), _number(g.get("y"))
        if x is None or y is None:
            continue
        coords.append({"gw": str(g.get("gw", "")), "label": str(g.get("label") or g.get("gw", "")),
                       "x": x, "y": y})

    gas = [str(a.get("gw") or "") for a in alerts or []
           if isinstance(a, dict) and a.get("type") == "gas_detected"]

    return {
        "settings": {
            "rssi_period_s": int(settings.get("rssi_period_s") or DEFAULT_RSSI_PERIOD_S),
            "max_conn": int(settings.get("max_conn") or DEFAULT_MAX_CONN),
            "move_alert_count": int(settings.get("move_alert_count") or MOVE_ALERT_COUNT),
            "move_hysteresis_db": float(settings.get("move_hysteresis_db")
                                        if settings.get("move_hysteresis_db") is not None
                                        else HYSTERESIS_DB),
        },
        "effective_max_conn": effective.get("max_conn"),
        "build_cap": int(effective.get("build_cap") or DEFAULT_MAX_CONN),
        "round_no": doc.get("round"),
        "round_open": bool(doc.get("open")),
        "round_deadline_s": doc.get("round_deadline_s"),
        "samples": samples,
        "now_s": now_s,
        "gateways": coords,
        "gas_gateways": gas,
        "last": _last(doc.get("last")),
    }


def _sighting_book(state: dict) -> SampleBook:
    book = SampleBook(window_s=sample_window_s(state["settings"]["rssi_period_s"]))
    for s in state["samples"]:
        book.add(s["gw"], s["mac"], s["rssi"], s["t_s"])
    return book


def _macs(state: dict) -> list[str]:
    """مچ‌بندهایی که در نقشه یا دور دیده شده‌اند."""
    macs = {s["mac"] for s in state["samples"]}
    last = state["last"]
    if last:
        macs |= set(last["bands"]) | set(last["unassigned"])
        for gw_macs in last["assignment"].values():
            macs |= set(gw_macs)
    return sorted(macs)


def _assigned_gateway(state: dict, mac: str) -> str | None:
    last = state["last"]
    if not last:
        return None
    for gw, macs in last["assignment"].items():
        if mac in macs:
            return gw
    return None


def map_points(state: dict) -> list[dict]:
    """موقعیت هر مچ‌بند از میانگین وزنی همان توابع multi_gateway.

    status: assigned (به گیت‌وی داده شده) یا unassigned (در دور تخصیص‌نشده).
    """
    now = state["now_s"]
    coords = {g["gw"]: (g["x"], g["y"]) for g in state["gateways"]}
    book = _sighting_book(state)
    last = state["last"]
    points = []
    for mac in _macs(state):
        seen = book.gateways_seeing(mac, now)
        sightings = {gw: (rssi, coords[gw]) for gw, rssi in seen.items() if gw in coords}
        est = position_estimate(sightings)
        unassigned = bool(last and mac in last["unassigned"])
        points.append({
            "mac": mac,
            "pos": est["pos"],
            "quality": est["quality"],
            "label": QUALITY_LABELS.get(est["quality"], est["quality"]),
            "status": "unassigned" if unassigned else "assigned",
            "gw": _assigned_gateway(state, mac),
        })
    return points


def build_alerts(state: dict) -> list[dict]:
    """هشدارهای جدا از لاگ؛ گاز اول می‌آید چون فوری است."""
    alerts: list[dict] = []
    for gw in sorted(set(state["gas_gateways"])):
        alerts.append({"kind": "gas", "mac": "", "text": f"نشت گاز در گیت‌وی {gw}"})
    last = state["last"]
    if last is None:
        return alerts
    for mac, reason in sorted(last["unassigned"].items()):
        if reason == "not_seen":
            alerts.append({"kind": "not_seen", "mac": mac, "text": f"{mac}: دیده‌نشده"})
    for mac, reason in sorted(last["bands"].items()):
        if mac in last["unassigned"]:
            continue
        if reason == "not_worn":
            alerts.append({"kind": "not_worn", "mac": mac, "text": f"{mac}: روی دست نیست"})
        elif reason == "connect_failed":
            alerts.append({"kind": "connect_failed", "mac": mac, "text": f"{mac}: اتصال ناموفق"})
    for mac in last["move_alerts"]:
        alerts.append({"kind": "moved", "mac": mac,
                       "text": f"{mac}: بیش از {_fa(state['settings']['move_alert_count'])} بار جابه‌جا شد"})
    return alerts


def round_rows(state: dict) -> list[dict]:
    """نتیجهٔ هر مچ‌بند در آخرین دور؛ تخصیص‌نشده‌ها روشن علامت می‌خورند."""
    last = state["last"]
    if last is None:
        return []
    rows = []
    for mac in sorted(set(last["bands"]) | set(last["unassigned"])):
        if mac in last["unassigned"]:
            reason = last["unassigned"][mac]
            rows.append({"mac": mac, "status": "unassigned", "gw": None, "reason": reason,
                         "label": "تخصیص‌نشده: " + REASON_LABELS.get(reason, reason),
                         "ok": False})
            continue
        reason = last["bands"][mac]
        gw = _assigned_gateway(state, mac)
        rows.append({"mac": mac, "status": "assigned", "gw": gw, "reason": reason,
                     "label": REASON_LABELS.get(reason, reason), "ok": reason == "ok"})
    return rows


def round_header(state: dict) -> str:
    """یک خط خلاصه برای بالای جدول نتیجه."""
    last = state["last"]
    if last is None:
        if state["round_open"]:
            return f"دور {_fa(state['round_no'] or '؟')} در حال اجراست و هنوز جمع‌بندی نشده"
        return "هنوز دوری کامل نشده است"
    rows = round_rows(state)
    ok = sum(1 for r in rows if r["ok"])
    unassigned = sum(1 for r in rows if r["status"] == "unassigned")
    failed = len(rows) - ok - unassigned
    parts = [f"دور {_fa(last['round'] or '؟')}", f"{_fa(ok)} موفق",
             f"{_fa(failed)} ناموفق", f"{_fa(unassigned)} تخصیص‌نشده"]
    silent = last["silent_gateways"] or last["missing_gateways"]
    if silent:
        parts.append("بی‌پاسخ: " + "، ".join(silent))
    if last["timed_out"]:
        parts.append("مهلت تمام شد")
    return "؛ ".join(parts)
