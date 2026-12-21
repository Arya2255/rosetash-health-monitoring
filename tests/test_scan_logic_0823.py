# -*- coding: utf-8 -*-
"""نسخهٔ ۰.۸.۲۳: منطق لحظه‌ای جدول اسکن (کدام گیت‌وی چه می‌پاید، معلق و ادامه، مالکیت).

    python3 tests/test_scan_logic_0823.py
"""
import os
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "backend"))
os.environ["ROZTASH_LOG_DIR"] = tempfile.mkdtemp(prefix="roztash-0823-")
from scan_logic import scan_logic  # noqa: E402

NOW = 1_000_000.0
A, B, C = "aa:00:00:00:00:01", "aa:00:00:00:00:02", "aa:00:00:00:00:03"
NAMES = {A: "علی", B: "رضا", C: "حسین"}


def _run(**kw):
    base = dict(gateways=[{"gw": "gw-1", "label": "گیت ۱", "online": True},
                          {"gw": "gw-2", "label": "گیت ۲", "online": True}],
                planned={"gw-1": [A, B], "gw-2": [C]}, owners={}, scans={}, seen={},
                pauses={}, manuals=[], names=NAMES)
    base.update(kw)
    return scan_logic(NOW, **base)


def _gw(out, gw):
    return next(g for g in out["gateways"] if g["gw"] == gw)


def test_queue_and_scanning_per_gateway():
    out = _run(scans={A: {"gw": "gw-1", "since": NOW - 5}},
               seen={A: [{"gw": "gw-1", "rssi": -60, "seen_at": NOW - 2}]})
    g1 = _gw(out, "gw-1")
    stages = {q["mac"]: q["stage"] for q in g1["queue"]}
    assert stages == {A: "scanning", B: "queued"}, stages
    assert [s["mac"] for s in g1["scanning"]] == [A]


def test_manual_pause_resumes_from_interrupted_band():
    out = _run(pauses={"gw-1": {"ts": NOW - 4, "mac": B}},
               manuals=[{"mac": C, "gateway": "gw-1", "status": "started",
                         "requested_at": NOW - 4}],
               seen={B: [{"gw": "gw-1", "rssi": -55, "seen_at": NOW - 1}]})
    g1 = _gw(out, "gw-1")
    assert g1["paused"] is True and g1["pause_mac"] == B
    assert "رضا" in g1["resume_text"], g1["resume_text"]
    stages = {q["mac"]: q["stage"] for q in g1["queue"]}
    assert stages[B] == "resume_first", stages
    assert stages[A] == "paused", stages
    assert g1["manual"][0]["name"] == "حسین" and g1["manual"][0]["status"] == "started"
    # گیت‌وی دیگر معلق نیست
    assert _gw(out, "gw-2")["paused"] is False


def test_pause_without_preempted_band_resumes_from_same_point():
    out = _run(pauses={"gw-1": {"ts": NOW - 2, "mac": None}})
    g1 = _gw(out, "gw-1")
    assert g1["paused"] and g1["pause_mac"] is None
    assert "همان نقطهٔ پنجره" in g1["resume_text"]


def test_offline_gateway_is_not_shown_paused():
    gws = [{"gw": "gw-1", "label": "گیت ۱", "online": False}]
    out = _run(gateways=gws, pauses={"gw-1": {"ts": NOW - 2, "mac": B}})
    assert _gw(out, "gw-1")["paused"] is False


def test_band_left_owner_view_shows_handover_countdown():
    out = _run(owners={A: {"gw": "gw-1", "since": NOW - 100, "seen": NOW - 10}},
               seen={A: [{"gw": "gw-2", "rssi": -70, "seen_at": NOW - 3}]})
    band = next(b for b in out["bands"] if b["mac"] == A)
    assert band["owner_gw"] == "gw-1" and band["seen_by"] == ["gw-2"]
    assert band["handover_in_s"] == 20, band
    q = next(q for q in _gw(out, "gw-1")["queue"] if q["mac"] == A)
    assert "واگذار" in q["detail"], q["detail"]


def test_double_risk_when_manual_gateway_differs_from_scheduled_owner():
    out = _run(owners={A: {"gw": "gw-1", "since": NOW - 50, "seen": NOW - 1}},
               seen={A: [{"gw": "gw-2", "rssi": -50, "seen_at": NOW - 1},
                         {"gw": "gw-1", "rssi": -80, "seen_at": NOW - 1}]})
    band = next(b for b in out["bands"] if b["mac"] == A)
    assert band["manual_gw"] == "gw-2" and band["double_risk"] is True, band


def test_scanning_on_other_gateway_is_marked_elsewhere():
    out = _run(scans={C: {"gw": "gw-2", "since": NOW - 2}})
    q = next(q for q in _gw(out, "gw-1")["queue"] if q["mac"] == C) if any(
        x["mac"] == C for x in _gw(out, "gw-1")["queue"]) else None
    assert q is None  # C is planned on gw-2 only
    stages = {x["mac"]: x["stage"] for x in _gw(out, "gw-2")["queue"]}
    assert stages[C] == "scanning"


def test_bridge_scan_board_reports_pause_and_manual_from_events():
    import bridge
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="scanlogic-"), "live.db")
    bridge._db = None
    c = bridge.db()
    now = time.time()
    c.execute("INSERT INTO gateway_registry(gw,label,kind) VALUES('gw-a','گیت الف','installed')")
    c.execute("INSERT INTO gateways(gw,last_seen,payload) VALUES('gw-a',?,?)",
              (now, '{"manual_measurement":true,"scan_policy_ready":true}'))
    c.execute("INSERT INTO employees(mac,name,staff_group) VALUES(?,?,?)", (A, "علی", "employee"))
    c.execute("INSERT INTO band_observations(mac,gw,rssi,seen_at,address_type) "
              "VALUES(?,?,?,?,0)", (A, "gw-a", -60, now))
    c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
              (now - 3, "gw-a", "scan_paused", A, "{}"))
    c.execute("INSERT INTO manual_measurements(request_id,mac,gateway,actor,requested_at,"
              "expires_at,status,detail,updated_at) VALUES('m1',?,'gw-a','owner',?,?,'pending','',?)",
              (B, now - 1, now + 100, now - 1))
    c.commit()
    doc = bridge.scan_board(now)
    gws = {g["gw"]: g for g in doc["logic"]["gateways"]}
    assert gws["gw-a"]["paused"] is True, gws["gw-a"]
    assert gws["gw-a"]["pause_mac"] == A
    assert gws["gw-a"]["manual"][0]["status"] == "pending"
    # اسکن معلق: دستبند اول؛ دستی هم ثبت شده و لیست اسکن زمان‌بندی را پر نمی‌کند
    assert gws["gw-a"]["scanning"] == []
    # رویداد ادامه، توقف را می‌بندد
    c.execute("INSERT INTO events(ts,gw,kind,mac,payload) VALUES(?,?,?,?,?)",
              (now - 1, "gw-a", "scan_resumed", None, "{}"))
    c.commit()
    gws = {g["gw"]: g for g in bridge.scan_board(now)["logic"]["gateways"]}
    assert gws["gw-a"]["paused"] is False




def test_scan_paused_event_clears_scanning_band_at_once():
    """توقف از فرم‌ور (از راه ingest پل) نباید دستبند قطع‌شده را ۳۰ ثانیه «در حال اسکن» نگه دارد."""
    import json
    import bridge
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="scanpause-"), "live.db")
    bridge._db = None
    now = time.time()
    bridge._scan_started.clear()
    bridge.ingest("roztash/gw-a/event", json.dumps(
        {"gw": "gw-a", "type": "scan_started", "mac": A, "detail": ""}), now)
    assert A in bridge._scan_started
    bridge.ingest("roztash/gw-a/event", json.dumps(
        {"gw": "gw-a", "type": "scan_paused", "mac": A, "reason": "manual_measure",
         "detail": "manual_measure"}), now + 1)
    assert A not in bridge._scan_started
    row = bridge.db().execute("SELECT kind,mac FROM events WHERE kind='scan_paused'").fetchone()
    assert row is not None and row["mac"] == A


def test_logic_widgets_build_for_paused_gateway_and_double_risk():
    sys.path.insert(0, os.path.join(_HERE, "..", "src"))
    from views import scan_board as sb
    gateway = {"gw": "gw-1", "label": "گیت ۱", "online": True, "paused": True,
               "pause_mac": A, "pause_name": "علی", "pause_since": NOW,
               "resume_text": "بعد از پایان دستی از همین دستبند ادامه می‌دهد: علی",
               "manual": [{"mac": C, "name": "حسین", "status": "started", "requested_at": NOW}],
               "scanning": [], "queue": [{"mac": A, "name": "علی", "stage": "resume_first",
                                          "stage_label": "اول صف بعد از دستی", "detail": "d",
                                          "seen_here": True, "seen_by": ["gw-1"]}]}
    assert sb._logic_gateway_card(gateway) is not None
    band = {"mac": A, "name": "علی", "owner_gw": "gw-1", "handover_in_s": 12,
            "seen_by": [], "manual_gw": "gw-2", "double_risk": True}
    assert sb._logic_band_row(band) is not None
    assert len(sb.RULES) == 10
    assert any("owner_since" in rule for rule in sb.RULES)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("OK -", name)
    print("نتیجه: همهٔ بررسی‌ها پاس شدند")
