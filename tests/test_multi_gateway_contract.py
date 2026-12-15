# -*- coding: utf-8 -*-
"""تست اتصال صفحه به قرارداد واقعی پل (بدون MQTT و بدون HTTP واقعی).

خروجی واقعی پل (multi_gateway_settings، دور بسته‌شده، set_multi_gateway_settings)
به همان شکلی که live.py می‌گیرد به ui.read_state داده می‌شود.

اجرا: python tests/test_multi_gateway_contract.py
"""
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "backend"))

import bridge  # noqa: E402
import live  # noqa: E402
import multi_gateway_ui as ui  # noqa: E402

A = "aa:bb:cc:dd:ee:01"
B = "aa:bb:cc:dd:ee:02"
C = "aa:bb:cc:dd:ee:03"
OWNER = "owner@example.test"
GW = [{"gw": "gw1", "label": "ورودی", "x": 0.2, "y": 0.2},
      {"gw": "gw2", "label": "انبار", "x": 0.8, "y": 0.2}]

_fixture = tempfile.mkdtemp(prefix="mg-contract-")
bridge.DB_PATH = os.path.join(_fixture, "live.db")
bridge.PHOTOS_DIR = os.path.join(_fixture, "photos")


def _fresh():
    bridge._mg.__init__()
    bridge._mg_pushed.clear()


def _owner(email):
    return "owner" if email == OWNER else ""


def _json_roundtrip(doc):
    """همان چیزی که از شبکه می‌آید: فقط داده‌های JSON."""
    return json.loads(json.dumps(doc))


def test_closed_round_from_real_bridge_drives_the_screen() -> None:
    _fresh()
    now = time.time()
    sent = []

    def fake_publish(topic, payload, retained=False):
        sent.append(topic)
        return True, "sent"

    policy = {"health_by_gateway": {"gw1": [A], "gw2": [B]}}
    with patch.object(bridge, "publish", side_effect=fake_publish), \
            patch.object(bridge, "gateway_ids", return_value=["gw1", "gw2"]), \
            patch.object(bridge, "employee_scan_policy", return_value=policy):
        bridge.ingest("roztash/gw1/presence", json.dumps({"samples": [
            {"mac": A, "rssi": -45, "age_ms": 0}]}), recv_ts=now)
        bridge.ingest("roztash/gw2/presence", json.dumps({"samples": [
            {"mac": A, "rssi": -50, "age_ms": 0}]}), recv_ts=now)
        bridge.multi_gateway_tick(now)  # دور ۱ باز می‌شود
        bridge.ingest("roztash/gw1/health", json.dumps({"mac": A, "reason": "not_worn"}),
                      recv_ts=now + 5)
        bridge.multi_gateway_tick(now + 601)  # مهلت دور ۱ می‌رسد

    doc = _json_roundtrip(bridge.multi_gateway_settings())
    assert {"ok", "now_s", "samples", "settings", "effective", "round_deadline_s",
            "round", "open", "last"} <= set(doc)
    assert doc["open"] is True and doc["round"] == 2  # دور بعدی بلافاصله باز شده

    state = ui.read_state(doc, gateways=GW, alerts=[])
    assert state is not None and state["last"] is not None
    last = state["last"]
    assert last["round"] == 1
    assert last["bands"][A] == "not_worn"
    assert last["assignment"]["gw1"] == [A]  # قوی‌ترین گیت‌وی
    assert "gw2" in last["silent_gateways"]  # گیت‌وی بی‌پاسخ

    alerts = ui.build_alerts(state)
    assert any(a["kind"] == "not_worn" and a["mac"] == A for a in alerts)
    rows = {r["mac"]: r for r in ui.round_rows(state)}
    assert rows[A]["gw"] == "gw1" and rows[A]["label"] == "روی دست نیست"
    (point,) = [p for p in ui.map_points(state) if p["mac"] == A]
    assert point["quality"] == "ok" and point["pos"] is not None  # دو گیت‌وی دیده‌اند
    assert "دور ۱" in ui.round_header(state)


def test_unassigned_band_is_marked_from_real_round() -> None:
    _fresh()
    now = time.time()
    policy = {"health_by_gateway": {"gw1": [], "gw2": []}}
    with patch.object(bridge, "publish", return_value=(True, "sent")), \
            patch.object(bridge, "gateway_ids", return_value=["gw1", "gw2"]), \
            patch.object(bridge, "employee_scan_policy", return_value=policy):
        # مچ‌بند C در فهرست سلامت است ولی هیچ گیت‌وی آن را نمی‌بیند
        policy["health_by_gateway"]["gw1"] = [C]
        bridge.multi_gateway_tick(now)
        bridge.multi_gateway_tick(now + 601)
    state = ui.read_state(_json_roundtrip(bridge.multi_gateway_settings()), gateways=GW)
    rows = {r["mac"]: r for r in ui.round_rows(state)}
    assert rows[C]["status"] == "unassigned"
    assert rows[C]["label"].startswith("تخصیص‌نشده")
    assert any(a["kind"] == "not_seen" and a["mac"] == C for a in ui.build_alerts(state))


def test_save_posts_all_fields_to_the_real_route_and_bridge_accepts_them() -> None:
    _fresh()
    calls = []

    def fake_post(path, payload, timeout=4.0, *, actor=None):
        calls.append((path, dict(payload), actor))
        # همان مسیری که پل پردازش می‌کند؛ بدون HTTP
        ok, err = bridge.set_multi_gateway_settings(payload)
        return (True, "") if ok else (False, err)

    values = {"rssi_period_s": 5, "max_conn": 8, "move_alert_count": 2}
    payload = ui.settings_payload(values, hysteresis_db=6.0)
    with patch.object(bridge, "get_role", side_effect=_owner), \
            patch.object(live, "MODE", "1"), patch.object(live, "_post_json", side_effect=fake_post):
        ok, message = live.save_multi_gateway_settings(payload, actor=OWNER)
    assert (ok, message) == (True, "")
    path, sent, actor = calls[0]
    assert path == "/api/multi-gateway/settings"
    assert sent["actor"] == OWNER and actor == OWNER
    doc = bridge.multi_gateway_settings()
    assert doc["settings"]["rssi_period_s"] == 5 and doc["settings"]["max_conn"] == 8
    assert doc["settings"]["move_alert_count"] == 2


def test_save_without_actor_does_not_post() -> None:
    with patch.object(live, "_post_json", side_effect=AssertionError("must not post")):
        ok, message = live.save_multi_gateway_settings({"rssi_period_s": 5}, actor="")
    assert ok is False and message


def test_get_reads_the_real_route() -> None:
    seen = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(url, timeout=None):
        seen["url"] = url
        return FakeResponse(json.dumps({"ok": True, "settings": {}}).encode("utf-8"))

    with patch.object(live, "MODE", "1"), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        doc = live.multi_gateway_state()
    assert seen["url"].endswith("/api/multi-gateway/settings")
    assert doc == {"ok": True, "settings": {}}


def main() -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"OK   {test.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {test.__name__}: {exc!r}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
