# -*- coding: utf-8 -*-
"""تست واحد منطق نمایش چند گیت‌وی (بدون flet و بدون پل).

اجرا: python tests/test_multi_gateway_ui.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import multi_gateway_ui as ui  # noqa: E402

MAC1 = "aa:bb:cc:dd:ee:01"
MAC2 = "aa:bb:cc:dd:ee:02"


def test_parse_settings_defaults_and_valid() -> None:
    values, notes, err = ui.parse_settings("10", "10", "3", build_cap=10)
    assert err is None and notes == []
    assert values == {"rssi_period_s": 10, "max_conn": 10, "move_alert_count": 3}


def test_parse_settings_rejects_bad_input() -> None:
    assert ui.parse_settings("abc", "10", "3")[2]
    assert ui.parse_settings("0", "10", "3")[2] == "دوره RSSI کمتر از ۱ ثانیه قبول نیست"
    assert ui.parse_settings("10", "x", "3")[2]
    assert ui.parse_settings("10", "10", "0")[2]
    values, notes, err = ui.parse_settings("", "10", "3")
    assert values is None and err


def test_parse_settings_clamps_period_and_moves() -> None:
    values, notes, err = ui.parse_settings("9999", "10", "99")
    assert err is None
    assert values["rssi_period_s"] == ui.RSSI_PERIOD_MAX_S
    assert values["move_alert_count"] == ui.MOVE_ALERT_MAX
    assert len(notes) == 2


def test_parse_settings_caps_connections_to_build() -> None:
    values, notes, err = ui.parse_settings("10", "10", "3", build_cap=3)
    assert err is None
    assert values["max_conn"] == 3
    assert any("سقف اتصال" in n for n in notes)


def test_map_points_single_gateway_is_low_quality() -> None:
    state = ui.read_state({
        "ok": True, "now_s": 100.0,
        "settings": {"rssi_period_s": 10},
        "gateways": [{"gw": "gw-a", "x": 0.2, "y": 0.3}],
        "bands": [MAC1],
        "samples": [{"gw": "gw-a", "mac": MAC1, "rssi": -60, "t_s": 99.0}],
    })
    pts = ui.map_points(state)
    assert pts[0]["quality"] == "low"
    assert pts[0]["label"] == "دقت کم"
    assert pts[0]["pos"] == (0.2, 0.3)


def test_map_points_two_gateways_weighted_average() -> None:
    # وزن = 10^(RSSI/10): -60 و -70 دی‌بی‌ام؛ میانگین وزنی باید بین دو نقطه و به سمت قوی‌تر باشد
    state = ui.read_state({
        "ok": True, "now_s": 100.0,
        "settings": {"rssi_period_s": 10},
        "gateways": [{"gw": "gw-a", "x": 0.0, "y": 0.0}, {"gw": "gw-b", "x": 1.0, "y": 1.0}],
        "bands": [MAC1],
        "samples": [
            {"gw": "gw-a", "mac": MAC1, "rssi": -60, "t_s": 99.0},
            {"gw": "gw-b", "mac": MAC1, "rssi": -70, "t_s": 99.0},
        ],
    })
    pts = ui.map_points(state)
    assert pts[0]["quality"] == "ok" and pts[0]["label"] == "دقت خوب"
    x, y = pts[0]["pos"]
    # gw-a (0,0) قوی‌تر است؛ وزن gw-b (1,1) سهم x و y را می‌دهد
    expected = 10 ** (-70 / 10) / (10 ** (-60 / 10) + 10 ** (-70 / 10))
    assert abs(x - expected) < 1e-9 and abs(y - expected) < 1e-9
    assert x < 0.5  # به سمت gw-a (قوی‌تر) کشیده شده


def test_map_points_stale_and_none() -> None:
    state = ui.read_state({
        "ok": True, "now_s": 500.0,
        "settings": {"rssi_period_s": 10},
        "gateways": [{"gw": "gw-a", "x": 0.2, "y": 0.3}],
        "bands": [MAC1, MAC2],
        "samples": [],
        "last_known": {MAC1: {"x": 0.5, "y": 0.5, "at_s": 400.0}},
    })
    by_mac = {p["mac"]: p for p in ui.map_points(state)}
    assert by_mac[MAC1]["quality"] == "stale" and by_mac[MAC1]["label"] == "قدیمی"
    assert by_mac[MAC1]["pos"] == (0.5, 0.5)
    assert by_mac[MAC2]["quality"] == "none" and by_mac[MAC2]["pos"] is None


def test_map_points_ignores_unknown_gateway() -> None:
    state = ui.read_state({
        "ok": True, "now_s": 100.0,
        "settings": {"rssi_period_s": 10},
        "gateways": [],  # gw-x موقعیت ندارد
        "bands": [MAC1],
        "samples": [{"gw": "gw-x", "mac": MAC1, "rssi": -50, "t_s": 99.0}],
    })
    assert ui.map_points(state)[0]["quality"] == "none"


def test_window_scales_with_period() -> None:
    assert ui.window_for_period(10) == 30.0
    assert ui.window_for_period(100) == 200.0


def test_alerts_cover_each_kind_and_gas_first() -> None:
    state = ui.read_state({
        "ok": True,
        "gas_detected": True,
        "round": {"round": 4, "bands": {MAC1: "not_worn", MAC2: "connect_failed"}},
        "unassigned": {MAC1: "not_seen"},
        "move_alerts": [MAC2],
        "settings": {"move_alert_count": 3},
    })
    alerts = ui.build_alerts(state)
    kinds = [a["kind"] for a in alerts]
    assert kinds[0] == "gas"
    assert {"not_seen", "not_worn", "connect_failed", "moved"} <= set(kinds)
    assert len(alerts) == 5


def test_alerts_empty_when_nothing_wrong() -> None:
    state = ui.read_state({"ok": True, "round": {"round": 1, "bands": {MAC1: "ok"}}})
    assert ui.build_alerts(state) == []


def test_round_rows_give_persian_reason_and_fallback() -> None:
    state = ui.read_state({
        "ok": True,
        "round": {"round": 7, "bands": {MAC1: "connection_lost", MAC2: "ok"}},
        "unassigned": {"aa:bb:cc:dd:ee:03": "no_free_gateway"},
    })
    rows = {r["mac"]: r for r in ui.round_rows(state)}
    assert rows[MAC1]["label"] == "اتصال وسط کار قطع شد"
    assert rows[MAC2]["ok"] is True
    assert rows["aa:bb:cc:dd:ee:03"]["label"] == "گیت‌وی آزاد نبود"
    state2 = ui.read_state({"ok": True, "round": {"round": 1, "bands": {MAC1: "weird_code"}}})
    assert ui.round_rows(state2)[0]["label"] == "weird_code"


def test_round_header_counts_and_missing() -> None:
    state = ui.read_state({"ok": True, "round": {
        "round": 7, "timed_out": True, "missing_gateways": ["gw-b"],
        "bands": {MAC1: "ok", MAC2: "not_worn"}}})
    text = ui.round_header(state)
    assert "دور ۷" in text and "۱ موفق" in text and "۱ ناموفق" in text
    assert "gw-b" in text and "مهلت تمام شد" in text
    assert ui.round_header(ui.read_state({"ok": True})) == "هنوز دوری ثبت نشده است"


def test_read_state_none_and_bad_samples() -> None:
    assert ui.read_state(None) is None
    assert ui.read_state({"ok": False}) is None
    state = ui.read_state({"ok": True, "samples": [
        {"gw": "a", "mac": MAC1, "rssi": "x", "t_s": 1}, {"gw": "a", "mac": MAC1,
                                                          "rssi": -50, "t_s": 2}]})
    assert len(state["samples"]) == 1
    assert state["settings"]["rssi_period_s"] == 10
    assert state["settings"]["max_conn"] == 10
    assert state["settings"]["move_alert_count"] == 3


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
