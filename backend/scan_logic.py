"""منطق لحظه‌ای جدول اسکن: کدام گیت‌وی کدام مچ‌بند را می‌پاید، کار کدام گیت‌وی معلق است،
و بعد از اندازه‌گیری دستی از کجا ادامه می‌دهد.

فقط محاسبه است؛ هیچ داده‌ای نمی‌خواند و چیزی نمی‌نویسد. ورودی‌ها را bridge از
پایگاه داده و حافظهٔ پل می‌دهد. قواعد از کد فرم‌ور و پل گرفته شده‌اند:
  - مالکیت دستبند: backend/band_lease.py (TTL، هیسترزیس، نگه‌داشت زمانی)
  - دید تازه: فرم‌ور اگر ۶۰ ثانیه آگهی ندیده باشد، measure_unavailable ثبت می‌کند
  - دستی: فقط گیت‌وی مقصد، اسکن زمان‌بندی‌شدهٔ خودش را معلق می‌کند؛ دستبندی که
    در حال اسکن بود، با rewindCurrent اول صف می‌ماند و از همان نقطه ادامه می‌یابد.
"""
from __future__ import annotations

FRESH_S = 60          # فرم‌ور: hasFreshSighting
HANDOVER_TTL_S = 30   # band_lease.TTL_S: مالک بعد از این مدت نبودن رها می‌شود

STAGE_LABEL = {
    "scanning": "در حال اسکن (زمان‌بندی)",
    "manual": "دستی — در حال اندازه‌گیری",
    "resume_first": "اول صف بعد از دستی",
    "paused": "معلق تا پایان دستی",
    "queued": "در صف",
    "elsewhere": "الان روی گیت‌وی دیگری",
}


def _name(names: dict, mac: str) -> str:
    return names.get(mac) or "بدون کارکن"


def scan_logic(now: float, *, gateways: list, planned: dict, owners: dict, scans: dict,
               seen: dict, pauses: dict, manuals: list, names: dict) -> dict:
    fresh: dict[str, list] = {}
    for mac, rows in seen.items():
        keep = [r for r in rows if now - r["seen_at"] <= FRESH_S]
        if keep:
            fresh[mac] = sorted(keep, key=lambda r: -(r["rssi"] or -999))
    manual_by_gw: dict[str, list] = {}
    for m in manuals:
        manual_by_gw.setdefault(m["gateway"], []).append(m)
    planned_macs = {mac for macs in planned.values() for mac in macs}
    all_manual = {m["mac"] for m in manuals}
    scheduled_on = {mac: s["gw"] for mac, s in scans.items()}

    gw_rows = []
    for g in gateways:
        gw = g["gw"]
        online = bool(g.get("online"))
        mans = manual_by_gw.get(gw, []) if online else []
        pause = pauses.get(gw) if online else None
        paused = pause is not None
        pause_mac = pause.get("mac") if pause else None
        manual_macs = {m["mac"] for m in mans}
        queue = []
        for idx, mac in enumerate(planned.get(gw, []), start=1):
            seen_here = any(r["gw"] == gw for r in fresh.get(mac, []))
            seen_gws = [r["gw"] for r in fresh.get(mac, [])]
            owner = owners.get(mac) or {}
            if mac in manual_macs:
                stage = "manual"
                detail = "اندازه‌گیری دستی روی این گیت‌وی در جریان است"
            elif scheduled_on.get(mac) == gw:
                stage = "scanning"
                detail = "این دستبند الان اسکن می‌شود"
            elif scheduled_on.get(mac):
                stage = "elsewhere"
                detail = f"الان روی {scheduled_on[mac]} اسکن می‌شود؛ این گیت‌وی نوبتش را رد می‌کند"
            elif paused and pause_mac == mac:
                stage = "resume_first"
                detail = "نوبت دستی روی همین دستبند قطع شد؛ اول صف ادامه می‌دهد"
            elif paused:
                stage = "paused"
                detail = "اسکن زمان‌بندی تا پایان دستی متوقف است"
            else:
                stage = "queued"
                detail = f"نوبت {idx}"
            if stage in ("queued", "resume_first", "paused") and not seen_here:
                if owner.get("gw") == gw:
                    left = max(0, round(float(owner.get("seen", now)) + HANDOVER_TTL_S - now))
                    detail += (f"؛ در دید این گیت‌وی نیست (مالک فعلی). "
                               f"اگر {left} ثانیهٔ دیگر دیده نشود، مالکیت واگذار می‌شود")
                else:
                    detail += "؛ در دید این گیت‌وی نیست و فرم‌ور هنگام نوبت «بدون دید تازه» ثبت می‌کند"
            queue.append({"mac": mac, "name": _name(names, mac), "stage": stage,
                          "stage_label": STAGE_LABEL[stage], "detail": detail,
                          "seen_here": seen_here, "seen_by": seen_gws})
        if paused and pause_mac:
            resume = (f"بعد از پایان دستی از همین دستبند ادامه می‌دهد: "
                      f"{_name(names, pause_mac)}")
        elif paused:
            resume = "بعد از پایان دستی از همان نقطهٔ پنجره ادامه می‌دهد"
        else:
            resume = None
        gw_rows.append({
            "gw": gw, "label": g.get("label") or gw, "online": online,
            "paused": paused, "pause_mac": pause_mac,
            "pause_name": _name(names, pause_mac) if pause_mac else None,
            "pause_since": pause.get("ts") if pause else None,
            "resume_text": resume,
            "manual": [{"mac": m["mac"], "name": _name(names, m["mac"]),
                        "status": m["status"], "requested_at": m["requested_at"]} for m in mans],
            "scanning": [{"mac": mac, "name": _name(names, mac), "since": s["since"]}
                         for mac, s in scans.items()
                         if s["gw"] == gw and mac not in all_manual],
            "queue": queue,
        })

    bands = []
    for mac in sorted(set(owners) | planned_macs | set(scans) | all_manual | set(fresh)):
        owner = owners.get(mac)
        owner_gw = owner["gw"] if owner else None
        seen_gws = [r["gw"] for r in fresh.get(mac, [])]
        handover = None
        if owner_gw and owner_gw not in seen_gws:
            handover = max(0, round(float(owner.get("seen", now)) + HANDOVER_TTL_S - now))
        strongest = seen_gws[0] if seen_gws else None
        in_plan = mac in planned_macs
        bands.append({
            "mac": mac, "name": _name(names, mac),
            "owner_gw": owner_gw, "owner_since": owner.get("since") if owner else None,
            "planned_gw": next((gw for gw, macs in planned.items() if mac in macs), None),
            "seen_by": seen_gws, "handover_in_s": handover,
            "manual_gw": strongest,
            # اگر دستی زده شود، گیت‌وی قوی‌تر ممکن است با مالک زمان‌بندی‌شده فرق داشته باشد
            "double_risk": bool(in_plan and owner_gw and strongest and strongest != owner_gw),
        })
    return {"gateways": gw_rows, "bands": bands}

