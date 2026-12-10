#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تست فرمان آژیر (رلهٔ گیت‌وی) در پل.

پوشش: دسترسی، وضعیت نامعتبر، گیت‌وی ناشناس، و انتشار فرمان JSON
روی roztash/<gw>/cmd بدون retained. بدون شبکه و بدون MQTT واقعی.

    python3 tests/test_gateway_alarm.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import bridge  # noqa: E402

OWNER = "owner@example.test"
VIEWER = "viewer@example.test"


def main() -> None:
    bridge.DB_PATH = os.path.join(tempfile.mkdtemp(prefix="gw-alarm-test-"), "live.db")
    bridge.get_role = lambda email: "owner" if email == OWNER else ""

    ok, _ = bridge.upsert_gateway({"gw": "gw-alarm", "label": "سالن آژیر", "relay_enabled": True})
    assert ok
    ok, _ = bridge.upsert_gateway({"gw": "gw-plain", "label": "سالن بدون رله"})
    assert ok

    sent = []
    bridge.publish = lambda topic, payload, retained=False: (sent.append((topic, payload, retained)) or (True, ""))

    ok, err, _ = bridge.gateway_alarm({"actor": VIEWER, "gw": "gw-alarm", "state": "on"})
    assert (ok, err) == (False, "forbidden"), (ok, err)
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "blink"})
    assert (ok, err) == (False, "invalid state"), (ok, err)
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-nope", "state": "on"})
    assert (ok, err) == (False, "not found"), (ok, err)
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-plain", "state": "on"})
    assert (ok, err) == (False, "relay not enabled"), (ok, err)
    assert sent == [], sent

    ok, err, info = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "on"})
    assert ok and err == "" and info == {"gw": "gw-alarm", "state": "on"}, (ok, err, info)
    topic, payload, retained = sent[-1]
    assert topic == "roztash/gw-alarm/cmd" and retained is False, sent[-1]
    assert json.loads(payload) == {"action": "alarm", "state": "on"}, payload

    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "off"})
    assert ok, err
    assert json.loads(sent[-1][1]) == {"action": "alarm", "state": "off"}, sent[-1]

    manual = []
    bridge._start_manual_bale = lambda label, state, actor: manual.append((label, state, actor))
    bridge.publish = lambda topic, payload, retained=False: (sent.append((topic, payload, retained)) or (True, ""))
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "on"})
    assert ok and manual == [], (ok, manual)
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "on", "notify": True})
    assert ok and manual == [("سالن آژیر", "on", OWNER)], manual
    ok, err, _ = bridge.gateway_alarm({"actor": VIEWER, "gw": "gw-alarm", "state": "on", "notify": True})
    assert (ok, err) == (False, "forbidden") and len(manual) == 1, (ok, err, manual)

    bridge.publish = lambda *a, **k: (False, "broker down")
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "on"})
    assert (ok, err) == (False, "publish failed"), (ok, err)

    ok, _ = bridge.upsert_gateway({"gw": "gw-second", "label": "سالن دوم", "relay_enabled": True})
    assert ok
    bridge.publish = lambda topic, payload, retained=False: (sent.append((topic, payload, retained)) or (True, ""))
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-alarm", "state": "on"})
    assert (ok, err) == (False, "relay not enabled"), (ok, err)
    ok, err, _ = bridge.gateway_alarm({"actor": OWNER, "gw": "gw-second", "state": "on"})
    assert ok and json.loads(sent[-1][1]) == {"action": "alarm", "state": "on"}, (ok, err)

    print("OK - gateway alarm command checks passed")


if __name__ == "__main__":
    main()
