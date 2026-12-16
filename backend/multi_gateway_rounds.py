# -*- coding: utf-8 -*-
"""منطق دور چند گیت‌وی در پل: تنظیمات، نمونه‌های RSSI، تخصیص هر دور و جمع‌بندی.

این ماژول بدون پایگاه داده و بدون MQTT است؛ bridge.py ورودی‌ها را می‌دهد و پیام‌ها را می‌فرستد.
منطق تخصیص و جمع‌بندی از src/multi_gateway.py می‌آید تا برنامه و پل یک قاعده داشته باشند.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import multi_gateway as mg

# باید با kBuildMaxConn در firmware/gateway/config.h یکی باشد.
FIRMWARE_BUILD_MAX_CONN = 9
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


# ──────────────────────────────────────────────────────────────────────
# RoundPlanner: predicts how many rounds needed and plans assignments
# ──────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class PlannedAssignment:
    round: int
    status: str  # "planned" | "in_progress" | "done"
    assignments: dict[str, list[str]]  # gw -> [mac, ...]
    unassigned: dict[str, str]  # mac -> reason
    unassigned_count: int


@dataclass(frozen=True)
class RoundPlan:
    current_round: int
    total_rounds_needed: int
    rounds_remaining: int
    capacity_per_round: int
    total_wristbands: int
    plan: list[PlannedAssignment]
    prediction_basis: str
    note: str


class RoundPlanner:
    """Computes how many rounds are needed to cover all visible wristbands
    and predicts the assignment for each future round based on current RSSI."""

    def __init__(self, gateways: list[str], max_conn_per_gw: int = 9):
        self.gateways = sorted(set(gateways))
        self.max_conn_per_gw = max_conn_per_gw

    def calculate_plan(self, samples: list[dict], wristbands: list[str],
                       current_round: int = 0, active_round: dict | None = None) -> RoundPlan:
        """Calculate round plan based on current RSSI samples.

        Args:
            samples: list of {"gw", "mac", "rssi", "t_s"}
            wristbands: list of MAC strings that should be monitored
            current_round: current round number (0 = no round started)
            active_round: if a round is in progress, its assignment dict

        Returns:
            RoundPlan with predicted rounds and assignments
        """
        if not self.gateways:
            return RoundPlan(
                current_round=current_round,
                total_rounds_needed=0,
                rounds_remaining=0,
                capacity_per_round=0,
                total_wristbands=0,
                plan=[],
                prediction_basis="no_gateways",
                note="No gateways configured"
            )

        capacity_per_round = len(self.gateways) * self.max_conn_per_gw
        if capacity_per_round == 0:
            return RoundPlan(
                current_round=current_round,
                total_rounds_needed=0,
                rounds_remaining=0,
                capacity_per_round=0,
                total_wristbands=len(wristbands),
                plan=[],
                prediction_basis="zero_capacity",
                note="Zero connection capacity"
            )

        # Build medians from current samples
        from multi_gateway import canonical_mac
        medians: dict[str, dict[str, float]] = {}
        for mac in sorted({m for m in wristbands if canonical_mac(m)}):
            seen: dict[str, list[float]] = {gw: [] for gw in self.gateways}
            for s in samples:
                if s.get("mac") == mac and s.get("gw") in self.gateways:
                    rssi = s.get("rssi")
                    if isinstance(rssi, (int, float)):
                        seen[s["gw"]].append(float(rssi))
            med = {}
            for gw, vals in seen.items():
                if vals:
                    vals.sort()
                    med[gw] = vals[len(vals) // 2]
            if med:
                medians[mac] = med

        # Assign for current/in-progress round
        if active_round and active_round.get("assignment"):
            # Use active round's assignment as round 1
            current_assignment = active_round["assignment"]
            current_unassigned = active_round.get("unassigned", {})
        else:
            # Predict current round assignment
            from multi_gateway import Assigner
            assigner = Assigner(cap=self.max_conn_per_gw, hysteresis_db=6.0)
            result = assigner.assign(sorted(medians), medians)
            current_assignment = {gw: list(macs) for gw, macs in result.by_band.items()}
            current_unassigned = dict(result.unassigned)

        all_assigned = set()
        for macs in current_assignment.values():
            all_assigned.update(macs)

        # Remaining wristbands that need future rounds
        remaining = [m for m in sorted(wristbands) if canonical_mac(m) and m not in all_assigned
                     and m not in current_unassigned]

        # Build plan
        plan: list[PlannedAssignment] = []

        # Round 1 (current or in-progress)
        round1_status = "in_progress" if active_round else "planned"
        plan.append(PlannedAssignment(
            round=current_round or 1,
            status=round1_status,
            assignments=current_assignment,
            unassigned=current_unassigned,
            unassigned_count=len(current_unassigned)
        ))

        # Future rounds
        round_no = (current_round or 1) + 1
        while remaining and round_no <= 10:  # cap at 10 rounds for safety
            # For future rounds, use same medians (prediction basis)
            # But exclude already assigned in previous planned rounds
            future_medians = {m: medians[m] for m in remaining if m in medians}
            if future_medians:
                assigner = Assigner(cap=self.max_conn_per_gw, hysteresis_db=6.0)
                result = assigner.assign(sorted(future_medians), future_medians)
                assignment = {gw: list(macs) for gw, macs in result.by_band.items()}
                unassigned = dict(result.unassigned)
                for macs in assignment.values():
                    for m in macs:
                        if m in remaining:
                            remaining.remove(m)
                for m in unassigned:
                    if m in remaining:
                        remaining.remove(m)
            else:
                # No medians for remaining -> they will be unassigned (no_slot)
                assignment = {gw: [] for gw in self.gateways}
                unassigned = {m: "no_slot" for m in remaining}
                remaining = []

            plan.append(PlannedAssignment(
                round=round_no,
                status="planned",
                assignments=assignment,
                unassigned=unassigned,
                unassigned_count=len(unassigned)
            ))
            round_no += 1

        total_rounds_needed = len(plan)
        if remaining:
            total_rounds_needed += len(remaining) // capacity_per_round + (1 if len(remaining) % capacity_per_round else 0)

        rounds_remaining = max(0, total_rounds_needed - 1)

        return RoundPlan(
            current_round=current_round or 1,
            total_rounds_needed=total_rounds_needed,
            rounds_remaining=rounds_remaining,
            capacity_per_round=capacity_per_round,
            total_wristbands=len(wristbands),
            plan=plan,
            prediction_basis="current_rssi_samples",
            note="پیش‌بینی بر اساس RSSI فعلی؛ ممکن است در اجرا تغییر کند"
        )
