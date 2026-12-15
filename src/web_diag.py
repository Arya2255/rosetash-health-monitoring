# -*- coding: utf-8 -*-
"""عیب‌یابی وب، شبکه و کلادفلر از داخل خود برنامه.

وقتی وب یا دسترسی از اینترنت کار نمی‌کند، این ماژول در همان سشن لاگ نشان می‌دهد
کدام مرحله خراب است:
  1. راه‌اندازی: نسخه‌ها، پورت ۸۵۵۰ و پردازهٔ صاحب آن، کلید و فایل‌های لازم
  2. شبکه: DNS و TCP به api.cloudflare.com، argotunnel.com و پورت ۷۸۴۴
  3. کلادفلر: اعتبار کلید (فقط در هدر ارسال می‌شود)، پردازهٔ cloudflared و خطاهای لاگ تونل
  4. پایش هر ۱۵ ثانیه: آدرس محلی و آدرس عمومی؛ فقط گذار وضعیت و ضربان آرام ثبت می‌شود
وقتی وضعیت از «سالم» به «خراب» برود، بررسی شبکه و کلادفلر همان لحظه ثبت می‌شود.
هیچ کلید، توکن یا داده سلامت در لاگ نمی‌آید. خطای این ماژول هرگز برنامه را نمی‌اندازد.

اجرای دستی (گزارش یک‌باره روی خروجی):
    python src/web_diag.py
"""
from __future__ import annotations

import calendar
import importlib.metadata
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import applog

PORT = 8550
INTERVAL = 15            # ثانیه بین دو پایش
HEARTBEAT_EVERY = 20     # هر ۲۰ پایش (حدود ۵ دقیقه) یک ضربان کامل
APP_MARKER = b"flutter_bootstrap.js"
TCP_TARGETS = (("api.cloudflare.com", 443), ("region1.v2.argotunnel.com", 7844))
DNS_TARGETS = ("region1.v2.argotunnel.com", "api.cloudflare.com")
USER_AGENT = "RoztashWebDiag/0.8.41"  # کلادفلر کاربرهای پیش‌فرض پایتون را با ۴۰۳ رد می‌کند
TOKEN_RE = re.compile(r"(cfut_[A-Za-z0-9_\-]+|Bearer\s+\S+|TUNNEL_TOKEN=\S+)")
_ERR_RE = re.compile(r"\b(ERR|error|failed|timeout|unauthorized|refused)\b", re.I)
_NOWIN = 0x08000000 if os.name == "nt" else 0
_LOCK = threading.Lock()
_STARTED = False


def _home() -> str:
    return os.path.expanduser("~")


def scrub(text) -> str:
    """هر کلید یا توکنی که ممکن است در متن باشد را پنهان می‌کند."""
    return TOKEN_RE.sub("<hidden>", str(text))


def _short(text, limit: int = 120) -> str:
    return scrub(text).replace("\n", " ").strip()[:limit]


def _run(args, timeout: float = 6) -> str:
    try:
        out = subprocess.run(args, capture_output=True, timeout=timeout,
                             creationflags=_NOWIN)
        return (out.stdout + out.stderr).decode("utf-8", "replace")
    except Exception as exc:
        return f"<{type(exc).__name__}>"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=.5):
            return True
    except OSError:
        return False


def port_owner(port: int = PORT):
    """PID و نام پردازه‌ای که روی پورت گوش می‌دهد (فقط ویندوز)."""
    if os.name != "nt":
        return None, ""
    for line in _run(["netstat", "-ano", "-p", "TCP"]).splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[3].upper() == "LISTENING" and parts[1].endswith(f":{port}"):
            if parts[4].isdigit():
                pid = int(parts[4])
                return pid, _image(pid)
    return None, ""


def _image(pid: int) -> str:
    first = _run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"]).strip().splitlines()
    line = first[0] if first else ""
    return line.split(",")[0].strip('"') if line.startswith('"') else ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
_LOCAL_OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def probe(url: str, mode: str = "app", timeout: float = 4) -> dict:
    """یک GET بدون دنبال‌کردن تغییرمسیر.

    mode="app": فقط پاسخ ۲۰۰ با نشانهٔ رابط برنامه سالم است.
    mode="gate": ۲۰۰ یا تغییرمسیر ۳xx (صفحهٔ ورود Cloudflare Access) سالم است.
    """
    res = {"ok": False, "status": 0, "ms": 0, "reason": "", "location": ""}
    t0 = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = _LOCAL_OPENER if urlsplit(url).hostname == "127.0.0.1" else _OPENER
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read(65536)
            res["status"] = r.status
            if r.status == 200:
                res["ok"] = mode == "gate" or APP_MARKER in body
                res["reason"] = "" if res["ok"] else "no_app_marker"
            else:
                res["reason"] = f"http_{r.status}"
    except urllib.error.HTTPError as e:
        res["status"] = e.code
        loc = e.headers.get("Location", "") if e.headers else ""
        res["location"] = urlsplit(loc).netloc if loc else ""
        res["ok"] = mode == "gate" and 300 <= e.code < 400
        res["reason"] = "" if res["ok"] else f"http_{e.code}"
    except urllib.error.URLError as e:
        res["reason"] = type(e.reason).__name__ if e.reason is not None else "URLError"
    except Exception as e:  # timeout و خطاهای دیگر
        res["reason"] = type(e).__name__
    res["ms"] = int((time.monotonic() - t0) * 1000)
    res["reason"] = _short(res["reason"], 60)
    return res


def dns_check(host: str) -> dict:
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        return {"ok": True, "reason": f"{len({i[4][0] for i in infos})}_ip"}
    except Exception as e:
        return {"ok": False, "reason": type(e).__name__}


def tcp_check(host: str, port: int, timeout: float = 4) -> dict:
    t0 = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True, "ms": int((time.monotonic() - t0) * 1000), "reason": ""}
    except Exception as e:
        return {"ok": False, "ms": int((time.monotonic() - t0) * 1000),
                "reason": type(e).__name__}


def _cf_key() -> str:
    """کلید فقط خوانده می‌شود تا در هدر درخواست برود؛ هرگز در لاگ نمی‌آید."""
    try:
        with open(os.path.join(_home(), ".cloudflared", "rosetash-cf-api-token"),
                  encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def cloudflare_api_check() -> dict:
    key = _cf_key()
    if not key:
        return {"ok": False, "reason": "no_key_file"}
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/user/tokens/verify",
        headers={"Authorization": "Bearer " + key, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            body = json.load(r)
            status = str((body.get("result") or {}).get("status", ""))[:20]
            return {"ok": bool(body.get("success")), "reason": status or "-"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "reason": f"http_{e.code}"}
    except Exception as e:
        return {"ok": False, "reason": _short(type(e).__name__, 40)}


def cloudflared_running():
    if os.name != "nt":
        return None
    return "cloudflared.exe" in _run(["tasklist", "/FI", "IMAGENAME eq cloudflared.exe", "/NH"]).lower()


def _cloudflared_path():
    for p in (os.path.join(_home(), ".cloudflared", "cloudflared.exe"), shutil.which("cloudflared")):
        if p and os.path.isfile(p):
            return p
    return None


_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")


def _recent(lines, window_s: int = 1800):
    """فقط سطرهای ۳۰ دقیقهٔ اخیر (سطر بی‌زمان هم نگه داشته می‌شود)."""
    now = time.time()
    keep = []
    for ln in lines:
        m = _TS_RE.match(ln)
        if m:
            try:
                ts = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                ts = now
            if now - ts > window_s:
                continue
        keep.append(ln)
    return keep


def tunnel_log_summary(path: str = "", tail_bytes: int = 65536) -> dict:
    """انتهای لاگ cloudflared: اتصال‌های برقرار و خطاهای ۳۰ دقیقهٔ اخیر (بدون توکن)."""
    path = path or os.path.join(_home(), ".cloudflared", "rosetash-tunnel.log")
    try:
        size = os.path.getsize(path)
        age_min = int((time.time() - os.path.getmtime(path)) / 60)
        with open(path, "rb") as f:
            f.seek(max(0, size - tail_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()[-300:]
    except OSError:
        return {"found": False, "connected": 0, "errors": 0, "age_min": -1, "last_error": ""}
    lines = _recent(lines)
    errors = [ln for ln in lines if _ERR_RE.search(ln)]
    connected = sum("Registered tunnel connection" in ln for ln in lines)
    return {"found": True, "connected": connected, "errors": len(errors),
            "age_min": age_min, "last_error": _short(errors[-1], 160) if errors else ""}


def public_host() -> str:
    """نشانی عمومی: از ROZTASH_PUBLIC_URL، یا فقط فیلد host در rosetash-remote.json."""
    env = os.environ.get("ROZTASH_PUBLIC_URL", "").strip()
    if env:
        return urlsplit(env if "://" in env else "https://" + env).netloc
    try:
        with open(os.path.join(_home(), ".cloudflared", "rosetash-remote.json"),
                  encoding="utf-8") as f:
            return str(json.load(f).get("host", "")).strip()
    except (OSError, ValueError):
        return ""


def _changed(state: dict, key: str, ok: bool) -> bool:
    """True وقتی وضعیت این کلید نسبت به دفعهٔ قبل عوض شده یا اولین بار است."""
    prev = state.get(key)
    state[key] = ok
    return prev is None or prev != ok


def _emit(section: str, action: str, res: dict, **extra) -> None:
    applog.event(section, action, ok=res["ok"], status=res["status"] or "-",
                 ms=res["ms"], reason=res["reason"] or "-",
                 location=res["location"] or "-", **extra)


def _snapshot(why: str) -> None:
    """وضعیت شبکه، کلادفلر و تونل؛ هنگام خرابی، شروع و ضربان ثبت می‌شود."""
    hosts = list(DNS_TARGETS)
    ph = public_host()
    if ph:
        hosts.append(ph)
    for h in hosts:
        d = dns_check(h)
        applog.event("شبکه", "dns", ok=d["ok"], host=h, reason=d["reason"], why=why)
    targets = list(TCP_TARGETS) + ([(ph, 443)] if ph else [])
    for h, p in targets:
        t = tcp_check(h, p)
        applog.event("شبکه", "tcp", ok=t["ok"], host=h, port=p, ms=t["ms"],
                     reason=t["reason"] or "-", why=why)
    cf = cloudflare_api_check()
    applog.event("کلادفلر", "کلید", ok=cf["ok"], reason=cf["reason"], why=why)
    applog.event("کلادفلر", "پردازه", ok=cloudflared_running(),
                 path="yes" if _cloudflared_path() else "no", why=why)
    tl = tunnel_log_summary()
    tunnel_ok = tl["found"] and tl["connected"] > 0 and tl["errors"] == 0 and tl["age_min"] < 60
    applog.event("کلادفلر", "تونل", ok=tunnel_ok, connected=tl["connected"],
                 errors=tl["errors"], age_min=tl["age_min"],
                 last=tl["last_error"] or "-", why=why)


def preflight(port: int = PORT, assets_dir=None, net: bool = True) -> list:
    """بررسی پیش‌نیازها پیش از راه‌اندازی وب. هر ردیف یک خط در لاگ می‌شود."""
    rows = []

    def add(name, ok, detail=""):
        ok = bool(ok)
        rows.append((name, ok, detail))
        applog.event("پیش‌نیاز", name, ok=ok, detail=_short(detail or "-", 80))

    try:
        flet_v = importlib.metadata.version("flet")
    except Exception:
        flet_v = ""
    add("پایتون", True, sys.version.split()[0])
    add("نسخه برنامه", True, applog.app_version())
    add("نسخه flet", flet_v, flet_v or "not_installed")
    add("پوشه رابط", bool(assets_dir) and os.path.isdir(assets_dir or ""), assets_dir or "none")
    busy = _port_open("127.0.0.1", port)
    owner, image = port_owner(port) if busy else (None, "")
    add("پورت وب آزاد", not busy, f"pid={owner} {image}" if busy else "free")
    add("لاگ فعال", applog.session_path() is not None)
    add("کلید کلادفلر در فایل", bool(_cf_key()), "present" if _cf_key() else "missing")
    add("cloudflared", _cloudflared_path() is not None, _cloudflared_path() or "missing")
    try:
        import portable_runtime
        bridge = portable_runtime.bridge_healthy()
    except Exception:
        bridge = False
    add("پل داده", bridge, "healthy" if bridge else "not_running")
    if net:
        _snapshot("شروع")
    return rows


def check_once(port: int, state: dict, beat: int) -> dict:
    """یک دور پایش. فقط گذار وضعیت و ضربان آرام ثبت می‌شود."""
    local = probe(f"http://127.0.0.1:{port}/", mode="app")
    owner, image = port_owner(port)
    beat_due = beat % HEARTBEAT_EVERY == 0
    why_local = "گذار" if _changed(state, "local", local["ok"]) else ""
    if why_local or beat_due:
        _emit("وب", "محلی", local, why=why_local or "ضربان",
              owner=owner or "-", proc=image or "-")
    if why_local == "گذار" and not local["ok"]:
        _snapshot("خرابی")
    host = public_host()
    if host:
        pub = probe(f"https://{host}/", mode="gate")
        why_pub = "گذار" if _changed(state, "public", pub["ok"]) else ""
        if why_pub or beat_due:
            _emit("وب", "عمومی", pub, why=why_pub or "ضربان", host=host)
        if why_pub == "گذار" and not pub["ok"]:
            _snapshot("خرابی_عمومی")
    if beat_due and not why_local:
        _snapshot("ضربان")
    return {"local": local}


def _run_loop(port: int, assets_dir, interval: float) -> None:
    try:
        preflight(port, assets_dir)
    except Exception:
        applog.exception("بررسی پیش‌نیازهای وب ناموفق بود")
    state, beat = {}, 0
    time.sleep(3)
    while True:
        beat += 1
        try:
            check_once(port, state, beat)
        except Exception:
            applog.exception("پایش وب خطا داد")
        time.sleep(interval)


def start_watchdog(port: int = PORT, assets_dir=None, interval: float = INTERVAL) -> bool:
    """پایش در یک رشتهٔ پس‌زمینه؛ بار دوم فقط یک‌بار شروع می‌شود."""
    global _STARTED
    with _LOCK:
        if _STARTED:
            return False
        _STARTED = True
    threading.Thread(target=_run_loop, args=(port, assets_dir, interval),
                     name="web-diag", daemon=True).start()
    return True


def main() -> None:
    """گزارش دستی: پیش‌نیازها و یک دور پایش، و نشانی فایل لاگ."""
    applog.setup()
    applog.info("اجرای دستی عیب‌یابی وب")
    preflight(PORT)
    check_once(PORT, {}, HEARTBEAT_EVERY)
    path = applog.session_path()
    print("فایل لاگ:", path or "لاگ خاموش است")
    if path:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if "رویداد" in line:
                    print(line.rstrip())


if __name__ == "__main__":
    main()
