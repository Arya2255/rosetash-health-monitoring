import base64
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))

import bridge  # noqa: E402

fixture = tempfile.mkdtemp(prefix="photo-blob-check-")
bridge.DB_PATH = os.path.join(fixture, "live.db")
bridge.PHOTOS_DIR = os.path.join(fixture, "photos")

# Minimal valid 1x1 PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
MAC = "aa:bb:cc:dd:ee:01"
uri = "data:image/png;base64," + base64.b64encode(PNG).decode()

ok, err = bridge.upsert_employee({"mac": MAC, "name": "تست", "photo": uri})
assert ok, err

# 1) The BLOB column must hold the exact uploaded bytes
conn = sqlite3.connect(bridge.DB_PATH)
blob = conn.execute("SELECT photo_blob, photo FROM employees WHERE mac=?", (MAC,)).fetchone()
conn.close()
assert blob is not None, "no row"
assert blob[0] is not None, "photo_blob is NULL"
assert bytes(blob[0]) == PNG, "photo_blob bytes differ from upload"
print("BLOB stored:", len(blob[0]), "bytes, matches upload; photo file name =", blob[1])

# 2) Serving must come from the DB: delete the disk copy and read again
for name in os.listdir(bridge.PHOTOS_DIR):
    os.remove(os.path.join(bridge.PHOTOS_DIR, name))
got = bridge.get_photo(MAC)
assert got is not None and got[0] == PNG and got[1] == "image/png", got
print("get_photo served from DB after disk copy removed: OK")

# 3) Backfill: a legacy row with file only (NULL blob) gets copied in on startup
conn = sqlite3.connect(bridge.DB_PATH)
conn.execute("UPDATE employees SET photo_blob=NULL WHERE mac=?", (MAC,))
conn.commit()
conn.close()
os.makedirs(bridge.PHOTOS_DIR, exist_ok=True)
fname = blob[1]
with open(os.path.join(bridge.PHOTOS_DIR, fname), "wb") as fh:
    fh.write(PNG)
bridge._db = None  # force reopen -> runs ensure_schema + backfill
bridge.db()
conn = sqlite3.connect(bridge.DB_PATH)
back = conn.execute("SELECT photo_blob FROM employees WHERE mac=?", (MAC,)).fetchone()[0]
conn.close()
assert bytes(back) == PNG, "backfill did not copy bytes"
print("backfill copied legacy file into photo_blob: OK")

# 4) Delete clears the blob
ok, err = bridge.upsert_employee({"mac": MAC, "name": "تست", "photo": ""})
assert ok, err
conn = sqlite3.connect(bridge.DB_PATH)
cleared = conn.execute("SELECT photo_blob FROM employees WHERE mac=?", (MAC,)).fetchone()[0]
conn.close()
assert cleared in (None, b""), "blob not cleared"
print("delete cleared photo_blob: OK")
print("DB PHOTO CHECK PASSED")
