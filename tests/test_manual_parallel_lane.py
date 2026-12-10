"""Static checks for the manual HR/SpO2 lane that runs beside the scheduled scan."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "firmware" / "gateway"


class ManualParallelLaneTests(unittest.TestCase):
    def setUp(self):
        self.ino = (ROOT / "gateway.ino").read_text(encoding="utf-8")
        self.cpp = (ROOT / "ble_central.cpp").read_text(encoding="utf-8")
        self.header = (ROOT / "ble_central.h").read_text(encoding="utf-8")

    def test_manual_lane_is_a_second_instance_with_its_own_connection(self):
        self.assertIn("static BleCentral ble_manual;", self.ino)
        self.assertIn("ble_manual.beginManual(", self.ino)
        self.assertIn("ble.linkManual(&ble_manual);", self.ino)
        self.assertIn("void beginManual(uint32_t measure_timeout_ms);", self.header)
        self.assertIn("xTaskCreate(workerEntry, \"manual-gatt\"", self.cpp)
        self.assertNotIn("NimBLEDevice::init", self.cpp[self.cpp.index("void BleCentral::beginManual"):
                                                        self.cpp.index("// --- leased policy")])

    def test_both_lanes_share_one_connect_gate(self):
        self.assertIn("bool BleCentral::connectGated(", self.cpp)
        self.assertEqual(self.cpp.count("connectGated(c, addr, !warm)"), 2)
        self.assertNotIn("c->connect(addr, !warm)", self.cpp)
        self.assertIn("!connectGateBusy()", self.cpp)

    def test_policy_and_sightings_reach_the_manual_lane(self):
        self.assertIn("if (manual_lane_) manual_lane_->setScanPolicy(policy, received_ms);", self.cpp)
        self.assertIn("if (manual_lane_) manual_lane_->stopScanPolicy();", self.cpp)
        self.assertIn("if (manual_lane_) manual_lane_->importSighting(forwarded);", self.cpp)

    def test_same_band_rules(self):
        self.assertIn('"band_busy_scheduled"', self.ino)
        self.assertIn('"band_busy_manual"', self.ino)
        self.assertIn("bandHeld(ble, cmac)", self.ino)
        self.assertIn("bandHeld(ble_manual, mac.data())", self.ino)

    def test_manual_lane_logs_its_transitions(self):
        self.assertIn('Serial.printf("[manual] job started', self.ino)
        self.assertIn('Serial.printf("[manual] rejected', self.ino)
        self.assertIn("manualMeasureStarted()", self.ino)
        self.assertIn('finishManualMeasure("measure_reject", "band_busy_scheduled")', self.ino)
        self.assertIn("finishManualMeasure(\"measure_done\")", self.ino)

    def test_scheduled_scan_timing_and_cap_are_unchanged(self):
        self.assertIn("static const uint16_t kVitalsEveryN = 1;", self.ino)
        self.assertIn("if (now - last_presence_ms >= 10000)", self.ino)
        self.assertIn("ble.pruneStale(now, 60000);", self.ino)
        self.assertIn("static constexpr int kMaxSamples = 32;", self.header)
        self.assertIn("scan_->setInterval(scan_interval_ms_);", self.cpp)
        self.assertIsNotNone(re.search(r"health_schedule\.openIfDue\(mqtt\.policy\(\), millis\(\)\)", self.ino))


if __name__ == "__main__":
    unittest.main()
