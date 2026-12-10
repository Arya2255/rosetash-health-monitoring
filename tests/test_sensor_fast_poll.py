"""Static checks: temperature/humidity are sampled every 2 s, not once per health window."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "firmware" / "gateway"


class SensorFastPollTests(unittest.TestCase):
    def setUp(self):
        self.ino = (ROOT / "gateway.ino").read_text(encoding="utf-8")

    def test_sensor_period_is_dht11_minimum(self):
        self.assertIn("static const uint32_t kSensorPeriodMs = 2000;", self.ino)

    def test_sensor_is_read_outside_the_health_window(self):
        loop_start = self.ino.index("B0) دما و رطوبت")
        window = self.ino.index("// B) sequential health windows")
        self.assertLess(loop_start, window)
        block = self.ino[loop_start:window]
        self.assertIn("uint32_t(now - last_dht_read_ms) >= kSensorPeriodMs", block)
        self.assertIn("readDht(now) == 1", block)

    def test_changed_reading_triggers_an_immediate_status(self):
        block = self.ino[self.ino.index("B0) دما و رطوبت"):self.ino.index("// B) sequential health windows")]
        self.assertIn("mqtt.requestStatusPublish();", block)
        self.assertIn("fabsf(dht_temperature - prev_t) >= 0.05f", block)


if __name__ == "__main__":
    unittest.main()
