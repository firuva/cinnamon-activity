import unittest
from unittest.mock import Mock, patch
import presence
from pypresence import StatusDisplayType


class CompactSwitch(unittest.TestCase):
    def test_switch_without_touching_settings(self):
        rpc = Mock()
        rpc.disconnected.return_value = False
        cfg = presence.Settings()
        cfg.private = False
        cfg.data.update(layout='compact', hidden='', stats=False, afk=False, media=False)
        telegram = presence.ActiveApp('Telegram', 'telegramdesktop')
        firefox = presence.ActiveApp('Firefox', 'firefox')
        samples = iter([(10,telegram), (11,firefox), (13,telegram),
                        (14,firefox), (20,firefox), (23.9,firefox), (24,firefox)])
        clock = Mock()
        clock.time.return_value = 1000
        def window():
            try:
                now, app = next(samples)
            except StopIteration:
                raise KeyboardInterrupt
            clock.monotonic.return_value = now
            return app
        tray = Mock(restart_requested=False)
        with patch.object(presence,'TrayController',return_value=tray), \
             patch.object(presence,'Settings',return_value=cfg), \
             patch.object(presence,'time',clock), \
             patch.object(presence,'POLL_SECONDS',0), \
             patch.object(presence,'active_app',side_effect=window), \
             patch.object(presence,'Presence',return_value=rpc):
            clock.monotonic.return_value = 10
            presence.run()
        calls = [c.kwargs for c in rpc.update.call_args_list]
        self.assertEqual([c['details'] for c in calls],['Telegram','Firefox'])
        self.assertEqual(calls[-1]['status_display_type'],StatusDisplayType.DETAILS)
        self.assertIsNone(calls[-1]['state'])
        self.assertEqual(calls[-1]['start'],990)
