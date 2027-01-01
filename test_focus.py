import unittest
from types import SimpleNamespace
from focus import Focus

class TestFocus(unittest.TestCase):
    def test_switch(self):
        f = Focus()
        a, b = [SimpleNamespace(app_id=x) for x in ('Firefox','Telegram')]
        self.assertEqual(f.sample(a, 1), (a, 1))
        self.assertEqual(f.sample(b, 3), (a, 1))
        self.assertEqual(f.sample(a, 5), (a, 1))
        self.assertEqual(f.sample(b, 6), (a, 1))
        self.assertEqual(f.sample(b, 15.99), (a, 1))
        self.assertEqual(f.sample(b, 16), (b, 6))
        self.assertEqual(f.sample(None, 17), (b, 6))
        self.assertEqual(f.sample(None, 27), (None, None))
