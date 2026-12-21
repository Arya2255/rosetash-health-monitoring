"""قفل موقت مچ‌بند روی گیت‌وی (lease) برای اندازه‌گیری سلامت.

هر مچ‌بند در یک زمان فقط یک گیت‌وی مالک دارد که اندازه‌گیری را انجام می‌دهد:
  - مالک = گیت‌وی با بیشترین RSSI که ظرفیت آزاد دارد
  - مالک فعلی تا وقتی نگه داشته می‌شود که مچ‌بند را ببیند (TTL)
  - گیت‌وی دیگر فقط وقتی جای مالک را می‌گیرد که RSSI‌اش حداقل HYSTERESIS_DB بهتر باشد
    و این برتری HOLD_S ثانیه پیاپی ادامه داشته باشد (جلوگیری از پرش)
  - هر گیت‌وی حداکثر MAX_PER_GATEWAY مچ‌بند دارد (سقف اتصال BLE فرم‌ور)

ورودی: candidates = {mac: [(gw, rssi, seen_at), ...]} فقط از گیت‌وی‌های نصب‌شده و آنلاین.
خروجی: {mac: gw} برای مچ‌بندهایی که مالک دارند.
وضعیت فقط در حافظهٔ پل است؛ با ری‌استارت پل از نو ساخته می‌شود.
"""
from __future__ import annotations

HYSTERESIS_DB = 8
HOLD_S = 10
TTL_S = 30
MAX_PER_GATEWAY = 3

# مقادیر قابل تنظیم توسط کاربر (تنظیمات → قواعد مالکیت مچ‌بند)
LEASE_DEFAULTS = {"hysteresis_db": HYSTERESIS_DB, "hold_s": HOLD_S, "ttl_s": TTL_S}
LEASE_LIMITS = {"hysteresis_db": (0, 20), "hold_s": (1, 120), "ttl_s": (5, 600)}


def normalize_lease_settings(raw) -> tuple[dict | None, str]:
    """اعتبارسنجی مقادیر کاربر برای مالکیت/جابه‌جایی. برمی‌گرداند (params, error)."""
    if not isinstance(raw, dict):
        return None, "invalid lease settings"
    out = {}
    for key, (low, high) in LEASE_LIMITS.items():
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            return None, f"invalid lease setting: {key}"
        out[key] = value
    return out, ""


class LeaseTable:
    def __init__(self, *, hysteresis_db=HYSTERESIS_DB, hold_s=HOLD_S,
                 ttl_s=TTL_S, capacity=MAX_PER_GATEWAY):
        self.hysteresis_db = hysteresis_db
        self.hold_s = hold_s
        self.ttl_s = ttl_s
        self.capacity = capacity
        self._owner: dict[str, dict] = {}      # mac -> {"gw", "seen"}
        self._challenge: dict[str, dict] = {}  # mac -> {"gw", "since"}

    @staticmethod
    def _ranked(rows):
        return sorted(rows, key=lambda r: (-r[1], r[0]))

    def owners(self) -> dict:
        """مالک فعلی هر مچ‌بند و زمان واگذاری آن (فقط خواندنی)."""
        return {mac: {"gw": o["gw"], "since": o.get("since"), "seen": o.get("seen")}
                for mac, o in self._owner.items()}

    def assign(self, now: float, candidates: dict) -> dict:
        loads: dict[str, int] = {}
        result: dict[str, str] = {}
        # ۱) مالک‌های فعلی: بمانند اگر هنوز دیده می‌شوند
        for mac in sorted(self._owner):
            rows = candidates.get(mac) or []
            owner = self._owner[mac]
            own = [r for r in rows if r[0] == owner["gw"]]
            if own:
                owner["seen"] = max(r[2] for r in own)
            if not own or now - owner["seen"] > self.ttl_s:
                self._owner.pop(mac, None)
                self._challenge.pop(mac, None)
                continue
            result[mac] = owner["gw"]
            loads[owner["gw"]] = loads.get(owner["gw"], 0) + 1
        # ۲) جابه‌جایی فقط با هیسترزیس و نگهداشت زمانی
        for mac in sorted(result):
            rows = self._ranked(candidates.get(mac) or [])
            owner_gw = result[mac]
            owner_rssi = max(r[1] for r in rows if r[0] == owner_gw)
            top = rows[0]
            better = (top[0] != owner_gw and top[1] >= owner_rssi + self.hysteresis_db
                      and loads.get(top[0], 0) < self.capacity)
            if not better:
                self._challenge.pop(mac, None)
                continue
            ch = self._challenge.get(mac)
            if not ch or ch["gw"] != top[0]:
                self._challenge[mac] = {"gw": top[0], "since": now}
                continue
            if now - ch["since"] >= self.hold_s:
                loads[owner_gw] -= 1
                loads[top[0]] = loads.get(top[0], 0) + 1
                result[mac] = top[0]
                self._owner[mac] = {"gw": top[0], "seen": top[2], "since": now}
                self._challenge.pop(mac, None)
        # ۳) مچ‌بندهای بدون مالک: بهترین گیت‌وی با ظرفیت آزاد
        for mac in sorted(candidates):
            if mac in result:
                continue
            for gw, rssi, seen_at in self._ranked(candidates[mac] or []):
                if loads.get(gw, 0) < self.capacity:
                    self._owner[mac] = {"gw": gw, "seen": seen_at, "since": now}
                    result[mac] = gw
                    loads[gw] = loads.get(gw, 0) + 1
                    break
        return result
