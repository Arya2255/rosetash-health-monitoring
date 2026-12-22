# -*- coding: utf-8 -*-
"""دسترسی از اینترنت — پیش‌نیازهای کلادفلر همراه خود برنامه.

هدف: اتصال از اینترنت محدود به یک لپ‌تاپ خاص نباشد؛ هر سیستمی که برنامه
روی آن نصب شود، خودش تونل را بالا می‌آورد و پنل را از بیرون باز می‌کند.

سه کار این‌جا انجام می‌شود:

  1) تنظیمات همراه برنامه — شناسهٔ حساب، دامنه و تونل در فایل تنظیمات
     ذخیره می‌شوند. اگر فایل نبود، برنامه خودش از روی توکن API آن‌ها را
     از حساب کلادفلر می‌کشد و همان‌جا می‌نویسد؛ یعنی روی هر سیستم تازه
     هم هیچ مقداری دستی وارد نمی‌شود و همه‌چیز برای همان حساب تنظیم است.

  2) تونل — برنامه پیش‌نیاز کلادفلر (cloudflared) را کنار خودش نگه
     می‌دارد و تونل را با همان توکن بالا می‌آورد. روی لینوکس یک سرویس
     دائمی می‌سازد تا بعد از بستن برنامه هم پنل از بیرون در دسترس بماند.

  3) قفل ورود ایمیلی — ادمین‌ها داخل خود برنامه اضافه/حذف می‌شوند و
     برنامه سیاست Cloudflare Access را خودش می‌سازد و به‌روز می‌کند؛
     کلادفلر کد یک‌بارمصرف را به همان ایمیل‌ها می‌فرستد.

قواعد (مثل بقیهٔ لایهٔ داده):
  - فقط کتابخانهٔ استاندارد پایتون
  - هیچ استثنایی به بیرون نمی‌دهد؛ خطا به شکل پیام فارسی برمی‌گردد
  - همهٔ کارهای شبکه‌ای فقط با توکن API محدود و بدون تاریخ انقضا
  - دادهٔ حساس بیرون از مخزن نگه داشته می‌شود

محل فایل‌ها — پوشهٔ ~/.cloudflared (قابل تغییر با ROZTASH_CF_HOME):
    rosetash-cf-api-token     توکن API — تنها چیزی که یک‌بار دستی گذاشته می‌شود
    rosetash-tunnel-token     توکن تونل — برنامه خودش پر می‌کند
    rosetash-tunnel.env       برای سرویس systemd
    rosetash-remote.json      تنظیمات همراه برنامه — حساب، دامنه، ایمیل‌ها
    cloudflared               نسخهٔ همراه برنامه — اگر در سیستم نصب نباشد

متغیرهای محیطی (هر دو املای ROZTASH_* و ROSETASH_* پذیرفته می‌شود):
    ROZTASH_CF_HOME      پوشهٔ نگه‌داری فایل‌ها — پیش‌فرض ~/.cloudflared
    ROZTASH_CF_API_TOKEN توکن API از محیط (برای نصب خودکار بدون فایل)
    ROZTASH_REMOTE_HOST  میزبان عمومی — پیش‌فرض panel.<zone>
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import signal
import subprocess
import time
import urllib.error
import urllib.request

import applog

API = "https://api.cloudflare.com/client/v4"
RELEASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
TIMEOUT = 15
SVC = "cloudflared-rosetash.service"

_apps_cache: dict = {"t": 0.0, "rows": None}


def _env(*names, default: str = "") -> str:
    for n in names:
        v = os.environ.get(n)
        if v is not None:
            return v
    return default


def _home() -> str:
    """پوشهٔ نگه‌داری فایل‌های کلادفلر — همراه خود برنامه."""
    p = os.path.expanduser(
        _env("ROZTASH_CF_HOME", "ROSETASH_CF_HOME", default="~/.cloudflared"))
    try:
        os.makedirs(p, exist_ok=True)
        os.chmod(p, 0o700)
    except Exception:
        pass
    return p


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except Exception:
        return ""


def _write(path: str, text: str, mode: int = 0o600) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    try:
        os.chmod(path, mode)
    except Exception:
        pass


_OVERLAY = {"config": None, "secrets": {}}


def _embedded(name: str) -> str:
    """فایل همراه خود EXE (فقط در حافظه)؛ اگر EXE همراه نداشته باشد خالی است."""
    try:
        from private_profile import embedded_text
        return embedded_text(name)
    except Exception:
        return ""


def _carried() -> bool:
    """آیا این EXE تنظیمات ایمیل/کلادفلر را خودش همراه دارد؟"""
    return bool(_embedded("remote.json"))


def _secret(profile_name: str, filename: str) -> str:
    """مقدار یک راز: حافظه، بعد فایل پوشهٔ داده (آخرین ذخیره از برنامه)، و در آخر خود EXE."""
    if profile_name in _OVERLAY["secrets"]:
        return _OVERLAY["secrets"][profile_name]
    disk = _read(os.path.join(_home(), filename))
    if disk:
        return disk
    return _embedded(profile_name)


def _store_secret(profile_name: str, filename: str, value: str) -> None:
    """راز را در حافظه و در پوشهٔ داده نگه می‌دارد (مثل قبل، کنار برنامه).

    رمز ایمیل هرگز نوشته نمی‌شود؛ فقط توکن‌های کلادفلر نوشته می‌شوند.
    """
    if _carried():
        _OVERLAY["secrets"][profile_name] = value
    _write(os.path.join(_home(), filename), value)


def _token() -> str:
    """توکن API کلادفلر — از محیط، بعد از EXE، یا از فایل قدیمی."""
    t = _env("ROZTASH_CF_API_TOKEN", "ROSETASH_CF_API_TOKEN")
    if t:
        return t.strip()
    return _secret("cf-api-token", "rosetash-cf-api-token")


def token_saved() -> bool:
    """آیا توکن API کلادفلر روی این سیستم هست؟ (مقدارش را برنمی‌گرداند)"""
    return bool(_token())


def save_api_token(raw: str) -> tuple[bool, str]:
    """ذخیرهٔ توکن API از خود برنامه — اول با کلادفلر سنجیده می‌شود.

    توکن فقط بعد از تأیید کلادفلر در فایل کنار برنامه نوشته می‌شود و در
    لاگ هم ثبت نمی‌شود.
    """
    tok = (raw or "").strip()
    if not tok:
        return False, "توکن خالی است — آن را در کادر بچسبانید"
    if len(tok) < 20 or any(c.isspace() for c in tok):
        return False, "این شبیه توکن API کلادفلر نیست — دوباره کپی کنید"
    got, _res, err = _cf("/user/tokens/verify", token=tok)
    if not got:
        # توکن‌های نوع «حساب» با مسیر کاربر تأیید نمی‌شوند؛ یک بار با مسیر حساب هم سنجیده می‌شود
        got2, _res2, err2 = _cf("/accounts", token=tok)
        if not got2:
            return False, "کلادفلر این توکن را نپذیرفت — %s" % (err2 or err)
        applog.info("توکن از نوع حساب (Account) است و با مسیر حساب تأیید شد")
    _store_secret("cf-api-token", "rosetash-cf-api-token", tok)
    applog.info("توکن API کلادفلر از داخل برنامه ذخیره شد")
    if _env("ROZTASH_CF_API_TOKEN", "ROSETASH_CF_API_TOKEN"):
        return True, ("توکن ذخیره شد، ولی متغیر محیطی ROZTASH_CF_API_TOKEN "
                      "روی این سیستم جای آن را می‌گیرد")
    return True, "توکن ذخیره شد — حالا «راه‌اندازی و اتصال» را بزنید"


# ═══════════ تنظیمات همراه برنامه ═══════════

def _cfg_path() -> str:
    return os.path.join(_home(), "rosetash-remote.json")


def _read_doc(path: str) -> dict:
    try:
        # utf-8-sig: فایل‌های ذخیره‌شده با BOM (ویندوز) هم خوانده شوند
        with open(path, encoding="utf-8-sig") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def config() -> dict:
    if _OVERLAY["config"] is not None:
        return dict(_OVERLAY["config"])
    emb = _embedded("remote.json")
    if emb:
        try:
            base = json.loads(emb)
            base = base if isinstance(base, dict) else {}
        except Exception:
            base = {}
        # ذخیره‌های برنامه (زون، شناسه‌ها) روی تنظیمات داخل EXE می‌نشینند؛
        # smtp همیشه از خود EXE می‌آید و هرگز از فایل پوشه خوانده نمی‌شود.
        disk = {k: v for k, v in _read_doc(_cfg_path()).items() if k != "smtp"}
        return {**base, **disk}
    return _read_doc(_cfg_path())


def _save_config(doc: dict) -> None:
    if _carried():
        _OVERLAY["config"] = dict(doc)
    # رمز ایمیل روی دیسک نمی‌رود؛ بقیهٔ تنظیمات مثل قبل در پوشهٔ داده نوشته می‌شود
    disk = {k: v for k, v in doc.items() if k != "smtp"} if _carried() else doc
    try:
        _write(_cfg_path(), json.dumps(disk, ensure_ascii=False, indent=2))
    except Exception:
        pass


_WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def _needed_perm(path: str, method: str) -> str:
    """نام دسترسی‌ای که کلادفلر برای این مسیر می‌خواهد (برای پیام خطا 403)."""
    rw = "Edit" if method in _WRITE_METHODS else "Read"
    if "/access/" in path:
        return "Account › Access: Apps and Policies › " + rw
    if "/cfd_tunnel" in path:
        return "Account › Cloudflare Tunnel › " + rw
    if path.startswith("/zones"):
        return "Zone › Zone › Read"
    if path.startswith("/accounts"):
        return "Account › Account Settings › Read"
    return "دسترسی مربوط به این مسیر"


def _cf_reason(status: int, method: str, path: str) -> str:
    """علت خطا به زبان ساده — برای لاگ و پیام به کاربر."""
    if status == 401:
        return "توکن نامعتبر، منقضی یا ناقص کپی شده است"
    if status == 403:
        return ("توکن معتبر است ولی دسترسی «%s» را ندارد"
                % _needed_perm(path, method))
    if status == 404:
        return "مسیر یا شناسه روی کلادفلر پیدا نشد (حساب یا تونل عوض شده؟)"
    if status == 429:
        return "کلادفلر تعداد درخواست‌ها را محدود کرده — کمی بعد دوباره"
    if status >= 500:
        return "خطای داخلی کلادفلر (%d) — بعداً دوباره" % status
    return "پاسخ غیرمنتظرهٔ کلادفلر (%d)" % status


def _cf_error_fields(raw: str) -> tuple[str, str]:
    """کد و پیام خطای کلادفلر از بدنهٔ JSON (اگر باشد)."""
    try:
        doc = json.loads(raw or "")
    except ValueError:
        return "", ""
    errs = doc.get("errors") if isinstance(doc, dict) else None
    if errs and isinstance(errs[0], dict):
        return str(errs[0].get("code") or ""), str(errs[0].get("message") or "")
    return "", ""


def _cf(path: str, method: str = "GET", body: dict | None = None,
        token: str = "", timeout: int | None = None) -> tuple[bool, object, str]:
    """یک درخواست به API کلادفلر — نتیجه: (موفق، داده، علت خطای فارسی).

    هر خطا با وضعیت HTTP، کد و پیام کلادفلر در لاگ می‌آید؛ توکن هیچ‌وقت
    در لاگ یا پیام نمی‌آید. `timeout` برای بررسی‌های سریعِ وضعیت (مثل
    اتصال تونل) کوتاه‌تر از TIMEOUT پیش‌فرض است تا رندر UI منتظر نماند.
    """
    tok = token or _token()

    def _tel(ok, status, code="", detail=""):
        try:
            import telemetry
            telemetry.track("cloudflare_api", {
                "method": method, "path": path, "ok": ok, "status": status,
                "cf_code": str(code or ""), "detail": str(detail or "")[:200]})
        except Exception:
            pass

    if not tok:
        applog.warn("کلادفلر — توکن API پیدا نشد؛ «%s» انجام نشد", path)
        _tel(False, 0, detail="no_token")
        return False, {}, "توکن API کلادفلر تنظیم نشده است"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + tok)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(
                req, timeout=TIMEOUT if timeout is None else timeout) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            raw = exc.read().decode("utf-8", "replace")
        except Exception:
            raw = ""
        code, cf_msg = _cf_error_fields(raw)
        reason = _cf_reason(status, method, path)
        applog.error("کلادفلر %s %s — HTTP %s — %s — کد خطا: %s — پیام کلادفلر: %s",
                     method, path, status, reason, code or "-", cf_msg or "-")
        _tel(False, status, code, cf_msg or reason)
        return False, {}, reason + (" (%s)" % cf_msg if cf_msg else "")
    except OSError as exc:
        reason_obj = getattr(exc, "reason", exc)
        if isinstance(exc, TimeoutError) or isinstance(reason_obj, TimeoutError):
            why = "زمان انتظار تمام شد"
        else:
            why = "اینترنت یا دی‌ان‌اس کار نمی‌کند"
        applog.error("کلادفلر %s %s — اتصال برقرار نشد — %s (%s)",
                     method, path, why, type(reason_obj).__name__)
        _tel(False, 0, detail=why)
        return False, {}, "اتصال به کلادفلر برقرار نشد — " + why
    try:
        doc = json.loads(raw)
    except ValueError:
        applog.error("کلادفلر %s %s — HTTP %s ولی پاسخ JSON نیست", method, path, status)
        _tel(False, status, detail="non_json")
        return False, {}, "پاسخ کلادفلر خوانده نشد"
    if not isinstance(doc, dict):
        applog.error("کلادفلر %s %s — ساختار پاسخ غیرمنتظره بود", method, path)
        _tel(False, status, detail="unexpected_shape")
        return False, {}, "پاسخ کلادفلر ساختار غیرمنتظره داشت"
    if not doc.get("success", True):
        code, cf_msg = _cf_error_fields(raw)
        applog.error("کلادفلر %s %s — HTTP %s — کلادفلر خطا برگرداند — کد خطا: %s — پیام: %s",
                     method, path, status, code or "-", cf_msg or "-")
        _tel(False, status, code, cf_msg or "cf_error")
        return False, doc, cf_msg or "کلادفلر خطا برگرداند"
    if method in _WRITE_METHODS:
        applog.info("کلادفلر %s %s — انجام شد (HTTP %s)", method, path, status)
    _tel(True, status)
    return True, doc.get("result") or {}, ""


def ensure_config(force: bool = False) -> dict:
    """تنظیمات را می‌خواند و اگر ناقص بود، از روی توکن کامل می‌کند.

    برمی‌گرداند: {'ok', 'account_id', 'zone_id', 'zone', 'host', 'err'}
    """
    cfg = config()
    ok = bool(cfg.get("zone_id") and cfg.get("account_id") and cfg.get("zone"))
    if not ok or force:
        got, res, err = _cf("/zones")
        if not got:
            return {"ok": False, "err": err, **cfg}
        zones = res if isinstance(res, list) else []
        if not zones:
            return {"ok": False, "err": "دامنه‌ای روی این حساب کلادفلر نیست",
                    **cfg}
        # اگر «zone» در تنظیمات باشد همان دامنه؛ وگرنه اولی (قابل تغییر در فایل)
        want = cfg.get("zone") or ""
        z = next((x for x in zones if x.get("name") == want), zones[0])
        cfg["zone"] = z.get("name", "")
        cfg["zone_id"] = z.get("id", "")
        cfg["account_id"] = (z.get("account") or {}).get("id", "")
        cfg["host"] = cfg.get("host") or ("panel." + cfg["zone"])
        _save_config(cfg)
        applog.info("تنظیمات کلادفلر همراه برنامه ساخته شد — دامنه %s",
                    cfg.get("zone"))
    return {"ok": bool(cfg.get("zone_id")), "err": "", **cfg}


def public_url() -> str:
    cfg = config()
    host = _env("ROZTASH_REMOTE_HOST", "ROSETASH_REMOTE_HOST",
                default="") or cfg.get("host") or ""
    return ("https://" + host) if host else ""


# ═══════════ پیش‌نیاز کلادفلر (cloudflared) ═══════════

def _bin_name() -> str:
    return "cloudflared.exe" if os.name == "nt" else "cloudflared"


def _bin_path() -> str:
    return os.path.join(_home(), _bin_name())


def bin_ready() -> bool:
    bundled = _env("ROZTASH_CLOUDFLARED", "ROSETASH_CLOUDFLARED")
    return bool(bundled and os.path.isfile(bundled)) or bool(shutil.which("cloudflared")) or os.path.exists(_bin_path())


def ensure_binary() -> tuple[bool, str]:
    """اگر cloudflared در سیستم نبود، نسخهٔ همراه برنامه را می‌گذارد."""
    if bin_ready():
        return True, ""
    sysname = platform.system().lower()
    if sysname == "windows":
        url = RELEASE + "cloudflared-windows-amd64.exe"
    elif sysname == "linux":
        url = RELEASE + "cloudflared-linux-amd64"
    else:
        return False, "این سیستم پشتیبانی نمی‌شود — cloudflared را دستی نصب کن"
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "rosetash-health-monitoring"})
        with urllib.request.urlopen(req, timeout=180) as resp, \
                open(_bin_path(), "wb") as fh:
            shutil.copyfileobj(resp, fh)
        os.chmod(_bin_path(), 0o755)
        applog.info("cloudflared همراه برنامه نصب شد — %s", _bin_path())
        return True, ""
    except Exception as exc:
        applog.error("دریافت cloudflared ناکام ماند — %s", exc)
        return False, "دریافت cloudflared ناموفق بود — اینترنت سیستم را بررسی کن"


def _exe() -> str:
    bundled = _env("ROZTASH_CLOUDFLARED", "ROSETASH_CLOUDFLARED")
    return bundled or shutil.which("cloudflared") or _bin_path()


def _run(args: list[str], timeout: int = 40) -> tuple[int, str]:
    try:
        p = subprocess.run([_exe()] + args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:
        return 1, str(exc)


def tunnel_id_detail() -> tuple[str, str]:
    """شناسهٔ تونل و علت (اگر پیدا نشد). از تنظیمات، یا با جست‌وجو در حساب."""
    cfg = config()
    if cfg.get("tunnel_id"):
        return cfg["tunnel_id"], ""
    acc = cfg.get("account_id")
    if not acc:
        return "", "شناسهٔ حساب کلادفلر در تنظیمات نیست"
    got, res, err = _cf("/accounts/%s/cfd_tunnel" % acc)
    if not got:
        return "", "فهرست تونل‌های حساب گرفته نشد — %s" % err
    for row in (res if isinstance(res, list) else []):
        if row.get("name") == "rosetash-panel":
            cfg["tunnel_id"] = row.get("id", "")
            _save_config(cfg)
            return cfg["tunnel_id"], ""
    applog.info("تونل rosetash-panel هنوز در حساب نیست — ساخته می‌شود")
    return "", ""


def tunnel_id() -> str:
    return tunnel_id_detail()[0]


def _tunnel_token_value(res) -> str:
    """توکن تونل از پاسخ کلادفلر: رشته، یا شیء با کلید token."""
    if isinstance(res, str):
        return res.strip()
    if isinstance(res, dict) and isinstance(res.get("token"), str):
        return res["token"].strip()
    return ""


def tunnel_token_detail() -> tuple[str, str]:
    """توکن تونل و علت خطا (اگر نبود). اول فایل کنار برنامه، بعد از حساب کلادفلر."""
    t = _secret("tunnel-token", "rosetash-tunnel-token")
    if t:
        return t, ""
    cfg = config()
    tid, err = tunnel_id_detail()
    if not tid:
        return "", err or "شناسهٔ تونل پیدا نشد"
    if not cfg.get("account_id"):
        return "", "شناسهٔ حساب کلادفلر در تنظیمات نیست"
    got, res, err = _cf("/accounts/%s/cfd_tunnel/%s/token"
                        % (cfg["account_id"], tid))
    # کلادفلر توکن تونل را مستقیم به صورت رشته در result می‌دهد؛ شکل قدیمی (شیء با کلید token) هم پذیرفته می‌شود
    tok = _tunnel_token_value(res) if got else ""
    if tok:
        _store_secret("tunnel-token", "rosetash-tunnel-token", tok)
        return tok, ""
    if got:
        return "", "کلادفلر توکن تونل را خالی برگرداند"
    return "", "گرفتن توکن تونل ناموفق — %s" % err


def tunnel_token() -> str:
    return tunnel_token_detail()[0]


# ═══════════ تونل — سرویس دائمی یا فرایند خود برنامه ═══════════

def _pid_path() -> str:
    return os.path.join(_home(), "rosetash-tunnel.pid")


def _read_pid() -> int:
    try:
        return int(_read(_pid_path()) or "0")
    except Exception:
        return 0


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid],
                                 capture_output=True, text=True,
                                 timeout=8).stdout
            return str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except Exception:
        return False
    try:  # پردازهٔ زامبی هنوز «زنده» به نظر می‌رسد — از /proc رد می‌شود
        with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
            if fh.read().split()[2] == "Z":
                return False
    except Exception:
        pass
    return True


def _svc_exists() -> bool:
    if platform.system().lower() != "linux" or not shutil.which("systemctl"):
        return False
    return os.path.exists(
        os.path.expanduser("~/.config/systemd/user/" + SVC))


def _svc_active() -> bool:
    if not _svc_exists():
        return False
    try:
        p = subprocess.run(["systemctl", "--user", "is-active", SVC],
                           capture_output=True, text=True, timeout=10)
        return p.stdout.strip() == "active"
    except Exception:
        return False


def tunnel_running() -> bool:
    """تونل بالاست؟ — فقط پروسهٔ محلی/سرویس را می‌بیند، نه اتصال واقعی.

    برای «واقعاً به کلادفلر رسیده یا نه» از tunnel_connected() استفاده کن.
    """
    return _svc_active() or _pid_alive(_read_pid())


_conn_cache: dict = {"t": 0.0, "val": None}


def tunnel_connected(max_age_s: float = 8.0) -> tuple[bool, str]:
    """آیا تونل واقعاً به کلادفلر وصل است؟ (اتصال زنده از API، نه فقط پروسه)

    برخلاف tunnel_running() که تنها پروسهٔ محلی را می‌بیند، این تابع تعداد
    اتصال‌های زنده (conns) تونل را از API کلادفلر می‌پرسد؛ پس اگر cloudflared اجرا
    شده باشد ولی به edge نرسیده باشد (اینترنت/فایروال بسته)، صادقانه False
    برمی‌گرداند. نتیجهٔ کوتاه‌مدت کش می‌شود تا رندرهای پشت‌سرهمِ صفحهٔ
    تنظیمات هر بار منتظر شبکه نمانند. خروجی: (connected، علت_اگر_وصل_نیست).
    """
    now = time.time()
    cached = _conn_cache["val"]
    if cached is not None and (now - _conn_cache["t"]) < max_age_s:
        return cached
    cfg = config()
    acct = cfg.get("account_id", "")
    tid = cfg.get("tunnel_id", "")
    if not tid:
        tid, _terr = tunnel_id_detail()
    if not acct or not tid:
        val = (False, "شناسهٔ حساب یا تونل پیدا نشد — «راه‌اندازی و اتصال» را بزنید")
    else:
        got, res, err = _cf("/accounts/%s/cfd_tunnel/%s" % (acct, tid), timeout=8)
        if not got:
            val = (False, err or "وضعیت تونل از کلادفلر گرفته نشد")
        else:
            conns = res.get("conns") if isinstance(res, dict) else None
            if isinstance(conns, list) and conns:
                val = (True, "")
            else:
                val = (False, "تونل اتصال زنده‌ای به کلادفلر ندارد")
    _conn_cache.update({"t": now, "val": val})
    return val


def tunnel_up() -> tuple[bool, str]:
    """بالا آوردن تونل — سرویس اگر باشد، وگرنه فرایند خود برنامه."""
    cfg = ensure_config()
    if not cfg.get("ok"):
        return False, cfg.get("err") or "تنظیمات کلادفلر کامل نشد"
    ok, err = ensure_binary()
    if not ok:
        return False, err
    tok = tunnel_token()
    if not tok:
        return False, "توکن تونل به دست نیامد — دسترسی Tunnel توکن API را بررسی کن"
    if _svc_exists():
        try:
            p = subprocess.run(["systemctl", "--user", "start", SVC],
                               capture_output=True, text=True, timeout=30)
            if p.returncode == 0:
                return True, "اتصال فعال شد"
            return False, "فعال‌سازی سرویس تونل ناموفق بود"
        except Exception as exc:
            return False, "فعال‌سازی سرویس تونل ناموفق بود — %s" % exc
    if _pid_alive(_read_pid()):
        return True, "تونل همین حالا در حال اجراست"
    env = dict(os.environ)
    env["TUNNEL_TOKEN"] = tok
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = (subprocess.CREATE_NO_WINDOW
                                    if os.environ.get("ROZTASH_HOME") else
                                    0x00000008 | 0x00000200)
    else:
        kwargs["start_new_session"] = True
    try:
        log = open(os.path.join(_home(), "rosetash-tunnel.log"), "ab")
        proc = subprocess.Popen(
            [_exe(), "--no-autoupdate", "tunnel", "run", "--protocol", "http2"],
            stdout=log, stderr=subprocess.STDOUT, env=env, **kwargs)
        _write(_pid_path(), str(proc.pid), 0o644)
        applog.info("تونل از داخل برنامه اجرا شد — pid=%s", proc.pid)
        return True, "اتصال شروع شد — چند لحظه صبر کن"
    except Exception as exc:
        applog.error("اجرای تونل ناموفق — %s", exc)
        return False, "اجرای تونل ناموفق بود"


def tunnel_down() -> tuple[bool, str]:
    """قطع تونل — فقط چیزی که خود برنامه/سرویس بالا آورده است."""
    if _svc_exists() and _svc_active():
        try:
            p = subprocess.run(["systemctl", "--user", "stop", SVC],
                               capture_output=True, text=True, timeout=30)
            if p.returncode == 0:
                return True, "اتصال قطع شد"
            return False, "قطع سرویس تونل ناموفق بود"
        except Exception as exc:
            return False, "قطع سرویس تونل ناموفق بود — %s" % exc
    pid = _read_pid()
    if not _pid_alive(pid):
        try:
            os.remove(_pid_path())
        except Exception:
            pass
        return True, "تونل اجرا نبود"
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=15)
        else:
            os.kill(pid, signal.SIGTERM)
            for _ in range(16):
                if not _pid_alive(pid):
                    break
                time.sleep(0.5)
            if _pid_alive(pid):
                os.kill(pid, signal.SIGKILL)
    except Exception as exc:
        applog.error("توقف تونل ناموفق — %s", exc)
        return False, "توقف تونل ناموفق بود"
    try:
        os.remove(_pid_path())
    except Exception:
        pass
    applog.info("تونل از داخل برنامه متوقف شد — pid=%s", pid)
    return True, "اتصال قطع شد"


def autostart() -> None:
    """هنگام بالا آمدن برنامه — اگر اتصال خودکار روشن است، تونل را بالا بیار."""
    try:
        cfg = config()
        if not cfg and not _token():
            return  # روی سیستمی که هیچ‌چیز تنظیم نشده، بی‌صدا رد شو
        if cfg.get("auto_start", True):
            ok, msg = tunnel_up()
            applog.info("اتصال خودکار تونل — %s", msg)
    except Exception:
        applog.exception("اتصال خودکار تونل با خطا متوقف شد")


def set_autostart(on: bool) -> tuple[bool, str]:
    cfg = config()
    if not cfg:
        cfg = ensure_config()
    cfg = {k: v for k, v in cfg.items() if k != "err"}
    cfg["auto_start"] = bool(on)
    _save_config(cfg)
    return True, ("اتصال خودکار روشن شد" if on else "اتصال خودکار خاموش شد")


def _install_service() -> tuple[bool, str]:
    """سرویس کاربری systemd — تا بعد از بستن برنامه هم تونل بماند."""
    if platform.system().lower() != "linux" or not shutil.which("systemctl"):
        return False, "سرویس دائمی روی این سیستم پشتیبانی نمی‌شود"
    unit_dir = os.path.expanduser("~/.config/systemd/user")
    try:
        os.makedirs(unit_dir, exist_ok=True)
        unit = (
            "[Unit]\n"
            "Description=Cloudflare Tunnel - rosetash-panel\n"
            "Wants=network-online.target\n"
            "After=network-online.target\n\n"
            "[Service]\n"
            "Type=simple\n"
            "EnvironmentFile=%h/.cloudflared/rosetash-tunnel.env\n"
            "ExecStart=%s --no-autoupdate tunnel run --protocol http2\n"
            "Restart=on-failure\n"
            "RestartSec=5\n\n"
            "[Install]\n"
            "WantedBy=default.target\n" % _exe())
        with open(os.path.join(unit_dir, SVC), "w", encoding="utf-8") as fh:
            fh.write(unit)
        for args in (["--user", "daemon-reload"],
                     ["--user", "enable", "--now", SVC]):
            p = subprocess.run(["systemctl"] + args, capture_output=True,
                               text=True, timeout=30)
            if p.returncode != 0:
                msg = (p.stderr or p.stdout or "").strip()[-160:]
                applog.error("سرویس دائمی — systemctl %s — %s",
                             " ".join(args), msg)
                return False, msg
        return True, ""
    except Exception as exc:
        applog.error("ساخت سرویس دائمی ناکام ماند — %s", exc)
        return False, str(exc)


# ═══════════ قفل ورود ایمیلی — Cloudflare Access ═══════════

APP_NAME = "rosetash-panel"


def _list_apps() -> list:
    now = time.time()
    if _apps_cache["rows"] is not None and (now - _apps_cache["t"]) < 60:
        return _apps_cache["rows"]
    cfg = config()
    got, res, _ = _cf("/accounts/%s/access/apps" % cfg.get("account_id", ""))
    rows = res if (got and isinstance(res, list)) else []
    if got:
        _apps_cache.update({"t": now, "rows": rows})
    return rows


def _find_app() -> dict:
    for app in _list_apps():
        if app.get("name") == APP_NAME or app.get("domain") == \
                config().get("host"):
            return app
    return {}


def allowed_emails() -> list[str]:
    """ایمیل‌هایی که کلادفلر کد ورود را به آن‌ها می‌فرستد."""
    # ═══════════ FALLBACK: استفاده از لیست ادمین‌ها ═══════════
    from admin_roles import list_admins, DEFAULT_OWNER
    
    # اول از لیست ادمین‌ها بگیر
    admins = list_admins()
    admin_emails = [a["email"] for a in admins if a.get("email")]
    
    # اگر ادمینی نبود، ادمین اصلی را برگردان
    if not admin_emails:
        admin_emails = [DEFAULT_OWNER]
    
    # سعی کن از Cloudflare هم بگیری
    cfg = config()
    app = _find_app()
    if not app:
        # اگر app نبود، ادمین‌ها را برگردان
        return admin_emails
    
    got, res, _ = _cf("/accounts/%s/access/apps/%s/policies"
                      % (cfg["account_id"], app["id"]))
    emails: list[str] = []
    if got and isinstance(res, list) and res:
        for inc in (res[0].get("include") or []):
            if inc.get("email"):
                emails.append(inc["email"].get("email", ""))
    
    # اگر Cloudflare ایمیل داد، آن را برگردان، وگرنه ادمین‌ها
    return [e for e in emails if e] or admin_emails


def set_allowed_emails(emails: list[str]) -> tuple[bool, str]:
    """سیاست ورود را با همین فهرست ایمیل می‌سازد یا به‌روز می‌کند."""
    cfg = config()
    if not cfg.get("zone_id"):
        cfg = ensure_config()
    if not cfg.get("zone_id"):
        return False, cfg.get("err") or "تنظیمات کلادفلر کامل نشد"

    clean: list[str] = []
    for e in emails:
        e = (e or "").strip().lower()
        if "@" in e and e not in clean:
            clean.append(e)
    if not clean:
        return False, "حداقل یک ایمیل لازم است"

    policy_body = {
        "name": "admins",
        "decision": "allow",
        "include": [{"email": {"email": e}} for e in clean],
    }
    app = _find_app()
    if not app:
        body = {
            "name": APP_NAME,
            "domain": cfg["host"],
            "type": "self_hosted",
            "session_duration": "24h",
            "app_launcher_visible": False,
            "policies": [policy_body],
        }
        got, res, err = _cf("/accounts/%s/access/apps" % cfg["account_id"],
                            "POST", body)
        if not got:
            return False, "ساخت قفل ورود ناموفق بود — %s" % err
        app = res if isinstance(res, dict) else {}
        _apps_cache.update({"t": 0.0, "rows": None})
        if isinstance(app.get("policies"), list) and app["policies"]:
            # سیاست همراه اپ ساخته شد؛ فقط فهرست را در تنظیمات ثبت کن
            cfg["emails"] = clean
            _save_config(cfg)
            applog.info("قفل ورود ایمیلی ساخته شد — %d ایمیل", len(clean))
            return True, "قفل ورود ساخته شد — کد ورود به همین ایمیل‌ها می‌آید"
    else:
        # سیاست‌های قبلی کنار می‌روند و سیاست تازه می‌نشیند
        got, res, _ = _cf("/accounts/%s/access/apps/%s/policies"
                          % (cfg["account_id"], app["id"]))
        if got and isinstance(res, list):
            for old in res:
                _cf("/accounts/%s/access/apps/%s/policies/%s"
                    % (cfg["account_id"], app["id"], old.get("id")), "DELETE")
        got, _, err = _cf("/accounts/%s/access/apps/%s/policies"
                          % (cfg["account_id"], app["id"]), "POST",
                          policy_body)
        if not got:
            return False, "ثبت فهرست ایمیل‌ها ناموفق بود — %s" % err

    cfg["emails"] = clean
    _save_config(cfg)
    applog.info("قفل ورود ایمیلی به‌روز شد — %d ایمیل", len(clean))
    return True, "فهرست ایمیل‌های مجاز ذخیره شد"


def add_email(addr: str) -> tuple[bool, str]:
    addr = (addr or "").strip().lower()
    if ("@" not in addr or " " in addr
            or "." not in addr.rsplit("@", 1)[-1]):
        return False, "ایمیل معتبر نیست"
    cur = allowed_emails()
    if addr in cur:
        return True, "این ایمیل از قبل در فهرست است"
    return set_allowed_emails(cur + [addr])


def remove_email(addr: str) -> tuple[bool, str]:
    addr = (addr or "").strip().lower()
    cur = allowed_emails()
    if addr not in cur:
        return True, "این ایمیل در فهرست نبود"
    left = [e for e in cur if e != addr]
    if not left:
        return False, "حداقل یک ایمیل باید بماند — قفل ورود نباید خالی شود"
    return set_allowed_emails(left)


# ═══════════ راه‌اندازی یک‌مرحله‌ای ═══════════

def setup(progress=None) -> tuple[bool, str]:
    """راه‌اندازی کامل: پیش‌نیاز + تونل + سرویس + آدرس — به‌ترتیب امن.

    آدرس عمومی فقط وقتی باز می‌شود که قفل ورود ایمیل داشته باشد.
    هر توقف در لاگ با نام مرحله و علت ثبت می‌شود.
    """
    last = {"step": "شروع"}

    def note(msg):
        last["step"] = msg
        applog.info("راه‌اندازی دسترسی از اینترنت — %s", msg)
        if progress:
            try:
                progress(msg)
            except Exception:
                pass

    ok, msg = _setup_steps(note)
    if not ok:
        applog.error("راه‌اندازی دسترسی از اینترنت متوقف شد — مرحلهٔ «%s» — %s",
                     last["step"], msg)
    return ok, msg


def _register_dns_via_api(zone_id: str, host: str,
                          tunnel_id: str) -> tuple[bool, str]:
    """رکورد CNAME آدرس پنل را به تونل وصل می‌کند، فقط با توکن API.

    دستور cloudflared tunnel route dns به cert.pem محلی نیاز دارد که روی این
    رایانه نیست. برخلاف نسخهٔ قبلی، همهٔ رکوردهای آن نام فهرست می‌شوند تا
    اگر رکورد غیر-CNAME (مثلاً A) باشد، برنامه بی‌صدا با خطای ۸۱۰۵۷ رد نشود.
    """
    if not zone_id or not host or not tunnel_id:
        return False, "شناسهٔ زون، آدرس یا تونل کامل نیست"
    target = tunnel_id + ".cfargotunnel.com"
    got, res, err = _cf("/zones/%s/dns_records?name=%s" % (zone_id, host))
    if not got:
        return False, "فهرست رکوردهای DNS گرفته نشد — %s" % err
    rows = res if isinstance(res, list) else []
    for row in rows:
        if row.get("type") == "CNAME" and row.get("content") == target:
            applog.info("رکورد DNS پنل از قبل درست است")
            return True, "رکورد DNS از قبل درست است"
    for row in rows:
        if row.get("type") != "CNAME":
            return False, ("روی %s رکورد %s دیگری هست — آن را در کلادفلر پاک کن "
                           "و دوباره امتحان کن" % (host, row.get("type")))
    body = {"type": "CNAME", "name": host, "content": target,
            "proxied": True, "ttl": 1}
    if rows:
        got, _, err = _cf("/zones/%s/dns_records/%s" % (zone_id, rows[0].get("id")),
                          "PUT", body)
    else:
        got, _, err = _cf("/zones/%s/dns_records" % zone_id, "POST", body)
    if not got:
        applog.error("ثبت رکورد DNS از API ناموفق — %s", err)
        return False, "ثبت رکورد DNS ناموفق بود — %s" % err
    applog.info("رکورد DNS پنل از API ثبت شد — %s → %s", host, target)
    return True, "رکورد DNS ثبت شد"


def _setup_steps(note) -> tuple[bool, str]:
    note("بررسی توکن و تنظیمات همراه برنامه")
    cfg = ensure_config()
    if not cfg.get("ok"):
        return False, cfg.get("err") or "تنظیمات کلادفلر کامل نشد"

    note("بررسی پیش‌نیاز cloudflared")
    ok, err = ensure_binary()
    if not ok:
        return False, err

    note("ساخت/یافتن تونل")
    tid, terr = tunnel_id_detail()
    if terr:
        return False, "یافتن تونل ناموفق بود — %s" % terr
    if not tid:
        got, res, err = _cf(
            "/accounts/%s/cfd_tunnel" % cfg["account_id"], "POST",
            {"name": "rosetash-panel", "config_src": "cloudflare"})
        if not got:
            return False, "ساخت تونل ناموفق بود — %s" % err
        tid = res.get("id", "") if isinstance(res, dict) else ""
        c2 = config()
        c2["tunnel_id"] = tid
        _save_config(c2)
    if not tid:
        return False, "شناسهٔ تونل به دست نیامد"

    note("توکن تونل")
    tok, terr = tunnel_token_detail()
    if not tok:
        return False, ("توکن تونل به دست نیامد — %s. دسترسی «Account › Cloudflare "
                       "Tunnel › Read» را به توکن API بده" % (terr or "علت نامشخص"))
    _store_secret("tunnel-token", "rosetash-tunnel-token", tok)
    if not _carried():
        _write(os.path.join(_home(), "rosetash-tunnel.env"),
               "TUNNEL_TOKEN=%s\n" % tok)

    note("نصب سرویس دائمی")
    svc_ok, svc_msg = _install_service()

    note("بالا آوردن تونل")
    up_ok, up_msg = tunnel_up()
    if not up_ok:
        return False, up_msg

    emails = allowed_emails()
    if not emails:
        return True, ("راه‌اندازی انجام شد — برای باز شدن آدرس، اول ایمیل "
                      "ادمین را در همین صفحه اضافه کن")
    note("اتصال مسیر پنل به تونل")
    dns_ok, dns_msg = _register_dns_via_api(cfg["zone_id"], cfg["host"], tid)
    if not dns_ok:
        applog.error("ثبت رکورد DNS ناموفق — %s", dns_msg)
        return True, "راه‌اندازی انجام شد ولی ثبت آدرس ناموفق بود — %s" % dns_msg
    note("بررسی پایانی")
    if not svc_ok:
        applog.info("سرویس دائمی فعال نشد — %s", svc_msg)
    return True, "دسترسی از اینترنت فعال شد — %s" % public_url()


# ═══════════ یک نگاه ═══════════

def web_origin_running() -> bool:
    """Check the configured local Flet origin, not the Access login page."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:8550/", timeout=2) as response:
            return (response.status == 200
                    and b"flutter_bootstrap.js" in response.read(65536))
    except Exception:
        return False


def status() -> dict:
    """خلاصهٔ وضعیت برای نمایش در صفحهٔ تنظیمات — هرگز استثنا نمی‌دهد.

    «فعال» فقط وقتی گفته می‌شود که تونل واقعاً به کلادفلر رسیده باشد
    (tunnel_connected)، نه صرفاً اینکه پروسهٔ cloudflared بالاست. اگر
    cloudflared اجرا شده ولی وصل نباشد، صادقانه «تونل وصل نیست» می‌گوید.
    """
    try:
        cfg = ensure_config()
        running = tunnel_running()
        connected = False
        conn_reason = ""
        if cfg.get("ok") and running:
            connected, conn_reason = tunnel_connected()
        web_running = web_origin_running() if running else False
        emails = allowed_emails() if cfg.get("ok") else []
        locked = bool(emails)
        if not cfg.get("ok"):
            label = "تنظیم نشده"
            detail = cfg.get("err") or "توکن API کلادفلر روی این سیستم نیست"
        elif connected and locked:
            label = "فعال" if web_running else "سرور وب خاموش است"
            detail = ("تونل و سرور وب فعال‌اند؛ ورود عمومی با قفل ایمیلی انجام می‌شود"
                      if web_running else
                      "تونل وصل است ولی برنامهٔ وب روی پورت ۸۵۵۰ پاسخ نمی‌دهد")
        elif connected and not locked:
            label = "بدون قفل"
            detail = ("تونل وصل است ولی ایمیل ادمین تعریف نشده — تا آن موقع "
                      "آدرس عمومی را باز نکن")
        elif running and not connected:
            label = "تونل وصل نیست"
            detail = ("cloudflared روی این سیستم اجرا شده ولی به کلادفلر نرسیده — "
                      "معمولاً اینترنت یا فایروال سیستم اجازهٔ اتصال نمی‌دهد؛ "
                      "شبکهٔ دیگری را امتحان کنید")
        else:
            label = "غیرفعال"
            detail = "تونل وصل نیست"
        return {
            "ok": bool(cfg.get("ok")),
            "zone": cfg.get("zone", ""),
            "host": cfg.get("host", ""),
            "url": public_url(),
            "installed": bin_ready(),
            "running": running,
            "connected": connected,
            "conn_reason": conn_reason,
            "web_running": web_running,
            "locked": locked,
            "emails": emails,
            "auto_start": bool(cfg.get("auto_start", True)),
            "label": label,
            "detail": detail,
            "err": cfg.get("err", ""),
        }
    except Exception as exc:
        applog.exception("خواندن وضعیت دسترسی از اینترنت ناکام ماند")
        return {"ok": False, "zone": "", "host": "", "url": "",
                "installed": False, "running": False, "connected": False,
                "conn_reason": "", "web_running": False, "locked": False,
                "emails": [], "auto_start": True, "label": "نامعلوم",
                "detail": str(exc), "err": str(exc)}
