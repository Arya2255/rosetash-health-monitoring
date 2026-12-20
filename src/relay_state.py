# -*- coding: utf-8 -*-
"""ساخت وضعیت ارسالی به رلهٔ ابری از دادهٔ پل زنده.

این ماژول فقط دادهٔ «خلاصه» بیرون می‌دهد: وضعیت هر کارکن (حیاتی‌های همان
لحظه) و وضعیت گیت‌وی‌ها. تاریخ کامل نمونه‌ها، عکس‌ها و لاگ هرگز به رله
نمی‌رود؛ آن‌ها در `live.db` روی همان رایانه می‌مانند.

خطاها بیرون نمی‌روند: اگر پل در دسترس نباشد، وضعیت «بدون داده» برمی‌گردد.
"""

from __future__ import annotations

import time

MAX_EMPLOYEES = 120


def admin_users() -> list[dict]:
    """فهرست ادمین‌های مجاز برای ورود اپ موبایل (ایمیل + نقش)."""
    try:
        from admin_roles import list_admins
        rows = list_admins() or []
    except Exception:  # noqa: BLE001
        return []
    users = []
    for row in rows:
        email = str(row.get("email") or "").strip().lower()
        if not email:
            continue
        users.append({
            "email": email,
            "role": str(row.get("role") or "viewer"),
            "name": str(row.get("label") or row.get("name") or ""),
        })
    return users


def _vital(employee: dict, key: str):
    """حیاتی را از هر جایی که در داده باشد پیدا می‌کند (شکل داده ممکن است فرق کند)."""
    for holder in ("vitals", "health", "latest"):
        sub = employee.get(holder)
        if isinstance(sub, dict) and sub.get(key) is not None:
            return sub.get(key)
    return employee.get(key)


def build_snapshot(max_employees: int = MAX_EMPLOYEES) -> dict:
    """وضعیت جاری کارکنان و گیت‌وی‌ها — برای رلهٔ ابری."""
    now = int(time.time())
    try:
        from live import live_status
        doc = live_status()
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "generated_at": now, "employees": [], "error": str(exc)[:160]}

    if not isinstance(doc, dict) or not doc.get("ok"):
        return {"available": False, "generated_at": now, "employees": []}

    rows = []
    for employee in (doc.get("employees") or [])[:max_employees]:
        if not isinstance(employee, dict):
            continue
        rows.append({
            "mac": employee.get("mac") or "",
            "name": employee.get("name") or "",
            "status": employee.get("status") or "",
            "hr": _vital(employee, "hr"),
            "spo2": _vital(employee, "spo2"),
            "battery": _vital(employee, "battery"),
            "temp": _vital(employee, "temp") or _vital(employee, "temperature"),
            "last_seen": employee.get("last_seen") or employee.get("seen_at"),
        })

    gateways = doc.get("gateways") or []
    return {
        "available": True,
        "generated_at": now,
        "employees": rows,
        "employees_count": len(rows),
        "gateways_count": len(gateways),
        "gateways_online": sum(1 for g in gateways if isinstance(g, dict) and g.get("online")),
        "bands_count": len(doc.get("bands") or []),
    }
