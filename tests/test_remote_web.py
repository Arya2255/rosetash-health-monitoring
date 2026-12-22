"""Tunnel status must not claim the web app is ready on a closed origin."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import remote


class RemoteWebStatusTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(remote, 'ensure_config', return_value={
            'ok': True, 'host': 'panel.example.test', 'zone': 'example.test',
        }))
        self.enterContext(patch.object(remote, 'tunnel_running', return_value=True))
        # این تست‌ها رفتار «سرور وب» را می‌سنجند، نه اتصال تونل؛ اتصال را وصل
        # و ثابت فرض کن تا به API/urlopen واقعی وابسته نباشند.
        self.enterContext(patch.object(remote, 'tunnel_connected', return_value=(True, "")))
        self.enterContext(patch.object(remote, 'allowed_emails', return_value=['admin@example.test']))
        self.enterContext(patch.object(remote, 'public_url', return_value='https://panel.example.test'))
        self.enterContext(patch.object(remote, 'bin_ready', return_value=True))

    def test_live_tunnel_with_closed_origin_reports_web_unavailable(self):
        with patch.object(remote.urllib.request, 'urlopen', side_effect=ConnectionRefusedError):
            status = remote.status()
        self.assertFalse(status.get('web_running', True))
        self.assertEqual(status['label'], 'سرور وب خاموش است')
        self.assertNotIn('پنل از اینترنت با قفل ایمیلی کلادفلر باز است', status['detail'])

    def test_live_tunnel_with_flet_origin_reports_components_ready(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'<html><script src="flutter_bootstrap.js"></script></html>'
        response.__enter__.return_value = response
        with patch.object(remote.urllib.request, 'urlopen', return_value=response) as request:
            status = remote.status()
        self.assertTrue(status.get('web_running', False))
        self.assertEqual(status['label'], 'فعال')
        self.assertIn('سرور وب', status['detail'])
        self.assertEqual(request.call_args.args[0], 'http://127.0.0.1:8550/')

    def test_unrelated_http_service_does_not_count_as_flet(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'<html>Other service</html>'
        response.__enter__.return_value = response
        with patch.object(remote.urllib.request, 'urlopen', return_value=response):
            status = remote.status()
        self.assertFalse(status.get('web_running', True))


class HonestTunnelStatusTests(unittest.TestCase):
    """وضعیت باید وقتی cloudflared بالاست ولی به کلادفلر نرسیده، صادقانه باشد."""

    def setUp(self):
        self.enterContext(patch.object(remote, 'ensure_config', return_value={
            'ok': True, 'host': 'panel.example.test', 'zone': 'example.test'}))
        self.enterContext(patch.object(remote, 'allowed_emails',
                                       return_value=['admin@example.test']))
        self.enterContext(patch.object(remote, 'public_url',
                                       return_value='https://panel.example.test'))
        self.enterContext(patch.object(remote, 'bin_ready', return_value=True))

    def test_process_running_but_not_connected_is_reported_honestly(self):
        self.enterContext(patch.object(remote, 'tunnel_running', return_value=True))
        self.enterContext(patch.object(remote, 'tunnel_connected',
                                       return_value=(False, "تونل اتصال زنده‌ای به کلادفلر ندارد")))
        with patch.object(remote.urllib.request, 'urlopen',
                          side_effect=ConnectionRefusedError):
            status = remote.status()
        self.assertTrue(status['running'])
        self.assertFalse(status['connected'])
        self.assertEqual(status['label'], 'تونل وصل نیست')
        self.assertIn('کلادفلر', status['detail'])
        self.assertNotEqual(status['label'], 'فعال')

    def test_not_running_means_not_connected(self):
        self.enterContext(patch.object(remote, 'tunnel_running', return_value=False))
        self.enterContext(patch.object(remote, 'tunnel_connected',
                                       return_value=(False, "")))
        status = remote.status()
        self.assertFalse(status['running'])
        self.assertFalse(status['connected'])
        self.assertEqual(status['label'], 'غیرفعال')

    def test_connected_and_locked_with_web_is_active(self):
        self.enterContext(patch.object(remote, 'tunnel_running', return_value=True))
        self.enterContext(patch.object(remote, 'tunnel_connected',
                                       return_value=(True, "")))
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'<script src="flutter_bootstrap.js"></script>'
        response.__enter__.return_value = response
        with patch.object(remote.urllib.request, 'urlopen', return_value=response):
            status = remote.status()
        self.assertTrue(status['connected'])
        self.assertEqual(status['label'], 'فعال')


class TunnelConnectedTests(unittest.TestCase):
    """tunnel_connected() باید conns تونل را از API کلادفلر بخواند."""

    def setUp(self):
        remote._conn_cache.update({"t": 0.0, "val": None})
        self.addCleanup(lambda: remote._conn_cache.update({"t": 0.0, "val": None}))
        self.enterContext(patch.object(remote, 'config', return_value={
            'account_id': 'acct1', 'tunnel_id': 'tid1'}))

    def test_live_conns_means_connected(self):
        with patch.object(remote, '_cf',
                          return_value=(True, {"conns": [{"id": "c1"}],
                                               "status": "active"}, "")):
            ok, reason = remote.tunnel_connected(max_age_s=0)
        self.assertTrue(ok)
        self.assertEqual(reason, "")

    def test_empty_conns_means_not_connected(self):
        with patch.object(remote, '_cf',
                          return_value=(True, {"conns": [], "status": "down"}, "")):
            ok, reason = remote.tunnel_connected(max_age_s=0)
        self.assertFalse(ok)
        self.assertIn("کلادفلر", reason)

    def test_api_failure_is_not_connected_and_carries_reason(self):
        with patch.object(remote, '_cf',
                          return_value=(False, {}, "اتصال به کلادفلر برقرار نشد")):
            ok, reason = remote.tunnel_connected(max_age_s=0)
        self.assertFalse(ok)
        self.assertIn("کلادفلر", reason)

    def test_missing_ids_not_connected_without_api_call(self):
        with patch.object(remote, 'config', return_value={}), \
             patch.object(remote, 'tunnel_id_detail', return_value=("", "no id")), \
             patch.object(remote, '_cf') as cf:
            ok, reason = remote.tunnel_connected(max_age_s=0)
        self.assertFalse(ok)
        cf.assert_not_called()


if __name__ == '__main__':
    unittest.main()
