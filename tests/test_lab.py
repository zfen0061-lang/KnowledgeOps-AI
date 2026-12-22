import unittest
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ktem.research import lab
from ktem.research.desk import Desk, CN_TIME


def cfg(kind="holder", **kw):
    return lab.validate(dict(kind=kind, name="实验", days="30") | kw)


def bars():
    start = datetime(2024, 1, 1, tzinfo=CN_TIME)
    return [
        dict(
            timestamp=int((start + timedelta(days=i)).timestamp() * 1000),
            open=10,
            close=10,
            high=11,
            low=9,
            volume=100,
        )
        for i in range(60)
    ]


class StrategyTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.desk = Desk(root.name)

    def test_validation(self):
        for kw in [
            dict(m0="0.4"),
            dict(w0="nan"),
            dict(w0=0),
            dict(fast=30),
            dict(days=3.5),
        ]:
            with self.assertRaises(ValueError):
                cfg(**kw)

    def test_private(self):
        def call(u, t):
            return lab.handle(
                self.desk, u, dict(task=t, name="例", kind="ma", code="600519")
            )["saved"]

        call("a", "labSave")
        self.assertEqual(len(call("a", "labSave")), 1)
        self.assertFalse(call("b", "labDelete"))
        self.assertEqual(call("a", "lab")[0]["code"], "600519")
        self.assertFalse(call("a", "labDelete"))

    def test_rank(self):
        rows = [(c, c, [2, 10, v], "") for c, v in zip("dcba", [None, 5, 0, 2])]
        out = lab.rank(rows, cfg("leader"))
        self.assertEqual([r["code"] for r in out], ["b", "a"])
        self.assertEqual(out[0]["parts"], [20, 17.5, 25])
        self.assertEqual(lab.rank(rows[:1], cfg("holder"))[0]["score"], 50)

    def test_etf(self):
        with patch.object(
            self.desk,
            "etfs",
            return_value=dict(
                base="a", latest="b", rows=[["f", "基金", 110, 10], ["x", "新", 5, 5]]
            ),
        ):
            out = lab.scan(self.desk, "a", cfg("etf"))
            self.assertEqual(out["rows"][0]["values"], [10, 10, 110])

    def test_notice_only(self):
        a = ["a", "a", [2, None, 200], "2024-02-02", "2023-12-31"]
        b = ["a", "a", [0.5, None, 50], "2024-02-12", "2024-01-31"]
        result = lab.replay(bars(), cfg(), [b, a])
        self.assertEqual([t[1] for t in result["trades"]], ["2024-02-03", "2024-02-13"])
        self.assertLess(result["gain"], 0)
        self.assertTrue(lab.replay(bars(), cfg(), [a])["holding"])
        with self.assertRaises(ValueError):
            lab.replay(bars(), cfg(), [])
        prices = bars()
        prices[33]["volume"] = 0
        self.assertEqual(lab.replay(prices, cfg(), [a])["skipped"], 1)

    def test_cross(self):
        prices = bars()
        prices[34]["close"] = 11
        for k in ["ma", "macd"]:
            r = lab.replay(prices, cfg(k, fast=2, slow=4))
            self.assertEqual(r["trades"][0][1], lab.bar_day(prices[35]))
            self.assertEqual(
                [t[2] for t in r["trades"]],
                ["进入", "退出"] + (["进入"] if k == "macd" else []),
            )
            self.assertAlmostEqual(
                r["curve"][-1][2], 1 + r["benchmark"] / 100, places=5
            )

    def test_short_exit_uses_previous_close_and_retries(self):
        data = bars()
        diff = [-1] * 31 + [1] * 29
        data[32]["close"] = 9.5
        data[33].update(high=9, low=9, open=9, close=9)
        data[34].update(open=8, low=8)
        with patch.object(lab, "factors", return_value=diff):
            timed = lab.replay(data, cfg("ma", lossPct=3, cost=0))
            base = lab.replay(data, cfg("ma", cost=0))
        self.assertEqual(timed["reasons"], ["金叉", "收盘触发止损"])
        self.assertEqual(timed["trades"][1][:2], [lab.bar_day(data[32]), lab.bar_day(data[34])])
        self.assertEqual(timed["skipped"], 1)
        self.assertAlmostEqual(timed["gain"], -20)
        self.assertTrue(base["holding"])

    def test_short_duration_and_profit(self):
        data = bars()
        data[32]["close"] = 10.6
        with patch.object(lab, "factors", return_value=[-1] * 31 + [1] * 29):
            timed = lab.replay(data, cfg("ma", holdDays=5))
            target = lab.replay(data, cfg("ma", profitPct=6))
        self.assertEqual(timed["trades"][1][1], lab.bar_day(data[37]))
        self.assertEqual(target["trades"][1][1], lab.bar_day(data[33]))
        self.assertEqual(target["reasons"][1], "收盘触发止盈")
        for kw in (dict(holdDays=-1),dict(holdDays=1.5),dict(lossPct=110)):
            with self.assertRaises(ValueError):
                cfg("ma", **kw)
        with self.assertRaises(ValueError):
            cfg("leader",m2=-1)

    def test_ladder(self):
        def row(c, n):
            return dict(
                c=c, n=c, m=1, lbc=n, amount=200, fund=10, zbc=1, hybk="行业", fbt=93300
            )

        with (
            patch.object(self.desk, "bars", return_value=bars()),
            patch.object(
                lab,
                "zt",
                side_effect=[[row("600001", 2)], [row("600001", 1), row("600002", 1)]],
            ),
        ):
            summary, rows = lab.ladder(self.desk)
            self.assertIn("50.0%", summary)
            self.assertEqual(rows[0][2], [2, 5, 1])
        with patch.object(lab, "fetch", return_value={"data": {"qdate": 20240210}}):
            with self.assertRaises(ValueError):
                lab.zt("20240209")

    def test_value(self):
        with (
            patch.object(self.desk, "watch", return_value=["600001.SH", "600002.SH"]),
            patch.object(
                self.desk,
                "pool",
                return_value=[
                    [c, c, "科技", "2023-10-30", 0, 0, 8, 1, 1]
                    for c in ["600001.SH", "600002.SH"]
                ],
            ),
            patch.object(
                self.desk,
                "quote",
                side_effect=lambda c: dict(
                    pe=15 if c == "600001.SH" else 12, stamp="2024-01-01"
                ),
            ),
        ):
            r = lab.scan(self.desk, "a", cfg("value"))
            self.assertEqual(r["rows"][0]["code"], "600002.SH")

    def test_disclosure_history(self):
        row = dict(
            HOLDER_NAME=lab.STATE[0],
            REPORT_TYPE="定期报告",
            HOLD_RATIO=2.6,
            HOLD_NUM_CHANGE=None,
            HOLD_NUM=50000,
            SECUCODE="601398.SH",
            SECURITY_NAME_ABBR="示例",
            END_DATE="2023-12-31",
            NOTICE_DATE="2024-02-02",
        )
        with patch.object(
            lab,
            "report",
            return_value=[
                row,
                row,
                dict(row, HOLDER_NAME="其他"),
                dict(row, NOTICE_DATE=""),
                dict(row, NOTICE_DATE="2023-12-20"),
            ],
        ):
            data = lab.disclosures(self.desk, 0, code="601398.SH")
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0][2], [2.6, None, 5])
            self.assertEqual(
                lab.replay(bars(), cfg(), data)["disclosures"],
                [["2023-12-31", "2024-02-02", 2.6, "2024-02-03"]],
            )

    def test_warmup(self):
        with self.assertRaises(ValueError):
            lab.replay(bars(), cfg("macd", days="60"))
