# -*- coding: utf-8 -*-
"""منطق چند گیت‌وی: تجمیع RSSI، تخصیص مچ‌بند به گیت‌وی، هیسترزیس، شمارش جابه‌جایی،
نقشهٔ وزنی و برچسب دقت. بدون UI و بدون MQTT؛ ورودی و خروجی ساده دارد تا تست واحد شود.

قواعد (تأییدشده):
  - هر مچ‌بند در هر دور فقط به یک گیت‌وی داده می‌شود.
  - گیت‌وی جدید باید حداقل HYSTERESIS_DB قوی‌تر باشد و HYSTERESIS_ROUNDS دور پشت‌سرهم
    تا تخصیص عوض شود.
  - هر گیت‌وی حداکثر cap مچ‌بند همزمان می‌گیرد.
  - جابه‌جایی: وقتی تعداد جابه‌جایی یک مچ‌بند به حد آستانه برسد، هشدار.
  - نقشه: وزن هر گیت‌وی = 10^(RSSI/10) ÷ مجموع وزن گیت‌وی‌های دیده‌کننده.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

HYSTERESIS_DB = 6.0
HYSTERESIS_ROUNDS = 3
MOVE_ALERT_COUNT = 3
DEFAULT_RSSI_PERIOD_S = 10
MIN_RSSI_PERIOD_S = 1
DEFAULT_MAX_CONN = 10

REASON_NOT_SEEN = "not_seen"
REASON_NO_FREE_GATEWAY = "no_free_gateway"


def clamp_rssi_period(seconds: float | int | None) -> int:
    """دورهٔ گزارش RSSI؛ پیش‌فرض ۱۰ ثانیه و کمتر از ۱ ثانیه قبول نیست."""
    if seconds is None:
        return DEFAULT_RSSI_PERIOD_S
    value = int(seconds)
    if value < MIN_RSSI_PERIOD_S:
        raise ValueError(f"rssi period must be at least {MIN_RSSI_PERIOD_S} s")
    return value


def clamp_max_conn(requested: int | None, build_cap: int) -> int:
    """سقف اتصال هم‌زمان: درخواست برنامه، محدود به سقف بیلد گیت‌وی."""
    if build_cap < 1:
        raise ValueError("build cap must be at least 1")
    if requested is None:
        requested = DEFAULT_MAX_CONN
    return max(1, min(int(requested), build_cap))


def weight(rssi_dbm: float) -> float:
    """وزن خطی یک RSSI منفی (قوی‌تر = وزن بیشتر)."""
    return 10.0 ** (float(rssi_dbm) / 10.0)


@dataclass
class SampleBook:
    """نمونه‌های RSSI هر (گیت‌وی، مچ‌بند) در پنجرهٔ زمانی محدود."""

    window_s: float = 30.0
    _samples: dict = field(default_factory=dict)  # (gw, mac) -> [(t_s, rssi)]

    def add(self, gw: str, mac: str, rssi: float, t_s: float) -> None:
        key = (gw, mac)
        self._samples.setdefault(key, []).append((float(t_s), float(rssi)))

    def prune(self, now_s: float) -> None:
        cutoff = now_s - self.window_s
        for key in list(self._samples):
            kept = [s for s in self._samples[key] if s[0] >= cutoff]
            if kept:
                self._samples[key] = kept
            else:
                del self._samples[key]

    def median(self, gw: str, mac: str, now_s: float) -> float | None:
        """میانهٔ نمونه‌های تازهٔ داخل پنجره؛ اگر نمونه‌ای نباشد None."""
        cutoff = now_s - self.window_s
        values = [r for t, r in self._samples.get((gw, mac), []) if t >= cutoff]
        if not values:
            return None
        return float(statistics.median(values))

    def gateways_seeing(self, mac: str, now_s: float) -> dict[str, float]:
        """گیت‌وی‌هایی که این مچ‌بند را دیده‌اند، با میانهٔ RSSI شان."""
        out: dict[str, float] = {}
        for (gw, m) in list(self._samples):
            if m != mac:
                continue
            med = self.median(gw, m, now_s)
            if med is not None:
                out[gw] = med
        return out


@dataclass
class Assignment:
    by_band: dict[str, str] = field(default_factory=dict)  # mac -> gw
    unassigned: dict[str, str] = field(default_factory=dict)  # mac -> reason
    moves: list[str] = field(default_factory=list)  # macs که امروز جابه‌جا شدند


@dataclass
class Assigner:
    """تخصیص هر دور؛ حالت بین دورها (گیت‌وی فعلی و دور پشت‌سرهم قوی‌تر) را نگه می‌دارد."""

    cap: int = DEFAULT_MAX_CONN
    hysteresis_db: float = HYSTERESIS_DB
    hysteresis_rounds: int = HYSTERESIS_ROUNDS
    current: dict = field(default_factory=dict)  # mac -> gw
    streak: dict = field(default_factory=dict)  # mac -> (candidate_gw, rounds)
    locked: set = field(default_factory=set)  # مچ‌بندهایی که الان اندازه‌گیری می‌شوند

    def assign(self, macs: list[str], medians: dict[str, dict[str, float]],
               busy_gateways: dict[str, int] | None = None) -> Assignment:
        """medians: mac -> {gw: rssi}. macs ترتیب را تعیین می‌کند (قوی‌ترین اول نیست)."""
        result = Assignment()
        load: dict[str, int] = dict(busy_gateways or {})
        for mac in macs:
            seen = medians.get(mac, {})
            if not seen:
                result.unassigned[mac] = REASON_NOT_SEEN
                self.streak.pop(mac, None)
                continue
            ranked = sorted(seen.items(), key=lambda kv: kv[1], reverse=True)
            if mac in self.locked and mac in self.current and self.current[mac] in seen:
                gw = self.current[mac]  # در حین اندازه‌گیری تخصیص عوض نمی‌شود
            else:
                gw = self._choose(mac, ranked, load)
            if gw is None:
                result.unassigned[mac] = REASON_NO_FREE_GATEWAY
                continue
            load[gw] = load.get(gw, 0) + 1
            previous = self.current.get(mac)
            if previous is not None and previous != gw:
                result.moves.append(mac)
            self.current[mac] = gw
            result.by_band[mac] = gw
        return result

    def _choose(self, mac: str, ranked: list, load: dict[str, int]):
        free = [(gw, r) for gw, r in ranked if load.get(gw, 0) < self.cap]
        if not free:
            return None
        best_gw, best_rssi = free[0]
        current = self.current.get(mac)
        if current is None or current not in dict(free):
            self.streak.pop(mac, None)
            return best_gw
        current_rssi = dict(free)[current]
        if best_gw == current:
            self.streak.pop(mac, None)
            return current
        if best_rssi - current_rssi < self.hysteresis_db:
            self.streak.pop(mac, None)
            return current
        cand, rounds = self.streak.get(mac, (None, 0))
        rounds = rounds + 1 if cand == best_gw else 1
        if rounds >= self.hysteresis_rounds:
            self.streak.pop(mac, None)
            return best_gw
        self.streak[mac] = (best_gw, rounds)
        return current

    def lock(self, macs: list[str]) -> None:
        self.locked.update(macs)

    def unlock(self, macs: list[str]) -> None:
        for mac in macs:
            self.locked.discard(mac)


@dataclass
class MoveCounter:
    """شمارش جابه‌جایی هر مچ‌بند؛ وقتی به حد برسد هشدار می‌دهد."""

    threshold: int = MOVE_ALERT_COUNT
    counts: dict = field(default_factory=dict)
    alerted: set = field(default_factory=set)

    def record(self, moved_macs: list[str]) -> list[str]:
        """برمی‌گرداند: مچ‌بندهایی که همین حالا به حد هشدار رسیدند."""
        fresh_alerts = []
        for mac in moved_macs:
            self.counts[mac] = self.counts.get(mac, 0) + 1
            if self.counts[mac] >= self.threshold and mac not in self.alerted:
                self.alerted.add(mac)
                fresh_alerts.append(mac)
        return fresh_alerts

    def reset(self) -> None:
        self.counts.clear()
        self.alerted.clear()


def position_estimate(sightings: dict[str, tuple[float, tuple[float, float]]],
                      last_known: tuple[float, float] | None = None,
                      last_known_at_s: float | None = None) -> dict:
    """sightings: gw -> (rssi, (x, y)) فقط برای گیت‌وی‌هایی که مچ‌بند را دیده‌اند.

    خروجی: {"pos": (x, y) | None, "quality": "ok" | "low" | "stale" | "none", "at_s": ...}
    """
    if not sightings:
        if last_known is None:
            return {"pos": None, "quality": "none", "at_s": None}
        return {"pos": last_known, "quality": "stale", "at_s": last_known_at_s}
    weights = {gw: weight(r) for gw, (r, _) in sightings.items()}
    total = sum(weights.values())
    x = sum(weights[gw] / total * sightings[gw][1][0] for gw in sightings)
    y = sum(weights[gw] / total * sightings[gw][1][1] for gw in sightings)
    quality = "low" if len(sightings) == 1 else "ok"
    return {"pos": (x, y), "quality": quality, "at_s": None}
