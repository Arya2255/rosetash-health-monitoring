# -*- coding: utf-8 -*-
"""تست منطق دور چند گیت‌وی در پل (بدون DB و MQTT).

اجرا: python tests/test_multi_gateway_rounds.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

import multi_gateway_rounds as mr  # noqa: E402

A = "aa:bb:cc:dd:ee:01"
B = "aa:bb:cc:dd:ee:02"
C = "aa:bb:cc:dd:ee:03"


def _eff(**stored):
    return mr.effective_settings(stored, build_cap=3)


def test_validate_settings_accepts_and_rejects():
    ok = mr.validate_settings({"rssi_period_s": 5, "max_conn": 10,
                               "move_alert_count": 3, "move_hysteresis_db": 6})
    assert ok == {"rssi_period_s": 5, "max_conn": 10, "move_alert_count": 3,
                  "move_hysteresis_db": 6.0}
    bad = [
        {"rssi_period_s": 0, "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": 6},
        {"rssi_period_s": 601, "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": 6},
        {"rssi_period_s": True, "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": 6},
        {"rssi_period_s": 5, "max_conn": 11, "move_alert_count": 3, "move_hysteresis_db": 6},
        {"rssi_period_s": 5, "max_conn": 10, "move_alert_count": 0, "move_hysteresis_db": 6},
        {"rssi_period_s": 5, "max_conn": 10, "move_alert_count": 3, "move_hysteresis_db": -1},
        {"rssi_period_s": 5, "max_conn": 10, "move_alert_count": 3},
    ]
    for doc in bad:
        try:
            mr.validate_settings(doc)
        except ValueError:
            continue
        raise AssertionError(f"accepted: {doc}")


def test_effective_settings_clamp_to_build_cap():
    eff = _eff(max_conn="10", rssi_period_s="5")
    assert eff.max_conn_requested == 10
    assert eff.max_conn == 3            # سقف بیلد فعلی
    assert eff.rssi_period_s == 5
    assert mr.firmware_settings(eff) == {"rssi_period_s": 5, "max_conn": 3}


def test_defaults_when_nothing_stored():
    eff = _eff()
    assert eff.rssi_period_s == 10 and eff.move_alert_count == 3
    assert eff.move_hysteresis_db == 6.0 and eff.max_conn == 3


def test_feed_presence_takes_only_valid_samples():
    r = mr.RoundRunner()
    n = r.feed_presence("gw1", [
        {"mac": A, "rssi": -60, "age_ms": 2000},
        {"mac": "AA:BB:CC:DD:EE:01", "rssi": -60, "age_ms": 0},   # حروف بزرگ
        {"mac": B, "rssi": 5, "age_ms": 0},                       # مثبت
        {"mac": B, "rssi": -60, "age_ms": -1},                    # منفی
        {"mac": B, "rssi": True, "age_ms": 0},                    # bool
        "not a dict",
    ], now_s=100.0, window_s=30.0)
    assert n == 1
    assert r.book.median("gw1", A, 100.0) == -60.0


def _runner_with(samples):
    """samples: [(gw, mac, rssi)] کنار هم در همین لحظه."""
    r = mr.RoundRunner()
    for gw, mac, rssi in samples:
        r.feed_presence(gw, [{"mac": mac, "rssi": rssi, "age_ms": 0}], 100.0, 30.0)
    return r


def test_start_round_gives_each_band_to_strongest_gateway():
    r = _runner_with([("gw1", A, -50), ("gw2", A, -80), ("gw1", B, -70), ("gw2", B, -55)])
    out = r.start_round(100.0, [A, B, C], ["gw1", "gw2"], _eff(), valid_s=600, deadline_s=600)
    assert out["assignment"] == {"gw1": [A], "gw2": [B]}
    assert out["unassigned"] == {C: "not_seen"}
    assert out["payloads"]["gw1"] == {"v": 1, "round": 1, "valid_s": 600, "macs": [A]}
    assert out["payloads"]["gw2"]["macs"] == [B]


def test_gateway_with_no_bands_gets_empty_list_to_clear_old_assignment():
    r = _runner_with([("gw1", A, -50)])
    out = r.start_round(100.0, [A], ["gw1", "gw2"], _eff(), valid_s=60, deadline_s=60)
    assert out["payloads"]["gw2"]["macs"] == []  # ارسال فهرست خالی لازم است
    assert out["payloads"]["gw2"]["valid_s"] == 60


def test_round_cannot_start_twice_and_numbers_increase():
    r = _runner_with([("gw1", A, -50)])
    first = r.start_round(100.0, [A], ["gw1"], _eff(), valid_s=60, deadline_s=60)
    try:
        r.start_round(101.0, [A], ["gw1"], _eff(), valid_s=60, deadline_s=60)
    except RuntimeError:
        pass
    else:
        raise AssertionError("second round started while one was open")
    assert first["round"] == 1
    r.finish_if_due(160.0)
    assert r.start_round(170.0, [A], ["gw1"], _eff(), valid_s=60, deadline_s=60)["round"] == 2


def test_health_outcome_mapping():
    assert mr.health_outcome({"fail": "none", "reason": "none"}) == "ok"
    assert mr.health_outcome({"fail": "none", "reason": "not_worn"}) == "not_worn"
    assert mr.health_outcome({"fail": "connect_failed", "reason": "connect_failed"}) == "connect_failed"
    assert mr.health_outcome({}) == "ok"


def test_only_assigned_band_outcomes_count_and_manual_is_ignored():
    r = _runner_with([("gw1", A, -50), ("gw1", B, -50)])
    r.start_round(100.0, [A], ["gw1"], _eff(), valid_s=60, deadline_s=60)
    r.note_health("gw1", B, "ok", 110.0)       # B is not assigned to gw1 this round
    r.note_health("gw1", A, "ok", 111.0)
    s = r.finish_if_due(160.0)
    assert s["bands"] == {A: "ok"}
    assert s["silent_gateways"] == []


def test_finish_closes_round_and_reports_silent_gateway_and_missing_result():
    r = _runner_with([("gw1", A, -50), ("gw2", B, -50)])
    r.start_round(100.0, [A, B], ["gw1", "gw2"], _eff(), valid_s=60, deadline_s=60)
    r.note_heard("gw1", 120.0)  # gw1 heard, no health for A
    assert r.finish_if_due(150.0) is None  # deadline not reached
    s = r.finish_if_due(160.0)
    assert s["silent_gateways"] == ["gw2"]
    assert s["bands"][A] == "unknown"
    assert s["bands"][B] == "unknown"
    assert s["timed_out"] is True
    assert r.active is None


def test_last_summary_carries_assignment_and_window_lists_fresh_samples():
    r = _runner_with([("gw1", A, -50), ("gw2", B, -60)])
    r.start_round(100.0, [A, B], ["gw1", "gw2"], _eff(), valid_s=60, deadline_s=60)
    r.note_heard("gw1", 110.0)
    r.note_heard("gw2", 110.0)
    s = r.finish_if_due(160.0)
    assert s["assignment"] == {"gw1": [A], "gw2": [B]}
    assert r.last_summary is s
    old = r.book.window(110.0)
    assert {(x["gw"], x["mac"]) for x in old} == {("gw1", A), ("gw2", B)}
    assert r.book.window(10_000.0) == []  # نمونه‌های قدیمی بیرون پنجره


def test_late_health_after_deadline_is_dropped():
    r = _runner_with([("gw1", A, -50)])
    r.start_round(100.0, [A], ["gw1"], _eff(), valid_s=60, deadline_s=60)
    r.note_health("gw1", A, "ok", 161.0)
    s = r.finish_if_due(160.0)
    assert s["bands"] == {A: "unknown"}


def test_move_is_reported_after_hysteresis_rounds():
    r = _runner_with([("gw1", A, -80), ("gw2", A, -40)])
    r.start_round(100.0, [A], ["gw1", "gw2"], _eff(), valid_s=60, deadline_s=60)
    r.finish_if_due(160.0)
    assert r.last_summary["assigned_counts"] == {"gw1": 0, "gw2": 1}
    # gw1 becomes clearly stronger; the move needs 3 rounds (hysteresis)
    moved_at = None
    for i in range(1, 5):
        t = 200.0 + i * 100.0
        r = _feed(r, [("gw1", A, -20), ("gw2", A, -70)], t)
        r.start_round(t, [A], ["gw1", "gw2"], _eff(), valid_s=60, deadline_s=60)
        r.finish_if_due(t + 60.0)
        if r.last_summary["assigned_counts"]["gw1"] == 1 and moved_at is None:
            moved_at = i
    assert moved_at == 3, moved_at


def _feed(r, samples, t):
    for gw, mac, rssi in samples:
        r.feed_presence(gw, [{"mac": mac, "rssi": rssi, "age_ms": 0}], t, 30.0)
    return r


def main() -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
    print(f"OK - {len(tests)} multi-gateway round tests passed")


if __name__ == "__main__":
    main()
