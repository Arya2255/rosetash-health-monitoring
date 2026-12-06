"""Dedicated diagnostics screen: manual HR, battery probe and save destination."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import components.gateway_diagnostics as gateway_ui
import views.diagnostics as diagnostics


def walk(control):
    yield control
    content = getattr(control, "content", None)
    if content is not None and not isinstance(content, str):
        yield from walk(content)
    for child in getattr(control, "controls", None) or []:
        yield from walk(child)


def find_data(control, value):
    return [item for item in walk(control) if getattr(item, "data", None) == value]


class Page:
    def __init__(self):
        self.services = []
        self.updates = 0
        self.web = False

    def update(self):
        self.updates += 1


class App:
    def __init__(self, role="owner"):
        self.page = Page()
        self.state = {
            "view": "diagnostics",
            "admin_email": "owner@example.test",
            "role": role,
            "logged_in": True,
            "diagnostics_gen": 0,
        }


EMPLOYEES = [{
    "mac": "aa:bb:cc:dd:ee:01",
    "name": "کارمند نمونه",
    "registered": True,
}]


class DiagnosticsViewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = App()
        self.patches = [
            patch.object(diagnostics.diagnostic_data, "live_employees",
                         return_value=EMPLOYEES),
            patch.object(diagnostics.diagnostic_data, "live_gateways",
                         return_value=[{"gw": "gw-a", "online": True}]),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    async def test_manual_heart_rate_uses_selected_registered_band(self):
        with patch.object(diagnostics.diagnostic_data, "send_measure",
                          return_value=(True, "درخواست در صف گیت‌وی است")) as send:
            screen = diagnostics.diagnostics_view(self.app)
            button = find_data(screen, "diagnostics:manual-heart-rate")[0]
            await button.on_click(None)

        send.assert_called_once_with(
            EMPLOYEES[0]["mac"], actor="owner@example.test", vitals_type="hr")
        status = find_data(screen, "diagnostics:measure-status")[0]
        self.assertIn("درخواست در صف", status.value)

    async def test_export_uses_selected_zip_path_after_collecting_diagnostics(self):
        destination = r"C:\Temp\roztash-support.zip"

        class Picker:
            async def save_file(self, **kwargs):
                self.kwargs = kwargs
                return destination

        picker = Picker()
        self.app._diagnostics_file_picker = picker
        network_result = {
            "firmware_log_capture": {
                "captured_gateways": 1,
                "requested_gateways": 1,
            },
        }
        with patch.object(diagnostics, "run_network_check",
                          return_value=network_result) as check, \
                patch.object(diagnostics.applog, "export_zip",
                             return_value=(destination, 4, 2048)) as export, \
                patch.object(diagnostics.asyncio, "to_thread",
                             new=AsyncMock(side_effect=lambda func, *args, **kwargs:
                                           func(*args, **kwargs))):
            screen = diagnostics.diagnostics_view(self.app)
            button = find_data(screen, "diagnostics:export")[0]
            await button.on_click(None)

        check.assert_called_once_with("owner@example.test")
        export.assert_called_once_with(dest=destination, view="diagnostics")
        self.assertEqual(picker.kwargs["allowed_extensions"], ["zip"])
        status = find_data(screen, "diagnostics:export-status")[0]
        self.assertIn(destination, status.value)

        request_id = "diag-" + "1" * 32
        responses = [
            (True, {"request_id": request_id, "status": "pending"}),
            (True, {
                "request_id": request_id,
                "status": "done",
                "devices": [{"mac": EMPLOYEES[0]["mac"], "rssi": -52}],
            }),
            (True, {"request_id": request_id, "status": "pending"}),
            (True, {
                "request_id": request_id,
                "status": "done",
                "mac": EMPLOYEES[0]["mac"],
                "connected": True,
                "battery": 87,
            }),
        ]
        with patch.object(gateway_ui.gateway_data, "gateway_diagnostic",
                          side_effect=responses), \
                patch.object(gateway_ui.asyncio, "to_thread",
                             new=AsyncMock(side_effect=lambda func, *args, **kwargs:
                                           func(*args, **kwargs))), \
                patch.object(gateway_ui.asyncio, "sleep", new=AsyncMock()), \
                patch.object(gateway_ui.applog, "info") as log_info:
            scan = find_data(screen, "gateway:diagnostic-scan")[0]
            await scan.on_click(None)
            probe = find_data(
                screen, "gateway:diagnostic-probe:" + EMPLOYEES[0]["mac"])
            self.assertEqual(len(probe), 1)
            self.assertEqual(probe[0].content, "دریافت باتری")
            await probe[0].on_click(None)

        self.assertTrue(any(
            "battery=%s" in str(call.args) and 87 in call.args
            for call in log_info.call_args_list
        ))

    def test_viewer_cannot_open_owner_diagnostics(self):
        viewer = App(role="viewer")
        with patch.object(diagnostics.diagnostic_data, "live_employees") as load:
            screen = diagnostics.diagnostics_view(viewer)
        load.assert_not_called()
        self.assertFalse(find_data(screen, "diagnostics:export"))
        self.assertFalse(find_data(screen, "diagnostics:manual-heart-rate"))


if __name__ == "__main__":
    unittest.main()
