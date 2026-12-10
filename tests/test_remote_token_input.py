"""The app takes the Cloudflare API token itself; a rejected token writes nothing."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import remote

GOOD = 'x' * 40


class SaveApiTokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.enterContext(patch.dict(os.environ, {'ROZTASH_CF_HOME': self.tmp}))
        os.environ.pop('ROZTASH_CF_API_TOKEN', None)
        os.environ.pop('ROSETASH_CF_API_TOKEN', None)
        self.path = os.path.join(self.tmp, 'rosetash-cf-api-token')

    def test_empty_and_malformed_are_rejected_without_calling_cloudflare(self):
        for raw in ('', '   ', 'short', 'has space in the middle of a long string here'):
            with patch.object(remote, '_cf') as cf:
                ok, _msg = remote.save_api_token(raw)
            self.assertFalse(ok)
            self.assertFalse(cf.called)
            self.assertFalse(os.path.exists(self.path))

    def test_rejected_by_cloudflare_writes_nothing(self):
        with patch.object(remote, '_cf', return_value=(False, {}, 'Invalid API Token')):
            ok, _msg = remote.save_api_token(GOOD)
        self.assertFalse(ok)
        self.assertFalse(os.path.exists(self.path))
        self.assertFalse(remote.token_saved())

    def test_accepted_token_is_saved(self):
        with patch.object(remote, '_cf', return_value=(True, {'status': 'active'}, '')) as cf:
            ok, _msg = remote.save_api_token('  ' + GOOD + '\n')
        self.assertTrue(ok)
        self.assertEqual(cf.call_args.kwargs.get('token'), GOOD)
        with open(self.path, encoding='utf-8') as fh:
            self.assertEqual(fh.read(), GOOD)
        self.assertTrue(remote.token_saved())
        if os.name != 'nt':
            self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_env_token_is_reported_as_overriding(self):
        with patch.dict(os.environ, {'ROZTASH_CF_API_TOKEN': GOOD}):
            with patch.object(remote, '_cf', return_value=(True, {}, '')):
                ok, msg = remote.save_api_token(GOOD)
        self.assertTrue(ok)
        self.assertIn('ROZTASH_CF_API_TOKEN', msg)


if __name__ == '__main__':
    unittest.main()
