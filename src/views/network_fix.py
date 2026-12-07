# -*- coding: utf-8 -*-
"""تشخیص فقط‌خواندنی شبکه سوئیچ — قابل اجرا از داخل برنامه.

این بخش از داخل برنامه اجرا می‌شود و نیاز به اجرای دستی PowerShell ندارد:
  • شناسایی کارت Ethernet ویندوز
  • بررسی پورت‌های محلی MQTT (۱۸۸۴) و پل (۸۷۲۶)
  • کشف گیت‌وی از روی رابط Ethernet و بررسی نیاز DHCP
  • تولید فایل لاگ برای ارسال از راه دور
"""

from __future__ import annotations

import json
import ipaddress
import os
import platform
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen

import flet as ft

from theme import BORDER, DANGER, FONT, FONT_B, FONT_MED, INK, OK, TEXT_MAIN, TEXT_MUTED, WARN, WHITE, fa_clock, txt
from tools.gateway_discovery import discover_gateways

BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1884
BRIDGE_URL = "http://127.0.0.1:8726/health"
BRIDGE_PORT = 8726

LOG_DIR = Path.home() / "Desktop" / "roztash_network_diag"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def _log_file() -> Path:
    return LOG_DIR / f"network_fix_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"


def _write_log(line: str, fh) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{ts}] {line}"
    print(entry)
    fh.write(entry + "\n")
    fh.flush()


def _run_cmd(cmd: list[str], timeout: int = 10) -> tuple[bool, str]:
    """اجرا یک دستور shell و برگشت (موفقیت، خروجی)."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (result.stdout or "").strip()
        err = (result.stderr or "").strip()
        if result.returncode == 0:
            return True, out or err
        return False, out or err or f"کد خطا {result.returncode}"
    except FileNotFoundError:
        return False, "دستور پیدا نشد"
    except subprocess.TimeoutExpired:
        return False, f"تایم‌اوت ({timeout}s)"
    except OSError as exc:
        return False, str(exc)


def _is_windows() -> bool:
    return platform.system().lower() == "windows"


def _get_ethernet_adapters() -> list[dict]:
    """فهرست کارت‌های Ethernet متصل و IPv4 آن‌ها؛ بدون تغییر تنظیمات."""
    if not _is_windows():
        return []
    script = (
        "$ErrorActionPreference='Stop'; "
        "Get-NetIPConfiguration | Where-Object { "
        "$_.NetAdapter.Status -eq 'Up' -and "
        "$_.NetAdapter.InterfaceDescription -match '(?i)Ethernet|802\\.3|GbE|Gigabit|W5500' "
        "} | ForEach-Object { [pscustomobject]@{ "
        "Name=$_.InterfaceAlias; "
        "InterfaceDescription=$_.NetAdapter.InterfaceDescription; "
        "IPv4Addresses=@($_.IPv4Address | ForEach-Object { $_.IPAddress }); "
        "PrefixLengths=@($_.IPv4Address | ForEach-Object { $_.PrefixLength }); "
        "Gateways=@($_.IPv4DefaultGateway | ForEach-Object { $_.NextHop }) "
        "} } | ConvertTo-Json -Depth 4 -Compress"
    )
    ok, out = _run_cmd(["powershell", "-NoProfile", "-NonInteractive",
                        "-Command", script])
    if not ok or not out:
        return []
    try:
        data = json.loads(out)
        if isinstance(data, dict):
            return [data]
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _values(value) -> list:
    if isinstance(value, list):
        return value
    return [value] if value not in (None, "") else []


def _adapter_candidates(adapters: list[dict]) -> list[dict]:
    """IPv4 interface records accepted by the gateway's UDP discovery."""
    candidates = []
    for adapter in adapters:
        ips = _values(adapter.get("IPv4Addresses"))
        prefixes = _values(adapter.get("PrefixLengths"))
        for ip, prefix in zip(ips, prefixes):
            try:
                interface = ipaddress.IPv4Interface(f"{ip}/{int(prefix)}")
            except (TypeError, ValueError):
                continue
            if (interface.ip.is_loopback or interface.ip.is_link_local
                    or interface.ip.is_unspecified
                    or interface.ip.is_multicast or interface.ip.is_reserved
                    or interface.ip in (interface.network.network_address,
                                        interface.network.broadcast_address)
                    or interface.network.prefixlen >= 31):
                continue
            candidates.append({
                "iface": str(adapter.get("Name") or ""),
                "ip": str(interface.ip),
                "prefix": interface.network.prefixlen,
            })
    return candidates


def _check_port(ip: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    """بررسی باز بودن یک پورت TCP."""
    try:
        with socket.create_connection((ip, port), timeout=timeout) as sock:
            return True, "باز است"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _bridge_health() -> tuple[bool, str]:
    try:
        with urlopen(BRIDGE_URL, timeout=1.5) as response:
            doc = json.loads(response.read().decode("utf-8"))
        if (response.status == 200 and isinstance(doc, dict)
                and doc.get("ok") is True and "db" in doc):
            return True, "پل پاسخ سالم داد"
        return False, "پاسخ پل سالم نیست"
    except (OSError, ValueError) as exc:
        return False, str(exc)


def _diagnose() -> dict:
    adapters = _get_ethernet_adapters()
    candidates = _adapter_candidates(adapters)
    broker_ok, broker_msg = _check_port(BROKER_HOST, BROKER_PORT)
    bridge_port_ok, bridge_port_msg = _check_port("127.0.0.1", BRIDGE_PORT)
    bridge_ok, bridge_msg = _bridge_health()
    discovery_error = ""
    try:
        gateways = discover_gateways(candidates=candidates, timeout_s=2.0) if candidates else []
    except OSError as exc:
        gateways = []
        discovery_error = str(exc)
    return {
        "adapters": adapters,
        "broker_ok": broker_ok,
        "broker_msg": broker_msg,
        "bridge_port_ok": bridge_port_ok,
        "bridge_port_msg": bridge_port_msg,
        "bridge_ok": bridge_ok,
        "bridge_msg": bridge_msg,
        "gateways": gateways,
        "discovery_error": discovery_error,
    }


def network_fix_view(app):
    """صفحهٔ تشخیص شبکهٔ سوئیچ؛ فقط مشاهده می‌کند و پیکربندی را تغییر نمی‌دهد."""
    page = app.page

    log_output = ft.TextField(
        label="خروجی تشخیص",
        multiline=True,
        read_only=True,
        min_lines=20,
        max_lines=25,
        expand=True,
    )

    status_text = ft.Text("در انتظار اجرا…", size=13, color=TEXT_MUTED)
    result_text = ft.Text("", size=13, color=TEXT_MUTED)

    def append_log(msg: str) -> None:
        log_output.value = (log_output.value + "\n" + msg) if log_output.value else msg
        page.update()

    def run_diagnostic(e) -> None:
        log_output.value = ""
        status_text.value = "در حال اجرا…"
        status_text.color = TEXT_MUTED
        result_text.value = ""
        page.update()

        with open(_log_file(), "w", encoding="utf-8") as fh:
            _write_log("شروع تشخیص شبکه سوئیچ Roztash", fh)
            _write_log(f"سیستم عامل: {platform.system()} {platform.release()}", fh)
            _write_log(f"میزبان: {socket.gethostname()}", fh)
            _write_log("\n--- بررسی بی‌خطر شبکه ---", fh)
            result = _diagnose()
            adapters = result["adapters"]
            if adapters:
                for adapter in adapters:
                    name = adapter.get("Name") or "نامشخص"
                    description = adapter.get("InterfaceDescription") or ""
                    addresses = _values(adapter.get("IPv4Addresses"))
                    prefixes = _values(adapter.get("PrefixLengths"))
                    gateways = _values(adapter.get("Gateways"))
                    address_text = ", ".join(
                        f"{ip}/{prefix}" for ip, prefix in zip(addresses, prefixes)
                    ) or "IPv4 ندارد"
                    _write_log(f"کارت: {name} — {description}", fh)
                    _write_log(f"IPv4: {address_text} — دروازه: "
                               f"{', '.join(map(str, gateways)) or 'ندارد'}", fh)
            else:
                _write_log("کارت Ethernet فعال پیدا نشد", fh)

            _write_log(f"بروکر MQTT روی همین لپ‌تاپ ({BROKER_PORT}): "
                       f"{'باز' if result['broker_ok'] else 'بسته'} — "
                       f"{result['broker_msg']}", fh)
            _write_log(f"پورت پل محلی ({BRIDGE_PORT}): "
                       f"{'باز' if result['bridge_port_ok'] else 'بسته'} — "
                       f"{result['bridge_port_msg']}", fh)
            _write_log(f"سلامت پل محلی: "
                       f"{'سالم' if result['bridge_ok'] else 'ناموفق'} — "
                       f"{result['bridge_msg']}", fh)

            gateways = result["gateways"]
            if gateways:
                for gateway in gateways:
                    _write_log(
                        f"گیت‌وی کشف‌شده: {gateway.get('gw')} — "
                        f"{gateway.get('ip')} — MQTT: "
                        f"{'متصل' if gateway.get('mqtt_connected') else 'قطع'}", fh)
            else:
                _write_log("پاسخی از گیت‌وی روی شبکهٔ Ethernet دریافت نشد", fh)
                if result["discovery_error"]:
                    _write_log("خطای کشف گیت‌وی: " + result["discovery_error"], fh)

            _write_log("هیچ IP، دروازه، DNS یا تنظیم شبکه‌ای تغییر داده نشد.", fh)
            _write_log("اگر سوئیچ DHCP ندارد، یک روتر/DHCP server در همین شبکه لازم است.", fh)

            all_ok = (result["broker_ok"] and result["bridge_ok"]
                      and bool(gateways))
            if all_ok:
                summary = "✅ بروکر و پل محلی آماده‌اند و دست‌کم یک گیت‌وی پاسخ داد"
                status_text.value = "شبکه آماده است"
                status_text.color = OK
                result_text.value = "گیت‌وی از شبکه کشف شد"
                result_text.color = OK
            else:
                summary = "⚠ اتصال کامل نیست — لاگ و سرویس DHCP شبکه را بررسی کنید"
                status_text.value = "شبکه آماده نیست"
                status_text.color = WARN
                result_text.value = "برای کار گیت‌وی، شبکه باید IP/DHCP و مسیر Ethernet داشته باشد"
                result_text.color = WARN
            _write_log(summary, fh)
            append_log("\n" + summary)
            _write_log(f"فایل لاگ: {_log_file()}", fh)
            append_log(f"\nفایل لاگ ذخیره شد: {_log_file()}")
            page.update()

    def copy_log(e) -> None:
        if log_output.value:
            page.set_clipboard(log_output.value)
            page.snack_bar = ft.SnackBar(ft.Text("لاگ کپی شد"))
            page.snack_bar.open = True
            page.update()

    def open_log_folder(e) -> None:
        if _is_windows():
            os.startfile(str(LOG_DIR))
        else:
            subprocess.run(["xdg-open", str(LOG_DIR)])

    return ft.Column([
        ft.Text("تشخیص شبکهٔ سوئیچ", size=18, weight=ft.FontWeight.BOLD, color=INK),
        ft.Text(
            "این صفحه فقط وضعیت Ethernet، بروکر و پل همین لپ‌تاپ، و پاسخ گیت‌وی را بررسی می‌کند؛ "
            "هیچ تنظیم IP را تغییر نمی‌دهد. سوئیچ ساده خودش DHCP نمی‌دهد.",
            size=12, color=TEXT_MUTED),
        ft.Row([
            ft.ElevatedButton("بررسی شبکه", icon=ft.Icons.NETWORK_CHECK, on_click=run_diagnostic,
                              bgcolor=INK, color=WHITE),
            ft.ElevatedButton("باز کردن پوشهٔ لاگ", icon=ft.Icons.FOLDER, on_click=open_log_folder),
            ft.ElevatedButton("کپی لاگ", icon=ft.Icons.COPY, on_click=copy_log),
        ], spacing=10),
        ft.Divider(),
        status_text,
        result_text,
        ft.Container(
            content=log_output,
            border=ft.border.Border.all(1, BORDER),
            border_radius=8,
            padding=10,
            expand=True,
        ),
    ], spacing=12, expand=True)
