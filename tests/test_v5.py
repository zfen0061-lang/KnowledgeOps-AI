import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from ktem.research import lab, batch, financial_review as rv
from ktem.research.pulse import build_points
from ktem.research.desk import CN_TIME
from ktem.research.fund_directory import parse
from ktem.research.replay_metrics import metrics


def bars():
    start = datetime(2023, 11, 15, tzinfo=CN_TIME)
    return [
        dict(
            timestamp=int((start + timedelta(days=i)).timestamp() * 1000),
            open=10,
            close=10,
            high=11,
            low=9,
            volume=1000,
        )
        for i in range(80)
    ]


def replay(data, diff, **extra):
    cfg = lab.validate(dict(kind="ma", name="test", days=40, cost=0) | extra)
    with patch.object(lab, "factors", return_value=diff):
        return lab.replay(data, cfg)


class Playback(unittest.TestCase):
    def test_no_order(self):
        r = replay(bars(), [1] * 80)
        self.assertFalse(r["trades"])
        self.assertIsNone(r["diagnostics"]["win"])
        self.assertEqual(r["drawdown"], 0)

    def test_open_at_end(self):
        data = bars()
        data[-1].update(close=11)
        r = replay(data, [-1] * 41 + [1] * 39, capital=200000, position=50)
        self.assertEqual(len(r["ledger"]), 1)
        self.assertTrue(r["holding"])
        self.assertAlmostEqual(r["gain"], 5)
        self.assertEqual(r["states"][-1][1], 100000)
        self.assertEqual(r["ledger"][0]["days"], 38)
        self.assertAlmostEqual(r["ledger"][0]["profit"], 10000)
        self.assertIsNone(r["diagnostics"]["win"])

    def test_cost_balance(self):
        data = bars()
        r = replay(
            data, [-1] * 42 + [1] * 16 + [-1] * 22, cost=10, slip=7, tax=5, position=35
        )
        self.assertAlmostEqual(r["gain"], 35 * ((1 - 0.0022) / (1 + 0.0017) - 1))
        self.assertAlmostEqual(r["diagnostics"]["fees"], -r["gain"] * 1000)
        self.assertEqual(r["states"][-1][0], 0)
        self.assertEqual(r["diagnostics"]["streak"], 1)

    def test_fill_dates_and_retry(self):
        data = bars()
        data[59]["volume"] = 0
        data[60].update(high=10, low=10)
        r = replay(data, [-1] * 42 + [1] * 16 + [-1] * 22)
        self.assertEqual(
            [t[1] for t in r["trades"]], [lab.bar_day(data[i]) for i in (43, 61)]
        )
        self.assertEqual(r["skipped"], 2)
        self.assertEqual(r["trades"][-1][0], lab.bar_day(data[58]))
        self.assertEqual(sum(s[0] > 0 for s in r["states"]), 18)
        for signal, day, side, price in r["trades"]:
            self.assertLess(signal, day)
            self.assertEqual(price, 10)

    def test_skipped_entry(self):
        data = bars()
        data[43].update(volume=0)
        r = replay(data, [-1] * 42 + [1] * 38)
        self.assertEqual(r["skipped"], 1)
        self.assertFalse(r["trades"])

    def test_three_losses(self):
        r = replay(bars(), [-1] * 42 + ([1] * 4 + [-1] * 4) * 4 + [-1] * 6, cost=10)
        self.assertEqual(r["diagnostics"]["streak"], 4)
        self.assertEqual(r["diagnostics"]["win"], 0)

    def test_signal_is_displayed(self):
        data = bars()
        for i, row in enumerate(data):
            row.update(close=10 + i % 6)
        a = lab.validate(dict(kind="macd", signal=4, name="N", days=30))
        b = dict(a, signal=9)
        r = lab.replay(data, a)
        detail = batch.detail(object(), "000001.SH", "A", data, a, r)
        self.assertNotEqual(lab.factors(data, a), lab.factors(data, b))
        self.assertEqual([v[2] / 2 for v in detail["ind"]], lab.factors(data, a)[-30:])
        self.assertIsNone(detail["market"])
        self.assertEqual(len(detail["prices"]), 30)

    def test_nav_compounds(self):
        curve = [
            ["2023-12-29", 1.2, 1],
            ["2024-01-02", 0.96, 1],
            ["2024-02-20", 1.2, 1],
        ]
        m = metrics(curve, [[0]] * 3, [])["periods"]
        self.assertAlmostEqual(m["2024-01"]["gain"], -20)
        self.assertAlmostEqual(m["2024-02"]["gain"], 25)
        self.assertAlmostEqual(m["2024"]["gain"], 0)
        self.assertNotIn("2024-03", m)


class Evidence(unittest.TestCase):
    def test_follow_index(self):
        def html(target):
            return "".join(
                f"<th>{k}</th><td>{v}</td>"
                for k, v in zip(
                    [
                        "基金全称",
                        "基金代码",
                        "跟踪标的",
                        "成立日期/规模",
                        "基金管理人",
                        "基金简称",
                    ],
                    [
                        "创业板交易型开放式指数基金",
                        "159915",
                        target,
                        "2011年09月20日",
                        "管理人",
                        "创业板ETF",
                    ],
                )
            )

        self.assertEqual(parse("159915", html("创业板指数(价格)"))["group"], "创业板")
        self.assertIsNone(parse("159915", html("创业板芯片指数"))["group"])
        self.assertIsNone(
            parse("159915", html("创业板指数").replace("开放式", "开放式联接"))
        )

    def test_change_and_spike(self):
        dates = list("abcd")
        scale = {
            k: {"x": ["X", v], "y": ["Y", 15]} for k, v in zip(dates, [100, 99, 65, 64])
        }
        prices = {k: dict.fromkeys(dates, 1) for k in "xy"}
        p = build_points(
            dates, scale, prices, dict(x="X", y="Y"), None, {}, starts={"y": "b"}
        )["points"]
        self.assertIsNone(p[2]["total"])
        self.assertIsNone(p[1]["total"])
        self.assertAlmostEqual(p[0]["total"], -0.0001)

    def test_time_cutoff(self):
        flags, missing, info = rv.evaluate(
            {}, {}, [["2020-05-15", "", "收到行政处罚决定书", ""]], "2019-01-01"
        )
        self.assertFalse(flags)
        self.assertIn("财报", missing)
        self.assertEqual(rv.classify("问询函")[0], 2)
        self.assertEqual(rv.classify("关于收到调查通知书的公告")[0], 3)
        self.assertEqual(rv.classify("非经营性资金占用及其他关联资金往来汇总表")[0], 1)
        self.assertEqual(rv.classify("撤销其他风险警示公告")[0], 1)

    def test_newest_and_conflict(self):
        base = dict(
            SECUCODE="600519.SH",
            REPORT_DATE="2024-03-31",
            NOTICE_DATE="2024-04-22",
            profit=50,
        )
        latest = dict(base, NOTICE_DATE="2024-05-10", profit=60)
        self.assertEqual(
            rv.collect([latest, base], "600519.SH", "2024-04-30")["2024-03-31"][
                "profit"
            ],
            50,
        )
        with self.assertRaises(ValueError):
            rv.collect([base, dict(base, profit=9)], "600519.SH", "2025-01-01")

    def test_bank_excluded(self):
        data = {"2025-09-30": dict(NOTICE_DATE="2025-10-31", ORG_TYPE="银行", ZCFZL=95)}
        f, m, _ = rv.evaluate(data, {}, [], "2025-11-20")
        self.assertFalse(f)
        self.assertIn("不适用", "".join(m))

    def test_pdf_columns(self):
        text = "单位：元 本报告期 年初至报告期末 营业收入 1,000.36 2.4% 3,500.00 7.48%"
        self.assertEqual(rv.extract_revenue(text, "2024-09-30"), 3500)
        self.assertIsNone(
            rv.extract_revenue(text.replace("：元", "：万元"), "2024-09-30")
        )
        self.assertIsNone(rv.extract_revenue(text, "2024-06-30"))
