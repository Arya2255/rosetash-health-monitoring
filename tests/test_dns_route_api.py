"""Panel DNS record must be created through the API, not cloudflared (no cert.pem here)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import remote

CFG = {'zone_id': 'zone1', 'host': 'panel.example.test'}
WANT = 'tun1.cfargotunnel.com'


class DnsRouteApiTests(unittest.TestCase):
    def test_creates_record_when_missing(self):
        calls = []

        def fake_cf(path, method='GET', body=None, token=''):
            calls.append((method, path, body))
            if method == 'GET':
                return True, [], ''
            return True, {'id': 'r1'}, ''

        with patch.object(remote, '_cf', side_effect=fake_cf):
            ok, msg = remote.dns_route(dict(CFG), 'tun1')
        self.assertTrue(ok, msg)
        self.assertEqual(calls[0][0], 'GET')
        self.assertIn('type=CNAME', calls[0][1])
        self.assertEqual(calls[1][0], 'POST')
        self.assertEqual(calls[1][1], '/zones/zone1/dns_records')
        self.assertEqual(calls[1][2]['content'], WANT)
        self.assertTrue(calls[1][2]['proxied'])

    def test_updates_record_pointing_elsewhere(self):
        rows = [{'id': 'r9', 'name': 'panel.example.test', 'content': 'old.cfargotunnel.com', 'proxied': True}]
        calls = []

        def fake_cf(path, method='GET', body=None, token=''):
            calls.append((method, path))
            if method == 'GET':
                return True, rows, ''
            return True, {}, ''

        with patch.object(remote, '_cf', side_effect=fake_cf):
            ok, _ = remote.dns_route(dict(CFG), 'tun1')
        self.assertTrue(ok)
        self.assertEqual(calls[1], ('PUT', '/zones/zone1/dns_records/r9'))

    def test_correct_record_is_left_alone(self):
        rows = [{'id': 'r1', 'name': 'panel.example.test', 'content': WANT, 'proxied': True}]
        calls = []

        def fake_cf(path, method='GET', body=None, token=''):
            calls.append(method)
            return True, rows, ''

        with patch.object(remote, '_cf', side_effect=fake_cf):
            ok, _ = remote.dns_route(dict(CFG), 'tun1')
        self.assertTrue(ok)
        self.assertEqual(calls, ['GET'])

    def test_api_error_is_reported(self):
        with patch.object(remote, '_cf', return_value=(False, {}, 'توکن نامعتبر')):
            ok, msg = remote.dns_route(dict(CFG), 'tun1')
        self.assertFalse(ok)
        self.assertIn('توکن', msg)


if __name__ == '__main__':
    unittest.main()
