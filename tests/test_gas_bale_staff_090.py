# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۱۲: نشت گاز به مچ‌بند HSE/سرپرست/سرشیفت، بله با شناسهٔ کارکن، توکن و
پین گازی روی نقشه، و لاگ تغییر رله/گاز.

اجرا: python tests/test_gas_bale_staff_090.py
"""
import os
import sqlite3
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-090-")

import alert_contacts as ac  # noqa: E402
import bale  # noqa: E402
import bale_alerts  # noqa: E402
import staff_alerts  # noqa: E402

MAC_HSE = "aa:bb:cc:dd:ee:01"
MAC_SUP = "aa:bb:cc:dd:ee:02"
MAC_EMP = "aa:bb:cc:dd:ee:03"


def _person(mac, group, **kw):
    base = {"mac": mac, "registered": True, "staff_group": group, "name": group,
            "present": True, "company": "", "dept": "", "line": ""}
    base.update(kw)
    return base


def _conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    staff_alerts.ensure_schema(c)
    return c


def test_gas_recipients_are_hse_supervisor_and_shift_lead_only():
    emps = [_person(MAC_HSE, "hse"), _person(MAC_SUP, "supervisor"),
            _person(MAC_EMP, "employee"),
            _person("aa:bb:cc:dd:ee:04", "shift_leader")]
    macs = {p["mac"] for p in ac.gas_recipients(emps)}
    assert macs == {MAC_HSE, MAC_SUP, "aa:bb:cc:dd:ee:04"}, macs


def test_gas_episode_opens_for_gateway_and_closes_when_clear():
    c = _conn()
    episodes = staff_alerts.sync_episodes(c, [], 100.0, gas_gateways=["gw-21"])
    assert len(episodes) == 1
    ep = next(iter(episodes.values()))
    assert ep["source_group"] == "gateway" and ep["issue"] == "gas_detected", dict(ep)
    assert ep["source_mac"] == "gateway:gw-21"
    # گاز قطع شد: اپیزود بسته می‌شود و فهرست فعال خالی است
    after = staff_alerts.sync_episodes(c, [], 130.0, gas_gateways=[])
    assert after == {}
    closed = c.execute("SELECT closed_at FROM staff_alert_episode").fetchone()
    assert closed["closed_at"] == 130.0


def test_gas_episode_is_separate_from_employee_health_episode():
    c = _conn()
    emp = _person(MAC_EMP, "employee", status="danger", issues=["spo2_low"])
    episodes = staff_alerts.sync_episodes(c, [emp], 100.0, gas_gateways=["gw-21"])
    groups = sorted(e["source_group"] for e in episodes.values())
    assert groups == ["employee", "gateway"], groups


def test_bale_notify_text_reaches_staff_targets_without_duplicates():
    sent = []
    old = (bale_alerts.get_bale_token, bale_alerts.bale_targets, bale.send_and_log)
    try:
        bale_alerts.get_bale_token = lambda: "tok"
        bale_alerts.bale_targets = lambda: [{"email": "admin@x", "id": 111}]
        bale.send_and_log = lambda chat, text, kind: sent.append(chat) or True
        n = bale_alerts.notify_text("گاز", kind="نشت گاز",
                                    extra=[{"email": "hse", "id": 222},
                                           {"email": "dup", "id": 111},
                                           {"email": "bad", "id": 0}])
    finally:
        bale_alerts.get_bale_token, bale_alerts.bale_targets, bale.send_and_log = old
    assert n == 2 and sent == [111, 222], (n, sent)


def test_bale_token_error_never_contains_token():
    import urllib.error
    secret = "123456:SECRETTOKEN"
    old_get, old_open = bale.get_bale_token, bale.urllib.request.urlopen
    try:
        bale.get_bale_token = lambda: secret

        def boom(req, timeout=0):
            raise urllib.error.URLError(f"dns failed for {secret}")
        bale.urllib.request.urlopen = boom
        ok, msg = bale.check_token()
    finally:
        bale.get_bale_token, bale.urllib.request.urlopen = old_get, old_open
    assert ok is False and secret not in msg, msg


def test_bale_recent_users_lists_chat_ids_from_start_messages():
    old = bale._call
    try:
        bale._call = lambda method, payload=None: (True, [
            {"message": {"chat": {"id": 555, "first_name": "علی", "last_name": "احمدی"},
                         "text": "/start"}},
            {"message": {"chat": {"id": 555, "first_name": "علی"}, "text": "hi"}},
            {"message": {"chat": {"id": -9, "first_name": "group"}}},
        ])
        ok, users = bale.recent_users()
    finally:
        bale._call = old
    # آخرین پیام هر شناسه برنده است؛ گروه (شناسهٔ منفی) فهرست نمی‌شود
    assert ok and users == [{"id": 555, "name": "علی", "text": "hi"}], users


def test_map_gas_gateway_is_red_while_gas_detected():
    import views.map as m
    from theme import OK
    base = {"gw": "gw-21", "kind": "installed", "online": True, "registered": True}
    assert m._gw_color(base) == OK
    assert m._gw_color({**base, "gas_detected": True}) == m._GAS_COLOR != OK


def test_gas_flag_change_is_logged_once_per_change():
    import bridge
    lines = []
    old = bridge.log
    try:
        bridge.log = lines.append
        bridge._flag_seen.clear()
        bridge._log_gateway_flag_change("gw-9", {"alarm_on": False, "gas_detected": False})
        bridge._log_gateway_flag_change("gw-9", {"alarm_on": False, "gas_detected": False})
        bridge._log_gateway_flag_change("gw-9", {"alarm_on": True, "gas_detected": False})
    finally:
        bridge.log = old
    assert lines == ["رلهٔ آژیر gw=gw-9: خاموش (گزارش گیت‌وی)",
                     "سنسور گاز gw=gw-9: خاموش (گزارش گیت‌وی)",
                     "رلهٔ آژیر gw=gw-9: روشن (گزارش گیت‌وی)"], lines


def test_staff_bale_targets_only_for_staff_with_id():
    import bridge
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE employees(mac TEXT, name TEXT, staff_group TEXT, bale_id INTEGER)")
    c.executemany("INSERT INTO employees VALUES(?,?,?,?)", [
        ("m1", "سرپرست", "supervisor", 701), ("m2", "HSE", "hse", 702),
        ("m3", "کارگر", "employee", 703), ("m4", "بی‌آیدی", "hse", None),
        ("m5", "تکراری", "shift_leader", 701)])
    ids = sorted(t["id"] for t in bridge._staff_bale_targets(c))
    assert ids == [701, 702], ids


def test_alerts_loop_survives_unexpected_error():
    src = open(os.path.join(_HERE, "..", "src", "views", "alerts.py"), encoding="utf-8").read()
    assert "except Exception as exc:" in src and "applog.warning" in src


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK  —", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
