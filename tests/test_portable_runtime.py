"""Verify portable startup paths using isolated temporary state only."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import portable_runtime as runtime


class PortableRuntimeTests(unittest.TestCase):
    def test_paths_point_to_writable_persistent_state(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{},clear=True):
            result = runtime.configure_state(Path(tmp)/'profile')
            self.assertEqual(Path(os.environ['ROZTASH_BRIDGE_DB']),result/'state/live.db')
            self.assertEqual(Path(os.environ['ROZTASH_CONFIG_HOME']),result)
            self.assertEqual(Path(os.environ['ROZTASH_CF_HOME']),result/'cloudflared')
            self.assertTrue((result/'logs').is_dir())

    def test_explicit_external_bridge_override_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'ROZTASH_BRIDGE':'http://example.invalid:9000'},clear=True):
            runtime.configure_state(Path(tmp))
            self.assertEqual(os.environ['ROZTASH_BRIDGE'],'http://example.invalid:9000')

    def test_valid_existing_bridge_is_reused_and_not_owned(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{},clear=True):
            runtime.configure_state(Path(tmp))
            supervisor=runtime.LocalServices(Path(tmp))
            with patch.object(runtime,'bridge_healthy',return_value=True),patch.object(runtime.subprocess,'Popen') as spawn:
                supervisor.start_bridge()
            spawn.assert_not_called()
            self.assertEqual(supervisor.children,[])

    def test_child_web_worker_skips_parent_owned_services_lock(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(runtime,'initialize',return_value=Path(tmp)), \
             patch.object(runtime.LocalServices,'acquire') as acquire, \
             patch.dict(os.environ,{'ROZTASH_CHILD_WORKER':'web'}):
            self.assertIsNone(runtime.start_services(web=True))
        acquire.assert_not_called()

    def test_child_web_worker_does_not_start_recursive_services(self):
        with patch.dict(os.environ,{'ROZTASH_CHILD_WORKER':'web'},clear=True):
            self.assertFalse(runtime.should_bootstrap())


    def test_tunnel_uses_saved_token_when_env_is_missing(self):
        """در EXE بسته‌بندی‌شده TUNNEL_TOKEN در محیط نیست؛ از توکن ذخیره‌شده/جاسازی‌شده استفاده شود."""
        import types
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'cloudflared').mkdir(parents=True)
            (root / 'run').mkdir(parents=True)
            (root / 'logs').mkdir(parents=True)
            tool = root / 'cloudflared.exe'
            tool.write_bytes(b'x')
            fake_remote = types.ModuleType('remote')
            fake_remote.tunnel_token = lambda: 'tok-embedded'
            captured = {}

            class FakeProc:
                pid = 4242

            def fake_popen(args, **kwargs):
                captured['args'] = args
                captured['env'] = kwargs.get('env')
                return FakeProc()

            services = runtime.LocalServices(root)
            with patch.dict(os.environ, {'ROZTASH_CLOUDFLARED': str(tool),
                                         'ROZTASH_CF_HOME': str(root / 'cloudflared')}), \
                 patch.dict(sys.modules, {'remote': fake_remote}), \
                 patch.object(runtime.subprocess, 'Popen', side_effect=fake_popen):
                services.start_tunnel()
            for handle in services.files:
                handle.close()
            self.assertEqual(captured['env']['TUNNEL_TOKEN'], 'tok-embedded')
            self.assertIn('tunnel', captured['args'])
            self.assertEqual((root / 'run' / 'cloudflared.pid').read_text(), '4242')
            self.assertEqual((root / 'cloudflared' / 'rosetash-tunnel.pid').read_text(), '4242')

    def test_tunnel_skips_when_no_token_anywhere(self):
        import types
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / 'cloudflared.exe'
            tool.write_bytes(b'x')
            fake_remote = types.ModuleType('remote')
            fake_remote.tunnel_token = lambda: ''
            services = runtime.LocalServices(root)
            with patch.dict(os.environ, {'ROZTASH_CLOUDFLARED': str(tool)}, clear=True), \
                 patch.dict(sys.modules, {'remote': fake_remote}), \
                 patch.object(runtime.subprocess, 'Popen') as spawn:
                services.start_tunnel()
            spawn.assert_not_called()


if __name__=='__main__':unittest.main()
