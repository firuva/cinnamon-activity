import io, tempfile, hashlib, unittest
from unittest.mock import patch
from pathlib import Path
import updater

class DownloadTest(unittest.TestCase):
    def test_transfer(self):
        data = b'x'*150000
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'app'
            path.write_bytes(b'old')
            asset=dict(size=len(data),browser_download_url='https://example.org/app',digest='sha256:'+hashlib.sha256(data).hexdigest())
            events=[]
            with patch.object(updater,'IMAGE',str(path)), patch.object(updater,'probe'), patch('urllib.request.urlopen',return_value=io.BytesIO(data)):
                updater.install(asset,lambda s,n:events.append((s,n)))
            self.assertEqual(path.read_bytes(),data)
            self.assertEqual([n for s,n in events if s=='download'],[65536,131072,150000])
            self.assertIn('0.0 КиБ/с',updater.download_text(75000,150000,0))
            self.assertIn('50%',updater.download_text(75000,150000,0))
            with patch.object(updater,'IMAGE',str(path)), patch('urllib.request.urlopen',return_value=io.BytesIO(b'bad')):
                with self.assertRaises(ValueError):
                    updater.install(asset)
            self.assertEqual(path.read_bytes(),data)
