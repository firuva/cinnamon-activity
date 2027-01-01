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
