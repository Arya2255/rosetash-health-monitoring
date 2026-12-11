# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۱۹: آستانه‌های ذخیره‌شدنی، نگه‌داشتن آخرین ضربان/باتری موفق، و عکس کارت داشبورد.

    python3 tests/test_thresholds_vitals_photo_0819.py
"""
import os
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0819-")
import bridge  # noqa: E402

OWNER = "owner@example.test"
VIEWER = "viewer@example.test"
MAC = "aa:bb:cc:dd:ee:19"


def _fresh_db():
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="thr-test-"), "live.db")
    bridge._db = None
    bridge.get_role = lambda email: "owner" if email == OWNER else ""
    return bridge.db()


def _defaults():
    return dict(bridge.THRESHOLD_DEFAULTS)


def test_defaults_are_valid():
    ok, err, values = bridge._check_thresholds(_defaults())
    assert ok and err == "" and values == _defaults(), err


def test_out_of_range_and_bad_order_are_rejected():
    doc = _defaults(); doc["spo2_warn"] = 101
    assert bridge._check_thresholds(doc)[1] == "threshold out of range"
    doc = _defaults(); doc["hr_danger_low"] = 60  # بالاتر از حد هشدار پایین
    assert bridge._check_thresholds(doc)[1] == "threshold order invalid"
    doc = _defaults(); doc["battery_warn"] = True
    assert bridge._check_thresholds(doc)[1] == "invalid thresholds"
    assert bridge._check_thresholds("x")[1] == "invalid thresholds"


def test_saved_thresholds_are_used_and_permission_enforced():
    c = _fresh_db()
    doc = _defaults(); doc["spo2_warn"] = 90; doc["spo2_danger"] = 85
    ok, err = bridge.set_monitoring_settings({"actor": OWNER, "thresholds": doc})
    assert ok and err == "", err
    assert bridge._thresholds(c)["spo2_warn"] == 90.0
    assert bridge.monitoring_settings()["thresholds"]["spo2_danger"] == 85.0
    ok, err = bridge.set_monitoring_settings({"actor": VIEWER, "thresholds": doc})
    assert (ok, err) == (False, "forbidden"), (ok, err)


def test_status_uses_saved_thresholds():
    health = {"state": "done", "n": 5, "avg": 80.0, "wearing": True, "fail": "none"}
    # اکسیژن ۹۳ با حد پیش‌فرض ۹۴ هشدار است
    # نسخهٔ ۰.۸.۳۸: خوانش اول «تأیید نشده» است؛ با خوانش قبلی همان شرط «تأیید شده» می‌شود
    _, issues = bridge._employee_status(True, health, {"spo2": 93, "battery": 80})
    assert "spo2_low_unconfirmed" in issues, issues
    _, issues = bridge._employee_status(True, health, {"spo2": 93, "battery": 80},
                                        prior={"spo2": 92})
    assert "spo2_low" in issues, issues
    # با حد ۹۰ دیگر هشدار نیست
    _, issues = bridge._employee_status(True, health, {"spo2": 93, "battery": 80},
                                        {**_defaults(), "spo2_warn": 90.0})
    assert "spo2_low" not in issues, issues


def test_failed_measurement_keeps_last_good_heart_rate_and_battery():
    c = _fresh_db()
    now = time.time()
    ok, _ = bridge.upsert_employee({"mac": MAC, "name": "علی", "staff_group": "employee"})
    assert ok
    c.execute("INSERT INTO health(ts,gw,mac,state,fail,wearing,ended,bpm,n,avg,payload) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (now - 300, "gw-1", MAC, "done", "none", 1, 1, "[80]", 5, 82.0, "{}"))
    c.execute("INSERT INTO health(ts,gw,mac,state,fail,wearing,ended,bpm,n,avg,payload) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (now - 10, "gw-1", MAC, "failed", "no_signal", 0, 1, "[]", 0, None, "{}"))
    c.execute("INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,spo2_ack,hrv_ack,"
              "steps,spo2_raw,hrv_raw,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (now - 200, "gw-1", MAC, 64, None, None, None, 0, 0, None, "[]", "[]", "{}"))
    c.execute("INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,spo2_ack,hrv_ack,"
              "steps,spo2_raw,hrv_raw,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (now - 5, "gw-1", MAC, None, None, None, None, 0, 0, None, "[]", "[]", "{}"))
    c.commit()
    old_mon = bridge._monitoring_state_for_mac
    old_vis = bridge._mac_data_visible
    try:
        bridge._monitoring_state_for_mac = lambda c, mac, now: {
            "scan_allowed": True, "scheduled_now": True, "monitoring_reason": "",
            "weekly_schedule": {}}
        bridge._mac_data_visible = lambda c, mac, ts, now: True
        rows = bridge._employees_view(c, now)
    finally:
        bridge._monitoring_state_for_mac = old_mon
        bridge._mac_data_visible = old_vis
    row = next(r for r in rows if r["mac"] == MAC)
    assert row["health"]["state"] == "failed", row["health"]
    assert row["last_ok_health"] and row["last_ok_health"]["avg"] == 82.0, row["last_ok_health"]
    assert row["vitals"]["battery"] == 64, row["vitals"]


def test_dashboard_card_shows_photo_and_last_good_heart_rate():
    import flet as ft
    from components.employee_card import employee_card

    def texts(ctrl, out):
        if isinstance(ctrl, ft.Text):
            out.append(str(ctrl.value))
        for attr in ("content", "controls"):
            child = getattr(ctrl, attr, None)
            for item in (child if isinstance(child, list) else [child] if child else []):
                texts(item, out)
        return out

    emp = {"mac": MAC, "name": "علی", "status": "warn", "health": {"state": "failed"},
           "last_ok_health": {"avg": 82.0, "n": 5, "age_s": 300},
           "vitals": {"battery": 64, "spo2": None}, "photo": None}
    card = employee_card(emp, lambda mac: None)
    assert "۸۲" in texts(card, []), texts(card, [])
    src = open(os.path.join(_HERE, "..", "src", "components", "employee_card.py"),
               encoding="utf-8").read()
    assert "person_avatar(emp" in src and "avatar_circle(name, r=19" not in src


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
