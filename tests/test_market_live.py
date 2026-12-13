"""Run explicitly with KNOWLEDGEOPS_MARKET_LIVE=1. No model or account required."""
import os
import unittest
from tempfile import TemporaryDirectory

from ktem.research.markets import Feeds, cn_series


@unittest.skipUnless(os.getenv("KNOWLEDGEOPS_MARKET_LIVE") == "1", "public network opt-in")
class LiveMarketTests(unittest.TestCase):
    def test_shenzhen_shanghai_beijing(self):
        with TemporaryDirectory() as root:
            feeds = Feeds(root)
            directory = feeds.stocks()
            for code in ("600519.SH", "002594.SZ", "920001.BJ", "000001.SZ"):
                with self.subTest(code=code):
                    self.assertIn(code, directory)
                    reports = feeds.company(code)
                    self.assertTrue(cn_series(code, reports, True))
                    self.assertTrue(cn_series(code, reports, False))
                    events = feeds.news(code)
                    self.assertTrue(events)
                    self.assertTrue(all(code[:6] in x[3] for x in events.values()))
                    self.assertFalse(feeds.notes)
