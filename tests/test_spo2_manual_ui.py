"""Employee profile: manual SpO2 mode and result text, with synthetic bridge data only."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live_dashboard_alerts import EMPLOYEE, MAC, fake_app, tagged, text, walk
import views.employee_detail as employee_detail
import flet as ft


class SpO2ManualUiTests(unittest.TestCase):
    def setUp(self):
        self.app = fake_app("employee")
        self.app.state.update(emp=MAC, empd_gen=0, admin_email="admin@example.test")
        self.employee = {**EMPLOYEE, "scan_paused": False, "manual_measurement": None}

    def build(self):
        with patch.object(employee_detail, "live_employees", return_value=[self.employee]):
            self.view = employee_detail.employee_detail_view(self.app)
        return self.view

    def test_spo2_manual_button_is_enabled_for_registered_employee_without_shift(self):
        self.employee["scan_allowed"] = False  # outside shift: must not block manual mode
        self.build()
        self.assertFalse(tagged(self.view, "employee:measure_spo2").disabled)
        self.assertFalse(tagged(self.view, "employee:measure_hr").disabled)

    def test_paused_employee_disables_both_manual_buttons(self):
        self.employee["scan_paused"] = True
        self.build()
        self.assertTrue(tagged(self.view, "employee:measure_spo2").disabled)
        self.assertTrue(tagged(self.view, "employee:measure_hr").disabled)

    def test_typed_spo2_entry_is_gone(self):
        self.build()
        fields = [c for c in walk(self.view) if isinstance(c, ft.TextField)]
        self.assertFalse(any("اکسیژن" in str(c.label or "") or "اكسيژن" in str(c.label or "") for c in fields))
        self.assertFalse(any(getattr(c, "text", None) == "ثبت دستی" for c in walk(self.view)))

    def test_done_result_shows_heart_rate_and_spo2_with_dash_for_missing(self):
        self.employee["manual_measurement"] = {"request_id": "measure-synthetic", "status": "done",
                                               "bpm": 81, "spo2": 96}
        self.build()
        feedback = tagged(self.view, "employee:measure-feedback").value
        self.assertIn("۸۱", feedback)
        self.assertIn("۹۶٪", feedback)

    def test_done_result_without_spo2_shows_dash_not_a_value(self):
        self.employee["manual_measurement"] = {"request_id": "measure-synthetic", "status": "done",
                                               "bpm": 81, "spo2": None}
        self.build()
        feedback = tagged(self.view, "employee:measure-feedback").value
        self.assertIn("۸۱", feedback)
        self.assertIn("اکسیژن خون: —", feedback)


if __name__ == "__main__":
    unittest.main()
