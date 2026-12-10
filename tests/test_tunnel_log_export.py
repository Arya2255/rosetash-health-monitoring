# -*- coding: utf-8 -*-
"""لاگ تونل کلادفلر باید در خروجی لاگ باشد (فایل در پوشهٔ کلادفلر است)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import applog  # noqa: E402
import remote  # noqa: E402


class TunnelLogExportTests(unittest.TestCase):
    def test_tunnel_log_from_cloudflare_home_is_exported(self):
        with tempfile.TemporaryDirectory() as cf, tempfile.TemporaryDirectory() as logs:
            Path(cf, "rosetash-tunnel.log").write_text("ERR tunnel registration failed\n", encoding="utf-8")
            with patch.object(remote, "_home", return_value=cf):
                names = dict(applog._extra_sources(logs))
            self.assertIn("rosetash-tunnel.log", names)
            self.assertIn("registration failed", names["rosetash-tunnel.log"])

    def test_missing_tunnel_log_is_skipped(self):
        with tempfile.TemporaryDirectory() as cf, tempfile.TemporaryDirectory() as logs:
            with patch.object(remote, "_home", return_value=cf):
                names = dict(applog._extra_sources(logs))
            self.assertNotIn("rosetash-tunnel.log", names)


if __name__ == "__main__":
    unittest.main()
