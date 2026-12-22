import unittest

from ktem.research.financial_review import evaluate
from ktem.research.replay_metrics import entry_windows


class FinancialChecks(unittest.TestCase):
    def test_dependent_on_non_recurring_even_without_cash(self):
        end = "2025-09-30"
        main = {
            end: dict(
                NOTICE_DATE="2025-10-25",
                ORG_TYPE="通用",
                PARENTNETPROFIT=100,
                KCFJCXSYJLR=40,
                XSMLL=16,
            ),
            "2024-09-30": dict(NOTICE_DATE="2024-10-25", XSMLL=24),
        }
        balances = {end: dict(INDUSTRY_NAME="通信设备")}
        flags, missing, info = evaluate(main, balances, [], "2025-10-30")
        self.assertIn("盈利质量", missing)
        self.assertEqual(len(info["checks"]), 7)
        self.assertIn("盈利依赖非经常项目", [f["name"] for f in flags])
        self.assertIn("毛利率同比下降", [f["name"] for f in flags])
        self.assertEqual(info["checks"][2]["status"], "不可比")

    def test_future_notice_excluded(self):
        main = {"2025-09-30": dict(NOTICE_DATE="2025-10-25", ORG_TYPE="通用")}
        self.assertFalse(evaluate(main, {}, [], "2025-10-20")[2])

    def test_negative_profit_and_industry(self):
        day = "2025-09-30"
        main = {
            day: dict(
                NOTICE_DATE="2025-10-01",
                ORG_TYPE="通用",
                PARENTNETPROFIT=-1,
                NETCASH_OPERATE_PK=-10,
                KCFJCXSYJLR=-10,
            )
        }

        def check(industry):
            return evaluate(
                main, {day: dict(INDUSTRY_NAME=industry)}, [], "2025-11-01"
            )[2]

        self.assertNotIn("checks", check("银行"))
        self.assertTrue(
            all(x["status"] == "不可比" for x in check("软件")["checks"][2:4])
        )


class WindowChecks(unittest.TestCase):
    def setUp(self):
        self.bars = [
            dict(open=100 + i, high=125, low=90, volume=100) for i in range(21)
        ]

    def test_net_and_horizon(self):
        first, _, last = entry_windows(
            self.bars, [(0, "a"), (3, "b"), (5, "c"), (20, "d")], 0.001, 0.002
        )
        self.assertEqual((first["count"], first["overlap"], first["short"]), (2, 1, 1))
        self.assertEqual(first["baselineCount"], 16)
        self.assertEqual(last["count"], 1)
        self.assertAlmostEqual(last["median"], 100 * (1.2 * 0.997 / 1.001 - 1))
        self.assertEqual(first["worst"][0], "c")

    def test_no_trades_and_blocked(self):
        self.bars[5]["volume"] = 0
        first = entry_windows(self.bars, [(0, "a")], 0, 0)[0]
        self.assertEqual(first["blocked"], 1)
        self.assertIsNone(first["win"])
        self.assertIsNone(entry_windows(self.bars, [], 0, 0)[0]["worst"])

    def test_flat_stock_and_index(self):
        self.bars[5].update(high=105, low=105)
        self.assertEqual(entry_windows(self.bars, [(0, "a")], 0, 0)[0]["count"], 0)
        self.assertEqual(
            entry_windows(self.bars, [(0, "a")], 0, 0, True)[0]["count"], 1
        )
