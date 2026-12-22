import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ktem.research.desk import Desk
from ktem.research.etf_check import reconcile, sz_history
from ktem.research.markets import save
from ktem.research.pulse import build_points


class ExchangeChecks(unittest.TestCase):
    @patch("ktem.research.etf_check.fetch")
    def test_szse_pages(self, fetch):
        def page(day):
            return [
                dict(
                    metadata=dict(pagecount=2),
                    data=[
                        dict(
                            fund_code="159915  ", size_date=day, current_size="1,023.22"
                        )
                    ],
                )
            ]

        fetch.side_effect = [page("2026-12-17"), page("2026-12-16")]
        self.assertEqual(
            sz_history("159915.SZ", "2026-12-16", "2026-12-17"),
            {"2026-12-17": 1023.22, "2026-12-16": 1023.22},
        )
        fetch.side_effect = [page("2026-12-15")]
        with self.assertRaises(ValueError):
            sz_history("159915.SZ", "2026-12-16", "2026-12-17")

    def test_omitted_market_and_gap(self):
        days = ["2026-12-16", "2026-12-17", "2026-12-18"]
        codes = ["510300.SH", "159915.SZ"]
        info = {"items": [dict(code=c, industry="宽基") for c in codes]}
        with TemporaryDirectory() as tmp:
            desk = Desk(Path(tmp))
            for day in days:
                save(desk.root / f"sse-{day}.json", {codes[0]: ["ETF", 100]})
            save(desk.root / "sz-history-159915.SZ.json", {days[1]: 50, days[2]: 55})
            totals = {"宽基": [1000000, 1000000, 1550000]}
            checks = reconcile(desk, info, days, totals)["宽基"]
            self.assertEqual(totals["宽基"], [None, 1500000, 1550000])
            self.assertEqual([r["state"] for r in checks], ["缺数", "仅含沪市", "一致"])
            self.assertEqual(checks[1]["raw"], 1000000)

    def test_no_cross_gap_flow(self):
        funds = {"x": "X", "y": "Y"}
        scale = {
            "a": {"x": ["X", 20], "y": ["Y", 30]},
            "b": {"x": ["X", 10]},
            "c": {"x": ["X", 30], "y": ["Y", 20]},
        }
        prices = {k: {"a": 1, "b": 2, "c": 3} for k in funds}
        p, q = build_points(
            ["a", "b", "c"], scale, prices, funds, "a", {"x": 20, "y": 30}
        )["points"]
        self.assertIsNone(p["total"])
        self.assertIsNone(q["units"])
        self.assertEqual(p["units"], 500000)
        self.assertIsNone(q["held"])
        self.assertIsNone(p["scenario"])

    def test_aggregate_omitted_industry(self):
        day = "2026-12-17"
        info = {
            "items": [
                dict(code="510300.SH", industry="甲"),
                dict(code="159915.SZ", industry="乙"),
            ]
        }
        with TemporaryDirectory() as tmp:
            desk = Desk(Path(tmp))
            save(desk.root / f"sse-{day}.json", {"510300.SH": ["ETF", 100]})
            save(desk.root / "sz-history-159915.SZ.json", {day: 50})
            t = reconcile(desk, info, [day], {"甲": [1000000], "乙": [None]})[
                "全部行业"
            ][0]
            self.assertEqual(
                (t["omitted"], t["total"], t["raw"], t["state"]),
                (1, 1500000, 1000000, "仅含沪市"),
            )
