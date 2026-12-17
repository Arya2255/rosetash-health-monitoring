# -*- coding: utf-8 -*-
"""قفل موقت مچ‌بند: پایداری، هیسترزیس، سقف ظرفیت و انقضا.

اجرا: python tests/test_band_lease.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from band_lease import LeaseTable  # noqa: E402


def main() -> None:
    # ۱) یک گیت‌وی مالک می‌شود و نگه می‌دارد
    t = LeaseTable()
    assert t.assign(0, {"m1": [("gwA", -60, 0)]}) == {"m1": "gwA"}
    assert t.assign(5, {"m1": [("gwA", -62, 5)]}) == {"m1": "gwA"}

    # ۲) گیت‌وی بهتر ولی کمتر از هیسترزیس: مالک نمی‌شود
    t = LeaseTable()
    t.assign(0, {"m": [("A", -60, 0)]})
    cands = {"m": [("A", -60, 20), ("B", -55, 20)]}  # ۵ dB بهتر، هیسترزیس ۸
    assert t.assign(20, cands) == {"m": "A"}
    assert t.assign(40, cands) == {"m": "A"}

    # ۳) برتری کافی اما کمتر از نگهداشت: هنوز جابه‌جا نمی‌شود
    t = LeaseTable()
    t.assign(0, {"m": [("A", -60, 0)]})
    better = {"m": [("A", -70, 0), ("B", -60, 0)]}  # ۱۰ dB بهتر
    assert t.assign(1, better) == {"m": "A"}
    assert t.assign(8, {"m": [("A", -70, 8), ("B", -60, 8)]}) == {"m": "A"}
    # ۴) نگهداشت کامل شد: جابه‌جایی
    assert t.assign(12, {"m": [("A", -70, 12), ("B", -60, 12)]}) == {"m": "B"}

    # ۵) سقف ظرفیت: گیت‌وی چهارم مچ‌بند نمی‌گیرد
    t = LeaseTable()
    out = t.assign(0, {f"m{i}": [("A", -60, 0), ("B", -70, 0)] for i in range(4)})
    assert sorted(out.values()).count("A") == 3 and sorted(out.values()).count("B") == 1, out

    # ۶) انقضا: مالک ۳۰ ثانیه دیده نشود، مچ‌بند به گیت‌وی دیگر می‌رود
    t = LeaseTable()
    t.assign(0, {"m": [("A", -60, 0), ("B", -70, 0)]})
    assert t.assign(31, {"m": [("B", -70, 31)]}) == {"m": "B"}

    # ۷) مچ‌بندی که دیده نمی‌شود، قفل ندارد
    t = LeaseTable()
    t.assign(0, {"m": [("A", -60, 0)]})
    assert t.assign(50, {}) == {}

    # ۸) خروجی ترتیب ورودی را تغییر نمی‌دهد
    t1, t2 = LeaseTable(), LeaseTable()
    c = {f"m{i}": [("A", -60 - i, 0), ("B", -61 - i, 0)] for i in range(5)}
    assert t1.assign(0, c) == t2.assign(0, dict(reversed(list(c.items()))))
    print("OK - band lease checks passed")


def test_owner_of_reports_current_owner_and_expiry() -> None:
    t = LeaseTable()
    assert t.owner_of("m1") is None
    t.assign(0, {"m1": [("gwA", -60, 0)]})
    assert t.owner_of("m1", 5) == "gwA"
    assert t.owner_of("m1", 100) is None  # expired past TTL


if __name__ == "__main__":
    main()
    test_owner_of_reports_current_owner_and_expiry()
    print("owner_of checks passed")
