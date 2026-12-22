from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from test_lab import bars
from ktem.research import lab, history, portfolio
from ktem.research.desk import Desk


class HistoricalReplay(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Desk(tmp.name)

    def test_date_limits(self):
        for bad in [
            dict(begin="2020-01-01"),
            dict(market="600519.SH"),
            dict(begin="2023-01-01", finish="2022-01-01"),
            dict(begin="1981-01-01", finish="2001-01-01"),
        ]:
            with self.assertRaises(ValueError):
                history.options(bad)

    def test_dates_and_warmup(self):
        with patch.object(
            history, "block", side_effect=lambda c, y: bars() if y == 2024 else []
        ):
            data, count = history.window(
                self.d, "600519.SH", dict(begin="2024-02-01", finish="2024-02-25")
            )
            self.assertEqual((len(data), count), (56, 25))
            self.assertEqual(lab.bar_day(data[-1]), "2024-02-25")
            with self.assertRaises(ValueError):
                history.window(
                    self.d, "600519.SH", dict(begin="2023-01-01", finish="2024-02-25")
                )

    def test_same_dates(self):
        data = bars()
        data[-1]["close"] = 11
        curve = [[lab.bar_day(b), 1, 1] for b in data[1::2]]
        result = history.compare(self.d, {}, curve, data)
        self.assertEqual(result["extra"], 29)
        self.assertAlmostEqual(result["gain"], 10)
        self.assertIsNone(history.summary(curve, result)[0]["annual"])
        with self.assertRaises(ValueError):
            history.compare(self.d, {}, curve, data[:-1])

    def test_proxy(self):
        prices = bars()
        prices[34]["close"] = 11
        with patch.object(self.d, "bars", return_value=prices):
            result = lab.handle(
                self.d,
                "user",
                dict(
                    task="labReplay",
                    kind="macd",
                    name="例",
                    days="30",
                    instrument="000300.SH",
                    fast="2",
                    slow="4",
                ),
            )
        self.assertEqual(result["crosses"][0], [lab.bar_day(prices[34]), "金叉"])
        self.assertEqual(
            result["trades"][0][:2], [lab.bar_day(prices[34]), lab.bar_day(prices[35])]
        )
        self.assertEqual(result["stats"][2]["gain"], 0)
        self.assertTrue(result["index"])
        self.assertEqual(len(result["prices"]), 30)
        self.assertAlmostEqual(result["stats"][0]["drawdown"], result["drawdown"])

    def test_portfolio_trades(self):
        data = {"a": bars(), "b": bars()}
        days = [lab.bar_day(b) for b in data["a"]]
        result = portfolio.simulate(data, (days, 30, {30: ["a"], 35: ["b"]}), 10)
        self.assertEqual(result["ledger"][1][-2:], [["b"], ["a"]])

    def test_stock_bad_bar_rejected(self):
        with patch.object(
            history,
            "fetch",
            return_value={
                "data": {
                    "sh600519": {
                        "hfqday": [["2024-02-02", "10", "11", "10", "9", "99"]]
                    }
                }
            },
        ):
            with self.assertRaises(ValueError):
                history.block("600519.SH", 2024)

    def test_index_wicks_are_display_only(self):
        rows = [
            ["2024-01-02", "100", "102", "103", "98", "123"],
            ["2024-01-03", "102", "104", "108", "108", "123"],
        ]
        with patch.object(
            history, "fetch", return_value={"data": {"sh000300": {"day": rows}}}
        ):
            a, b = history.block("000300.SH", 2024)
        self.assertEqual((a["high"], a["low"]), (103, 98))
        self.assertEqual((b["high"], b["low"]), (None, None))
        self.assertEqual((b["open"], b["close"]), (102, 104))
