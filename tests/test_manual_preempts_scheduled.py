"""Static checks: manual HR/SpO2 pauses the scheduled health window and resumes it at the same band."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "firmware" / "gateway"


class ManualPreemptsScheduledTests(unittest.TestCase):
    def setUp(self):
        self.ino = (ROOT / "gateway.ino").read_text(encoding="utf-8")
        self.cpp = (ROOT / "ble_central.cpp").read_text(encoding="utf-8")
        self.header = (ROOT / "ble_central.h").read_text(encoding="utf-8")
        self.sched = (ROOT / "health_schedule.h").read_text(encoding="utf-8")

    def test_schedule_pauses_and_keeps_its_cursor(self):
        self.assertIn("void pause() { paused_ = true; }", self.sched)
        self.assertIn("void resume() { paused_ = false; }", self.sched)
        self.assertIn("if (!active_ || paused_) return false;", self.sched)
        self.assertIn("if (paused_ || !enabled_ || active_", self.sched)
        self.assertIn("void rewindCurrent() { if (cursor_ > 0) --cursor_; }", self.sched)

    def test_manual_start_stops_other_scheduled_band_at_once(self):
        self.assertIn("pauseScheduledScan(cmac);", self.ino)
        self.assertIn("ble.abortHealthForPreempt();", self.ino)
        self.assertIn("void abortHealthForPreempt();", self.header)
        abort = self.cpp[self.cpp.index("void BleCentral::abortHealthForPreempt"):]
        abort = abort[:abort.index("\n}\n")]
        self.assertIn("cancelled_ = true;", abort)
        self.assertIn("client->disconnect();", abort)
        self.assertIn("client->cancelConnect();", abort)

    def test_same_band_rule_still_rejects_manual(self):
        self.assertIn("if (bandHeld(ble, cmac)) {", self.ino)
        self.assertIn('"band_busy_scheduled"', self.ino)

    def test_scheduled_band_returns_to_queue_and_scan_resumes(self):
        self.assertIn("health_schedule.rewindCurrent();", self.ino)
        self.assertIn("resumeScheduledScan();", self.ino)
        self.assertIn('mqtt.publishEvent("scan_resumed"', self.ino)
        self.assertIn('mqtt.publishEvent("scan_paused"', self.ino)

    def test_vibrate_and_diagnostic_jobs_are_not_preempted(self):
        self.assertIn("!ble.wasVibrate() && !ble.wasDiagnosticProbe()", self.ino)


if __name__ == "__main__":
    unittest.main()
