# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۳۸: حد بی‌داده (۳۰ دقیقه)، تأیید/تأیید‌نشدهٔ هشدار، بی‌ارتباط، و رویداد measure_attempt.

    python3 tests/test_no_data_confirm_0838.py
"""
import json
import os
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0838-")
import bridge  # noqa: E402

OWNER = "owner@example.test"
MAC = "aa:bb:cc:dd:ee:38"
GW = "gw-38"


def _fresh_db():
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="nd-test-"), "live.db")
    bridge._db = None
    bridge.get_role = lambda email: "owner" if email == OWNER else ""
    return bridge.db()


def _health(c, ts, avg, state="done", n=5, mac=MAC):
    c.execute("INSERT INTO health(ts,gw,mac,state,fail,wearing,ended,bpm,n,avg,payload) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              (ts, GW, mac, state, "none", 1, 1, "[]", n, avg, "{}"))
    c.commit()


def _gateway(c, gw, last_seen):
    c.execute("INSERT INTO gateways(gw,last_seen) VALUES(?,?) "
              "ON CONFLICT(gw) DO UPDATE SET last_seen=excluded.last_seen", (gw, last_seen))
    c.commit()


def _healthy():
    return {"state": "done", "n": 5, "avg": 80.0, "wearing": True, "fail": "none"}


# ── حد بی‌داده ───────────────────────────────────────────────

def test_no_data_default_and_limits():
    assert bridge.THRESHOLD_DEFAULTS["no_data_minutes"] == 30.0
    assert bridge.THRESHOLD_LIMITS["no_data_minutes"] == (5.0, 240.0)
    ok, err, values = bridge._check_thresholds(dict(bridge.THRESHOLD_DEFAULTS))
    assert ok and err == "" and values["no_data_minutes"] == 30.0, err
    doc = dict(bridge.THRESHOLD_DEFAULTS); doc["no_data_minutes"] = 4
    assert bridge._check_thresholds(doc)[1] == "threshold out of range"
    doc["no_data_minutes"] = 241
    assert bridge._check_thresholds(doc)[1] == "threshold out of range"


def test_no_data_boundary_is_exactly_thirty_minutes():
    c = _fresh_db()
    now = time.time()
    _gateway(c, GW, now)
    _health(c, now - 30 * 60, 80.0)
    assert bridge._no_data_state(c, MAC, now, 0.0, 30.0) == (False, False)
    c.execute("DELETE FROM health")
    c.commit()
    _health(c, now - 30 * 60 - 1, 80.0)
    assert bridge._no_data_state(c, MAC, now, 0.0, 30.0) == (True, False)


def test_no_data_clock_starts_at_shift_floor():
    c = _fresh_db()
    now = time.time()
    _gateway(c, GW, now)
    _health(c, now - 3 * 3600, 80.0)  # آخرین موفق قبل از شیفت فعلی
    floor = now - 10 * 60            # شیفت ۱۰ دقیقه پیش شروع شده
    assert bridge._no_data_state(c, MAC, now, floor, 30.0) == (False, False)


def test_never_measured_is_no_data_and_offline_gateway_is_silent():
    c = _fresh_db()
    now = time.time()
    # هیچ اندازه‌گیری و هیچ گیت‌وی آنلاینی
    _gateway(c, GW, now - 3600)
    assert bridge._no_data_state(c, MAC, now, 0.0, 30.0) == (True, True)
    # گیت‌وی آنلاین: فقط بی‌داده، نه بی‌ارتباط
    _gateway(c, GW, now)
    assert bridge._no_data_state(c, MAC, now, 0.0, 30.0) == (True, False)
    # آخرین دید مچ‌بند از گیت‌وی خاموش: بی‌ارتباط
    c.execute("INSERT INTO bands(mac,gw,rssi,seen_at,address_type) VALUES(?,?,?,?,?)",
              (MAC, "gw-off", -60, now - 3600, 0))
    c.execute("INSERT INTO gateways(gw,last_seen) VALUES('gw-off',0.0)")
    c.commit()
    assert bridge._no_data_state(c, MAC, now, 0.0, 30.0) == (True, True)


# ── تأیید یا تأیید‌نشدهٔ هشدار ضربان و اکسیژن ────────────────

def test_heart_rate_alert_is_unconfirmed_then_confirmed():
    h = {**_healthy(), "avg": 110.0}
    status, issues = bridge._employee_status(True, h, {"battery": 80})
    assert status == "warn" and issues == ["hr_high_unconfirmed"], (status, issues)
    status, issues = bridge._employee_status(True, h, {"battery": 80}, prior={"avg": 108.0})
    assert status == "warn" and issues == ["hr_high"], (status, issues)
    # خوانش قبلی زیر حد بود: هنوز تأیید نشده
    status, issues = bridge._employee_status(True, h, {"battery": 80}, prior={"avg": 90.0})
    assert issues == ["hr_high_unconfirmed"], issues


def test_low_heart_rate_follows_same_rule():
    h = {**_healthy(), "avg": 45.0 + 4.0}  # 49 زیر حد ۵۰
    _, issues = bridge._employee_status(True, {**h, "avg": 49.0}, {}, prior={"avg": 60.0})
    assert issues == ["hr_low_unconfirmed"], issues
    _, issues = bridge._employee_status(True, {**h, "avg": 49.0}, {}, prior={"avg": 49.5})
    assert issues == ["hr_low"], issues


def test_spo2_alert_is_unconfirmed_then_confirmed():
    status, issues = bridge._employee_status(True, _healthy(), {"spo2": 93, "battery": 80})
    assert status == "warn" and "spo2_low_unconfirmed" in issues, (status, issues)
    _, issues = bridge._employee_status(True, _healthy(), {"spo2": 93, "battery": 80},
                                        prior={"spo2": 92})
    assert "spo2_low" in issues and "spo2_low_unconfirmed" not in issues, issues


def test_danger_stays_red_even_when_unconfirmed():
    status, issues = bridge._employee_status(True, {**_healthy(), "avg": 125.0}, {"battery": 80})
    assert status == "danger" and "hr_high_unconfirmed" in issues, (status, issues)


def test_battery_alert_has_no_second_confirmation():
    _, issues = bridge._employee_status(True, _healthy(), {"battery": 15})
    assert issues == ["battery_low"], issues


def test_prior_readings_come_from_same_shift_only():
    c = _fresh_db()
    now = time.time()
    _health(c, now - 3600, 108.0)
    _health(c, now - 600, 112.0)
    prior = bridge._prior_readings(c, MAC, now - 7200, True)
    assert prior["avg"] == 108.0, prior
    # خوانش قبل از شیفت فعلی (floor) حساب نمی‌شود
    assert bridge._prior_readings(c, MAC, now - 300, True)["avg"] is None
    c.execute("INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,spo2_ack,hrv_ack,"
              "steps,spo2_raw,hrv_raw,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (now - 900, GW, MAC, None, None, None, None, 0, 0, None,
               json.dumps(["0:5c"]), "[]", "{}"))  # 0x5c = 92
    c.execute("INSERT INTO vitals(ts,gw,mac,battery,dev_fw,dev_hw,dev_maker,spo2_ack,hrv_ack,"
              "steps,spo2_raw,hrv_raw,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (now - 60, GW, MAC, None, None, None, None, 0, 0, None,
               json.dumps(["0:5e"]), "[]", "{}"))  # 0x5e = 94
    c.commit()
    assert bridge._prior_readings(c, MAC, now - 7200, False)["spo2"] == 92


# ── بی‌داده، بی‌ارتباط، و تلاش اندازه‌گیری در وضعیت ─────────────

def test_no_data_and_gateway_silent_statuses():
    status, issues = bridge._employee_status(False, None, None, no_data=True)
    assert (status, issues) == ("warn", ["no_data"]), (status, issues)
    status, issues = bridge._employee_status(False, None, None, no_data=True, gateway_silent=True)
    assert (status, issues) == ("warn", ["gateway_silent"]), (status, issues)
    assert bridge._employee_status(False, None, None) == ("off", [])


def test_first_failed_attempt_is_info_not_warning():
    # تلاش ناموفق پیش از رسیدن به سقف (پیش‌فرض ۵) هیچ نوشته‌ای روی کارت نمی‌گذارد
    status, issues = bridge._employee_status(True, None, None,
                                             attempt={"attempt": 1, "result": "fail"})
    assert status == "ok" and issues == [], (status, issues)
    status, issues = bridge._employee_status(True, None, None,
                                             attempt={"attempt": 4, "result": "fail"})
    assert status == "ok" and issues == [], (status, issues)
    status, issues = bridge._employee_status(True, None, None,
                                             attempt={"attempt": 5, "result": "fail"})
    assert status == "ok", (status, issues)  # بدون health، فقط سابقهٔ شکست
    status, issues = bridge._employee_status(True, None, None,
                                             attempt={"attempt": 1, "result": "lost"})
    assert status == "warn" and issues == ["measure_lost"], (status, issues)


def test_attempt_event_is_stored_and_shown_on_employee_row():
    c = _fresh_db()
    now = time.time()
    ok, _ = bridge.upsert_employee({"mac": MAC, "name": "علی", "staff_group": "employee"})
    assert ok
    _gateway(c, GW, now)
    topic = f"roztash/{GW}/event"
    payload = json.dumps({"type": "measure_attempt", "mac": MAC, "round": 7,
                          "attempt": 1, "result": "fail", "reason": "connect_failed"})
    old_mon = bridge._monitoring_state_for_mac
    old_vis = bridge._mac_data_visible
    try:
        always_on = lambda c, mac, now: {
            "scan_allowed": True, "scheduled_now": True, "monitoring_reason": "",
            "weekly_schedule": {}, "data_floor": None}
        bridge._monitoring_state_for_mac = always_on
        bridge._mac_data_visible = lambda c, mac, ts, now: True
        bridge.ingest(topic, payload, now - 5)
        kinds = [r["kind"] for r in c.execute("SELECT kind FROM events WHERE mac=?", (MAC,))]
        assert "measure_attempt" in kinds, kinds
        rows = bridge._employees_view(c, now)
    finally:
        bridge._monitoring_state_for_mac = old_mon
        bridge._mac_data_visible = old_vis
    row = next(r for r in rows if r["mac"] == MAC)
    assert "measure_retry" not in row["issues"], row["issues"]
    assert "measure_fail" not in row["issues"], row["issues"]
    assert "no_data" in row["issues"], row["issues"]


def test_settings_field_and_issue_labels_exist():
    settings_src = open(os.path.join(_HERE, "..", "src", "views", "settings.py"),
                        encoding="utf-8").read()
    assert '("no_data_minutes", ' in settings_src
    from components.common import ISSUE_LABELS
    for code in ("no_data", "gateway_silent", "hr_high_unconfirmed", "hr_low_unconfirmed",
                 "spo2_low_unconfirmed", "measure_retry", "measure_lost"):
        assert ISSUE_LABELS.get(code), code


def test_unconfirmed_and_info_codes_do_not_notify_staff():
    import operational_alerts
    import staff_alerts
    assert staff_alerts.is_notifiable_issue("no_data", "warn")
    assert staff_alerts.is_notifiable_issue("hr_high", "warn")
    assert not staff_alerts.is_notifiable_issue("hr_high_unconfirmed", "warn")
    assert staff_alerts.is_notifiable_issue("hr_high_unconfirmed", "danger")
    assert not staff_alerts.is_notifiable_issue("measure_retry", "ok")
    assert not staff_alerts.is_notifiable_issue("measure_lost", "warn")
    employee = {"mac": MAC, "registered": True, "scan_allowed": True, "status": "warn",
                "issues": ["hr_high_unconfirmed", "no_data", "measure_retry"]}
    records = operational_alerts._health_records([employee])
    keys = set(records)
    assert f"health:{MAC}:no_data" in keys, keys
    assert f"health:{MAC}:hr_high_unconfirmed" not in keys, keys
    assert f"health:{MAC}:measure_retry" not in keys, keys
    employee["status"] = "danger"
    employee["issues"] = ["hr_high_unconfirmed"]
    assert f"health:{MAC}:hr_high_unconfirmed" in set(operational_alerts._health_records([employee]))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
