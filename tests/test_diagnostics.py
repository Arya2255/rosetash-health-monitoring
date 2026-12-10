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
        for secret in ("abc123", "hunter2", "person@example.com"):
            self.assertNotIn(secret, text)
        self.assertIn("[REDACTED]", text)
        self.assertIn("[EMAIL]", text)
        # مک مچ‌بند کامل ثبت می‌شود (شناسهٔ دستگاه، نه داده‌ی سلامت)
        self.assertIn("88:57:21:B8:AC:29", text)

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

    def test_network_check_records_summary_without_gateway_details(self):
        fake_live = types.SimpleNamespace(
            discover_gateways=lambda actor: (True, [{"id": "private-gateway"}]),
            live_status=lambda force: {
                "ok": True,
                "gateways": [{"online": True}, {"online": False}],
            },
        )
        with patch.dict(sys.modules, {"live": fake_live}):
            from diagnostics import run_network_check
            result = run_network_check("admin@example.com")
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["gateway_responses"], 1)
        self.assertEqual(result["online_gateways"], 1)
        text = Path(applog.session_path()).read_text(encoding="utf-8")
        self.assertNotIn("private-gateway", text)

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
