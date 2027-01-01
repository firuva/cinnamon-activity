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

    def test_cover(self):
        from media import youtube_cover
        for url in ('https://www.youtube.com/watch?v=abcDEF123_-&t=60',
                    'https://youtu.be/abcDEF123_-','https://youtube.com/shorts/abcDEF123_-'):
            self.assertEqual(youtube_cover(url, 'file:///cover'), 'https://i.ytimg.com/vi/abcDEF123_-/hqdefault.jpg')
        self.assertIsNone(youtube_cover('https://notyoutube.com/watch?v=abcDEF123_-', None))

    @patch('media.subprocess.check_output', return_value='org.mpris.MediaPlayer2.player 123')
    def test_music(self, cmd):
        from presence import publish, ActiveApp
        from unittest.mock import Mock
        rpc = Mock()
        with patch('media._bus_get', side_effect=['s "Playing"', '"xesam:title" s "Song.MP3" "mpris:length" x 90000000', 'x 30000000']):
            item = current_media()
        publish(rpc, ActiveApp('Discord','discord'), 1, item)
        data = rpc.update.call_args.kwargs
        self.assertEqual(data['details'], '♪ Song')
        self.assertIsNone(data['state'])
        self.assertIsNone(data['small_image'])
        self.assertEqual(data['end']-data['start'],90)
