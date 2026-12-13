import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import httpx
from ktem.research.markets import (
    Feeds,
    directory,
    financial_rows,
    cn_series,
    announcements,
    save,
)


class MarketTests(unittest.TestCase):
    def test_aligned_dashboard_and_missing_comparisons(self):
        from ktem.research.dashboard import dashboard, growth, prior

        row = (Decimal("100000000"), "披露值", "https://example.org")
        last = ("2025-01-01", "2025-03-31", 0)
        current = ("2025-04-01", "2025-06-30", 0)
        series = {"a": {last: row, current: row}, "b": {last: row}}
        labels = {"a": "<one>", "b": "two"}
        html = dashboard(series, labels, False, 0, True)
        self.assertIn("最近共同期间 2025-01-01 至 2025-03-31", html)
        self.assertNotIn("<one>", html)
        self.assertEqual(prior(series["a"], current, False), row[0])
        self.assertIsNone(prior(series["a"], current, True))
        self.assertEqual(growth(1, -1), "基期非正")
        series["b"] = {("2025-01-02", "2025-03-31", 0): row}
        self.assertIn("没有起止日完全一致", dashboard(series, labels, False, 0, True))

    def test_directory_and_scope(self):
        data = {
            "stockList": [
                dict(code=c, category=t, zwjc=c)
                for c, t in [
                    ("000001", "A股"),
                    ("600519", "A股"),
                    ("920001", "A股"),
                    ("200001", "B股"),
                ]
            ]
        }
        self.assertEqual(set(directory(data)), {"600519.SH", "000001.SZ", "920001.BJ"})
        with TemporaryDirectory() as root:
            feeds = Feeds(root)
            self.assertNotEqual(
                feeds.personal("tom", "cn"), feeds.personal("tim", "cn")
            )
            with self.assertRaises(ValueError):
                feeds.company("../outside")

    def test_cumulative_and_missing(self):
        rows = {
            f"2025-{day}": ["2026-01-01", "", [v, None, None]]
            for day, v in [("03-31", "100.01"), ("06-30", "212.56"), ("12-31", "500")]
        }
        values = cn_series("000001.SZ", rows, False)
        self.assertEqual(values["2025-04-01", "2025-06-30", 0][0], Decimal("112.55"))
        self.assertEqual(len(values), 2)
        self.assertEqual(len(cn_series("000001.SZ", rows, True)), 1)
        rows["2025-03-31"][0] = "2026-02-01"
        self.assertEqual(len(cn_series("000001.SZ", rows, False)), 1)

    def test_field_selection_and_restatement(self):
        row = dict(
            SECUCODE="000001.SZ",
            CURRENCY="CNY",
            REPORT_DATE="2025-09-30",
            NOTICE_DATE="2025-10-25",
            OPERATE_INCOME_PK="100",
            TOTALOPERATEREVE="200",
        )
        rows = [row, dict(row, NOTICE_DATE="2025-10-26", OPERATE_INCOME_PK="111")]
        parsed = financial_rows({"result": {"data": rows[::-1]}}, "000001.SZ")
        self.assertEqual(parsed["2025-09-30"][-1][:3], ["111", None, None])
        with self.assertRaises(ValueError):
            financial_rows(
                {"result": {"data": [row, dict(row, OPERATE_INCOME_PK="112")]}},
                "000001.SZ",
            )

    def test_events(self):
        item = dict(
            art_code="AN123",
            codes=[dict(stock_code="000001")],
            notice_date="2026-05-01",
            title="年度报告更正公告",
        )
        data = {"data": {"list": [item, item]}}
        parsed = announcements(data, "000001.SZ")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed["AN123"][1], "更正")
        self.assertFalse(announcements(data, "002594.SZ"))

    def test_cache_fallback_is_disclosed(self):
        with TemporaryDirectory() as root:
            save(Path(root) / "directory.json", {"000001.SZ": ["name", "n"]})
            f = Feeds(root)
            with patch.object(
                httpx.Client, "get", side_effect=httpx.ConnectError("offline")
            ):
                self.assertTrue(f.stocks(True))
                self.assertIn("缓存", f.notes[0])
