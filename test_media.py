import unittest
from unittest.mock import patch
from media import current_media

class MediaTest(unittest.TestCase):
    @patch('media.subprocess.check_output', return_value='org.mpris.MediaPlayer2.firefox 123')
    def test_video(self, cmd):
        meta = '"xesam:title" s "Test" "xesam:url" s "https://youtube.com/watch" "mpris:length" x 90000000'
        with patch('media._bus_get', side_effect=['s "Playing"', meta, 'x 30000000', 's "Paused"']):
            item = current_media()
            self.assertTrue(item.is_video)
            self.assertEqual(item.position, 30000000)
            self.assertEqual(item.length, 90000000)
            self.assertIsNone(current_media())
