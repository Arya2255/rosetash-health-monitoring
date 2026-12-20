#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""دو کلاینت (دو گوشی/دو مرورگر) یک دیتابیس و یک پل را می‌بینند.

سؤال: وقتی چند نفر هم‌زمان با مرورگر/گوشی به پنل وصل می‌شوند، آیا هر کدام
دیتابیس و دادهٔ خودش را می‌سازد؟ پاسخ بر اساس کد «نه» است: پل فقط یک بار
بالا می‌آید و کارگر وب با همان `ROZTASH_BRIDGE_DB` و همان پل والد اجرا
می‌شود. این آزمون همان را روی سرور HTTP واقعی بررسی می‌کند:

  - چهار کلاینت هم‌زمان همان snapshot را می‌خوانند؛
  - نوشتن کلاینت A فوراً برای کلاینت B دیده می‌شود (دیتابیس مشترک)؛
  - پس از چند نشست، فقط یک فایل SQLite ساخته می‌شود (دیتابیس نشست‌محور نیست)؛
  - دستور کارگر وب همان executable با پرچم است و مسیر دیتابیس جدا نمی‌سازد.

اجرا از ریشهٔ مخزن:
    /usr/bin/python3 tests/test_shared_state_clients.py
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_location_policy import IsolatedBridge, bridge


class SharedStateClientTests(IsolatedBridge):
    def setUp(self):
        super().setUp()
        self.state_dir = Path(bridge.DB_PATH).parent
        self.server = bridge.Server(("127.0.0.1", 0), bridge.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, method, path, doc=None):
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8") if doc is not None else None
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        headers = {"Content-Type": "application/json"} if body else {}
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            raw = response.read()
            return response.status, json.loads(raw or b"{}")
        finally:
            conn.close()

    def test_two_simultaneous_clients_read_the_same_snapshot(self):
        self.assertTrue(bridge.upsert_employee({"mac": "aa:bb:cc:dd:ee:01", "name": "کارمند یک"})[0])
        results = {}

        def reader(name):
            status, doc = self.request("GET", "/api/snapshot")
            employees = doc.get("employees") or []
            results[name] = (status,
                             tuple(sorted(e.get("mac") for e in employees)))

        threads = [threading.Thread(target=reader, args=(f"c{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        self.assertEqual(len(results), 4)
        seen = set(results.values())
        self.assertEqual(len(seen), 1, f"کلاینت‌ها دادهٔ متفاوت دیدند: {results}")
        status, macs = next(iter(results.values()))
        self.assertEqual(status, 200)
        self.assertEqual(macs, ("aa:bb:cc:dd:ee:01",))

    def test_write_from_one_client_is_immediately_visible_to_another(self):
        status, doc = self.request("POST", "/api/catalogs",
                                   {"kind": "unit", "name": "واحد تست مشترک"})
        self.assertEqual(status, 200, doc)
        self.assertTrue(doc.get("ok"), doc)

        # catalogs_list به تفکیک نوع است: {"unit": [ {...} ], ...}
        status, doc = self.request("GET", "/api/catalogs")
        self.assertEqual(status, 200)
        units = (doc.get("catalogs") or {}).get("unit") or []
        self.assertIn("واحد تست مشترک", [row.get("name") for row in units])

        # کلاینت «دیگر» (اتصال و نشست جدا) همان رکورد را در snapshot می‌بیند.
        status, doc = self.request("GET", "/api/snapshot")
        self.assertEqual(status, 200)
        units = (doc.get("catalogs") or {}).get("unit") or []
        self.assertIn("واحد تست مشترک", [row.get("name") for row in units])

    def test_only_one_database_file_exists_after_multiple_sessions(self):
        for _ in range(3):
            status, _doc = self.request("GET", "/api/snapshot")
            self.assertEqual(status, 200)
        self.request("POST", "/api/catalogs", {"kind": "unit", "name": "واحد دوم"})
        self.request("GET", "/api/snapshot")
        databases = sorted(p.name for p in self.state_dir.iterdir() if p.suffix in (".db", ".sqlite"))
        self.assertEqual(databases, ["state.db"], f"دیتابیس نشست‌محور ساخته شد: {databases}")

    def test_web_worker_shares_the_parent_state_directory(self):
        """کارگر وب همان executable با پرچم است؛ مسیر حالت/dیتابیس را عوض نمی‌کند."""
        with tempfile.TemporaryDirectory(prefix="roztash-state-") as root:
            env = {"ROZTASH_HOME": root}
            with patch.dict(os.environ, env, clear=True):
                portable = self._import_portable_runtime()
                resolved = portable.configure_state()
                self.assertEqual(Path(resolved), Path(root))
                self.assertEqual(os.environ["ROZTASH_BRIDGE_DB"],
                                 str(Path(root) / "state" / "live.db"))
                web_cmd = portable.worker_command("web")
                self.assertTrue(any("--worker-web" in part for part in web_cmd), web_cmd)
                self.assertNotIn("ROZTASH_BRIDGE_DB", web_cmd)

    @staticmethod
    def _import_portable_runtime():
        import importlib
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
        return importlib.import_module("portable_runtime")


if __name__ == "__main__":
    unittest.main(verbosity=2)
