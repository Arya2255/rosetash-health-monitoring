# -*- coding: utf-8 -*-
"""Runs the firmware's pure C++ host tests (no Arduino, no BLE) with g++.

اجرا: python tests/test_firmware_host.py
نیاز: g++ در PATH و کتابخانهٔ ArduinoJson (مسیر پیش‌فرض یا متغیر ARDUINOJSON_SRC).
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GW = ROOT / "firmware" / "gateway"
DEFAULT_AJ = Path.home() / "Documents" / "Arduino" / "libraries" / "ArduinoJson" / "src"
TESTS = ["host_test/test_band_assignment.cpp", "host_test/test_gas_monitor.cpp", "host_test/test_conn_slots.cpp", "host_test/test_lane_dispatch.cpp", "host_test/test_scan_gate.cpp"]


def main() -> None:
    gxx = shutil.which("g++")
    if not gxx:
        print("SKIP - g++ not found")
        return
    aj = Path(os.environ.get("ARDUINOJSON_SRC") or DEFAULT_AJ)
    if not (aj / "ArduinoJson.h").exists():
        raise SystemExit(f"ArduinoJson not found at {aj}; set ARDUINOJSON_SRC")
    with tempfile.TemporaryDirectory() as tmp:
        for src in TESTS:
            exe = Path(tmp) / (Path(src).stem + (".exe" if os.name == "nt" else ""))
            build = subprocess.run(
                [gxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(GW), "-I", str(aj),
                 str(GW / src), "-o", str(exe)], capture_output=True, text=True)
            if build.returncode:
                raise SystemExit(f"compile failed: {src}\n{build.stderr}")
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            if run.returncode:
                raise SystemExit(f"host test failed: {src}\n{run.stdout}{run.stderr}")
            print(run.stdout.strip())
    print("OK - firmware host tests passed")


if __name__ == "__main__":
    sys.exit(main())
