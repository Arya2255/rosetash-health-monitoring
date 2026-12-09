"""درخواست دما و رطوبت گیت‌وی (DHT11) — سیاست و همبستگی پاسخ.

این ماژول هیچ I/O ندارد. پل (bridge.py) فرمان را روی MQTT منتشر می‌کند و
گیت‌وی نتیجه را در پیام وضعیت یا پیام اختصاصی برمی‌گرداند. اینجا فقط
«درخواست فعال» نگه داشته می‌شود تا دو درخواست هم‌زمان روی یک گیت‌وی
با هم قاطی نشوند و تا پاسخ در مهلت مشخص برسد.

مهلت پیش‌فرض ۱۰ ثانیه است — هم‌قدر که فریم‌ور فرصت خواندن سنسور و
انتشار نتیجه دارد.
"""
from __future__ import annotations

import re
import uuid

_TTL_S = 10.0
_GW = re.compile(r"\A[a-z0-9][a-z0-9._-]{0,22}\Z")


def ensure_schema(connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS gateway_temp_measures(
          request_id TEXT PRIMARY KEY, gw TEXT NOT NULL, actor TEXT NOT NULL,
          status TEXT NOT NULL, temperature REAL, humidity REAL,
          detail TEXT NOT NULL DEFAULT '',
          created_at REAL NOT NULL, expires_at REAL NOT NULL, updated_at REAL NOT NULL)
    """)
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_gateway_temp_measures_active "
        "ON gateway_temp_measures(gw,status,expires_at)")


def expire(connection, now: float) -> None:
    connection.execute(
        "UPDATE gateway_temp_measures SET status='timeout',detail='response_timeout',"
        "updated_at=? WHERE status='pending' AND expires_at<=?", (now, now))


def create(connection, *, actor: str, gw: str, now: float):
    """یک درخواست اندازه‌گیری تازه می‌سازد — (ok، خطا، سند فرمان)."""
    gw = str(gw or "").strip().lower()
    if not _GW.fullmatch(gw):
        return False, "invalid gw", {}
    expire(connection, now)
    active = connection.execute(
        "SELECT request_id FROM gateway_temp_measures WHERE gw=? AND status='pending' LIMIT 1",
        (gw,)).fetchone()
    if active:
        return False, "gateway measure busy", {"request_id": active["request_id"]}
    connection.execute("DELETE FROM gateway_temp_measures WHERE created_at<?", (now - 86400,))
    request_id = "temp-" + uuid.uuid4().hex
    connection.execute(
        "INSERT INTO gateway_temp_measures(request_id,gw,actor,status,created_at,expires_at,updated_at) "
        "VALUES(?,?,?,'pending',?,?,?)",
        (request_id, gw, actor, now, now + _TTL_S, now))
    connection.commit()
    command = {"action": "measure_temp", "request_id": request_id, "ttl_s": int(_TTL_S)}
    return True, "", {"request_id": request_id, "gw": gw, "command": command}


def publish_failed(connection, request_id: str, now: float) -> None:
    connection.execute(
        "UPDATE gateway_temp_measures SET status='failed',detail='publish_failed',updated_at=? "
        "WHERE request_id=? AND status='pending'", (now, request_id))
    connection.commit()


def record_result(connection, gw: str, doc: dict, now: float) -> bool:
    """نتیجهٔ دما/رطوبت را فقط برای درخواست فعال همان گیت‌وی قبول می‌کند."""
    if not isinstance(doc, dict) or doc.get("replayed") is True:
        return False
    request_id = doc.get("request_id")
    if not isinstance(request_id, str) or not request_id.startswith("temp-"):
        return False
    row = connection.execute(
        "SELECT * FROM gateway_temp_measures WHERE request_id=? AND gw=? AND status='pending'",
        (request_id, gw)).fetchone()
    if row is None or now >= row["expires_at"]:
        return False
    temperature = doc.get("temperature")
    humidity = doc.get("humidity")
    if type(temperature) not in (int, float) or type(humidity) not in (int, float):
        return False
    temperature = round(float(temperature), 1)
    humidity = round(float(humidity), 1)
    if not (-40.0 <= temperature <= 80.0 and 0.0 <= humidity <= 100.0):
        return False
    connection.execute(
        "UPDATE gateway_temp_measures SET status='done',temperature=?,humidity=?,detail='',"
        "updated_at=? WHERE request_id=? AND status='pending'",
        (temperature, humidity, now, request_id))
    connection.commit()
    return True


def status(connection, request_id: str, now: float):
    """وضعیت یک درخواست — (ok، خطا، سند)."""
    expire(connection, now)
    connection.commit()
    row = connection.execute(
        "SELECT * FROM gateway_temp_measures WHERE request_id=?",
        (str(request_id or ""),)).fetchone()
    if row is None:
        return False, "not found", {}
    return True, "", {
        "request_id": row["request_id"], "gw": row["gw"], "status": row["status"],
        "temperature": row["temperature"], "humidity": row["humidity"],
        "detail": row["detail"],
    }
