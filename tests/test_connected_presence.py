# -*- coding: utf-8 -*-
"""مچ‌بندی که گیت‌وی به آن وصل است نباید پس از ۶۰ ثانیه «قطع اتصال» شود.

بدون مچ‌بند واقعی: پیام‌های presence گیت‌وی را به ترتیب زمان پخش می‌کنیم.
    python3 tests/test_connected_presence.py
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import bridge  # noqa: E402

GW = "gw-test-conn"
MAC = "f3:b6:d6:b7:47:d7"
OTHER = "aa:bb:cc:dd:ee:02"


def fresh_db():
    d = tempfile.mkdtemp(prefix="conn-presence-")
    bridge.DB_PATH = os.path.join(d, "live.db")
    bridge.PHOTOS_DIR = os.path.join(d, "photos")


def setup_worker(t0):
    bridge.upsert_employee({"mac": MAC, "name": "کارکن آزمایشی"})
    sched = {k: [{"start": "00:00", "end": "23:59"}] for k in ["sat", "sun", "mon", "tue", "wed", "thu", "fri"]}
    with bridge._lock:
        bridge.db().execute("UPDATE employees SET weekly_schedule=?, schedule_updated_at=? WHERE mac=?",
                            (json.dumps(sched), t0 - 1000, MAC))
        bridge.db().commit()


def presence(t, bands, connected=None):
    doc = {"gw": GW, "ts": int(t), "bands": bands, "n": len(bands)}
    if connected:
        doc["connected_mac"] = connected
        doc["advertising_gap"] = True
    bridge.ingest(f"roztash/{GW}/presence", json.dumps(doc), recv_ts=t)


def status_at(t):
    snap = bridge.snapshot(now=t)
    row = next(e for e in snap["employees"] if e["mac"] == MAC)
    return row["present"], row["status"]


def main() -> None:
    fresh_db()
    t0 = time.time() + 5  # the monitoring data floor is the real save time
    setup_worker(t0)
    bridge.ingest(f"roztash/{GW}/status", json.dumps({"gw": GW, "online": True, "fw": "0.5.8"}), recv_ts=t0)

    # 1) connected band keeps presence across the whole job (> PRESENCE_TTL)
    for t in range(0, 131):
        if t <= 20 and t % 10 == 0:
            presence(t0 + t, [{"mac": MAC, "rssi": -70, "age_ms": 500}])
        if 40 <= t <= 120 and t % 10 == 0:
            presence(t0 + t, [], connected=MAC)
        if t in (45, 75, 110):
            present, status = status_at(t0 + t)
            assert present is True and status == "ok", f"t+{t}: connected band shown as {status}"
    print("PASS - connected band stays present through a 90 s job")

    # 2) regression: after the job the band is gone and not connected -> off after TTL
    t_end = t0 + 130
    present, status = status_at(t_end + 61)
    assert present is False and status == "off", "band that stopped advertising must go off after TTL"
    print("PASS - non-connected absent band still goes off after TTL")

    # 3) connected_mac for a band never seen by this gateway must not create a presence row
    presence(t_end + 70, [], connected=OTHER)
    n = bridge.db().execute("SELECT COUNT(*) FROM bands WHERE mac=?", (OTHER,)).fetchone()[0]
    assert n == 0, "connected_mac must only refresh an existing band row"
    print("PASS - connected_mac does not invent a band")

    print("connected presence tests PASSED")


if __name__ == "__main__":
    main()
