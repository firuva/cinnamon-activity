import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import updater

class PollTest(unittest.TestCase):
    @patch.object(updater,'VERSION','1.0.12')
    @patch.object(updater,'latest')
    @patch('urllib.request.build_opener')
    def test_redirect(self, opener, latest):
        def response(tag):
            opener.return_value.open.side_effect = HTTPError('url',302,'Found',{'Location':updater.REPO+'/releases/tag/'+tag},None)
        response('v1.0.12')
        self.assertIsNone(updater.poll(None))
        response('v1.0.13')
        known = ('v1.0.13',{})
        self.assertEqual(updater.poll(known),known)
        latest.assert_not_called()
        response('v1.0.14')
        updater.poll(known)
        latest.assert_called_once()
