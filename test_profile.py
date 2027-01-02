import unittest
from types import SimpleNamespace
from profile_card import identity, activity


class ProfileTest(unittest.TestCase):
    def test_identity(self):
        name,tag,url=identity(dict(id='123',global_name='Alex',username='alex1',avatar='a'*32))
        self.assertEqual((name,tag),('Alex','@alex1'))
        self.assertTrue(url.startswith('https://cdn.discordapp.com/avatars/123/'))
        self.assertEqual(identity(dict(username='n'))[0],'n')

    def test_private_and_music(self):
        media=SimpleNamespace(label='Track',is_video=False,length=120,position=60)
        self.assertEqual(activity(({},'hidden',None,media)),('Активность скрыта',None))
        self.assertEqual(activity(({},'active',None,media))[1],.5)
        self.assertIn('Firefox',activity(({},'active',SimpleNamespace(name='Firefox'),None))[0])

    def test_clock_labels(self):
        from profile_card import clock_labels
        self.assertEqual(clock_labels(65000000, 3725000000), ('01:05','−1:01:00'))
        self.assertEqual(clock_labels(8000000, 5000000), ('00:05','−00:00'))

    def test_self_window(self):
        import presence, os
        from unittest.mock import patch
        for pid, klass in [(os.getpid(),'python.Python'),(0,'app.CinnamonActivity')]:
            with patch.object(presence.subprocess,'check_output',side_effect=['42',f'0x2a 0 {pid} {klass} host Settings']):
                self.assertIs(presence.active_app(), presence.SELF_WINDOW)
        with patch.object(presence.subprocess,'check_output',side_effect=['42','0x2a 0 0 firefox.Firefox host Cinnamon Activity']):
            self.assertEqual(presence.active_app().app_id,'firefox')

    def test_tray_disconnect(self):
        from PIL import Image
        from profile_card import tray_pixels
        base = Image.new('RGBA',(64,64),'black')
        avatar = Image.new('RGBA',(64,64),'white').tobytes()
        for color, pixels, expected in [('green',avatar,255),('yellow',None,0),('red',None,0)]:
            icon = Image.frombytes('RGBA',(64,64),tray_pixels(base,color,pixels))
            self.assertEqual(icon.getpixel((47,47))[0],expected)
            self.assertEqual(icon.getpixel((11,52)),Image.new('RGBA',(1,1),color).getpixel((0,0)))

    def test_tray_no_indicator(self):
        from PIL import Image
        from profile_card import tray_pixels
        base = Image.new('RGBA',(64,64),'black')
        self.assertEqual(tray_pixels(base,None),base.tobytes())
        avatar = Image.new('RGBA',(64,64),'white').tobytes()
        icon = Image.frombytes('RGBA',(64,64),tray_pixels(base,None,avatar))
        self.assertEqual(icon.getpixel((11,52)),base.getpixel((11,52)))
        self.assertEqual(icon.getpixel((47,47))[0],255)
