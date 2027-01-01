import io
import unittest
import tempfile
import hashlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from settings import Settings
import updater


class SettingsTest(unittest.TestCase):
    def test_private(self):
        cfg = Settings()
        cfg.data.update(hidden='TelegramDesktop',afk=True)
        self.assertEqual(cfg.observe(SimpleNamespace(app_id='telegramdesktop')), 'hidden')
        cfg.private = True
        self.assertEqual(cfg.observe(None), 'hidden')
        cfg.private = False
        with patch('settings.subprocess.check_output',return_value=b'300001'):
            self.assertEqual(cfg.observe(None), 'afk')

    def test_replace(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d)/'test.AppImage'
            dest.write_bytes(b'old')
            asset = dict(size=3, digest='invalid', browser_download_url='test')
            with patch('updater.probe') as probe, patch('updater.IMAGE',str(dest)), patch('updater.urllib.request.urlopen',side_effect=lambda *a,**k:io.BytesIO(b'new')):
                with self.assertRaises(ValueError):
                    updater.install(asset)
                self.assertEqual(dest.read_bytes(),b'old')
                asset['digest'] = 'sha256:'+hashlib.sha256(b'new').hexdigest()
                probe.side_effect = OSError('failed launch')
                with self.assertRaises(OSError):
                    updater.install(asset)
                self.assertEqual(dest.read_bytes(), b'old')
                probe.side_effect = None
                updater.install(asset)
                self.assertEqual(dest.read_bytes(),b'new')

    def test_private_clears(self):
        import presence
        rpc = Mock()
        stop = Mock()
        stop.is_set.side_effect = [False,True]
        cfg = Settings()
        cfg.private = True
        cfg.data['stats'] = False
        with patch('presence.Settings',return_value=cfg), patch('presence.TrayController'), patch('presence.active_app', return_value=None), patch('presence.threading.Thread'), patch('presence.threading.Event',side_effect=[Mock(),stop]), patch('presence.Presence',return_value=rpc), patch('presence.close_rpc'):
            presence.run()
        rpc.clear.assert_called_once()
        rpc.update.assert_not_called()

    def test_release_buttons(self):
        with patch.object(updater,'PUBLIC_VERSION','1.0.12'):
            first, second = updater.buttons()
            self.assertEqual(first['url'],updater.REPO)
            self.assertIn('1.0.12', second['label'])
            self.assertLessEqual(len(second['label']),32)
            self.assertTrue(second['url'].endswith('/releases/latest/download/'+updater.NAME))
