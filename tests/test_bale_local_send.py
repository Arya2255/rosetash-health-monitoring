# -*- coding: utf-8 -*-
"""ارسال بله از مسیر واقعی کد (HTTP، JSON، لاگ) به یک API محلی ساختگی.

این تست به اینترنت یا ربات واقعی وصل نمی‌شود؛ فقط ثابت می‌کند که:
- درخواست درست ساخته و به مسیر /bot<token>/sendMessage فرستاده می‌شود،
- پاسخ موفق، خطای HTTP، ok=false و قطع شبکه، هر کدام درست ثبت می‌شوند،
- توکن هرگز در فایل لاگ ارسال بله نمی‌ماند.

ارسال واقعی (ربات تأییدشده و /start ادمین‌ها) جدا و دستی تست می‌شود.
اجرا: python tests/test_bale_local_send.py
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
HOME = tempfile.mkdtemp(prefix="rt-bale-local-")
os.environ["ROZTASH_CONFIG_HOME"] = HOME
TOKEN = "987654:LOCAL-FAKE-TOKEN-abcdefghijklmnop"
os.environ["BALE_BOT_TOKEN"] = TOKEN

import bale  # noqa: E402

SEEN = []
MODE = {"value": "ok"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(size).decode("utf-8") or "{}")
        SEEN.append({"path": self.path, "body": body,
                     "ctype": self.headers.get("Content-Type")})
        mode = MODE["value"]
        if mode == "http403":
            self._send(403, {"ok": False})
        elif mode == "not_ok":
            self._send(200, {"ok": False, "description": "rejected"})
        else:
            self._send(200, {"ok": True, "result": {"message_id": 1}})

    def _send(self, code, doc):
        raw = json.dumps(doc).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def _log_rows():
    with open(bale.LOG_FILE, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def main() -> None:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bale.API_BASE = f"http://127.0.0.1:{server.server_address[1]}"
    bale.LOG_FILE = os.path.join(HOME, "bale_delivery_log.jsonl")
    chat_id = 555001

    # ۱) موفق: درخواست درست و لاگ ok
    MODE["value"] = "ok"
    assert bale.send_and_log(chat_id, "هشدار تست", "تست محلی") is True
    req = SEEN[-1]
    assert req["path"] == f"/bot{TOKEN}/sendMessage", req["path"]
    assert req["body"] == {"chat_id": chat_id, "text": "هشدار تست"}, req["body"]
    assert req["ctype"] == "application/json", req["ctype"]
    rows = _log_rows()
    assert rows[-1]["status"] == "ok" and rows[-1]["kind"] == "تست محلی", rows[-1]

    # ۲) کد HTTP خطا: ناموفق، بدون توکن در لاگ
    MODE["value"] = "http403"
    assert bale.send_and_log(chat_id, "x", "تست ۴۰۳") is False
    assert _log_rows()[-1]["status"] == "failed"
    assert "403" in _log_rows()[-1]["detail"], _log_rows()[-1]

    # ۳) ok=false از سرور: ناموفق
    MODE["value"] = "not_ok"
    assert bale.send_and_log(chat_id, "x", "تست ok=false") is False
    assert _log_rows()[-1]["status"] == "failed"

    # ۴) قطع شبکه: ناموفق و توکن حذف شده
    server.shutdown()
    server.server_close()
    assert bale.send_and_log(chat_id, "x", "تست قطع") is False
    last = _log_rows()[-1]
    assert last["status"] == "failed", last
    assert TOKEN not in json.dumps(last, ensure_ascii=False), "token leaked into log"

    # ۵) هیچ‌جای فایل لاگ توکن نیست
    with open(bale.LOG_FILE, encoding="utf-8") as fh:
        assert TOKEN not in fh.read(), "token leaked into delivery log"

    print("OK - local Bale send path checks passed")


if __name__ == "__main__":
    main()
