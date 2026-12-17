"""The owner's rosetash-remote.json may be saved with a UTF-8 BOM by Windows tools."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import remote


class RemoteConfigBomTests(unittest.TestCase):
    def test_config_reads_settings_saved_with_utf8_bom(self):
        doc = {'smtp': {'user': 'sender@example.test', 'password': 'synthetic-only'}}
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {'ROZTASH_CF_HOME': tmp}), \
                patch.object(remote, '_embedded', return_value=''):
            Path(tmp, 'rosetash-remote.json').write_bytes(b'\xef\xbb\xbf' + json.dumps(doc).encode('utf-8'))
            self.assertEqual(remote.config().get('smtp'), doc['smtp'])


if __name__ == '__main__':
    unittest.main()
