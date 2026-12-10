"""Gateway discovery checks. UDP traffic stays on IPv4 loopback."""

import asyncio
import json
import socket
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tools import gateway_discovery as discovery  # noqa: E402
import views.gateways as gateways_ui  # noqa: E402
import msgpack  # noqa: E402
from flet.controls.base_control import BaseControl  # noqa: E402
from flet.messaging.connection import Connection  # noqa: E402
from flet.messaging.protocol import configure_encode_object_for_msgpack  # noqa: E402
from flet.messaging.session import Session  # noqa: E402
from flet.pubsub.pubsub_hub import PubSubHub  # noqa: E402

_QUERY = b"ROZTASH_GATEWAY_DISCOVERYWHO_IS_THERE"
_REPLY = b"ROZTASH_GATEWAY_DISCOVERYGATEWAY_HERE"
_DEVICE = {
    "v": 1,
    "gw": "gw-lab-1",
    "mac": "02:ab:cd:30:40:51",
    "fw": "0.1.5",
    "ip": "127.0.0.1",
    "transport": "ethernet",
    "mqtt_connected": False,
}


def _packet(**fields):
    return _REPLY + json.dumps(dict(_DEVICE, **fields)).encode("utf-8")


class GatewayDiscoveryTests(unittest.TestCase):
    def _loopback_scan(self, *replies):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as responder, \
                ThreadPoolExecutor(max_workers=1) as worker:
            responder.bind(("127.0.0.1", 0))
            responder.settimeout(1)

            def reply():
                query, peer = responder.recvfrom(1024)
                for packet in replies:
                    responder.sendto(packet, peer)
                return query

            received = worker.submit(reply)
            rows = discovery.discover_gateways(timeout_s=0.2, targets=[responder.getsockname()])
            self.assertEqual(received.result(timeout=1), _QUERY)
        return rows

    def test_loopback_finds_device_even_without_mqtt(self):
        self.assertEqual(self._loopback_scan(_packet()), [_DEVICE])

    def test_loopback_peer_address_is_authoritative_and_mac_is_canonical(self):
        expected = dict(_DEVICE, ip="127.0.0.1", mac=_DEVICE["mac"])
        self.assertEqual(self._loopback_scan(
            _packet(ip="192.0.2.123", mac=_DEVICE["mac"].upper())), [expected])

    def test_rejects_invalid_version_identity_address_transport_and_oversize(self):
        malformed = [
            _REPLY + b"{",
            _REPLY + b"[]",
            _REPLY + b"null",
            _REPLY + b"\xff",
            _packet(v=True),
            _packet(v=2),
            _packet(v=1.0),
            _packet(gw="GW-lab-1"),
            _packet(gw=" gw-lab-1"),
            _packet(gw="gw/lab/1"),
            _packet(gw="a" * 24),
            _packet(mac="not-a-mac"),
            _packet(fw=""),
            _packet(ip="not-an-ip"),
            _packet(ip="::1"),
            _packet(transport="wifi"),
            _packet(mqtt_connected=1),
            _packet() + b" " * 600,
        ]
        self.assertEqual(self._loopback_scan(*malformed), [])

    def test_deduplicates_same_identity_and_rejects_conflicting_macs(self):
        other_mac = "02:10:20:30:40:52"
        self.assertEqual(self._loopback_scan(
            _packet(), _packet(), _packet(mac=other_mac), _packet(),
            _packet(mac=other_mac), _packet()), [])

    def test_duplicate_replies_return_one_device(self):
        self.assertEqual(self._loopback_scan(_packet(), _packet()), [_DEVICE])

    def test_reported_mqtt_connection_never_creates_online_or_registry_status(self):
        rows = self._loopback_scan(_packet(mqtt_connected=True, online=True,
                                          registered=True, password="test-only-secret"))
        self.assertEqual(rows, [dict(_DEVICE, mqtt_connected=True)])

    def test_same_mac_claiming_different_gateway_ids_is_rejected(self):
        self.assertEqual(self._loopback_scan(
            _packet(), _packet(gw="gw-other"), _packet(), _packet(gw="gw-other")), [])

    def test_failed_adapter_does_not_abort_real_loopback_round_trip(self):
        real_socket = socket.socket
        attempts = []

        class StaleAdapterSocket(real_socket):
            def bind(self, address):
                raise OSError("synthetic stale adapter")

        def fail_first_client_socket(*args, **kwargs):
            attempts.append(1)
            if len(attempts) == 1:
                return StaleAdapterSocket(*args, **kwargs)
            return real_socket(*args, **kwargs)

        with real_socket(socket.AF_INET, socket.SOCK_DGRAM) as responder, \
                ThreadPoolExecutor(max_workers=1) as worker:
            responder.bind(("127.0.0.1", 0))
            responder.settimeout(1)

            def reply():
                query, peer = responder.recvfrom(1024)
                responder.sendto(_packet(), peer)
                return query

            received = worker.submit(reply)
            with patch.object(discovery.socket, "socket", side_effect=fail_first_client_socket):
                rows = discovery.discover_gateways(timeout_s=0.2,
                    targets=[("127.0.0.1", 1), responder.getsockname()])
            self.assertEqual(received.result(timeout=1), _QUERY)
            self.assertEqual(rows, [_DEVICE])

    def test_all_socket_setup_failures_report_error_instead_of_no_replies(self):
        with patch.object(discovery.socket, "socket", side_effect=OSError("adapter failure")):
            with self.assertRaises(OSError):
                discovery.discover_gateways(timeout_s=0.05, targets=[("127.0.0.1", 1)])

    def test_ignores_invalid_reply_prefix(self):
        self.assertEqual(self._loopback_scan(b"INVALID" + _packet()), [])

    def test_targets_broadcast_each_valid_non_loopback_interface_and_global(self):
        self.assertEqual(discovery._broadcast_targets([{
            "ip": "10.23.20.4", "prefix": "20", "iface": "ethernet-test"}, {
            "ip": "127.0.0.1", "prefix": "8", "iface": "loopback-test"}, {
            "ip": "bad", "prefix": "24", "iface": "invalid-test"}]), [
                ("10.23.31.255", 19199, "10.23.20.4", "ethernet-test"),
                ("255.255.255.255", 19199, None, ""),
            ])

    def test_zero_timeout_does_not_send(self):
        self.assertEqual(discovery.discover_gateways(timeout_s=0, targets=[("127.0.0.1", 1)]), [])
        for timeout in (-0.01, float("inf")):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                discovery.discover_gateways(timeout_s=timeout)

    def test_silent_loopback_responder_respects_deadline(self):
        import time
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as silent:
            silent.bind(("127.0.0.1", 0))
            started = time.monotonic()
            rows = discovery.discover_gateways(timeout_s=0.06, targets=[silent.getsockname()])
            elapsed = time.monotonic() - started
            silent.settimeout(0.2)
            self.assertEqual(silent.recvfrom(1024)[0], _QUERY)
        self.assertEqual(rows, [])
        self.assertLess(elapsed, 0.5)

    def test_non_ipv4_and_empty_explicit_targets_never_fall_back_to_broadcast(self):
        with patch.object(discovery.socket, "socket") as create:
            for targets in ([], [("::1", 19199)], [("localhost", 19199)]):
                self.assertEqual(discovery.discover_gateways(targets=targets), [])
            create.assert_not_called()


class _GatewayUiPage:
    def __init__(self):
        self.tasks = []
        self.updates = 0
        self.dialogs = []

    def run_task(self, handler):
        import asyncio
        task = asyncio.create_task(handler())
        self.tasks.append(task)
        return task

    def update(self):
        self.updates += 1

    def show_dialog(self, dialog):
        self.dialogs.append(dialog)

    def pop_dialog(self):
        if self.dialogs:
            return self.dialogs.pop()


class _GatewayUiApp:
    def __init__(self, role="owner", live=True):
        self.state = {"view": "gateways", "logged_in": True, "role": role,
                      "admin_email": "manager@example.test"}
        self.page = _GatewayUiPage()
        self.live = live
        self.rendered = 0
        self.snacks = []

    def render(self):
        self.rendered += 1

    def snack(self, message):
        self.snacks.append(message)


def _walk_text(root):
    values = []
    for control in _controls(root):
        for field in ("value", "content"):
            value = getattr(control, field, None)
            if isinstance(value, str):
                values.append(value)
    return "\n".join(values)


def _controls(root):
    found = [root]
    content = getattr(root, "content", None)
    if content is not None and not isinstance(content, str):
        found.extend(_controls(content))
    for child in getattr(root, "controls", None) or ():
        found.extend(_controls(child))
    return found


def _button(root, data):
    return next(control for control in _controls(root)
                if getattr(control, "data", None) == data)


def _controls_text(root):
    values = []
    for control in _controls(root):
        value = getattr(control, "value", None)
        if isinstance(value, str):
            values.append(value.replace("\u200c", ""))
    return "\n".join(values)



class GatewayPageHasNoNetworkDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    """جستجوی شبکه از صفحهٔ گیت‌وی‌ها حذف شده است؛ فقط دفتر پل نمایش داده می‌شود."""

    async def test_gateways_page_hides_network_search_and_sightings(self):
        sys.path.insert(0, str(ROOT / "src"))
        import views.gateways as gateways_ui
        app = _GatewayUiApp(role="owner")
        registered = {"gw": "gw-reg", "label": "reg", "registered": True,
                      "kind": "installed", "online": True}
        seen = {"gw": "gw-seen", "label": "", "registered": False,
                "kind": "installed", "network_seen": True, "online": False}
        unregistered = {"gw": "gw-new", "label": "", "registered": False,
                        "kind": "installed", "online": True}
        with patch.object(gateways_ui, "live_gateways",
                          return_value=[registered, seen, unregistered]):
            page = gateways_ui.gateways_view(app)
        self.assertFalse(any(getattr(c, "data", None) == "gateway:discover"
                             for c in _controls(page)))
        text = _controls_text(page)
        self.assertNotIn("کشف شبکهٔ محلی", text)
        self.assertNotIn("کشف‌شده از شبکه", text)
        self.assertNotIn("جستجوی گیت‌وی در شبکه", text)

    async def test_bridge_absence_still_shows_honest_message(self):
        sys.path.insert(0, str(ROOT / "src"))
        import views.gateways as gateways_ui
        app = _GatewayUiApp(role="owner")
        with patch.object(gateways_ui, "live_gateways", return_value=None):
            page = gateways_ui.gateways_view(app)
        self.assertIn("پل محلی در دسترس نیست", _controls_text(page))
