import unittest
from datetime import date, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ktem.research.desk import Desk
from ktem.research.markets import save
from ktem.research.pulse import build_points
from ktem.research.pulse_history import all_members, extend, series, single_series


class HistoryTests(unittest.TestCase):
    def test_partial_archive_and_rolling_window_keep_exchange_files(self):
        with TemporaryDirectory() as folder:
            d = Desk(folder)
            days = ["2025-01-02", "2025-01-03", "2025-01-06"]
            a, b, c = "510300.SH", "588000.SH", "159915.SZ"
            save(d.root / "pulse-calendar-2025.json", days)
            save(d.root / "pulse-sh-archive.json", {days[0]: {a: [a, 10]}})
            save(d.root / f"pulse-sh-{days[0]}.json", {b: [b, 20]})
            save(d.root / f"sse-{days[1]}.json", {a: [a, 11]})
            save(d.root / f"sz-history-{c}.json", {days[0]: 30})
            rows = {days[0]: {a: [a, 9]}}
            _, fallback = extend(
                d, {"years": [2025]}, [a, b, c], days[-1:], rows, {}, False
            )
            self.assertEqual(rows[days[0]], {a: [a, 9], b: [b, 20], c: [c, 30]})
            self.assertEqual(rows[days[1]], {a: [a, 11]})
            self.assertFalse(fallback)

    def test_older_data_never_replaces_exchange_or_fills_recent_gaps(self):
        with TemporaryDirectory() as folder:
            d = Desk(folder)
            dates = [
                (date(2024, 9, 1) + timedelta(days=i)).isoformat() for i in range(14)
            ]
            save(d.root / "pulse-calendar-2024.json", dates)
            save(d.root / "pulse-series-510300.SH-2024.json", dict.fromkeys(dates, 250))
            save(
                d.root / "pulse-sh-archive.json",
                {dates[0]: {"510300.SH": ["ETF", 123]}},
            )
            rows = {dates[0]: {"510300.SH": ["ETF", 100]}}
            days, source = extend(
                d, {"years": [2024]}, ["510300.SH"], dates[-8:], rows, {}, False
            )
            self.assertEqual(days, dates)
            self.assertEqual(rows[dates[0]]["510300.SH"][1], 100)
            self.assertEqual(source[dates[1]], ["510300.SH"])
            self.assertNotIn("510300.SH", rows[dates[-1]])

    def test_merger_not_redemption(self):
        dates = ["2024-09-19", "2024-09-20"]
        c = "510310.SH"
        p = build_points(
            dates,
            {dates[0]: {c: ["ETF", 100]}, dates[1]: {c: ["ETF", 50]}},
            {c: {dates[1]: 3}},
            {c: "ETF"},
            "2025-12-31",
            {c: 20},
        )["points"][0]
        self.assertEqual(p["units"], 500000)
        self.assertIsNone(p["total"])
        self.assertIsNone(p["held"])
        self.assertEqual(p["event"][0], c)

    @patch("ktem.research.pulse_history.get")
    def test_units_and_duplicate_dates(self, get):
        get.return_value = {"shares": [["2024-09-24", 15000]]}
        self.assertEqual(series("510300.SH", 2024), {"2024-09-24": 1.5})
        get.return_value["shares"] *= 2
        with self.assertRaises(ValueError):
            series("510300.SH", 2024)

    def test_fixed_basket_first_day_and_later_gap(self):
        days = ["2022-08-02", "2022-08-03", "2022-08-04", "2022-08-05"]
        scale = {days[1]: {"a": ["A", 10]}, days[2]: {"a": ["A", 10], "b": ["B", 20]}}
        selected = all_members(days, scale, ["a", "b"])
        self.assertEqual(selected, days[1:])
        points = build_points(selected, scale, {}, {"a": "A", "b": "B"}, None, {})[
            "points"
        ]
        self.assertEqual(points[-1]["units"], 300000)
        self.assertIsNone(points[-1]["total"])
        self.assertIsNone(points[0]["units"])

    def test_nav_before_shares_and_no_flow_across_gap(self):
        with TemporaryDirectory() as tmp:
            d = Desk(tmp)
            c = "510050.SH"
            dates = ["2012-01-04", "2012-01-05", "2012-01-06", "2012-01-09"]
            save(d.root / "pulse-index-nav.json", {"2004-12-30": 1})
            scale = {dates[i]: {c: ["ETF", 10000 * (i + 1)]} for i in (0, 1, 3)}
            s = single_series(
                d, dates, scale, {c: dict.fromkeys(dates, 2)}, {dates[0]: [c]}
            )
            self.assertEqual(s["first"], dates[0])
            self.assertEqual(s["values"][0][:3], ["2004-12-30", 1, None])
            self.assertIsNone(s["values"][1][4])
            self.assertEqual(s["values"][2][4:], [2, True])
            self.assertIsNone(s["values"][-1][4])
