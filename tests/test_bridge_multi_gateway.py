# -*- coding: utf-8 -*-
"""تست پل برای دور چند گیت‌وی: تنظیم، نمونه‌های RSSI، تخصیص و جمع‌بندی (بدون MQTT واقعی).

اجرا: python tests/test_bridge_multi_gateway.py
"""
import json
import os
import sys
import tempfile
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
import bridge  # noqa: E402

A = "aa:bb:cc:dd:ee:01"
B = "aa:bb:cc:dd:ee:02"
NOW = 1_700_000_000.0

_fixture = tempfile.mkdtemp(prefix="bridge-mg-")
bridge.DB_PATH = os.path.join(_fixture, "live.db")
bridge.PHOTOS_DIR = os.path.join(_fixture, "photos")
OWNER = "owner@example.test"


def _fresh():
    bridge._mg.__init__()
    bridge._mg_pushed.clear()


def _role(email):
    return "owner" if email == OWNER else ""


def test_defaults_and_effective_cap():
    _fresh()
    doc = bridge.multi_gateway_settings()
    assert doc["settings"] == {"rssi_period_s": 10, "max_conn": 10,
                               "move_alert_count": 3, "move_hysteresis_db": 6.0}
    assert doc["effective"] == {"max_conn": 10, "build_cap": 10}  # سقف بیلد با کتابخانه‌های ۱۰تایی
    assert doc["round_deadline_s"] == 600


def test_settings_write_requires_role_and_validates():
    _fresh()
    with patch.object(bridge, "get_role", side_effect=_role):
        ok, err = bridge.set_multi_gateway_settings({"actor": "nobody@example.test", "rssi_period_s": 5,
            "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": 6})
        assert (ok, err) == (False, "forbidden")
        ok, err = bridge.set_multi_gateway_settings({"actor": OWNER, "rssi_period_s": 0,
            "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": 6})
        assert ok is False and "rssi_period_s" in err
        ok, err = bridge.set_multi_gateway_settings({"actor": OWNER, "rssi_period_s": 2,
            "max_conn": 10, "move_alert_count": 2, "move_hysteresis_db": 4.5})
        assert (ok, err) == (True, "")
    doc = bridge.multi_gateway_settings()
    assert doc["settings"]["rssi_period_s"] == 2 and doc["settings"]["move_alert_count"] == 2
    assert doc["effective"]["max_conn"] == 10
    # برگرداندن به پیش‌فرض برای تست‌های بعدی
    with patch.object(bridge, "get_role", side_effect=_role):
        bridge.set_multi_gateway_settings({"actor": OWNER, "rssi_period_s": 10, "max_conn": 10,
                                           "move_alert_count": 3, "move_hysteresis_db": 6})


def test_presence_samples_reach_sample_book_and_plain_bands_do_not():
    _fresh()
    bridge.ingest("roztash/gw1/presence", json.dumps({
        "gw": "gw1", "ts": 1, "bands": [{"mac": A, "rssi": -70}], "n": 1,
        "samples": [{"mac": A, "rssi": -52, "age_ms": 0}, {"mac": A, "rssi": 3, "age_ms": 0}]}),
        recv_ts=NOW)
    assert bridge._mg.book.median("gw1", A, NOW) == -52.0  # مقدار مثبت نادیده گرفته شد


def test_settings_view_exposes_clock_and_window_samples():
    _fresh()
    bridge._mg.book.window_s = 30.0
    bridge._mg.book.add("gw1", A, -55.0, bridge.time.time() - 1)
    doc = bridge.multi_gateway_settings()
    assert abs(doc["now_s"] - bridge.time.time()) < 5
    assert [(s["gw"], s["mac"], s["rssi"]) for s in doc["samples"]] == [("gw1", A, -55.0)]
    assert doc["last"] is None and doc["open"] is False


def test_tick_publishes_settings_and_assignments_then_closes_by_deadline():
    _fresh()
    sent = []

    def fake_publish(topic, payload, retained=False):
        sent.append((topic, json.loads(payload)))
        return True, "sent"

    policy = {"health_by_gateway": {"gw1": [A], "gw2": [B]}}
    with patch.object(bridge, "publish", side_effect=fake_publish), \
            patch.object(bridge, "gateway_ids", return_value=["gw1", "gw2"]), \
            patch.object(bridge, "employee_scan_policy", return_value=policy):
        bridge.ingest("roztash/gw1/presence", json.dumps({"samples": [
            {"mac": A, "rssi": -45, "age_ms": 0}]}), recv_ts=NOW)
        bridge.ingest("roztash/gw2/presence", json.dumps({"samples": [
            {"mac": B, "rssi": -50, "age_ms": 0}]}), recv_ts=NOW)
        bridge.multi_gateway_tick(NOW)
        topics = [t for t, _ in sent]
        assert "roztash/gw1/settings" in topics and "roztash/gw2/settings" in topics
        assign = {t: p for t, p in sent if t.endswith("/assign")}
        assert assign["roztash/gw1/assign"] == {"v": 1, "round": 1, "valid_s": 600, "macs": [A]}
        assert assign["roztash/gw2/assign"]["macs"] == [B]
        assert all(p == {"rssi_period_s": 10, "max_conn": 10} for t, p in sent if t.endswith("/settings"))

        # دور باز است: تیک دوم نباید دور جدید باز کند
        sent.clear()
        bridge.multi_gateway_tick(NOW + 100)
        assert not [t for t, _ in sent if t.endswith("/assign")]

        # health به‌موقع از gw1 برای A؛ gw2 ساکت است
        bridge.ingest("roztash/gw1/health", json.dumps({
            "gw": "gw1", "mac": A, "fail": "none", "reason": "none", "wearing": True}), recv_ts=NOW + 120)
        # health دستی (request_id) به دور نمی‌آید
        bridge.ingest("roztash/gw2/health", json.dumps({
            "gw": "gw2", "mac": B, "fail": "none", "reason": "none", "request_id": "m1"}), recv_ts=NOW + 121)

        sent.clear()
        bridge.multi_gateway_tick(NOW + 600)  # مهلت دور اول = پنجرهٔ سلامت
        last = bridge._mg.last_summary
        assert last["round"] == 1
        assert last["bands"] == {A: "ok", B: "unknown"}
        assert last["silent_gateways"] == ["gw2"]
        assert [t for t, _ in sent if t.endswith("/assign")], "دور دوم باید باز شود"
        assert bridge._mg.round_no == 2


def test_round_with_no_bands_still_clears_every_gateway():
    _fresh()
    sent = []
    with patch.object(bridge, "publish", side_effect=lambda t, p, retained=False: (sent.append((t, json.loads(p))), (True, "sent"))[1]), \
            patch.object(bridge, "gateway_ids", return_value=["gw1"]), \
            patch.object(bridge, "employee_scan_policy", return_value={"health_by_gateway": {}}):
        bridge.multi_gateway_tick(NOW)
    assert ("roztash/gw1/assign", {"v": 1, "round": 1, "valid_s": 600, "macs": []}) in sent


def main() -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"OK - {len(tests)} bridge multi-gateway tests passed")


if __name__ == "__main__":
    main()
