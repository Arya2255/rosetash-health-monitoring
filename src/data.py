# -*- coding: utf-8 -*-
"""لایهٔ داده — تنها نقطهٔ اتصال رابط کاربری به منبع داده.

رابط کاربری (views و components) هرگز مستقیم با سخت‌افزار یا بک‌اند حرف نمی‌زند؛
همهٔ داده از این ماژول می‌آید.

دادهٔ نمایشی فقط با ROZTASH_DEMO_MODE=1 فعال می‌شود؛ در اجرای عادی، نبود پل
یعنی فهرست خالی/بدون داده، نه کارکن یا تجهیز ساختگی.

بخش «کارکنان» از فاز ۲ واقعی شده است: live_employees دفتر واقعی کارکنان را
از پل می‌آورد و save_employee/delete_employee ثبت و حذف می‌کنند؛ فهرست
دادهٔ نمایشی فقط با ROZTASH_DEMO_MODE=1 جایگزین می‌شود. بخش «مچ‌بندها»
(live_bands/save_band/delete_band)، «تعاریف پایه» (live_catalogs/save_catalog/
delete_catalog)، دفتر گیت‌وی‌ها (live_gateways/save_gateway/delete_gateway)
و عکس پرسنلی (photo_src) هم از همین لایه می‌آیند.
"""

import os

DEMO_MODE = os.environ.get("ROZTASH_DEMO_MODE") == "1"

if DEMO_MODE:
    from mock_data import (  # noqa: F401
        ALERTS_ACTIVE,
        ALERTS_HISTORY,
        EMPLOYEES,
        FACTORY_ZONES,
        INCIDENT_TIME,
        TRAFFIC_TODAY,
        WEEK_HOURS,
        ZONE_COLORS,
        ZONE_GW,
        ZONE_NAMES,
        attendance_summary,
        dept_summary,
        kpis,
        zone_usage,
    )
else:
    ALERTS_ACTIVE = []
    ALERTS_HISTORY = []
    EMPLOYEES = []
    FACTORY_ZONES = []
    INCIDENT_TIME = None
    TRAFFIC_TODAY = []
    WEEK_HOURS = []
    ZONE_COLORS = {}
    ZONE_GW = {}
    ZONE_NAMES = []

    def kpis():
        return {"present": 0, "total": 0, "warn": 0, "danger": 0, "off": 0, "avg_hr": 0}

    def dept_summary():
        return []

    def attendance_summary():
        return {"total": 0, "present": 0, "left": 0, "leave": 0,
                "absent": 0, "late": 0, "avg_min": 0}

    def zone_usage():
        return []

# ── فاز ۲: دادهٔ زندهٔ گیت‌وی از طریق پل محلی ──
# views هرگز مستقیم به live نباید وصل شوند؛ اگر به دادهٔ زندهٔ بیشتری
# نیاز باشد، تابع تازه‌ای همین‌جا ساخته می‌شود.
from live import (  # noqa: E402,F401
    acknowledge_alert,
    delete_band,
    delete_catalog,
    delete_employee,
    delete_gateway,
    discover_gateways,
    gateway_diagnostic,
    gateway_wifi_update,
    wifi_ap_password_status,
    save_wifi_ap_password,
    clear_wifi_ap_password,
    live_available,
    live_bands,
    live_catalogs,
    live_employees,
    live_gateways,
    live_scan_board,
    live_status,
    live_summary,
    netinfo,
    photo_src,
    save_band,
    scan_local_ble,
    save_catalog,
    save_employee,
    save_employee_monitoring,
    monitoring_settings,
    save_monitoring_settings,
    save_gateway,
    send_vibrate,
    send_measure,
    send_gateway_measure,
)

# ── دسترسی به اینترنت — نشان «زنده» نوار بالا از همین‌جا پر می‌شود ──
from netcheck import internet_available  # noqa: E402,F401

# ── نقشهٔ کارخانه — تصویر پایه و موقعیت نشانگرها ──
from map_data import (  # noqa: E402,F401
    MAP_ENTRANCE, MAP_GATEWAYS, MAP_IMAGE, MAP_IMAGE_H, MAP_IMAGE_W,
)

# ═══════════ دسترسی از اینترنت — تونل کلادفلر و قفل ورود ایمیلی داخل خود برنامه ═══════════
from remote import (  # noqa: E402,F401
    add_email as remote_add_email,
    allowed_emails as remote_emails,
    autostart as remote_autostart,
    public_url as remote_url,
    remove_email as remote_remove_email,
    set_autostart as remote_set_autostart,
    save_api_token as remote_save_token,
    setup as remote_setup,
    status as remote_status,
    token_saved as remote_token_saved,
    tunnel_down as remote_down,
    tunnel_up as remote_up,
)

# ═══════════ مدیریت نقش ادمین‌ها ═══════════
from admin_roles import (  # noqa: E402,F401
    can_delete_employees,
    can_backup,
    can_edit_map,
    can_manage_admins,
    can_manage_employee_scanning,
    can_manage_employee_schedules,
    can_manage_gateways,
    can_manage_remote,
    can_view_logs,
    can_view_settings,
    ensure_has_role,
    get_admin_name,
    get_role,
    list_admins,
    remove_admin,
    set_admin_name,
    set_role,
)

# ═══════════ دسترسی از اینترنت — صادرات اضافی ═══════════
from remote import set_allowed_emails  # noqa: E402,F401

from personnel import STAFF_GROUPS, SHIFTS, staff_group_label  # noqa: E402,F401
