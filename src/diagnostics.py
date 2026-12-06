# -*- coding: utf-8 -*-
"""Privacy-conscious local diagnostics for the support archive."""
from __future__ import annotations

import importlib.metadata
import ipaddress
import os
import platform
import socket
import sys
import time
from datetime import datetime, timezone

_STARTED_MONOTONIC = time.monotonic()
_LAST_DISCOVERY = {
    "status": "not_run",
    "gateway_responses": None,
    "online_gateways": None,
    "mqtt_gateway_sessions": "not_directly_verified",
    "firmware_log_capture": {
        "requested_gateways": 0, "captured_gateways": 0,
        "failed_gateways": 0, "results": [],
    },
}


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _loopback_host(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def _network_summary() -> dict:
    addresses = set()
    try:
        for result in socket.getaddrinfo(socket.gethostname(), None):
            address = result[4][0].split("%", 1)[0]
            parsed = ipaddress.ip_address(address)
            if not parsed.is_loopback and not parsed.is_unspecified:
                addresses.add(parsed)
    except (OSError, ValueError) as exc:
        return {"status": "error", "error_type": type(exc).__name__,
                "non_loopback_address_count": None,
                "masked_network_prefixes": []}
    prefixes = set()
    for address in addresses:
        if address.version == 4:
            octets = str(address).split(".")
            prefixes.add(".".join(octets[:3]) + ".x/24")
        else:
            prefixes.add(address.exploded[:19] + "…")
    return {
        "status": "pass",
        "non_loopback_address_count": len(addresses),
        "masked_network_prefixes": sorted(prefixes),
    }


def collect_diagnostics(view: str = "") -> dict:
    """Return useful local health status without collecting form or health data."""
    import applog

    broker_host = (os.environ.get("ROZTASH_MQTT_HOST")
                   or os.environ.get("ROSETASH_MQTT_HOST")
                   or "127.0.0.1")
    configured_port = (os.environ.get("ROZTASH_MQTT_PORT")
                       or os.environ.get("ROSETASH_MQTT_PORT") or "1884")
    configuration_errors = {}
    try:
        broker_port = int(configured_port)
        if not 1 <= broker_port <= 65535:
            raise ValueError("port outside valid range")
    except (TypeError, ValueError):
        broker_port = None
        configuration_errors["mqtt_port"] = "invalid"

    probe_errors = {}
    bridge_status = "error"
    broker_status = "error"
    bundled_broker = None
    bundled_tunnel = None
    try:
        import portable_runtime

        try:
            bridge_status = ("pass" if portable_runtime.bridge_healthy()
                             else "fail")
        except Exception as exc:
            probe_errors["bridge_health"] = type(exc).__name__
        if broker_port is not None:
            try:
                broker_status = (
                    "pass" if portable_runtime.port_open("127.0.0.1", broker_port)
                    else "fail")
            except Exception as exc:
                probe_errors["mqtt_broker"] = type(exc).__name__
        else:
            probe_errors["mqtt_broker"] = "invalid_port"
        try:
            bundled_broker = bool(portable_runtime.tool_path("mosquitto"))
            tunnel_path = os.environ.get("ROZTASH_CLOUDFLARED")
            bundled_tunnel = bool(
                (tunnel_path and os.path.isfile(tunnel_path))
                or portable_runtime.tool_path("cloudflared")
            )
        except Exception as exc:
            probe_errors["bundled_runtimes"] = type(exc).__name__
    except Exception as exc:
        probe_errors["portable_runtime"] = type(exc).__name__

    try:
        broker_is_loopback = _loopback_host(broker_host)
    except Exception as exc:
        broker_is_loopback = False
        probe_errors["mqtt_host"] = type(exc).__name__

    try:
        app_started = applog._SESSION.get("started_monotonic")
        uptime_seconds = (round(max(0, time.monotonic() - app_started))
                          if app_started else None)
    except Exception:
        uptime_seconds = None

    view_name = str(view or applog._SESSION.get("view") or "unknown")
    view_name = "".join(c for c in view_name if c.isalnum() or c in "_-")[:40]
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "application": {
            "name": "rosetash-health-monitoring",
            "version": applog.app_version(),
            "view": view_name,
            "runtime": "frozen" if getattr(sys, "frozen", False) else "source",
            "uptime_seconds": uptime_seconds,
            "ui_interaction_events_this_process": applog.ui_event_count(),
        },
        "environment": {
            "os": platform.system(),
            "os_release": platform.release(),
            "python": sys.version.split()[0],
            "flet": _package_version("flet"),
            "bleak": _package_version("bleak"),
            "demo_mode": os.environ.get("ROZTASH_DEMO_MODE") == "1",
            "log_dir_writable": os.access(applog.log_dir(), os.W_OK),
        },
        "local_services": {
            "bridge_health_endpoint": bridge_status,
            "mqtt_broker_loopback_tcp": broker_status,
            "mqtt_configured_port": broker_port,
            "mqtt_configured_host_is_loopback": broker_is_loopback,
            "mosquitto_runtime_available": bundled_broker,
            "cloudflared_runtime_available": bundled_tunnel,
        },
        "configuration_errors": configuration_errors,
        "probe_errors": probe_errors,
        "gateway_discovery": dict(_LAST_DISCOVERY),
        "network": _network_summary(),
        "privacy": {
            "form_values_collected": False,
            "health_measurements_collected": False,
            "firmware_health_measurements_collected": False,
            "firmware_battery_percent_collected": True,
            "credentials_collected": False,
            "addresses": "private IPv4 prefixes are masked; no MAC addresses included",
        },
    }


def _capture_firmware_logs(actor: str, gateway_id: str) -> tuple[str, list]:
    """Request and poll one owner-authorized firmware log snapshot."""
    from live import gateway_diagnostic

    ok, response = gateway_diagnostic(
        actor=actor, action="logs", gw=gateway_id)
    if not ok or not isinstance(response, dict):
        return "request_failed", []
    request_id = response.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        return "invalid_response", []

    deadline = time.monotonic() + 21
    while True:
        ok, response = gateway_diagnostic(
            actor=actor, action="status", request_id=request_id)
        if not ok or not isinstance(response, dict):
            return "request_failed", []
        status = response.get("status")
        if status == "done":
            entries = response.get("logs")
            return ("done", entries) if isinstance(entries, list) else (
                "invalid_response", [])
        if status in ("failed", "rejected", "timeout"):
            return status, []
        if time.monotonic() >= deadline:
            return "timeout", []
        time.sleep(0.5)


def _capture_online_firmware_logs(actor: str, gateways: list) -> dict:
    import applog

    online = sorted(
        (gateway for gateway in gateways
         if isinstance(gateway, dict) and gateway.get("online") is True
         and isinstance(gateway.get("gw"), str) and gateway["gw"]),
        key=lambda gateway: gateway["gw"])
    results = []
    captured = 0
    for index, gateway in enumerate(online, 1):
        try:
            status, entries = _capture_firmware_logs(actor, gateway["gw"])
        except (OSError, TypeError, ValueError) as exc:
            applog.warning("ESP32 log capture request failed — %s",
                           type(exc).__name__)
            status, entries = "request_failed", []
        try:
            applog.write_esp32_log_capture(index, status, entries)
        except OSError as exc:
            applog.error("Could not save ESP32 log capture — %s",
                         type(exc).__name__)
            status = "file_write_failed"
        if status == "done":
            captured += 1
        results.append({"gateway_index": index, "status": status})
    return {
        "requested_gateways": len(online),
        "captured_gateways": captured,
        "failed_gateways": len(online) - captured,
        "results": results,
    }


def run_network_check(actor: str) -> dict:
    """Discover gateways and collect bounded logs from online ESP32 gateways."""
    import applog

    try:
        from live import discover_gateways, live_status

        ok, response = discover_gateways(actor=actor)
        gateway_responses = len(response) if ok and isinstance(response, list) else None
        online_gateways = None
        firmware_log_capture = {
            "requested_gateways": 0, "captured_gateways": 0,
            "failed_gateways": 0, "results": [],
        }
        snapshot = live_status(force=True)
        if snapshot and snapshot.get("ok"):
            gateways = snapshot.get("gateways") or []
            online_gateways = sum(1 for gateway in gateways if gateway.get("online"))
            if ok:
                firmware_log_capture = _capture_online_firmware_logs(actor, gateways)
        result = {
            "status": "pass" if ok else "fail",
            "gateway_responses": gateway_responses,
            "online_gateways": online_gateways,
            "mqtt_gateway_sessions": "not_directly_verified",
            "firmware_log_capture": firmware_log_capture,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    except Exception as exc:
        applog.exception("بررسی تشخیصی گیت‌وی ناموفق بود — %s",
                         type(exc).__name__)
        result = {
            "status": "error",
            "gateway_responses": None,
            "online_gateways": None,
            "mqtt_gateway_sessions": "not_directly_verified",
            "firmware_log_capture": {
                "requested_gateways": 0, "captured_gateways": 0,
                "failed_gateways": 0, "results": [],
            },
            "error_type": type(exc).__name__,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    _LAST_DISCOVERY.clear()
    _LAST_DISCOVERY.update(result)
    applog.info(
        "بررسی تشخیصی شبکه پایان یافت — discovery=%s پاسخ=%s گیت‌وی آنلاین=%s لاگ ESP32=%s/%s",
        result["status"], result["gateway_responses"],
        result["online_gateways"],
        result["firmware_log_capture"]["captured_gateways"],
        result["firmware_log_capture"]["requested_gateways"],
    )
    return dict(result)
