# -*- coding: utf-8 -*-
"""تست واحد منطق چند گیت‌وی (بدون سخت‌افزار).

اجرا: python tests/test_multi_gateway.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import multi_gateway as mg  # noqa: E402


def test_rssi_period_default_and_floor() -> None:
    assert mg.clamp_rssi_period(None) == 10
    assert mg.clamp_rssi_period(5) == 5
    assert mg.clamp_rssi_period(2) == 2
    try:
        mg.clamp_rssi_period(0.5)
    except ValueError:
        pass
    else:
        raise AssertionError("period below 1 s must be rejected")


def test_max_conn_clamped_to_build_cap() -> None:
    assert mg.clamp_max_conn(20, 10) == 10
    assert mg.clamp_max_conn(None, 10) == 9  # DEFAULT_MAX_CONN = 9 (hard ceiling)
    assert mg.clamp_max_conn(4, 10) == 4
    assert mg.clamp_max_conn(0, 10) == 1


def test_median_uses_only_fresh_samples() -> None:
    book = mg.SampleBook(window_s=30)
    book.add("gw1", "AA", -60, 0)
    book.add("gw1", "AA", -70, 10)
    book.add("gw1", "AA", -50, 20)
    assert book.median("gw1", "AA", 25) == -60.0
    # پنجرهٔ ۳۰ ثانیه‌ای در t=45 از ۱۵ شروع می‌شود: فقط نمونهٔ t=20 می‌ماند
    assert book.median("gw1", "AA", 45) == -50.0
    assert book.median("gw1", "AA", 100) is None


def test_one_gateway_per_band_and_cap_respected() -> None:
    assigner = mg.Assigner(cap=2)
    medians = {
        "M1": {"gw1": -50.0, "gw2": -70.0},
        "M2": {"gw1": -55.0},
        "M3": {"gw1": -60.0, "gw2": -65.0},
    }
    result = assigner.assign(["M1", "M2", "M3"], medians)
    assert result.by_band["M1"] == "gw1"
    assert result.by_band["M2"] == "gw1"
    # gw1 پر است (cap=2) پس M3 به gw2 می‌رود
    assert result.by_band["M3"] == "gw2"
    assert len(result.by_band) == 3  # هر مچ‌بند یک گیت‌وی


def test_unseen_band_is_reported_not_seen() -> None:
    assigner = mg.Assigner()
    result = assigner.assign(["M9"], {})
    assert result.unassigned == {"M9": mg.REASON_NOT_SEEN}
    assert result.by_band == {}


def test_hysteresis_needs_margin_and_three_rounds() -> None:
    assigner = mg.Assigner(hysteresis_db=6.0, hysteresis_rounds=3)
    first = assigner.assign(["M1"], {"M1": {"gw1": -70.0}})
    assert first.by_band["M1"] == "gw1"
    # gw2 فقط ۳ دسی‌بل قوی‌تر است: تخصیص عوض نمی‌شود
    for _ in range(5):
        r = assigner.assign(["M1"], {"M1": {"gw1": -70.0, "gw2": -67.0}})
        assert r.by_band["M1"] == "gw1"
    assert r.moves == []
    # ۸ دسی‌بل قوی‌تر: دور اول و دوم هنوز نه، دور سوم عوض می‌شود
    seen = {"M1": {"gw1": -70.0, "gw2": -62.0}}
    assert assigner.assign(["M1"], seen).by_band["M1"] == "gw1"
    assert assigner.assign(["M1"], seen).by_band["M1"] == "gw1"
    moved = assigner.assign(["M1"], seen)
    assert moved.by_band["M1"] == "gw2"
    assert moved.moves == ["M1"]


def test_no_reassignment_while_locked() -> None:
    assigner = mg.Assigner()
    assigner.assign(["M1"], {"M1": {"gw1": -70.0}})
    assigner.lock(["M1"])
    r = assigner.assign(["M1"], {"M1": {"gw1": -90.0, "gw2": -40.0}})
    assert r.by_band["M1"] == "gw1"
    assert r.moves == []
    assigner.unlock(["M1"])


def test_move_alert_at_threshold_once() -> None:
    counter = mg.MoveCounter(threshold=3)
    assert counter.record(["M1"]) == []
    assert counter.record(["M1"]) == []
    assert counter.record(["M1"]) == ["M1"]
    # بعد از هشدار دوباره همان مچ‌بند هشدار تازه نمی‌دهد
    assert counter.record(["M1"]) == []


def test_weighted_position_and_quality() -> None:
    both = mg.position_estimate({
        "gw1": (-60.0, (0.0, 0.0)),
        "gw2": (-70.0, (10.0, 0.0)),
    })
    assert both["quality"] == "ok"
    x, y = both["pos"]
    assert 0.0 < x < 5.0 and abs(y) < 1e-9  # نزدیک‌تر به gw1
    weights = [mg.weight(-60.0), mg.weight(-70.0)]
    expected_x = 10.0 * weights[1] / sum(weights)
    assert abs(x - expected_x) < 1e-9

    single = mg.position_estimate({"gw1": (-60.0, (3.0, 4.0))})
    assert single["quality"] == "low"
    assert single["pos"] == (3.0, 4.0)


def test_no_sighting_is_stale_or_none() -> None:
    stale = mg.position_estimate({}, last_known=(1.0, 2.0), last_known_at_s=100.0)
    assert stale == {"pos": (1.0, 2.0), "quality": "stale", "at_s": 100.0}
    none = mg.position_estimate({})
    assert none["quality"] == "none" and none["pos"] is None


def test_assign_payload_shape_and_validation() -> None:
    doc = mg.assign_payload(4, ["aa:bb:cc:dd:ee:01"], 300)
    assert doc == {"v": 1, "round": 4, "valid_s": 300, "macs": ["aa:bb:cc:dd:ee:01"]}
    for bad_mac in ["AA:BB:CC:DD:EE:01", "aa-bb-cc-dd-ee-01", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:0g"]:
        try:
            mg.assign_payload(1, [bad_mac], 60)
        except ValueError:
            pass
        else:
            raise AssertionError(f"bad mac accepted: {bad_mac}")
    for bad_valid in [0, 601]:
        try:
            mg.assign_payload(1, [], bad_valid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"valid_s {bad_valid} accepted")
    try:
        mg.assign_payload(1, ["aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:01"], 60)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate mac accepted")


def test_plan_round_gives_each_band_to_one_gateway() -> None:
    medians = {
        "aa:bb:cc:dd:ee:01": {"gw1": -50.0, "gw2": -70.0},
        "aa:bb:cc:dd:ee:02": {"gw2": -60.0},
        "aa:bb:cc:dd:ee:03": {"gw1": -55.0, "gw2": -57.0},
        "aa:bb:cc:dd:ee:04": {"gw9": -40.0},  # gw9 is not in this site: ignored
    }
    plan = mg.plan_round(medians, ["gw1", "gw2"], cap=10)
    flat = [m for macs in plan.values() for m in macs]
    assert sorted(flat) == ["aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:02", "aa:bb:cc:dd:ee:03"]
    assert len(flat) == len(set(flat))
    assert "aa:bb:cc:dd:ee:01" in plan["gw1"]
    assert "aa:bb:cc:dd:ee:02" in plan["gw2"]


def test_plan_round_respects_gateway_cap() -> None:
    medians = {f"aa:bb:cc:dd:ee:{i:02x}": {"gw1": -60.0} for i in range(1, 5)}
    plan = mg.plan_round(medians, ["gw1"], cap=2)
    assert len(plan["gw1"]) == 2  # the other two stay unassigned this round


def test_round_collector_closes_when_all_reply() -> None:
    rc = mg.RoundCollector(round_no=3, gateways=["gw1", "gw2"], started_s=0, deadline_s=60)
    assert rc.record(3, "gw1", {"aa:bb:cc:dd:ee:01": "ok"}, 10)
    assert not rc.closed(10)
    assert rc.record(3, "gw2", {"aa:bb:cc:dd:ee:02": "connect_failed"}, 12)
    assert rc.closed(12)
    s = rc.summary(12)
    assert s["missing_gateways"] == [] and s["timed_out"] is False
    assert s["bands"] == {"aa:bb:cc:dd:ee:01": "ok", "aa:bb:cc:dd:ee:02": "connect_failed"}
    assert s["outcome_counts"] == {"ok": 1, "connect_failed": 1}


def test_round_collector_deadline_and_stale_replies() -> None:
    rc = mg.RoundCollector(round_no=3, gateways=["gw1", "gw2"], started_s=0, deadline_s=60)
    assert not rc.record(2, "gw1", {}, 5)          # other round
    assert not rc.record(3, "gw9", {}, 5)          # unknown gateway
    assert rc.record(3, "gw1", {"aa:bb:cc:dd:ee:01": "ok"}, 59)
    assert not rc.record(3, "gw1", {}, 59)         # duplicate reply
    assert not rc.closed(59)
    assert rc.closed(60)                           # deadline reached, gw2 silent
    assert not rc.record(3, "gw2", {"aa:bb:cc:dd:ee:02": "ok"}, 61)  # too late
    s = rc.summary(60)
    assert s["timed_out"] is True and s["missing_gateways"] == ["gw2"]
    assert s["bands"] == {"aa:bb:cc:dd:ee:01": "ok"}


def test_round_collector_prefers_ok_across_gateways() -> None:
    rc = mg.RoundCollector(round_no=1, gateways=["gw1", "gw2"], started_s=0, deadline_s=60)
    rc.record(1, "gw1", {"aa:bb:cc:dd:ee:01": "connect_failed"}, 5)
    rc.record(1, "gw2", {"aa:bb:cc:dd:ee:01": "ok"}, 6)
    assert rc.summary(6)["bands"]["aa:bb:cc:dd:ee:01"] == "ok"


def main() -> None:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"OK - {len(tests)} multi-gateway tests passed")


if __name__ == "__main__":
    main()
