import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from ktem.research.desk import (
    Desk,
    default_end,
    parse_bars,
    report,
    parse_quote,
    fallback_bars,
)
from ktem.research.market_tools import invoke


class MarketDesk(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Desk(tmp.name)
        self.symbol = "000001.SH"

    def test_watch_isolation(self):
        toggle = {"task": "star", "code": self.symbol}
        self.assertEqual(self.d.route("a", toggle), [self.symbol])
        self.assertEqual(self.d.watch("b"), [])
        self.assertEqual(self.d.route("a", toggle), [])
        with self.assertRaises(ValueError):
            self.d.route(None, toggle)

    def test_tools_reject_writes_and_extra_fields(self):
        for name, args in [
            ("star", {"code": self.symbol}),
            ("lookup_quote", {"code": self.symbol, "user": "a"}),
            ("recent_prices", {"code": "../.env"}),
        ]:
            with self.assertRaises(ValueError):
                invoke(self.d, name, args)
        with patch.object(self.d, "quote", return_value={"price": 1}):
            self.assertEqual(
                invoke(self.d, "lookup_quote", {"code": self.symbol})["data"]["price"],
                1,
            )

    def test_kline_order(self):
        data = dict(
            market=1,
            code="000001",
            klines=[
                "2025-04-02,1,2,2,1,10,30",
                "2025-04-01,1,1,1,1,0,0",
                "2025-04-03,10,9,1,3,5,8",
            ],
        )
        rows = parse_bars(data, self.symbol)
        self.assertEqual([r["close"] for r in rows], [1, 2])
        with self.assertRaises(ValueError):
            parse_bars(data, "000001.SZ")

    def test_incomplete_page(self):
        with patch(
            "ktem.research.desk.fetch",
            return_value={"result": {"data": [1], "count": 2, "pages": 1}},
        ):
            with self.assertRaises(ValueError):
                report("X", "", "Y", all_pages=True)

    def test_cache_on_failure(self):
        self.d.cached("demo", 1, lambda: [12])
        self.assertEqual(self.d.cached("demo", 0, lambda: int("bad")), [12])
        self.assertIn("缓存", self.d.notes[0])

    def test_bad_symbols(self):
        for req in [
            dict(task="chart", code="http://localhost"),
            dict(task="national", end="2020-01-01"),
            dict(task="delete", code=self.symbol),
        ]:
            with self.assertRaises(ValueError):
                self.d.route(1, req)
        self.assertRegex(default_end(), r"^20\d\d-\d\d-\d\d$")
        with self.assertRaises(ValueError):
            parse_quote("bad")

    def test_intraday_resets_per_day(self):
        payload = {
            "data": {
                "sh000001": {
                    "data": [
                        {
                            "date": "20250304",
                            "data": ["0930 120 3 360", "0931 110 5 580"],
                        },
                        {"date": "20250303", "data": ["0930 90 6 540"]},
                    ]
                }
            }
        }
        with patch("ktem.research.desk.fetch", return_value=payload):
            self.assertEqual(
                [r["volume"] for r in fallback_bars(self.symbol, "five", "0")],
                [6, 3, 2],
            )

    def test_stale_period_and_zero(self):
        with self.assertRaises(ValueError):
            self.d.pool("1999-12-31")
        with patch("ktem.research.desk.report", return_value=[]):
            self.assertEqual(self.d.holders("", default_end()), [])
