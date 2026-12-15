# -*- coding: utf-8 -*-
"""تست واحد منطق نمایش چند گیت‌وی (بدون flet و بدون پل).

اجرا: python tests/test_multi_gateway_ui.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import multi_gateway_ui as ui  # noqa: E402

A = "aa:bb:cc:dd:ee:01"
B = "aa:bb:cc:dd:ee:02"
C = "aa:bb:cc:dd:ee:03"


def _doc(**over):
    """پاسخ GET به شکل همان پل (کلیدهای واقعی)."""
    base = {
        "ok": True,
        "now_s": 100.0,
        "settings": {"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3,
                     "move_hysteresis_db": 6.0},
        "effective": {"max_conn": 10, "build_cap": 10},
        "round_deadline_s": 600,
        "round": 1,
        "open": False,
        "samples": [],
        "last": None,
    }
    base.update(over)
    return base


GW = [{"gw": "gw1", "label": "ورودی", "x": 0.2, "y": 0.2},
      {"gw": "gw2", "label": "انبار", "x": 0.8, "y": 0.2}]


def test_parse_settings_clamps_and_rejects() -> None:
    values, notes, err = ui.parse_settings("700", "10", "3")
    assert err is None and values["rssi_period_s"] == 600 and notes
    _, _, err = ui.parse_settings("0", "10", "3")
    assert err and "۱" in err
    _, _, err = ui.parse_settings("abc", "10", "3")
    assert err
    values, notes, _ = ui.parse_settings("10", "10", "99")
    assert values["move_alert_count"] == 20 and notes


def test_parse_settings_caps_connections_to_build() -> None:
    values, notes, err = ui.parse_settings("10", "12", "3", build_cap=10)
    assert err is None and values["max_conn"] == 10 and notes
    values, notes, _ = ui.parse_settings("10", "4", "3", build_cap=10)
    assert values["max_conn"] == 4 and notes == []


def test_settings_payload_has_all_four_keys_the_bridge_requires() -> None:
    payload = ui.settings_payload({"rssi_period_s": 5, "max_conn": 8, "move_alert_count": 2},
                                  hysteresis_db=6.0)
    assert payload == {"rssi_period_s": 5, "max_conn": 8, "move_alert_count": 2,
                       "move_hysteresis_db": 6.0}


def test_read_state_none_when_bridge_not_ok() -> None:
    assert ui.read_state(None) is None
    assert ui.read_state({"ok": False}) is None


def test_read_state_skips_bad_samples_and_keeps_effective_cap() -> None:
    doc = _doc(samples=[{"gw": "gw1", "mac": A.upper(), "rssi": -60, "t_s": 99.0},
                        {"gw": "gw1", "mac": A, "rssi": "x", "t_s": 99.0},
                        {"gw": "gw1"}],
               effective={"max_conn": 3, "build_cap": 10})
    state = ui.read_state(doc, gateways=GW)
    assert [s["mac"] for s in state["samples"]] == [A]
    assert state["effective_max_conn"] == 3 and state["build_cap"] == 10


def test_sample_window_matches_bridge_rule() -> None:
    assert ui.sample_window_s(10) == 30.0
    assert ui.sample_window_s(20) == 60.0


def test_map_weighted_position_and_quality() -> None:
    doc = _doc(samples=[{"gw": "gw1", "mac": A, "rssi": -60, "t_s": 99.0},
                        {"gw": "gw2", "mac": A, "rssi": -60, "t_s": 99.0}])
    state = ui.read_state(doc, gateways=GW)
    (point,) = ui.map_points(state)
    assert point["quality"] == "ok" and abs(point["pos"][0] - 0.5) < 1e-9
    doc = _doc(samples=[{"gw": "gw1", "mac": B, "rssi": -60, "t_s": 99.0}])
    (point,) = ui.map_points(ui.read_state(doc, gateways=GW))
    assert point["quality"] == "low" and point["label"] == "دقت کم"


def test_map_band_without_sighting_has_no_position() -> None:
    doc = _doc(last={"round": 1, "bands": {}, "unassigned": {C: "not_seen"},
                     "assignment": {}, "silent_gateways": [], "missing_gateways": [],
                     "timed_out": False, "move_alerts": []})
    (point,) = ui.map_points(ui.read_state(doc, gateways=GW))
    assert point["pos"] is None and point["status"] == "unassigned"


def test_alerts_come_from_separate_sources_and_gas_first() -> None:
    doc = _doc(last={"round": 2,
                     "bands": {A: "not_worn", B: "connect_failed", C: "not_seen"},
                     "unassigned": {C: "not_seen"},
                     "assignment": {"gw1": [A, B]}, "silent_gateways": [],
                     "missing_gateways": [], "timed_out": False, "move_alerts": [A]})
    alerts = ui.build_alerts(ui.read_state(
        doc, gateways=GW, alerts=[{"type": "gas_detected", "gw": "gw1"},
                                  {"type": "gateway_offline", "gw": "gw2"}]))
    kinds = [a["kind"] for a in alerts]
    assert kinds[0] == "gas"
    assert "gateway_offline" not in kinds  # فقط نشت گاز از این بخش می‌آید
    assert kinds.count("not_seen") == 1  # C فقط یک بار، با وجود دو منبع
    assert {"not_worn", "connect_failed", "moved"} <= set(kinds)


def test_round_rows_mark_unassigned_and_show_reasons() -> None:
    doc = _doc(last={"round": 3, "bands": {A: "ok", B: "measure_timeout", C: "not_seen"},
                     "unassigned": {C: "not_seen"}, "assignment": {"gw1": [A], "gw2": [B]},
                     "silent_gateways": [], "missing_gateways": [], "timed_out": False,
                     "move_alerts": []})
    rows = {r["mac"]: r for r in ui.round_rows(ui.read_state(doc, gateways=GW))}
    assert rows[A]["ok"] is True and rows[A]["gw"] == "gw1"
    assert rows[B]["label"] == "مهلت اندازه‌گیری تمام شد" and rows[B]["gw"] == "gw2"
    assert rows[C]["status"] == "unassigned" and rows[C]["label"].startswith("تخصیص‌نشده")


def test_round_header_states() -> None:
    assert ui.round_header(ui.read_state(_doc(), gateways=GW)) == "هنوز دوری کامل نشده است"
    open_state = ui.read_state(_doc(open=True), gateways=GW)
    assert "در حال اجراست" in ui.round_header(open_state)
    closed = _doc(last={"round": 4, "bands": {A: "ok"}, "unassigned": {}, "assignment": {"gw1": [A]},
                        "silent_gateways": ["gw2"], "missing_gateways": ["gw2"],
                        "timed_out": True, "move_alerts": []})
    header = ui.round_header(ui.read_state(closed, gateways=GW))
    assert "دور ۴" in header and "۱ موفق" in header and "بی‌پاسخ: gw2" in header
    assert "مهلت تمام شد" in header


def test_no_gas_without_gas_alert() -> None:
    alerts = ui.build_alerts(ui.read_state(_doc(), gateways=GW, alerts=[]))
    assert alerts == []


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
