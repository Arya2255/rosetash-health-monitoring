# -*- coding: utf-8 -*-
"""تست عیب‌یابی وب (web_diag) — بدون اینترنت و بدون رابط گرافیکی.

بررسی می‌کند که:
  - کلید و توکن هرگز در متن لاگ نمی‌مانند (scrub)؛
  - پروب محلی و عمومی ۲۰۰، تغییرمسیر Access و خطای HTTP را درست تشخیص می‌دهد؛
  - پورت بسته خطای قابل فهم می‌دهد و برنامه را نمی‌اندازد؛
  - ثبت فقط روی گذار وضعیت انجام می‌شود، نه در هر پایش؛
  - خلاصهٔ لاگ تونل اتصال‌ها و خطاها را می‌شمارد و توکن را پنهان می‌کند؛
  - پیش‌نیازها بدون بررسی شبکه اجرا می‌شوند و فایل لاگ را می‌سازند.

اجرا از ریشهٔ مخزن:
    set PYTHONUTF8=1 && python tests/test_web_diag.py
"""
import http.server
import os
import socket
import sys
import tempfile
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "src"))

TMP = tempfile.mkdtemp(prefix="roztash-webdiag-test-")
os.environ["ROZTASH_LOG_DIR"] = TMP

import web_diag as wd  # noqa: E402


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/app":
            body = b"<script src='flutter_bootstrap.js'></script>"
            self.send_response(200)
        elif self.path == "/gate":
            body = b"login"
            self.send_response(302)
            self.send_header("Location", "https://team.cloudflareaccess.com/login?x=1")
        else:
            body = b"boom"
            self.send_response(500)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _serve():
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def _closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_scrub_hides_secrets():
    s = wd.scrub("k=cfut_ABC_123-xyz Authorization: Bearer eyJhbG.abc TUNNEL_TOKEN=eyJtoken")
    for secret in ("cfut_ABC", "eyJhbG", "eyJtoken"):
        assert secret not in s, s
    assert "<hidden>" in s


def test_probe_app_and_gate_and_errors():
    srv, port = _serve()
    try:
        app = wd.probe(f"http://127.0.0.1:{port}/app", mode="app")
        assert app["ok"] and app["status"] == 200 and app["reason"] == "", app

        gate = wd.probe(f"http://127.0.0.1:{port}/gate", mode="gate")
        assert gate["ok"] and gate["status"] == 302, gate
        assert gate["location"] == "team.cloudflareaccess.com", gate
        assert "login" not in gate["location"]

        gate_as_app = wd.probe(f"http://127.0.0.1:{port}/gate", mode="app")
        assert not gate_as_app["ok"], gate_as_app

        boom = wd.probe(f"http://127.0.0.1:{port}/boom", mode="app")
        assert not boom["ok"] and boom["reason"] == "http_500", boom
    finally:
        srv.shutdown()


def test_probe_closed_port_is_reported_not_raised():
    res = wd.probe(f"http://127.0.0.1:{_closed_port()}/", mode="app", timeout=2)
    assert not res["ok"] and res["reason"], res


def test_change_detection_logs_only_transitions():
    state = {}
    assert wd._changed(state, "local", True) is True    # اولین بار
    assert wd._changed(state, "local", True) is False   # بدون تغییر
    assert wd._changed(state, "local", False) is True   # سالم -> خراب
    assert wd._changed(state, "local", False) is False
    assert wd._changed(state, "local", True) is True    # خراب -> سالم


def test_tunnel_log_summary_counts_and_hides_token():
    path = os.path.join(TMP, "tunnel.log")
    with open(path, "w", encoding="utf-8") as f:
        f.write("INF Registered tunnel connection connIndex=0\n")
        f.write("ERR failed to dial token=cfut_SECRETVALUE\n")
        f.write("INF Registered tunnel connection connIndex=1\n")
    tl = wd.tunnel_log_summary(path)
    assert tl["found"] and tl["connected"] == 2 and tl["errors"] == 1, tl
    assert "cfut_SECRETVALUE" not in tl["last_error"], tl

    missing = wd.tunnel_log_summary(os.path.join(TMP, "nope.log"))
    assert not missing["found"] and missing["connected"] == 0, missing


def test_tunnel_log_ignores_old_errors():
    import time as _t
    path = os.path.join(TMP, "tunnel-old.log")
    old = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(_t.time() - 6 * 3600))
    now = _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{old} ERR failed to dial old\n")
        f.write(f"{now} INF Registered tunnel connection connIndex=0\n")
    tl = wd.tunnel_log_summary(path)
    assert tl["errors"] == 0 and tl["connected"] == 1, tl


def test_preflight_without_network_runs_and_flags_missing_assets():
    _srv, port = _serve()
    try:
        rows = wd.preflight(port=port, assets_dir=os.path.join(TMP, "no-such-dir"), net=False)
    finally:
        _srv.shutdown()
    names = {name: ok for name, ok, _ in rows}
    assert names["پوشه رابط"] is False, names
    assert names["پورت وب آزاد"] is False, names   # پورت را سرور تست اشغال کرده
    assert "پایتون" in names and names["پایتون"] is True, names
    log_file = wd.applog.session_path()
    assert log_file and os.path.exists(log_file), log_file


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("OK  -", t.__name__)
    print("نتیجه: همهٔ بررسی‌ها پاس شد")


if __name__ == "__main__":
    main()
