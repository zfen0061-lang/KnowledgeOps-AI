from datetime import datetime
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_lab import bars, cfg
from ktem.research import lab, tracking, portfolio, pulse, draft
from ktem.research.desk import Desk, CN_TIME, FUNDS
from ktem.research.markets import save


class MarketExperiments(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Desk(tmp.name)

    def test_fixed_ratio_repricing(self):
        old = {"a": ["", 10000]}
        now = {"a": ["", 15000]}
        prices = {"a": {"prev": 4, "today": 3}}
        result = pulse.scenario(old, now, prices, "prev", "today", {"a": 50})
        self.assertEqual(result["value"], 2.25)
        self.assertEqual(result["price"], -0.5)
        self.assertEqual(result["shares"], 0.75)
        self.assertEqual(result["delta"], result["value"] - 2)
        for ratios in ({}, {"a": 101}, {"a": 50, "b": 20}):
            self.assertIsNone(pulse.scenario(old, now, prices, "prev", "today", ratios))
        self.assertIsNone(pulse.scenario(old, now, prices, "gap", "today", {"a": 50}))

    def test_nav(self):
        d = "2025-01-03"
        old = {k: ["", 10000] for k in FUNDS}
        now = {k: ["", 20000] for k in FUNDS}
        prices = {k: {d: 2} for k in FUNDS}
        self.assertEqual(pulse.estimate(old, now, prices, d)["total"], 10)
        self.assertEqual(pulse.estimate(now, old, prices, d)["total"], -10)
        prices["510300.SH"] = {"2025-01-02": 2}
        self.assertIsNone(pulse.estimate(old, now, prices, d)["total"])

    def test_tracking(self):
        req = dict(name="观察", kind="quality", track="on", top="2")
        a = lab.handle(self.d, "a", dict(task="labSave", **req))["saved"][0]
        folder = self.d.feed.personal("a", "desk").parent
        save(folder / "desk.json", ["600519.SH"])

        def result(names):
            return dict(
                summary="示例",
                total=len(names),
                rows=[dict(code=n, name=n) for n in names],
            )

        with patch.object(
            tracking, "scan", side_effect=[result("ab"), result("ac"), result("cd")]
        ) as fn:
            tracking.capture(self.d, folder, a, datetime(2025, 1, 1, tzinfo=CN_TIME))
            tracking.capture(self.d, folder, a, datetime(2025, 1, 1, tzinfo=CN_TIME))
            h = tracking.capture(
                self.d, folder, a, datetime(2025, 1, 2, tzinfo=CN_TIME)
            )
            self.assertEqual(fn.call_args.kwargs["watch"], ["600519.SH"])
        self.assertEqual(len(h["items"]), 2)
        self.assertEqual(h["removed"], [["a", "a"]])
        self.assertEqual(h["changes"][0], ["c", "c", 1, 2])
        self.assertFalse(
            lab.handle(self.d, "b", dict(task="labHistory", **req))["items"]
        )
        self.assertFalse(tracking.history(folder, dict(a, top=3))["items"])

    def test_scheduled(self):
        for user, v in [("a", "on"), ("b", "off")]:
            lab.handle(
                self.d, user, dict(task="labSave", kind="quality", name="例", track=v)
            )
        with patch.object(tracking, "capture") as record:
            tracking.refresh(self.d)
            record.assert_called_once()
            self.assertEqual(
                record.call_args.args[1], self.d.feed.personal("a", "desk").parent
            )

    def test_archive(self):
        src = self.d.root / "pool-sample.json"
        save(src, [1])
        pulse.archive(self.d)
        dest = next((self.d.root / "history").glob("*/pool-sample.json"))
        self.assertEqual(tracking.read(dest)["data"], [1])

    def test_portfolio(self):
        series = {"a": bars(), "b": bars()}
        conf = cfg("ma", fast=2, slow=5, top=1)
        dates, start, plan = portfolio.prepare(series, conf)
        self.assertEqual(plan[start], ["a"])
        series["b"][start]["close"] = 11
        self.assertEqual(portfolio.prepare(series, conf)[2][start], ["a"])
        series["a"][start]["volume"] = 0
        run = portfolio.simulate(series, (dates, start, plan), 10)
        self.assertEqual(run["skips"], 1)
        self.assertEqual(run["ledger"][0][3], [])
        self.assertEqual(len(run["periods"]), 3)
        self.assertLess(run["gain"], 0)
        series["a"].pop()
        with self.assertRaises(ValueError):
            portfolio.prepare(series, conf)

    def test_cash(self):
        series = {"a": bars(), "b": bars()}
        conf = cfg("ma", fast=2, slow=5, m0=100)
        result = portfolio.simulate(series, portfolio.prepare(series, conf), 10)
        self.assertEqual(result["gain"], 0)

    def test_short_exit_draft(self):
        with patch.object(
            draft, "model_json",
            return_value='{"kind":"macd","holdDays":5,"lossPct":3,"profitPct":6}',
        ):
            form = draft.draft("MACD 最多持有 5 天，止损 3%，止盈 6%")
        self.assertEqual(
            (form["kind"], form["holdDays"], form["lossPct"], form["profitPct"]),
            ("macd", 5, 3, 6),
        )

    def test_draft(self):
        with patch.object(
            draft, "model_json", return_value='{"kind":"ma","fast":7,"slow":18}'
        ):
            self.assertEqual(draft.draft("七日均线")["fast"], 7)
        for text in [
            '{"kind":"ma","code":"unsafe"}',
            '{"kind":"ma","step":0}',
            '{"kind":"ma","track":true}',
            '{"kind":"holder","holdDays":5}',
            '{"kind":"macd","holdDays":1.5}',
            "invalid",
        ]:
            with (
                patch.object(draft, "model_json", return_value=text),
                self.assertRaises(ValueError),
            ):
                draft.draft("不要执行")
