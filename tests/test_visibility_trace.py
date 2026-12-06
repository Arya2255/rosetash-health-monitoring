# -*- coding: utf-8 -*-
"""Offline tests for time-correlated visibility tracing."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import visibility_trace


class VisibilityTraceTests(unittest.TestCase):
    @patch("serial.tools.list_ports.comports", return_value=[])
    def test_serial_port_scan_explains_empty_list(self, _comports):
        ports, error = visibility_trace.list_serial_ports()
        self.assertEqual(ports, [])
        self.assertEqual(error, "no_ports")

    @patch("serial.tools.list_ports.comports")
    def test_serial_port_scan_returns_device_and_description(self, comports):
        comports.return_value = [
            type("Port", (), {"device": "COM7", "description": "USB Serial"})(),
        ]
        ports, error = visibility_trace.list_serial_ports()
        self.assertEqual(ports, [("COM7", "USB Serial")])
        self.assertIsNone(error)

    def test_normal_mac_and_bridge_rows(self):
        self.assertEqual(
            visibility_trace.normal_mac("F3:B6:D6:B7:47:D7"),
            "f3:b6:d6:b7:47:d7",
        )
        self.assertEqual(visibility_trace.normal_mac("not-a-mac"), "")
        doc = {
            "bands": [
                {"mac": "F3:B6:D6:B7:47:D7", "rssi": -71, "gw": "gw-a"},
                {"mac": "invalid", "rssi": -60, "gw": "gw-a"},
                {"mac": "AA:BB:CC:DD:EE:02", "rssi": True, "gw": "gw-b"},
            ],
        }
        self.assertEqual(
            visibility_trace.snapshot_band_rows(doc),
            [{"mac": "f3:b6:d6:b7:47:d7", "rssi": -71, "gateway": "gw-a"}],
        )

    def test_measurement_snapshot_logs_status_not_physiological_values(self):
        rows = visibility_trace.snapshot_measurement_rows({
            "health": [{
                "mac": "AA:BB:CC:DD:EE:02", "gw": "gw-a",
                "ts": "2026-12-04T10:00:00Z", "state": "done",
                "fail": "none", "wearing": True, "ended": True,
                "bpm": [78, 79], "n": 2, "avg": 78.5,
            }],
            "vitals": [{
                "mac": "AA:BB:CC:DD:EE:02", "gw": "gw-a",
                "ts": "2026-12-04T10:00:01Z", "battery": 90,
                "spo2_ack": True, "spo2_raw": ["0AB2:5D010203040506"],
            }],
        })
        self.assertEqual(rows[0]["kind"], "health")
        self.assertEqual(rows[0]["sample_count"], 2)
        self.assertNotIn("bpm", rows[0])
        self.assertNotIn("avg", rows[0])
        self.assertEqual(rows[1]["battery"], 90)
        self.assertTrue(rows[1]["spo2_ack"])
        self.assertEqual(rows[1]["spo2_frame_count"], 1)
        self.assertTrue(rows[1]["spo2_valid_frame"])
        self.assertNotIn("spo2", rows[1])

    def test_writer_creates_timestamped_jsonl_and_csv(self):
        with tempfile.TemporaryDirectory(prefix="visibility-trace-") as directory:
            writer = visibility_trace.TraceWriter(directory)
            row = writer.write(
                "laptop_ble",
                "seen",
                mac="AA:BB:CC:DD:EE:02",
                rssi=-68,
            )
            writer.close()
            self.assertTrue(writer.jsonl_path.is_file())
            self.assertTrue(writer.csv_path.is_file())
            self.assertIn("T", row["utc"])
            self.assertEqual(row["mac"], "aa:bb:cc:dd:ee:02")
            sanitized = visibility_trace.safe_detail(
                "ip=192.168.10.24 email=person@example.com token=secret")
            self.assertNotIn("192.168.10.24", sanitized)
            self.assertNotIn("person@example.com", sanitized)
            self.assertNotIn("token=secret", sanitized)


if __name__ == "__main__":
    unittest.main()
