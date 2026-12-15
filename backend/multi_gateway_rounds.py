# -*- coding: utf-8 -*-
"""منطق دور چند گیت‌وی در پل: تنظیمات، نمونه‌های RSSI، تخصیص هر دور و جمع‌بندی.

این ماژول بدون پایگاه داده و بدون MQTT است؛ bridge.py ورودی‌ها را می‌دهد و پیام‌ها را می‌فرستد.
منطق تخصیص و جمع‌بندی از src/multi_gateway.py می‌آید تا برنامه و پل یک قاعده داشته باشند.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import multi_gateway as mg

# باید با kBuildMaxConn در firmware/gateway/config.h یکی باشد.
FIRMWARE_BUILD_MAX_CONN = 10
MAX_REQUEST_CONN = 10
SETTING_DEFAULTS = {
    "rssi_period_s": str(mg.DEFAULT_RSSI_PERIOD_S),
    "max_conn": str(mg.DEFAULT_MAX_CONN),
    "move_alert_count": str(mg.MOVE_ALERT_COUNT),
    "move_hysteresis_db": str(mg.HYSTERESIS_DB),
}
FIRMWARE_MAX_RSSI_PERIOD_S = 600
MIN_SAMPLE_WINDOW_S = 30.0
MAX_SAMPLE_AGE_MS = 60_000


def validate_settings(doc: dict) -> dict:
    """تنظیمات ورودی را بررسی و به نوع درست برمی‌گرداند؛ خطا ValueError می‌دهد."""

    def whole(key: str, low: int, high: int) -> int:
        value = doc.get(key)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer {low}..{high}")
        return value

    def number(key: str, low: float, high: float) -> float:
        value = doc.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ValueError(f"{key} must be a number {low}..{high}")
        return float(value)

    return {
        "rssi_period_s": whole("rssi_period_s", mg.MIN_RSSI_PERIOD_S, FIRMWARE_MAX_RSSI_PERIOD_S),
        "max_conn": whole("max_conn", 1, MAX_REQUEST_CONN),
        "move_alert_count": whole("move_alert_count", 1, 99),
        "move_hysteresis_db": number("move_hysteresis_db", 0.0, 30.0),
    }


@dataclass(frozen=True)
class Effective:
    rssi_period_s: int
    max_conn_requested: int
    max_conn: int  # پس از محدود شدن به سقف بیلد
    move_alert_count: int
    move_hysteresis_db: float


def effective_settings(stored: dict[str, str], build_cap: int = FIRMWARE_BUILD_MAX_CONN) -> Effective:
    """مقدارهای ذخیره‌شده (رشته) را به مقدار مؤثر تبدیل می‌کند."""
    merged = {**SETTING_DEFAULTS, **{k: v for k, v in stored.items() if k in SETTING_DEFAULTS}}
    requested = int(merged["max_conn"])
    return Effective(
        rssi_period_s=mg.clamp_rssi_period(int(merged["rssi_period_s"])),
        max_conn_requested=requested,
        max_conn=mg.clamp_max_conn(requested, build_cap),
        move_alert_count=int(merged["move_alert_count"]),
        move_hysteresis_db=float(merged["move_hysteresis_db"]),
    )


def firmware_settings(eff: Effective) -> dict:
    """فقط کلیدهایی که فرم‌ور می‌فهمد؛ بقیه (آستانه‌ها) در برنامه می‌مانند."""
    return {"rssi_period_s": eff.rssi_period_s, "max_conn": eff.max_conn}


def sample_window_s(eff: Effective) -> float:
    return max(MIN_SAMPLE_WINDOW_S, 3.0 * eff.rssi_period_s)


def health_outcome(doc: dict) -> str:
    """دلیل نتیجهٔ یک اندازه‌گیری از پیام health فرم‌ور."""
    reason = str(doc.get("reason") or "")
    if reason in ("", "none"):
        fail = str(doc.get("fail") or "")
        return "ok" if fail in ("", "none") else fail
    return reason


@dataclass
class _Round:
    number: int
    started_s: float
    deadline_s: float
    gateways: list[str]
    assignment: dict[str, list[str]]
    unassigned: dict[str, str]
    move_alerts: list[str]
    heard: dict[str, float] = field(default_factory=dict)
    outcomes: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class RoundRunner:
    """یک دور زنده: نمونه‌های RSSI، تخصیص، پاسخ گیت‌وی‌ها و جمع‌بندی در مهلت."""

    build_cap: int = FIRMWARE_BUILD_MAX_CONN
    book: mg.SampleBook = field(default_factory=mg.SampleBook)
    assigner: mg.Assigner = field(default_factory=mg.Assigner)
    moves: mg.MoveCounter = field(default_factory=mg.MoveCounter)
    round_no: int = 0
    active: _Round | None = None
    last_summary: dict | None = None

    def feed_presence(self, gw: str, samples, now_s: float, window_s: float | None = None) -> int:
        """نمونه‌های presence را به SampleBook می‌دهد؛ نمونه نامعتبر کنار گذاشته می‌شود."""
        if window_s is not None:
            self.book.window_s = window_s
        accepted = 0
        for s in samples if isinstance(samples, list) else []:
            if not isinstance(s, dict):
                continue
            mac, rssi, age = s.get("mac"), s.get("rssi"), s.get("age_ms")
            if not mg.canonical_mac(mac) or isinstance(rssi, bool) or not isinstance(rssi, (int, float)):
                continue
            if not -127 <= rssi < 0 or type(age) is not int or not 0 <= age <= MAX_SAMPLE_AGE_MS:
                continue
            self.book.add(gw, mac, float(rssi), now_s - age / 1000.0)
            accepted += 1
        self.book.prune(now_s)
        return accepted

    def start_round(self, now_s: float, macs: list[str], gateways: list[str],
                    eff: Effective, valid_s: int, deadline_s: float) -> dict:
        """دور جدید: هر مچ‌بند به یک گیت‌وی؛ فهرست هر گیت‌وی (حتی خالی) برای فرستادن."""
        if self.active is not None:
            raise RuntimeError("round still open")
        self.round_no += 1
        gateways = sorted(set(gateways))
        self.assigner.cap = eff.max_conn
        self.assigner.hysteresis_db = eff.move_hysteresis_db
        self.moves.threshold = eff.move_alert_count
        medians: dict[str, dict[str, float]] = {}
        for mac in sorted({m for m in macs if mg.canonical_mac(m)}):
            seen = {gw: self.book.median(gw, mac, now_s) for gw in gateways}
            medians[mac] = {gw: r for gw, r in seen.items() if r is not None}
        result = self.assigner.assign(sorted(medians), medians)
        per_gw: dict[str, list[str]] = {gw: [] for gw in gateways}
        for mac, gw in sorted(result.by_band.items()):
            per_gw[gw].append(mac)
        payloads = {gw: mg.assign_payload(self.round_no, per_gw[gw], valid_s) for gw in gateways}
        move_alerts = self.moves.record(result.moves)
        self.active = _Round(self.round_no, now_s, now_s + deadline_s, gateways, per_gw,
                             dict(result.unassigned), move_alerts)
        return {"round": self.round_no, "payloads": payloads, "assignment": per_gw,
                "unassigned": dict(result.unassigned), "moves": list(result.moves),
                "move_alerts": move_alerts}

    def note_heard(self, gw: str, now_s: float) -> None:
        """گیت‌وی در این دور پیامی فرستاده است (presence یا health)."""
        if self.active and gw in self.active.gateways and now_s <= self.active.deadline_s:
            self.active.heard[gw] = now_s

    def note_health(self, gw: str, mac: str, outcome: str, now_s: float) -> None:
        """نتیجهٔ یک مچ‌بند تخصیص‌شده به همین گیت‌وی؛ اندازه‌گیری دستی به این دور نمی‌آید."""
        r = self.active
        if r is None or gw not in r.gateways or now_s > r.deadline_s:
            return
        if mac not in r.assignment.get(gw, []):
            return
        r.heard[gw] = now_s
        r.outcomes.setdefault(gw, {})[mac] = outcome

    def finish_if_due(self, now_s: float) -> dict | None:
        """اگر مهلت دور رسیده، جمع‌بندی را برمی‌گرداند و دور را می‌بندد."""
        r = self.active
        if r is None or now_s < r.deadline_s:
            return None
        coll = mg.RoundCollector(round_no=r.number, gateways=r.gateways,
                                 started_s=r.started_s, deadline_s=r.deadline_s)
        silent = []
        for gw in r.gateways:
            if gw not in r.heard:
                silent.append(gw)
                continue
            outcomes = dict(r.outcomes.get(gw, {}))
            for mac in r.assignment.get(gw, []):
                outcomes.setdefault(mac, "unknown")  # تخصیص شد ولی نتیجه نرسید
            coll.record(r.number, gw, outcomes, r.deadline_s)
        summary = coll.summary(r.deadline_s)
        for gw in silent:
            for mac in r.assignment.get(gw, []):
                summary["bands"].setdefault(mac, "unknown")  # گیت‌وی ساکت: نتیجه‌ای نیست
        summary["bands"] = {**summary["bands"], **r.unassigned}
        summary["silent_gateways"] = silent
        summary["unassigned"] = dict(r.unassigned)
        summary["move_alerts"] = list(r.move_alerts)
        summary["assigned_counts"] = {gw: len(macs) for gw, macs in r.assignment.items()}
        summary["assignment"] = {gw: list(macs) for gw, macs in r.assignment.items()}
        self.last_summary = summary
        self.active = None
        return summary
