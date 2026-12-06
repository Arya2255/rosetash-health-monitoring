"""Privacy and behavior tests for app diagnostics and interaction breadcrumbs."""
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
TEMP_LOGS = tempfile.mkdtemp(prefix="roztash-diagnostics-test-")
os.environ["ROZTASH_LOG_DIR"] = TEMP_LOGS

import applog  # noqa: E402


class Control:
    def __init__(self, *, controls=None, content=None, **callbacks):
        self.controls = controls or []
        self.content = content
        for name, callback in callbacks.items():
            setattr(self, name, callback)


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        applog.setup(directory=TEMP_LOGS, force=True)

    def tearDown(self):
        applog.close()

    def test_interactions_are_logged_without_field_values(self):
        calls = []

        def click(_event):
            calls.append("click")

        def change(_event):
            calls.append("change")

        field = Control(on_change=change)
        button = Control(content="Sensitive dynamic label", icon="Icons.SAVE",
                         on_click=click)
        root = Control(controls=[button, field])
        wrapped = applog.instrument_ui(root, "employees")
        self.assertEqual(wrapped, 2)
        self.assertEqual(applog.instrument_ui(root, "employees"), 0)
        button.on_click(object())
        field.on_change(type("Event", (), {"data": "private form value"})())
        text = Path(applog.session_path()).read_text(encoding="utf-8")
        self.assertEqual(calls, ["click", "change"])
        self.assertIn("ui-interaction view=employees event=on_click control=Control", text)
        self.assertIn("action=icon:SAVE", text)
        self.assertIn("ui-interaction view=employees event=on_change", text)
        self.assertNotIn("Sensitive dynamic label", text)
        self.assertNotIn("private form value", text)
        self.assertEqual(applog.ui_event_count(), 2)

    def test_log_formatter_redacts_credentials_and_identifiers(self):
        applog.error(
            "token=abc123 password=hunter2 user=person@example.com "
            "device=88:57:21:B8:AC:29"
        )
        text = Path(applog.session_path()).read_text(encoding="utf-8")
        for secret in ("abc123", "hunter2", "person@example.com", "88:57:21:B8:AC:29"):
            self.assertNotIn(secret, text)
        self.assertIn("[REDACTED]", text)
        self.assertIn("[EMAIL]", text)
        self.assertIn("[MAC]", text)

    def test_support_archive_contains_diagnostics_without_raw_network_addresses(self):
        with patch("portable_runtime.bridge_healthy", return_value=True), \
                patch("portable_runtime.port_open", return_value=True), \
                patch("portable_runtime.tool_path", return_value=None):
            path, count, size = applog.export_zip(
                directory=TEMP_LOGS, view="logs",
                dest=os.path.join(TEMP_LOGS, "support.zip"))
        self.assertTrue(path)
        self.assertGreater(count, 0)
        self.assertGreater(size, 0)
        with zipfile.ZipFile(path) as archive:
            report = json.loads(archive.read("diagnostics.json"))
            self.assertEqual(report["application"]["view"], "logs")
            self.assertEqual(report["local_services"]["bridge_health_endpoint"], "pass")
            self.assertTrue(report["privacy"]["form_values_collected"] is False)
            self.assertNotIn("hostname", report)
            session_info = archive.read("session-info.txt").decode("utf-8")
            self.assertNotIn(socket_hostname(), session_info)

    def test_support_archive_includes_all_retained_app_and_service_logs(self):
        with tempfile.TemporaryDirectory(prefix="roztash-all-logs-") as temp:
            log_dir = Path(temp) / "logs"
            cf_home = Path(temp) / "cloudflared"
            network_log_dir = Path(temp) / "Desktop" / "roztash_network_diag"
            log_dir.mkdir()
            cf_home.mkdir()
            network_log_dir.mkdir(parents=True)
            expected = set()
            for index in range(8):
                main = log_dir / f"app-20261202-0000{index}.log"
                rotated = Path(str(main) + ".1")
                main.write_text(f"session {index}\n", encoding="utf-8")
                rotated.write_text("token=private-token name='Private Person'\n",
                                   encoding="utf-8")
                expected.update((main.name, rotated.name))
            for service in ("bridge", "mqtt", "web"):
                path = log_dir / f"service-{service}.log"
                path.write_text(f"{service} started\n", encoding="utf-8")
                expected.add(path.name)
            tunnel_log = cf_home / "rosetash-tunnel.log"
            tunnel_log.write_text("tunnel started\n", encoding="utf-8")
            expected.add(tunnel_log.name)
            network_log = network_log_dir / "network_fix_20261202_120000.log"
            network_log.write_text(
                "[2026-12-02 12:00:00] میزبان: private-host\n"
                "[2026-12-02 12:00:01] IPv4: 192.168.10.24/24 — "
                "دروازه: 192.168.10.1\n",
                encoding="utf-8",
            )
            expected.add(network_log.name)
            (log_dir / "live.db").write_bytes(b"database")
            (log_dir / "bridge-auth.key").write_text("private-key",
                                                      encoding="utf-8")

            with patch.dict(os.environ, {
                    "ROZTASH_CF_HOME": str(cf_home), "USERPROFILE": temp}):
                archive_path, count, size = applog.export_zip(
                    directory=str(log_dir),
                    dest=str(log_dir / "support-all.zip"),
                )

            self.assertTrue(archive_path)
            self.assertEqual(count, len(expected))
            self.assertGreater(size, 0)
            with zipfile.ZipFile(archive_path) as archive:
                self.assertTrue(expected.issubset(set(archive.namelist())))
                self.assertNotIn("live.db", archive.namelist())
                self.assertNotIn("bridge-auth.key", archive.namelist())
                rotated = archive.read("app-20261202-00000.log.1").decode("utf-8")
                self.assertNotIn("private-token", rotated)
                self.assertNotIn("Private Person", rotated)
                self.assertIn("name=[REDACTED]", rotated)
                network = archive.read(network_log.name).decode("utf-8")
                self.assertNotIn("private-host", network)
                self.assertIn("192.168.10.x/24", network)
                self.assertIn("2026-12-02 12:00:01", network)

    def test_network_check_records_summary_without_gateway_details(self):
        def diagnostic(actor, action, gw="", request_id=""):
            if action == "logs":
                return True, {"request_id": "diag-request"}
            return True, {"status": "done", "logs": []}

        fake_live = types.SimpleNamespace(
            discover_gateways=lambda actor: (True, [{"id": "private-gateway"}]),
            live_status=lambda force: {
                "ok": True,
                "gateways": [{"gw": "private-gateway", "online": True},
                             {"online": False}],
            },
            gateway_diagnostic=diagnostic,
        )
        with patch.dict(sys.modules, {"live": fake_live}):
            from diagnostics import run_network_check
            result = run_network_check("admin@example.com")
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["gateway_responses"], 1)
        self.assertEqual(result["online_gateways"], 1)
        self.assertEqual(result["firmware_log_capture"]["captured_gateways"], 1)
        text = Path(applog.session_path()).read_text(encoding="utf-8")
        self.assertNotIn("private-gateway", text)

    def test_network_check_archives_redacted_esp32_logs(self):
        def diagnostic(actor, action, gw="", request_id=""):
            if action == "logs":
                return True, {"request_id": "diag-request"}
            return True, {"status": "done", "logs": [
                {"uptime_ms": 5300, "line":
                 "measurement_ack stage=2 accepted=1 mac=aa:bb:cc:dd:ee:01"},
                {"uptime_ms": 5400, "line":
                 "dhcp ip=192.168.10.24 email=person@example.com"},
            ]}

        fake_live = types.SimpleNamespace(
            discover_gateways=lambda actor: (True, [{"id": "private-gateway"}]),
            live_status=lambda force: {
                "ok": True,
                "gateways": [{"gw": "private-gateway", "online": True}],
            },
            gateway_diagnostic=diagnostic,
        )
        with tempfile.TemporaryDirectory(prefix="roztash-esp32-logs-") as temp:
            with patch.dict(os.environ, {"ROZTASH_LOG_DIR": temp}), \
                    patch.dict(sys.modules, {"live": fake_live}), \
                    patch("portable_runtime.bridge_healthy", return_value=True), \
                    patch("portable_runtime.port_open", return_value=True), \
                    patch("portable_runtime.tool_path", return_value=None):
                applog.setup(directory=temp, force=True)
                from diagnostics import run_network_check
                result = run_network_check("admin@example.com")
                archive_path, count, _ = applog.export_zip(
                    directory=temp, dest=os.path.join(temp, "esp32.zip"))
                applog.close()

            self.assertEqual(result["firmware_log_capture"]["captured_gateways"], 1)
            self.assertTrue(archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                captures = [name for name in archive.namelist()
                            if name.startswith("esp32-logs-")]
                self.assertEqual(len(captures), 1)
                firmware_log = archive.read(captures[0]).decode("utf-8")
                report = json.loads(archive.read("diagnostics.json"))
            self.assertIn("measurement_ack stage=2 accepted=1", firmware_log)
            self.assertNotIn("aa:bb:cc:dd:ee:01", firmware_log)
            self.assertNotIn("192.168.10.24", firmware_log)
            self.assertNotIn("person@example.com", firmware_log)
            self.assertNotIn("private-gateway", firmware_log)
            self.assertEqual(
                report["gateway_discovery"]["firmware_log_capture"]
                ["captured_gateways"], 1)

    def test_invalid_mqtt_port_is_reported_as_configuration_error(self):
        from diagnostics import collect_diagnostics
        with patch.dict(os.environ, {"ROZTASH_MQTT_PORT": "70000"}), \
                patch("portable_runtime.bridge_healthy", return_value=True), \
                patch("portable_runtime.port_open") as port_open, \
                patch("portable_runtime.tool_path", return_value=None):
            report = collect_diagnostics(view="logs")
        self.assertEqual(report["configuration_errors"]["mqtt_port"], "invalid")
        self.assertEqual(report["local_services"]["mqtt_broker_loopback_tcp"],
                         "error")
        self.assertFalse(port_open.called)


def socket_hostname():
    import socket
    return socket.gethostname()


if __name__ == "__main__":
    unittest.main()
