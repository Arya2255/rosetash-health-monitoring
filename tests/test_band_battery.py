"""Offline tests for tools/band_battery.py (no BLE needed).

Real data: the five captured band frames in CAPTURED_FRAMES (CRC16 verified
against pi/f.java u()). Synthetic data: battery replies built with the layout
from mi/b.java h() (payload[5] = percent). No real 04,41 reply has been
captured yet, so the synthetic cases test the parser, not the band.
"""
import importlib.util
import pathlib
import unittest

_HERE = pathlib.Path(__file__).resolve().parent
# Works in the repo layout (tests/ next to tools/) and in a flat folder
# (test_band_battery.py next to band_battery.py).
_CANDIDATES = [
    _HERE / "band_battery.py",
    _HERE.parent / "tools" / "band_battery.py",
    _HERE / "tools" / "band_battery.py",
]
_SCRIPT = next((p for p in _CANDIDATES if p.is_file()), None)
if _SCRIPT is None:
    raise FileNotFoundError("band_battery.py not found next to this test or in tools/")
_spec = importlib.util.spec_from_file_location("band_battery", _SCRIPT)
bb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bb)

# Real reply captured on 2026-12-09 12:04:42 by a live run (valid CRC16, feature 0x41).
LIVE_BATTERY_REPLY = "BA 31 00 07 22 BF 00 02 04 00 41 00 02 64 00"

CAPTURED_FRAMES = [
    ("BA 21 00 05 33 EE 00 0A A7 00 1F 00 00", "33 EE"),
    ("BA 21 00 07 F1 B8 00 0B 02 00 70 00 02 01 02", "F1 B8"),
    ("BA 21 00 05 1D 1D 00 0D A6 00 05 00 00", "1D 1D"),
    ("BA 31 00 06 66 50 00 0D A6 00 06 00 01 01", "66 50"),
    ("BA 21 00 0D 29 CB 03 00 0A 00 AB 00 08 52 00 1A 0C 09 01 02 0A", "29 CB"),
]


def fb(s: str) -> bytes:
    return bytes.fromhex(s.replace(" ", ""))


class Crc16Tests(unittest.TestCase):
    def test_captured_frames_crc_matches(self):
        for hexstr, crc in CAPTURED_FRAMES:
            frame = fb(hexstr)
            self.assertEqual(bb.crc16(frame[8:]), int(crc.replace(" ", ""), 16), hexstr)


class BuildFrameTests(unittest.TestCase):
    def test_battery_request_bytes(self):
        # 04,40 request, seq 1, CRC16 0x85A7 (same as pi/f.java u() on 04 00 40 00 00)
        self.assertEqual(
            bb.battery_request(1).hex(" ").upper(),
            "BA 21 00 05 85 A7 00 01 04 00 40 00 00",
        )

    def test_request_is_not_the_reply_code(self):
        self.assertEqual(bb.FEATURE_BATTERY_REQ, 0x40)
        self.assertEqual(bb.FEATURE_BATTERY_RSP, 0x41)
        self.assertEqual(bb.battery_request(1)[10], 0x40)  # feature byte of the request

    def test_handshake_frame_matches_captured(self):
        # captured: BA 21 00 05 33 EE 00 0A A7 00 1F 00 00 (seq 10)
        self.assertEqual(bb.build_frame(10, 0xA7, 0x1F, use_crc16=True).hex(" ").upper(),
                         "BA 21 00 05 33 EE 00 0A A7 00 1F 00 00")

    def test_crc8_variant_header(self):
        frame = bb.battery_request(1, use_crc16=False)
        self.assertEqual(frame[1], 0x20)
        self.assertEqual(frame[4], 0x00)  # CRC-8 sits in the low byte


class ParseFrameTests(unittest.TestCase):
    def test_captured_frames_parse_with_crc_ok(self):
        for hexstr, _ in CAPTURED_FRAMES:
            info = bb.parse_frame(fb(hexstr))
            self.assertIsNotNone(info, hexstr)
            self.assertTrue(info["use_crc16"])

    def test_bad_crc_is_dropped(self):
        frame = bytearray(fb(CAPTURED_FRAMES[0][0]))
        frame[-1] ^= 0x01
        self.assertIsNone(bb.parse_frame(bytes(frame)))

    def test_length_mismatch_is_dropped(self):
        self.assertIsNone(bb.parse_frame(fb(CAPTURED_FRAMES[0][0]) + b"\x00"))


class LiveBatteryReplyTests(unittest.TestCase):
    def test_live_reply_crc_ok_and_percent_100(self):
        info = bb.parse_battery(fb(LIVE_BATTERY_REPLY))
        self.assertIsNotNone(info)
        self.assertEqual(info["raw_percent"], 0x64)
        self.assertEqual(info["percent"], 100)
        self.assertEqual(info["state"], 0)
        self.assertTrue(info["use_crc16"])


class BatteryReplyTests(unittest.TestCase):
    # SYNTHETIC: layout from mi/b.java h(): payload = 04 00 41 00 02 | percent | state
    def _reply(self, percent, state=1, seq=3):
        return bb.build_frame(seq, 0x04, 0x41, bytes([percent, state]), use_crc16=True)

    def test_reads_percent_and_state(self):
        info = bb.parse_battery(self._reply(47, 1))
        self.assertEqual(info["percent"], 47)
        self.assertEqual(info["state"], 1)

    def test_percent_is_clamped_to_100(self):
        info = bb.parse_battery(self._reply(120))
        self.assertEqual(info["percent"], 100)
        self.assertEqual(info["raw_percent"], 120)

    def test_request_echo_is_not_a_battery_reply(self):
        self.assertIsNone(bb.parse_battery(bb.battery_request(1)))

    def test_bad_crc_reply_is_ignored(self):
        frame = bytearray(self._reply(47))
        frame[5] ^= 0xFF
        self.assertIsNone(bb.parse_battery(bytes(frame)))


class AssemblerTests(unittest.TestCase):
    def test_frame_split_over_two_notifications(self):
        frame = bb.build_frame(3, 0x04, 0x41, bytes([47, 1]))
        asm = bb.FrameAssembler()
        self.assertEqual(asm.feed(frame[:5]), [])
        out = asm.feed(frame[5:])
        self.assertEqual(out, [frame])

    def test_two_frames_in_one_notification(self):
        a = bb.build_frame(1, 0x04, 0x41, bytes([10, 0]))
        b = bb.build_frame(2, 0x04, 0x41, bytes([20, 0]))
        self.assertEqual(bb.FrameAssembler().feed(a + b), [a, b])


if __name__ == "__main__":
    unittest.main()
