import unittest
from unittest.mock import Mock, patch
import presence


class ModeTest(unittest.TestCase):
    @patch('presence.uptime_label',return_value='Uptime')
    def test_layouts(self, _):
        rpc = Mock()
        for mode, icon, top, bottom in [('uptime',False,'Uptime','Firefox'),
                                        ('classic',True,'Firefox · Uptime','В приложении: 00:00:20'),
                                        ('compact',False,'Firefox',None)]:
            with patch('presence.time.monotonic',return_value=120), patch('presence.time.time',return_value=500):
                presence.publish(rpc,presence.ActiveApp('Firefox','firefox'),100,None,mode,icon)
            args = rpc.update.call_args.kwargs
            self.assertEqual((args['details'],args['state'],args['start']),(top,bottom,480))
            self.assertEqual(bool(args['small_image']),icon)
