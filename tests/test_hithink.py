"""Offline adapter checks and an explicit live probe. No keys in output."""

import os
import unittest
from unittest.mock import patch, Mock
from tempfile import TemporaryDirectory
from datetime import datetime

from ktem.research import hithink as api
from ktem.research.desk import CN_TIME, Desk

CODE = "600519.SH"
NOW = int(datetime.now(CN_TIME).timestamp() * 1000)
ROW = dict(
    thscode=CODE,
    volume=300,
    turnover=34000,
    last_price=11,
    prev_price=10,
    open_price=10,
    high_price=12,
    low_price=9,
)
BAR = dict(
    date_ms=NOW,
    close_price=11,
    open_price=10,
    high_price=12,
    low_price=9,
    volume=300,
    turnover=34000,
)


def response(row, code=0, status=200):
    return Mock(
        status_code=status,
        json=Mock(return_value=dict(code=code, data=dict(timestamp=NOW, item=[row]))),
    )


class HiThink(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.desk = Desk(tmp.name)
        self.desk.feed.stocks = Mock(return_value={CODE: ("贵州茅台", "")})
        self.desk.quote = Mock(return_value={"source": "腾讯"})
        self.desk.bars = Mock(return_value=[dict(timestamp=NOW)])
        self.desk.hithink_key = "test"
        api._memory.clear()
        api._pause_until = 0
        self.addCleanup(api._memory.clear)
        self.addCleanup(setattr, api, "_pause_until", 0)

    def chart(self, code=CODE):
        return self.desk.route(
            "user", dict(task="chart", code=code, period="101", adjust="2")
        )

    @patch.object(api.httpx, "get")
    def test_sources_units_and_cache(self, get):
        get.side_effect = [response(ROW), response(BAR)]
        data = self.chart()
        self.assertEqual(data, self.chart())
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs["params"], dict(thscodes=CODE))
        self.assertEqual(get.call_args.kwargs["params"]["adjust"], "backward")
        self.assertEqual(data["bars"][0]["volume"], 3)
        self.assertAlmostEqual(data["quote"]["change"], 10)
        self.assertEqual(data["quote"]["amount"], 3.4)
        self.assertEqual(data["barSource"], "同花顺")
        self.assertEqual(data["quote"]["name"], "贵州茅台")

    @patch.object(api.httpx, "get")
    def test_fund(self, get):
        get.return_value = response(dict(ROW, thscode="510300.SH"))
        data = self.chart("510300.SH")
        self.assertEqual(get.call_args.kwargs["params"], dict(thscode="510300.SH"))
        self.assertTrue(get.call_args.args[0].endswith("fund/market/snapshot"))
        self.assertEqual(get.call_count, 1)
        self.desk.bars.assert_called_once()
        self.assertFalse(data["stock"])

    @patch.object(api.httpx, "get")
    def test_wrong_symbol_and_bad_candle(self, get):
        get.side_effect = [
            response(dict(ROW, thscode="000001.SZ")),
            response(dict(BAR, high_price=1)),
        ]
        self.assertEqual(self.chart()["quote"]["source"], "腾讯")
        self.desk.bars.assert_called_once()
        self.assertEqual(len(self.desk.notes), 2)

    @patch.object(api.httpx, "get")
    def test_cooldown(self, get):
        for bad in (
            response(ROW, code=1001),
            response(ROW, status=401),
            response(ROW, status=429),
        ):
            api._pause_until = 0
            get.reset_mock()
            get.return_value = bad
            self.assertEqual(self.chart()["quote"]["source"], "腾讯")
            self.assertEqual(get.call_count, 1)
            self.assertNotIn("test", str(self.desk.notes))

    @patch.object(api.httpx, "get")
    def test_no_credentials_or_index(self, get):
        self.chart("000300.SH")
        self.desk.hithink_key = None
        self.chart()
        get.assert_not_called()

    @patch.object(api.httpx, "get")
    def test_duplicate_dates(self, get):
        get.return_value = Mock(
            status_code=200,
            json=Mock(return_value={"code": 0, "data": {"item": [BAR, BAR]}}),
        )
        with self.assertRaises(ValueError):
            api.daily("test", CODE, "0")


@unittest.skipUnless(os.environ.get("KO_LIVE_HITHINK") == "1", "opt-in live service")
class LiveHiThink(unittest.TestCase):
    def test_live(self):
        from decouple import config

        key = config("HITHINK_FINANCE_API_KEY", default="").strip()
        if not key:
            self.skipTest("missing HiThink key")
        for symbol, fund in [(CODE, False), ("510300.SH", True)]:
            q = api.snapshot(key, symbol, symbol, fund)
            self.assertGreater(q["price"], 0)
            print(symbol, q["stamp"], q["price"])
        self.assertTrue(api.daily(key, CODE, "0"))
