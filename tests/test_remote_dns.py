"""DNS record for the panel must be created through the API, not the cloudflared CLI."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import remote

TUNNEL = 'a641f2df-46aa-4621-bceb-5633319175dd'
TARGET = TUNNEL + '.cfargotunnel.com'


class RemoteDnsTests(unittest.TestCase):
    def test_creates_cname_when_no_record_exists(self):
        with patch.object(remote, '_cf', side_effect=[(True, [], ''), (True, {}, '')]) as cf:
            ok, _ = remote._register_dns_via_api('zone1', 'panel.example.test', TUNNEL)
        self.assertTrue(ok)
        method, body = cf.call_args_list[1].args[1], cf.call_args_list[1].args[2]
        self.assertEqual(method, 'POST')
        self.assertEqual(body['type'], 'CNAME')
        self.assertEqual(body['name'], 'panel.example.test')
        self.assertEqual(body['content'], TARGET)
        self.assertTrue(body['proxied'])

    def test_existing_correct_record_is_left_alone(self):
        rows = [{'id': 'r1', 'type': 'CNAME', 'content': TARGET}]
        with patch.object(remote, '_cf', return_value=(True, rows, '')) as cf:
            ok, _ = remote._register_dns_via_api('zone1', 'panel.example.test', TUNNEL)
        self.assertTrue(ok)
        self.assertEqual(cf.call_count, 1)

    def test_existing_wrong_cname_is_updated_in_place(self):
        rows = [{'id': 'r1', 'type': 'CNAME', 'content': 'old.cfargotunnel.com'}]
        with patch.object(remote, '_cf', side_effect=[(True, rows, ''), (True, {}, '')]) as cf:
            ok, _ = remote._register_dns_via_api('zone1', 'panel.example.test', TUNNEL)
        self.assertTrue(ok)
        self.assertEqual(cf.call_args_list[1].args[1], 'PUT')
        self.assertTrue(cf.call_args_list[1].args[0].endswith('/dns_records/r1'))

    def test_foreign_non_cname_record_is_not_overwritten(self):
        rows = [{'id': 'r9', 'type': 'A', 'content': '1.2.3.4'}]
        with patch.object(remote, '_cf', return_value=(True, rows, '')) as cf:
            ok, msg = remote._register_dns_via_api('zone1', 'panel.example.test', TUNNEL)
        self.assertFalse(ok)
        self.assertIn('A', msg)
        self.assertEqual(cf.call_count, 1)


if __name__ == '__main__':
    unittest.main()
